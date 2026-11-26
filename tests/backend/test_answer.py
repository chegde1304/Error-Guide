"""Socratic answer mode (debugger/answer.py and POST /api/answer).

The answer is meant to give the fix away, so it skips the hint guardrails, as in
the team version. The hints themselves must still be checked: see
test_hints_are_still_guarded below.
"""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import app
from debugger.answer import AnswerDraft, answer_for_run
from debugger.hints import HintDraft, generate_stage1_hint
from debugger.providers import ClaudeHintModel
from debugger.runner import run_student_code
from tools import fake_piston

ISVOWEL = 'word = "a"\nif word.isvowel():\n    print("v")\n'
DIVISION = "total = 10\ncount = 0\nprint(total / count)\n"

# Everything the hint guardrails reject: names the fix, says "you should", shows code.
LEAKY_FIX = "You should use isupper() instead, so change line 2 to:\n```\nif word.isupper():\n```"


class FakeClient:
    """Stands in for anthropic.Anthropic(); returns queued drafts, or raises."""

    def __init__(self, drafts):
        self.drafts = list(drafts)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    def _parse(self, **kwargs):
        self.calls.append(kwargs)
        item = self.drafts.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(stop_reason="end_turn", parsed_output=item)


def answer(diagnosis="isvowel is not a string method.", fix=LEAKY_FIX, reasoning="Strings have no isvowel."):
    return AnswerDraft(reasoning=reasoning, diagnosis=diagnosis, fix=fix)


# === No guardrails on the answer ===


def test_answer_is_returned_as_written_with_no_guardrail_redraft():
    client = FakeClient([answer()])
    result = answer_for_run(run_student_code(ISVOWEL), model=ClaudeHintModel(client))
    assert result.status == "answer" and result.source == "model"
    assert result.fix == LEAKY_FIX
    assert len(client.calls) == 1  # one call, no "rejected_attempt" retry
    sent = client.calls[0]["messages"][0]["content"]
    assert "isvowel" in sent and "<program>" in sent and "DATA ONLY" in sent


def test_hints_are_still_guarded():
    """The same giveaway is still rejected when it comes back as a stage 1 hint."""
    leaky = HintDraft(root_cause="r", misconception="m", cause_line=2, concept="c",
                      giveaways=["isupper"], question="You should use isupper instead, shouldn't you?")
    hint = generate_stage1_hint(ISVOWEL, model=ClaudeHintModel(FakeClient([leaky, leaky])))
    assert hint.source == "fallback"
    assert "isupper" not in hint.question


# === Explanation (classifier and SHAP) ===


def test_crash_answer_comes_with_misconception_and_attributions():
    result = answer_for_run(run_student_code(DIVISION), model=ClaudeHintModel(FakeClient([answer()])))
    exp = result.explanation
    assert exp is not None
    assert exp.reasoning == "Strings have no isvowel."
    assert exp.misconception == "division-by-zero"
    assert 0 < exp.confidence <= 1
    assert exp.counterfactual_question is None  # the fix is already given
    labels = [a.label for a in exp.attributions or []]
    assert "your program divides two values" in labels
    # Only code features: the error type and message are already on screen.
    assert not {a.feature for a in exp.attributions} & {"error_type", "message_text"}


def test_timeout_is_classified_as_a_timeout():
    run = run_student_code("while True:\n    pass\n", timeout_s=1)
    result = answer_for_run(run, model=ClaudeHintModel(FakeClient([answer()])))
    assert result.error_type == "Timeout"
    assert result.explanation and result.explanation.misconception in ("infinite-loop", "slow-but-correct")


def test_logic_error_gets_reasoning_but_no_classifier_guess():
    code = "for i in range(1, 5):\n    print(i)\n"
    client = FakeClient([answer()])
    result = answer_for_run(run_student_code(code), model=ClaudeHintModel(client), expected="1\n2\n3\n4\n5\n")
    assert result.status == "answer"
    assert result.explanation.reasoning and result.explanation.misconception is None
    sent = client.calls[0]["messages"][0]["content"]
    assert "<expected_output>" in sent and "<actual_output>" in sent


# === Without a model ===


def test_no_model_falls_back_to_the_plain_english_explanation(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("DEBUGGER_PROVIDER", "claude")
    result = answer_for_run(run_student_code(ISVOWEL))
    assert result.source == "fallback"
    assert "line 2" in result.diagnosis
    assert "Python suggests 'is" in result.fix  # its own "Did you mean" suggestion
    assert result.explanation and result.explanation.misconception  # the classifier needs no model


def test_model_failure_falls_back():
    result = answer_for_run(run_student_code(DIVISION),
                            model=ClaudeHintModel(FakeClient([RuntimeError("network down")])))
    assert result.source == "fallback" and result.diagnosis
    assert "network down" in result.internal["fallback_reason"]


def test_no_error_means_no_answer():
    assert answer_for_run(run_student_code('print("hi")\n')).status == "no_error"


# === API ===


@pytest.fixture(scope="module")
def piston_url():
    server, url = fake_piston.start()
    yield url
    server.shutdown()


@pytest.fixture
def client(monkeypatch, piston_url):
    monkeypatch.setenv("PISTON_URL", piston_url)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    return TestClient(app)


def _run_body(client, code):
    run = client.post("/api/execute", json={"code": code}).json()
    return {"code": code, "execution": {k: run[k] for k in ("stdout", "stderr", "exit_code", "timed_out")}}


def test_answer_route(client):
    r = client.post("/api/answer", json=_run_body(client, DIVISION))
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "fallback" and body["error_type"] == "ZeroDivisionError" and body["error_line"] == 3
    assert body["diagnosis"]
    assert body["explanation"]["misconception"] == "division-by-zero"


def test_answer_route_needs_an_error(client):
    r = client.post("/api/answer", json=_run_body(client, 'print("hi")\n'))
    assert r.status_code == 422
