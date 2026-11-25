import pytest

from debugger.analysis import analyse
from debugger.explain import explain
from debugger.runner import run_student_code
from evals.cases import CASES

MORE = {
    "none-round": ("x = None\nprint(round(x, 1))\n", "round() was not given a number"),
    "none-attr": ("x = None\nx.append(1)\n", "The value is None, so it has no .append"),
    "int-call": ("n = 5\nn()\n", "An integer can't be called like a function"),
    "len-int": ("print(len(5))\n", "len() can't measure an integer"),
    "missing-arg": ("def f(a, b):\n    return a\nf(1)\n", "f() was called without all the values it needs"),
    "str-lt-int": ('print("3" < 4)\n', "Python can't compare these two values with <"),
    "unpack": ("a, b = [1, 2, 3]\n", "More values than variables"),
    "eof": ("x = input()\n", "The program asked for input but there was none"),
    "paren": ('print("hi"\n', "A bracket ( is opened but never closed"),
    "quote": ('print("hi)\n', "A piece of text is missing its closing quote"),
    "module": ("import numpi\n", "Python can't find a module called numpi"),
    "float-power": ("x = 10.0\nprint(x ** 1000)\n", "The result is too big for a decimal number"),
    "math-exp": ("import math\nprint(math.exp(1000))\n", "A math function's result is too big"),
    "int-to-float": ("print(float(10 ** 400))\n", "This whole number is too big to turn into a decimal"),
    "inf-to-int": ('print(int(float("inf")))\n', "Infinity can't become a whole number"),
    "too-big-for-c": ("print(len(range(10 ** 30)))\n", "This number is too big for that function"),
    "no-import": ("r = 3\narea = math.pi * r ** 2\n", "math is a module that hasn't been imported"),
    "import-too-late": ("print(random.randint(1, 6))\nimport random\n", "random is a module that hasn't been imported"),
    "unknown": ('raise RuntimeError("boom")\n', "Your program stopped with a RuntimeError"),
}


def friendly_for(code, stdin=""):
    report = analyse(run_student_code(code, stdin=stdin, timeout_s=2))
    return report, explain(report)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_every_common_bug_gets_a_plain_explanation_without_the_answer(case):
    report, f = friendly_for(case.code, case.stdin)
    assert f is not None and f.title and f.message
    text = f"{f.title} {f.message}"
    # No Python jargon a beginner can't read, and none of Python's suggestions.
    for jargon in ("Traceback", "NoneType", "subscriptable", "operand", "literal", "Did you mean", "Maybe you meant"):
        assert jargon not in text, (jargon, text)
    for giveaway in report.giveaways:
        assert giveaway not in text.replace(case.code, ""), (giveaway, text)
    if report.line:
        assert f"line {report.line}" in f.message


@pytest.mark.parametrize("key", MORE)
def test_specific_wording(key):
    code, title = MORE[key]
    _, f = friendly_for(code)
    assert f.title == title


def test_typo_explanation_does_not_name_the_real_variable():
    _, f = friendly_for("total = 0\nprint(totl)\n")
    assert "totl" in f.message and "total" not in f.message


# Syntax errors: the box follows Python's own suggestion instead of a generic message.
SYNTAX = {
    "comma": ("scores = [10, 20 30, 40]\n", "Python thinks a comma (,) is missing"),
    "if-assign": ("x = 5\nif x = 5:\n    print(1)\n", "A single = is used where Python expected a comparison"),
    "print-no-brackets": ('print "hi"\n', "print needs round brackets"),
    "curly-quotes": ("print(\u201chi\u201d)\n", "There are curly quote marks in your code"),
    "return-outside": ("return 5\n", "return is only allowed inside a function"),
    "break-outside": ("break\n", "break is only allowed inside a loop"),
    "def-no-brackets": ("def greet:\n    print(\"hi\")\n\ngreet()\n", "Python expected an opening bracket ("),
    "import-nothing": ("from math import\n", "Nothing comes after import"),
}


@pytest.mark.parametrize("key", SYNTAX)
def test_syntax_error_wording_follows_pythons_suggestion(key):
    code, title = SYNTAX[key]
    report, f = friendly_for(code)
    assert report.error_type in ("SyntaxError", "IndentationError", "TabError")
    assert f.title == title, f
    assert f"line {report.line}" in f.message
    for jargon in ("Did you mean", "Maybe you meant", "Perhaps you forgot", "literal"):
        assert jargon not in f.title + f.message


def test_different_syntax_errors_get_different_messages():
    messages = {friendly_for(code)[1].message for code, _ in SYNTAX.values()}
    assert len(messages) == len(SYNTAX)


@pytest.mark.parametrize("tok, title", [
    ("in", "Python expected the word in"),
    ("]", "Python expected a closing bracket ]"),
    ("=>", "Python expected '=>'"),
])
def test_any_expected_token_message_gets_its_own_wording(tok, title):
    from debugger.analysis import ErrorReport
    report = ErrorReport(kind="syntax", error_type="SyntaxError", message=f"expected '{tok}'", line=3)
    f = explain(report)
    assert f.title == title
    assert f.message.startswith("On line 3,")


def test_assignment_in_if_mentions_comparison():
    _, f = friendly_for("x = 5\nif x = 5:\n    print(1)\n")
    assert "==" in f.message


def test_no_error_gives_nothing():
    report, f = friendly_for('print("ok")\n')
    assert f is None
