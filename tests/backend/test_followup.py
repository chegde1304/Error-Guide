from types import SimpleNamespace

import pytest

from debugger.followup import FollowUpDraft, followup_for_run
from debugger.prompts import MAX_FOLLOWUP_QUESTIONS
from debugger.providers import ClaudeHintModel
from debugger.runner import run_student_code

ISVOWEL = 'word = input()\nif word.isvowel():\n    print("v")\n'
TRUE = 'done = true\nif done:\n    print("finished")\n'
Q1 = "On line 2 you call isvowel() on a string. Is isvowel actually one of the methods Python strings have?"


class FakeClient:
    """Stands in for anthropic.Anthropic(); returns queued drafts."""

    def __init__(self, drafts):
        self.drafts = list(drafts)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    def _parse(self, **kwargs):
        self.calls.append(kwargs)
        d = self.drafts.pop(0)
        if isinstance(d, Exception):
            raise d
        return SimpleNamespace(stop_reason="end_turn", parsed_output=d)


def draft(assessment, response_type, text, giveaways=("isupper",), cause_line=2):
    return FollowUpDraft(assessment=assessment, assessment_reason="r", root_cause="c", cause_line=cause_line,
                         giveaways=list(giveaways), response_type=response_type, text=text)


def run(code, stdin=""):
    return run_student_code(code, stdin=stdin, timeout_s=2)


def follow(code, turns, drafts, stdin="a\n", model_name="claude-opus-5-5"):
    client = FakeClient(drafts)
    result = followup_for_run(run(code, stdin), turns, model=ClaudeHintModel(client, model_name))
    return result, client


FOUND = "Yes, that's it. Python strings have no isvowel method, so on line 2 Python can't find it and stops. Change line 2 and run the program again."
NARROW = "You're looking at the right line. On line 2, which part comes after the dot, and is that name in the list of string methods?"


def test_student_who_found_it_gets_an_answer():
    result, client = follow(ISVOWEL, [(Q1, "isvowel isnt a real string method")], [draft("found_it", "answer", FOUND)])
    assert result.kind == "answer" and result.final and result.source == "model"
    assert result.assessment == "found_it" and result.text == FOUND
    user = client.calls[0]["messages"][0]["content"]
    assert "<student_reply>\nisvowel isnt a real string method\n</student_reply>" in user
    assert "follow-up tutor" in client.calls[0]["system"][0]["text"]


def test_partly_right_student_gets_a_narrower_question():
    result, _ = follow(ISVOWEL, [(Q1, "something on line 2 is wrong")], [draft("partly", "question", NARROW)])
    assert result.kind == "question" and not result.final and result.turn == 1


def test_found_it_must_be_an_answer_and_question_must_not_be_an_answer():
    result, client = follow(ISVOWEL, [(Q1, "isvowel doesnt exist for strings")],
                            [draft("found_it", "question", NARROW), draft("found_it", "answer", FOUND)])
    assert result.kind == "answer" and result.internal["attempts"] == 2
    assert "rejected_attempt" in client.calls[1]["messages"][0]["content"]


def test_answer_cannot_name_the_fix_unless_the_student_did():
    leak = "Yes. On line 2 Python strings have no isvowel, so use isupper or a membership check. Run it again."
    result, _ = follow(ISVOWEL, [(Q1, "isvowel isn't a method")], [draft("found_it", "answer", leak)] * 2)
    assert result.source == "fallback"
    # The student wrote "True" themselves, so the answer may say it.
    ok = "Yes, that's it. On line 1 Python only knows True with a capital T, so true is an unknown name. Change line 1 and run it again."
    result, _ = follow(TRUE, [("On line 1 where is true created?", "it should be True with a capital")],
                       [draft("found_it", "answer", ok, giveaways=["True"], cause_line=1)], stdin="")
    assert result.source == "model" and result.text == ok


def test_lowercase_spelling_in_reply_does_not_unlock_the_capitalised_fix():
    leak = "On line 1, Python only knows True, so true is unknown. Change line 1 and run it again."
    result, _ = follow(TRUE, [("On line 1 where is true created?", "true is a boolean")],
                       [draft("found_it", "answer", leak, giveaways=["True"], cause_line=1)] * 2, stdin="")
    assert result.source == "fallback"


def test_repeated_question_is_rejected():
    result, _ = follow(ISVOWEL, [(Q1, "dunno")], [draft("unsure", "question", Q1), draft("unsure", "question", NARROW)])
    assert result.text == NARROW and result.internal["attempts"] == 2


def test_last_follow_up_must_answer_and_may_explain_fully():
    turns = [(Q1, "dunno")] + [(f"Question {i} about isvowel on line 2?", "no idea") for i in range(MAX_FOLLOWUP_QUESTIONS - 1)]
    full = "On line 2, isvowel is not a string method, so Python stops there. Strings have isupper and others but not isvowel. Change line 2 and run it again."
    result, client = follow(ISVOWEL, turns, [draft("unsure", "question", NARROW), draft("unsure", "answer", full)])
    assert result.kind == "answer" and result.final and result.text == full
    assert "last allowed follow-up" in client.calls[0]["messages"][0]["content"]


def test_model_failure_falls_back_to_a_more_concrete_question():
    result, _ = follow(ISVOWEL, [(Q1, "no idea")], [RuntimeError("boom")])
    assert result.source == "fallback" and result.kind == "question" and not result.final
    assert "dir(str)" in result.text and "isupper" not in result.text


def test_fallback_recognises_a_reply_that_names_the_fix():
    result, _ = follow(TRUE, [("On line 1 where is true created?", "should it be True")], [RuntimeError("boom")], stdin="")
    assert result.kind == "answer" and result.final and result.text.startswith("Yes, that's it.")


def test_fallback_answers_on_the_last_turn():
    turns = [(Q1, "no")] * (MAX_FOLLOWUP_QUESTIONS)
    result, _ = follow(ISVOWEL, turns, [RuntimeError("boom")])
    assert result.kind == "answer" and result.final and "line 2" in result.text


def test_no_error_gives_nothing():
    client = FakeClient([])
    assert followup_for_run(run('print("ok")\n'), [(Q1, "x")], model=ClaudeHintModel(client)) is None
