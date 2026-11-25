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


def test_students_own_spelling_is_allowed_but_the_fix_is_not():
    # `done = true`: Python suggests True. The question may quote the student's "true",
    # but must not say "True".
    code = 'done = true\nif done:\n    print("finished")\n'
    ok = "On line 1 you set done to true. Where does Python define a value called true?"
    leak = "On line 1, is true the same as Python's True?"
    assert check_question(ok, giveaways={"True"}, code=code, student_line_text="done = true") == []
    assert check_question(leak, giveaways={"True"}, code=code, student_line_text="done = true")
    assert check_question("On line 1, should done be TRUE?", giveaways={"True"}, code=code,
                          student_line_text="done = true")


@pytest.mark.parametrize("code, must_mention", [
    ("import mylib\n\nr = 3\nprint(r)\n", "import mylib"),
    ("import maths\n", "import maths"),
    ("from math import sqroot\n", "import sqroot from math"),
    ("r = 3\narea = math.pi * r ** 2\n", "imported"),
])
def test_import_errors_get_an_import_fallback_question(code, must_mention):
    report = analyse(run_student_code(code, timeout_s=2))
    q = fallback_question(report)
    assert must_mention in q and "variables" not in q
    assert check_question(q, giveaways=report.giveaways, code=code, student_line_text=report.line_text) == []


def test_misspelled_standard_module_is_a_giveaway():
    report = analyse(run_student_code("import maths\n", timeout_s=2))
    assert "math" in report.giveaways


def test_power_operator_and_dunder_names_are_not_markdown():
    code = "x = 10.0\nprint(x ** 1000)\n"
    q = "On line 2 you work out x ** 1000. Roughly how big is that, and can a decimal number get that big?"
    assert check_question(q, giveaways=set(), code=code) == []
    assert check_question("Is **x** too big on line 2?", giveaways=set(), code=code)


def test_overflow_fallback_questions_pass_the_checks():
    code = "x = 10.0\nprint(x ** 1000)\n"
    report = analyse(run_student_code(code, timeout_s=2))
    from debugger.fallback import followup_fallback
    for q in (fallback_question(report), followup_fallback(report, 1)):
        assert check_question(q, giveaways=report.giveaways, code=code, student_line_text=report.line_text) == []


@pytest.mark.parametrize("q, ok", [
    ("Look at line 2. Try adding print(type(x)) on a new line above line 2 and run it. What does it show?", True),
    ("On line 2, try adding a print of x first. What does it show?", True),
    ("On line 2, try using len(word) to check. What number do you get?", True),
    ("On line 2, try using an int for x. Does that work?", False),
    ("On line 2, try changing x. Does that work?", False),
])
def test_suggesting_an_experiment_is_allowed_but_suggesting_the_change_is_not(q, ok):
    problems = check_question(q, giveaways=set(), code="x = 10.0\nprint(x ** 1000)\n", max_words=60)
    assert (problems == []) == ok, problems


@pytest.mark.parametrize("q, ok", [
    # One question followed by one short pointer: accepted (this was wrongly rejected).
    ("On line 3 you call word.isvowel(). Is isvowel one of the methods that Python strings actually have? "
     "You can check the documentation or run dir(str) to see the list.", True),
    ("On line 2 you call isvowel(). Is isvowel a string method?", True),
    # No question, two questions, or a long tail after the question: rejected.
    ("On line 2 you call isvowel(). Check whether strings have it.", False),
    ("On line 2 you call isvowel(). Is it a string method? Which methods do strings have?", False),
    ("On line 2, is isvowel a string method? Look it up. Then run dir(str). Then compare the names.", False),
])
def test_one_question_may_be_followed_by_one_short_sentence(q, ok):
    problems = check_question(q, giveaways={"isupper"}, code=CODE, student_line_text="if word.isvowel():")
    assert (problems == []) == ok, problems


KEY_CODE = 'student = {"name": "Ana", "age": 19}\nprint(student["Name"])\n'
KEY_LINE = 'print(student["Name"])'


@pytest.mark.parametrize("giveaway", ['"name"', "'name'", "name"])
def test_quoting_the_students_own_wrong_key_is_allowed(giveaway):
    # The student looked up "Name" but the key is "name". Quoting their own "Name" back is
    # fine (both of these were wrongly rejected); saying the right key is not.
    for q in [
        'On line 2 you look up "Name" in student. Compare that spelling with the keys you typed on line 1, '
        "character by character. Are they exactly the same?",
        'On line 2 you look up the key "Name" in student. Compare that exact spelling, letter by letter, with '
        "the keys you used when you created student on line 1. Do they match?",
    ]:
        assert check_question(q, giveaways={giveaway}, code=KEY_CODE, student_line_text=KEY_LINE) == []
    leak = 'On line 2 you look up "Name". Is the key on line 1 actually "name"?'
    assert check_question(leak, giveaways={giveaway}, code=KEY_CODE, student_line_text=KEY_LINE)
