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
    assert "sitting next to a student" in client.calls[0]["system"][0]["text"]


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


def test_name_shown_in_pythons_message_may_be_used():
    # Python's message in the Output tab already says "Did you mean: 'True'?", so saying True
    # is quoting what the student can see, not a leak.
    text = "On line 1, Python only knows True, so true is unknown. Change line 1 and run it again."
    result, _ = follow(TRUE, [("On line 1 where is true created?", "true is a boolean")],
                       [draft("found_it", "answer", text, giveaways=["True"], cause_line=1)], stdin="")
    assert result.source == "model"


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
    assert result.kind == "answer" and result.final and result.text.startswith("Yes, you've got it.")


def test_fallback_answers_on_the_last_turn():
    turns = [(Q1, "no")] * (MAX_FOLLOWUP_QUESTIONS)
    result, _ = follow(ISVOWEL, turns, [RuntimeError("boom")])
    assert result.kind == "answer" and result.final and "line 2" in result.text


def test_no_error_gives_nothing():
    client = FakeClient([])
    assert followup_for_run(run('print("ok")\n'), [(Q1, "x")], model=ClaudeHintModel(client)) is None


GEN = 'squares = (x * x for x in range(5))\n\nprint("Sum:", sum(squares))\nprint("Max:", max(squares))\n'


def test_used_up_generator_is_explained_to_the_model_and_the_student():
    from debugger.analysis import analyse
    from debugger.explain import explain

    report = analyse(run(GEN, ""))
    facts = " ".join(report.facts)
    assert "created on line 1 as a generator" in facts and "Line 3 already went through" in facts
    assert {"list(", "square brackets"} <= report.giveaways
    assert explain(report).title == "max() was given nothing to look at"


def test_follow_ups_escalate_instead_of_repeating():
    q1 = "On line 4, max() finds nothing in squares. What do you think squares still contains after line 3 has gone through it?"
    first, _ = follow(GEN, [(q1, "idk")], [RuntimeError("down")], stdin="")
    second, _ = follow(GEN, [(q1, "idk"), (first.text, "no clue")], [RuntimeError("down")], stdin="")
    assert "print(sum(squares)) twice" in first.text
    assert "line 1" in second.text and second.text != first.text


def test_reworded_repeat_is_rejected_and_the_prompt_lists_what_was_said():
    q1 = "On line 4, max() finds nothing in squares. What does squares contain after line 3 uses it?"
    asked = "Okay. On line 4, max() finds nothing in squares. What does squares still contain after line 3 used it?"
    better = "Fair enough. Try putting print(sum(squares)) twice in a row right after line 1. Do both lines print the same number?"
    turns = [(q1, "it has numbers"), (asked, "still numbers?")]
    result, client = follow(GEN, turns, [draft("wrong_idea", "question", asked, giveaways=(), cause_line=1),
                                         draft("wrong_idea", "question", better, giveaways=(), cause_line=1)], stdin="")
    assert result.text == better and result.internal["attempts"] == 2
    user = client.calls[0]["messages"][0]["content"]
    assert "<already_said>" in user and asked in user
    assert "follow-up 2 of at most 3" in user


@pytest.mark.parametrize("reply, opening", [
    ("i dont know", "That's okay"),
    ("just tell me the answer", "I'd rather help you spot it yourself"),
    ("maybe word is empty", "Okay, let's look at it from a slightly different angle."),
])
def test_rule_based_follow_up_reacts_to_the_kind_of_reply(reply, opening):
    result, _ = follow(ISVOWEL, [(Q1, reply)], [RuntimeError("boom")])
    assert result.text.startswith(opening)
    # It can't understand the reply, so it never claims the reply helped or was close.
    for claim in ("Thanks", "that helps", "closer", "Nearly"):
        assert claim not in result.text


def test_overflow_follow_up_quotes_the_power_operator():
    # ** used to be mistaken for Markdown, so every model question quoting x ** 1000 was rejected.
    code = "x = 10.0\nprint(x ** 1000)\n"
    q = "That's okay. On line 2 you work out x ** 1000. Is there a biggest number a decimal like 10.0 can hold?"
    result, _ = follow(code, [("On line 2, how big is x ** 1000?", "i dont know")],
                       [draft("unsure", "question", q, giveaways=(), cause_line=2)], stdin="")
    assert result.source == "model" and result.text == q


MATH = "import math\nprint(math.sqroot(16))\n"


def test_text_the_student_can_see_is_not_flagged():
    from debugger.guardrails import check_question

    # Python's message (minus its hidden suggestion) is on screen, so its words may be quoted
    # even when they would otherwise look like instructions or giveaways.
    visible = "ValueError: should be a positive number, try using abs"
    q = 'On line 2 Python says "try using abs". What value does x have just before that line?'
    code = "x = -1\nprint(f(x))\n"
    assert check_question(q, giveaways={"abs"}, code=code)  # not visible: flagged
    assert check_question(q, giveaways={"abs"}, code=code, visible_text=visible) == []


def test_hint_may_point_at_the_did_you_mean_in_the_output_tab():
    # From the log: this was rejected for "did you mean", but the Output tab shows Python's
    # full message, suggestion included, so pointing at it is fine.
    hint = ("That's okay, it's easy to miss a letter in a name like this. Look closely at the word right "
            "after math. on line 2 and read it letter by letter. Does it have the same letters, in the same "
            "order, as the name in the error message's Did you mean hint?")
    result, _ = follow(MATH, [("On line 2, does math really contain sqroot?", "i dont know")],
                       [draft("unsure", "question", hint, giveaways=("sqrt",))], stdin="")
    assert result.source == "model" and result.text == hint


def test_visible_did_you_mean_would_be_allowed():
    from debugger.guardrails import check_question

    q = "On line 2, what does the Did you mean part of the error say, and how is it spelled differently?"
    code = "import math\nprint(math.sqroot(16))\n"
    shown = "AttributeError: module 'math' has no attribute 'sqroot'. Did you mean: 'sqrt'?"
    assert check_question(q, giveaways={"sqrt"}, code=code, visible_text=shown) == []


def test_contrasting_list_question_is_not_a_giveaway():
    # From the log: rejected for "list" and "once", which the model had listed as giveaways.
    # Asking "a list you can read again, or something that hands out values one at a time?" is
    # exactly what a tutor would ask; it doesn't state the fix.
    hint = ("That's okay, this one is easy to miss. Look at line 1 and the round brackets around the expression, "
            "and think about whether that makes squares a list you can read again or something that hands out "
            "its values one at a time. What happens to those values once sum() has taken them all?")
    result, _ = follow(GEN, [("On line 4, what does squares contain after line 3?", "i dont know")],
                       [draft("unsure", "question", hint, giveaways=("list", "once", "list(", "square brackets"),
                              cause_line=1)], stdin="")
    assert result.source == "model" and result.text == hint


def test_the_fix_itself_is_still_blocked_in_a_generator_hint():
    from debugger.guardrails import check_question

    for leak in ["On line 1, what if you wrapped it in list( ) so squares keeps its values?",
                 "On line 1, would square brackets instead of round ones keep the values?"]:
        assert check_question(leak, giveaways={"list", "list(", "square brackets"}, code=GEN, max_words=60)


ISVOWEL15 = 'def count_vowels(xs):\n    ans = 0\n    for x in xs:\n        if x.isvowel():\n            ans += 1\n    return ans\n\nprint(count_vowels("vrbik"))\n'


def test_hint_that_doubts_the_student_is_rejected_and_a_kind_one_passes():
    # From the log: the student said "i thought it was a method that str had".
    accusatory = ("Makes sense you'd think so, since it's written just like a method call on line 4. The real "
                  "question is whether that exact name after the dot is one a str comes with. Have you used any "
                  "string methods before, and does isvowel look like one of them?")
    kind = ("That's a fair guess, since it's written just like a string method on line 4. Let's check it "
            "together: if you run print(dir(str)), Python lists every method a string has. Is isvowel in that list?")
    result, client = follow(ISVOWEL15, [("On line 4 you call x.isvowel(). Is isvowel a str method?",
                                         "i thought it was a method that str had")],
                            [draft("wrong_idea", "question", accusatory, giveaways=(), cause_line=4),
                             draft("wrong_idea", "question", kind, giveaways=(), cause_line=4)], stdin="")
    assert result.text == kind and result.internal["attempts"] == 2
    problems = " ".join(result.internal["rejected"][0]["problems"])
    assert "the real question" in problems and "have you used" in problems
    assert "Let's check it together" in client.calls[0]["system"][0]["text"]
