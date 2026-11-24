import pytest

from debugger.analysis import analyse
from debugger.fallback import fallback_question
from debugger.guardrails import check_question
from debugger.runner import run_student_code
from evals.cases import CASES

CODE = 'word = input()\nif word.isvowel():\n    print("v")\n'


def test_good_question_passes():
    q = "On line 2 you call isvowel() on a string. Is isvowel actually one of the methods Python strings have?"
    assert check_question(q, giveaways={"isupper"}, code=CODE, student_line_text="if word.isvowel():") == []


@pytest.mark.parametrize("q", [
    "Did you mean to use isupper on line 2?",
    "On line 2, you should check membership with in instead?",
    "On line 2 isvowel is wrong. Is it a method? What could you use?",
    "Is `isvowel` a string method on line 2?",
    "What does the error mean?",
])
def test_bad_questions_are_rejected(q):
    assert check_question(q, giveaways={"isupper"}, code=CODE, student_line_text="if word.isvowel():")


def test_student_words_are_not_giveaways():
    # The student wrote 'total' on the failing line, so quoting it back is fine.
    q = "On line 3, where is total given its first value?"
    assert check_question(q, giveaways={"total"}, code="x=1\n\nprint(total)\n", student_line_text="print(total)") == []


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_fallback_questions_never_leak(case):
    report = analyse(run_student_code(case.code, stdin=case.stdin, timeout_s=2))
    q = fallback_question(report)
    problems = check_question(q, giveaways=report.giveaways | set(case.must_not_say),
                              code=case.code, student_line_text=report.line_text)
    assert problems == [], (q, problems)
