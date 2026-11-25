"""Logic errors: comparing the output with what the student expected, guessing the kind
of mistake, and the stage 1 / stage 2 hints about it."""

from types import SimpleNamespace

import pytest

from debugger.followup import FollowUpDraft, followup_for_run
from debugger.guardrails import check_question, logic_giveaway_problems, new_code_problems
from debugger.hints import LogicDraft, hint_for_run
from debugger.logic import analyse_logic, compare_output, describe_difference, strip_prompts
from debugger.prompts import LOGIC_SYSTEM_PROMPT, MAX_FOLLOWUP_QUESTIONS
from debugger.providers import ClaudeHintModel
from debugger.runner import run_student_code
from evals.logic_cases import CASES

SUM = "total = 0\nfor i in range(1, 5):\n    total = total + i\nprint(total)\n"
FACT = "def factorial(n):\n    if n == 0:\n        return 0\n    return n * factorial(n - 1)\n\nprint(factorial(5))\n"
AVG = "a = 4\nb = 8\naverage = a + b / 2\nprint(average)\n"


class FakeClient:
    def __init__(self, drafts):
        self.drafts = list(drafts)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    def _parse(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(stop_reason="end_turn", parsed_output=self.drafts.pop(0))


def model(drafts):
    client = FakeClient(drafts)
    return ClaudeHintModel(client, "claude-haiku-5-5"), client


def logic_draft(question, category="off_by_one", cause_line=2, giveaways=("6",)):
    return LogicDraft(root_cause="r", misconception="m", cause_line=cause_line, concept="loops",
                      giveaways=list(giveaways), question=question, category=category)


def run(code, stdin=""):
    return run_student_code(code, stdin=stdin, timeout_s=3)


# ---- Comparing outputs ---------------------------------------------------------------


def test_same_output_matches_ignoring_trailing_spaces_and_blank_lines():
    assert compare_output("15  \n\n", "\n15\n").matches
    assert not compare_output("15\n", "16\n").matches


def test_input_prompts_are_not_part_of_the_output():
    code = 'n = int(input("Enter n: "))\nprint(n * 2)\n'
    assert strip_prompts("Enter n: 10\n", code) == "10\n"
    assert compare_output("Enter n: 10\n", "10", code).matches
    assert compare_output("Enter n: 10\n", "Enter n: 10", code).matches  # typed with the prompt


@pytest.mark.parametrize("actual, expected, says", [
    ("10\n", "15\n", 'Line 1 of the output is "10", but you expected "15".'),
    ("Ann\nBo\n", "Ann\nBo\nCy\n", 'The missing line 3 should be "Cy"'),
    ("5\n4\n3\n2\nLiftoff!\n", "5\n4\n3\n2\n1\nLiftoff!\n", 'The line "1" (line 5 of what you expected) is missing'),
    ("1\n2\n3\n", "1\n2\n", 'The extra line 3 is "3"'),
    ("Total:10\n", "Total: 10\n", "the difference is in spaces or capital letters"),
])
def test_difference_is_described_in_plain_english(actual, expected, says):
    title, message = describe_difference(compare_output(actual, expected))
    assert title == "Your output is different from what you expected"
    assert says in message


# ---- Guessing the kind of mistake -----------------------------------------------------


@pytest.mark.parametrize("case", CASES, ids=[c.id for c in CASES])
def test_sample_programs_get_the_right_kind_of_mistake_and_line(case):
    r = run(case.code, case.stdin)
    assert r.ok, r.stderr
    report = analyse_logic(case.code, r.stdout, case.expected)
    assert report is not None and report.kind == "logic" and report.has_error
    assert report.details["category"] == case.category
    assert report.line in case.cause_lines


def test_facts_describe_the_code_without_guessing():
    report = analyse_logic(FACT, "0\n", "120\n")
    assert "factorial stops calling itself when n == 0 (line 2) and returns 0 there." in report.facts
    report = analyse_logic(AVG, "8.0\n", "6.0\n")
    assert any("Python works out b / 2 first" in f for f in report.facts)
    report = analyse_logic(SUM, "10\n", "15\n")
    assert "On line 2, range(1, 5) starts at 1 and stops before reaching 5." in report.facts


def test_matching_output_is_not_a_logic_error():
    assert analyse_logic(SUM, "10\n", "10\n") is None
    hint = hint_for_run(run(SUM), expected="10")
    assert hint.status == "no_error"


def test_output_with_no_clues_is_other():
    report = analyse_logic('print("hello")\n', "hello\n", "goodbye\n")
    assert report.details["category"] == "other"


# ---- Guardrails for logic hints --------------------------------------------------------


def test_code_that_is_not_in_the_program_is_rejected():
    assert new_code_problems("On line 2, what if it were range(1, 6)?", SUM)
    assert new_code_problems("On line 2, would i <= 5 behave differently?", "i = 1\nwhile i < 5:\n    i += 1\n")
    # Quoting the student's own code, or suggesting a print, is fine.
    assert not new_code_problems("On line 2 you wrote range(1, 5). What does print(i) show?", SUM)


def test_short_giveaways_count_for_logic_hints():
    allowed = SUM + "\n15\n10"
    assert logic_giveaway_problems("Should the loop reach 6?", {"6"}, allowed)
    assert not logic_giveaway_problems("Which values between 1 and 5 does it add?", {"1", "5"}, allowed)


def test_rule_based_questions_pass_the_question_checks():
    for case in CASES:
        hint = hint_for_run(run(case.code, case.stdin), expected=case.expected)
        assert hint.source == "fallback" and hint.category == case.category
        assert not check_question(hint.question, giveaways=set(), code=case.code), (case.id, hint.question)
        assert not new_code_problems(hint.question, case.code), (case.id, hint.question)


# ---- Stage 1 with a model ---------------------------------------------------------------


GOOD = "You expected 15 but got 10. On line 2 you wrote range(1, 5). Which values does i actually take, first and last?"


def test_model_hint_for_a_logic_error():
    m, client = model([logic_draft(GOOD)])
    hint = hint_for_run(run(SUM), model=m, expected="15")
    assert hint.source == "model" and hint.question == GOOD
    assert hint.category == "off_by_one" and hint.cause_line == 2 and hint.error_type == "LogicError"
    call = client.calls[0]
    assert call["system"][0]["text"] == LOGIC_SYSTEM_PROMPT
    user = call["messages"][0]["content"]
    assert "<expected_output>\n15\n</expected_output>" in user
    assert "<actual_output>\n10\n</actual_output>" in user
    assert "<first_guess>category: off_by_one, line 2</first_guess>" in user


def test_model_hint_that_writes_the_fix_is_retried_then_falls_back():
    leak = "On line 2 the loop uses range(1, 5). What happens with range(1, 6)?"
    m, client = model([logic_draft(leak), logic_draft("Should line 2 go up to 6?")])
    hint = hint_for_run(run(SUM), model=m, expected="15")
    assert hint.source == "fallback" and hint.category == "off_by_one"
    assert "range(1, 6)" in client.calls[1]["messages"][0]["content"]  # the model is told what was wrong
    assert len(hint.internal["rejected"]) == 2


def test_unknown_category_from_the_model_keeps_the_first_guess():
    q = "On line 3 you wrote average = a + b / 2. With a as 4 and b as 8, what does Python work out first?"
    m, _ = model([logic_draft(q, category="maths", cause_line=3, giveaways=[])])
    hint = hint_for_run(run(AVG), model=m, expected="6.0")
    assert hint.source == "model" and hint.category == "calculation"


def test_prompt_stays_short_for_haiku():
    assert len(LOGIC_SYSTEM_PROMPT.split()) < 550


# ---- Stage 2 ------------------------------------------------------------------------------


def test_followups_without_a_model_step_down_then_answer():
    r = run(FACT)
    hint = hint_for_run(r, expected="120")
    turns = [(hint.question, "idk")]
    seen = [hint.question]
    for turn in range(1, MAX_FOLLOWUP_QUESTIONS + 1):
        f = followup_for_run(r, turns, expected="120")
        assert f.source == "fallback" and f.turn == turn
        assert f.text not in seen
        seen.append(f.text)
        if f.final:
            break
        assert f.kind == "question" and "factorial" in f.text
        turns.append((f.text, "not sure"))
    assert f.kind == "answer" and "base case on line 2" in f.text


def test_reply_naming_the_kind_of_mistake_counts_as_found_without_a_model():
    r = run(SUM)
    hint = hint_for_run(r, expected="15")
    f = followup_for_run(r, [(hint.question, "oh it stops one before 5 so 5 is not included")], expected="15")
    assert f.kind == "answer" and f.assessment == "found_it"


def test_model_followup_gets_both_outputs_and_cannot_write_the_fix():
    q1 = GOOD
    leak = FollowUpDraft(assessment="unsure", assessment_reason="r", root_cause="c", cause_line=2, giveaways=[],
                         response_type="question", text="No worries. On line 2, what would range(1, 6) give you?")
    ok = FollowUpDraft(assessment="unsure", assessment_reason="r", root_cause="c", cause_line=2, giveaways=[],
                       response_type="question",
                       text="That's okay. Add print(i) inside the loop on line 2. Which numbers come out?")
    client = FakeClient([leak, ok])
    f = followup_for_run(run(SUM), [(q1, "idk")], model=ClaudeHintModel(client, "claude-haiku-5-5"), expected="15")
    assert f.source == "model" and f.text == ok.text
    user = client.calls[0]["messages"][0]["content"]
    assert "<expected_output>\n15\n</expected_output>" in user and "<error_output>" not in user
    assert "or it ran but printed something different" in client.calls[0]["system"][0]["text"]


def test_crash_followups_are_unchanged_by_expected_output():
    # A crash is still a crash, even if the student also typed an expected output.
    crash = 'word = input()\nif word.isvowel():\n    print("v")\n'
    r = run(crash, "a\n")
    hint = hint_for_run(r, expected="v")
    assert hint.error_type == "AttributeError" and hint.category is None
