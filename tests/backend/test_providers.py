from types import SimpleNamespace

import pytest

from debugger.hints import HintDraft, generate_stage1_hint
from debugger.providers import ClaudeHintModel, GeminiHintModel, default_hint_model

CODE = 'word = "a"\nif word.isvowel():\n    print("v")\n'
GOOD = "On line 2 you call isvowel() on a string. Is isvowel actually one of the methods Python strings have?"


def draft(question):
    return HintDraft(root_cause="isvowel is not a str method", misconception="isvowel exists",
                     cause_line=2, concept="string methods", giveaways=["isupper"], question=question)


class FakeGemini:
    """Stands in for google.genai.Client(); returns queued responses."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses.pop(0)


def parsed(d):
    return SimpleNamespace(parsed=d, text=d.model_dump_json())


def test_gemini_question_is_returned_with_same_prompt_and_schema():
    client = FakeGemini([parsed(draft(GOOD))])
    hint = generate_stage1_hint(CODE, model=GeminiHintModel(client, "gemini-3.5-flash"))
    assert hint.source == "model" and hint.question == GOOD
    assert hint.internal["model"] == "gemini:gemini-3.5-flash"
    call = client.calls[0]
    assert call["model"] == "gemini-3.5-flash"
    assert "isvowel" in call["contents"]
    assert call["config"].response_schema is HintDraft
    assert call["config"].response_mime_type == "application/json"
    assert "leading question" in call["config"].system_instruction


def test_gemini_output_goes_through_the_same_guardrails():
    client = FakeGemini([parsed(draft("On line 2, did you mean isupper?")), parsed(draft(GOOD))])
    hint = generate_stage1_hint(CODE, model=GeminiHintModel(client))
    assert hint.source == "model" and hint.internal["attempts"] == 2
    assert "rejected_attempt" in client.calls[1]["contents"]


def test_gemini_text_only_response_is_parsed():
    client = FakeGemini([SimpleNamespace(parsed=None, text=draft(GOOD).model_dump_json())])
    hint = generate_stage1_hint(CODE, model=GeminiHintModel(client))
    assert hint.question == GOOD


def test_gemini_blocked_or_rate_limited_falls_back():
    client = FakeGemini([SimpleNamespace(parsed=None, text=None)])
    hint = generate_stage1_hint(CODE, model=GeminiHintModel(client))
    assert hint.source == "fallback" and "isvowel" in hint.question


@pytest.fixture
def clean_env(monkeypatch):
    for name in ("DEBUGGER_PROVIDER", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
                 "GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_MODEL", "DEBUGGER_MODEL"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_default_is_claude(clean_env):
    assert default_hint_model() is None  # no key
    clean_env.setenv("ANTHROPIC_API_KEY", "sk-test")
    model = default_hint_model()
    assert isinstance(model, ClaudeHintModel) and model.name == "claude:claude-opus-5-5"


def test_gemini_selected_by_env(clean_env):
    clean_env.setenv("DEBUGGER_PROVIDER", "gemini")
    clean_env.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert default_hint_model() is None  # the Claude key does not count for Gemini
    clean_env.setenv("GEMINI_API_KEY", "test-key")
    clean_env.setenv("GEMINI_MODEL", "gemini-3.8-flash")
    model = default_hint_model()
    assert isinstance(model, GeminiHintModel) and model.name == "gemini:gemini-3.8-flash"


def test_unknown_provider_is_an_error(clean_env):
    clean_env.setenv("DEBUGGER_PROVIDER", "openai")
    with pytest.raises(ValueError):
        default_hint_model()


class FakeClaude:
    """Stands in for anthropic.Anthropic(); returns one parsed draft with usage numbers."""

    def __init__(self, d, output_tokens=900):
        self.calls = []
        self.response = SimpleNamespace(
            stop_reason="end_turn", parsed_output=d,
            content=[SimpleNamespace(type="thinking", thinking=""),
                     SimpleNamespace(type="text", text=d.model_dump_json())],
            usage=SimpleNamespace(input_tokens=300, cache_read_input_tokens=1100,
                                  cache_creation_input_tokens=0, output_tokens=output_tokens),
        )
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    def _parse(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def test_each_model_call_logs_its_time_and_thinking_tokens(caplog):
    caplog.set_level("INFO", logger="debugger.providers")
    hint = generate_stage1_hint(CODE, model=ClaudeHintModel(FakeClaude(draft(GOOD)), "claude-haiku-5-5"))
    assert hint.source == "model" and len(hint.internal["model_seconds"]) == 1
    line = next(r.getMessage() for r in caplog.records if r.getMessage().startswith("model call"))
    assert "claude:claude-haiku-5-5 HintDraft" in line
    assert "input 1400 tokens (1100 from cache)" in line and "output 900 tokens" in line
    answer = len(draft(GOOD).model_dump_json()) // 4
    assert f"(answer ~{answer}, thinking ~{900 - answer})" in line


def test_a_rejected_draft_shows_up_as_a_second_timed_call():
    client = FakeGemini([parsed(draft("On line 2, did you mean isupper?")), parsed(draft(GOOD))])
    hint = generate_stage1_hint(CODE, model=GeminiHintModel(client))
    assert len(hint.internal["model_seconds"]) == 2


def test_the_model_and_its_connection_are_reused_until_the_settings_change(clean_env):
    clean_env.setenv("ANTHROPIC_API_KEY", "sk-test")
    first = default_hint_model()
    assert default_hint_model() is first  # same client, so its open connection is reused
    clean_env.setenv("DEBUGGER_MODEL", "claude-haiku-5-5")
    second = default_hint_model()
    assert second is not first and second.name == "claude:claude-haiku-5-5"
