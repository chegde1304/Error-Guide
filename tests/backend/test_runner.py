import pytest

from debugger.analysis import analyse
from debugger.explain import explain
from debugger.runner import SandboxUnavailable, result_from_piston

LOOP = "i = 0\nwhile i < 5:\n    print(i)\n"


@pytest.mark.parametrize("run", [
    {"status": "TO", "stdout": "0\n0\n", "stderr": "", "code": None, "signal": "SIGKILL"},
    {"status": "XX", "message": "Sandbox keeper received fatal signal 6", "stdout": "0\n" * 50,
     "stderr": "", "code": None, "signal": None},
    {"status": None, "message": None, "stdout": "0\n", "stderr": "Sandbox keeper received fatal signal 6",
     "code": 1, "signal": None},
    {"status": "OL", "message": "stdout length exceeded", "stdout": "0\n", "stderr": "", "code": None,
     "signal": "SIGKILL"},
    {"status": "SG", "stdout": "0\n", "stderr": "", "code": None, "signal": "SIGABRT"},
])
def test_sandbox_stopping_a_loop_is_reported_as_a_timeout(run):
    result = result_from_piston(LOOP, "", run)
    assert result.timed_out and result.returncode is None
    assert "Sandbox" not in result.stderr
    f = explain(analyse(result))
    assert "loop" in f.message.lower()


def test_python_errors_are_not_mistaken_for_timeouts():
    run = {"status": "RE", "stdout": "", "code": 1, "signal": None, "message": "",
           "stderr": 'Traceback (most recent call last):\n  File "/piston/jobs/x/main.py", line 1, in <module>\n'
                     "    print(1/0)\nZeroDivisionError: division by zero\n"}
    result = result_from_piston("print(1/0)\n", "", run)
    assert not result.timed_out and result.returncode == 1
    assert analyse(result).error_type == "ZeroDivisionError"


def test_internal_sandbox_failure_without_a_loop_is_a_sandbox_problem():
    run = {"status": "XX", "message": "Sandbox keeper received fatal signal 6", "stdout": "",
           "stderr": "", "code": None, "signal": None}
    with pytest.raises(SandboxUnavailable):
        result_from_piston('print("hi")\n', "", run)
