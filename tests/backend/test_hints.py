from types import SimpleNamespace

from debugger.hints import HintDraft, generate_stage1_hint
from debugger.providers import ClaudeHintModel

CODE = 'word = "a"\nif word.isvowel():\n    print("v")\n'


class FakeClient:
    """Stands in for anthropic.Anthropic(); returns queued drafts."""

    def __init__(self, drafts):
        self.drafts = list(drafts)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    def _parse(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(stop_reason="end_turn", parsed_output=self.drafts.pop(0))


def draft(question, giveaways=("isupper",)):
    return HintDraft(root_cause="isvowel is not a str method", misconception="isvowel exists",
                     cause_line=2, concept="string methods", giveaways=list(giveaways), question=question)


GOOD = "On line 2 you call isvowel() on a string. Is isvowel actually one of the methods Python strings have?"


def test_model_question_is_returned():
    client = FakeClient([draft(GOOD)])
    hint = generate_stage1_hint(CODE, model=ClaudeHintModel(client))
    assert hint.status == "hint" and hint.source == "model" and hint.question == GOOD
    assert hint.error_type == "AttributeError" and hint.cause_line == 2
    call = client.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert "isvowel" in call["messages"][0]["content"]
    assert "root_cause" not in hint.student_view()


def test_leaky_question_is_retried_with_feedback():
    client = FakeClient([draft("On line 2, did you mean isupper?"), draft(GOOD)])
    hint = generate_stage1_hint(CODE, model=ClaudeHintModel(client))
    assert hint.source == "model" and hint.question == GOOD
    assert "rejected_attempt" in client.calls[1]["messages"][0]["content"]
    assert hint.internal["attempts"] == 2


def test_falls_back_after_two_bad_questions():
    bad = draft("You should use a different method on line 2?")
    hint = generate_stage1_hint(CODE, model=ClaudeHintModel(FakeClient([bad, bad])))
    assert hint.source == "fallback"
    assert "isvowel" in hint.question and hint.question.endswith("?")


def test_model_failure_falls_back():
    class Broken(FakeClient):
        def _parse(self, **kwargs):
            raise ConnectionError("offline")

    hint = generate_stage1_hint(CODE, model=ClaudeHintModel(Broken([])))
    assert hint.source == "fallback" and "offline" in hint.internal["fallback_reason"]


def test_working_code_gets_no_hint():
    hint = generate_stage1_hint('print("ok")\n', model=ClaudeHintModel(FakeClient([])))
    assert hint.status == "no_error" and hint.question is None and hint.stdout == "ok\n"


def test_student_view_hides_python_suggestion():
    hint = generate_stage1_hint(CODE, model=ClaudeHintModel(FakeClient([draft(GOOD)])))
    assert "Did you mean" in hint.error_message
    assert hint.student_view()["error_message"] == "'str' object has no attribute 'isvowel'"


def test_lowercase_true_gets_the_model_question_not_the_fallback(caplog):
    code = 'done = true\nif done:\n    print("finished")\n'
    q = "On line 1 you set done to true. Where in your program is a value called true created?"
    client = FakeClient([draft(q, giveaways=())])
    with caplog.at_level("INFO"):
        hint = generate_stage1_hint(code, model=ClaudeHintModel(client, "claude-haiku-5-5"))
    assert hint.source == "model" and hint.question == q
    assert "on attempt 1" in caplog.text


def test_haiku_request_has_no_fallbacks_but_opus_does():
    haiku, opus = FakeClient([draft(GOOD)]), FakeClient([draft(GOOD)])
    generate_stage1_hint(CODE, model=ClaudeHintModel(haiku, "claude-haiku-5-5"))
    generate_stage1_hint(CODE, model=ClaudeHintModel(opus))
    assert "fallbacks" not in haiku.calls[0] and "betas" not in haiku.calls[0]
    assert opus.calls[0]["fallbacks"] == "default"


def test_fallback_reason_is_logged(caplog):
    leaky = draft("On line 2, did you mean isupper?")
    client = FakeClient([leaky, leaky])
    with caplog.at_level("INFO"):
        hint = generate_stage1_hint(CODE, model=ClaudeHintModel(client))
    assert hint.source == "fallback"
    assert "rejected by guardrails" in caplog.text
    assert "used the fallback question" in caplog.text
