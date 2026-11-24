import pytest

from debugger.analysis import analyse
from debugger.runner import run_student_code
from evals.cases import CASES


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_detects_error_type_and_line(case):
    report = analyse(run_student_code(case.code, stdin=case.stdin, timeout_s=2))
    assert report.has_error
    assert report.error_type == case.error_type
    assert report.line == case.error_line


def test_no_error():
    report = analyse(run_student_code('print("hi")\n'))
    assert report.kind == "none" and not report.has_error


def test_isvowel_facts_are_verified():
    code = 'w = "a"\nw.isvowel()\n'
    report = analyse(run_student_code(code))
    assert any("'isvowel' is not an attribute or method of Python's built-in str type" in f for f in report.facts)


def test_name_typo_marks_real_name_as_giveaway():
    report = analyse(run_student_code("total = 1\nprint(totl)\n"))
    assert "total" in report.giveaways


def test_python_did_you_mean_is_a_giveaway():
    report = analyse(run_student_code("import math\nmath.sqroot(4)\n"))
    assert "sqrt" in report.giveaways


def test_use_before_assignment_fact():
    report = analyse(run_student_code("print(x)\nx = 3\n"))
    assert any("after it is used" in f for f in report.facts)


def test_chained_exception_uses_last():
    code = "try:\n    1/0\nexcept ZeroDivisionError:\n    [][1]\n"
    report = analyse(run_student_code(code))
    assert report.error_type == "IndexError" and report.line == 4
