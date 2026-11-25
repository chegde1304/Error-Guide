"""The effort / thinking settings and the speed comparison script (offline: fake client)."""

from types import SimpleNamespace

import pytest

from debugger.providers import ClaudeHintModel, default_hint_model


@pytest.mark.parametrize("model, effort, thinking, expected", [
    ("claude-haiku-5-5", "medium", True, "adaptive"),
    ("claude-haiku-5-5", "low", False, "disabled"),
    ("claude-sonnet-5-5", "low", False, "between_tools"),
    ("claude-opus-5-5", "low", False, "adaptive"),   # Opus 5.5 can't turn thinking off
    ("claude-haiku-5-5", "max", False, "adaptive"),  # nor can any model at xhigh / max
])
def test_thinking_setting_per_model(model, effort, thinking, expected):
    assert ClaudeHintModel(None, model, effort, thinking).thinking == {"type": expected}


def test_thinking_off_from_the_environment(monkeypatch):
    for name in ("DEBUGGER_PROVIDER", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("DEBUGGER_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("DEBUGGER_EFFORT", "low")
    monkeypatch.setenv("DEBUGGER_THINKING", "off")
    model = default_hint_model()
    assert model.effort == "low" and model.thinking == {"type": "disabled"}
    monkeypatch.delenv("DEBUGGER_THINKING")
    assert default_hint_model().thinking == {"type": "adaptive"}


def test_the_thinking_setting_is_sent_to_the_api():
    calls = []

    def parse(**kwargs):
        calls.append(kwargs)
        raise RuntimeError("offline")

    model = ClaudeHintModel(SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=parse))),
                            "claude-haiku-5-5", "low", False)
    with pytest.raises(RuntimeError):
        model.structured("system", "user", SimpleNamespace)
    assert calls[0]["thinking"] == {"type": "disabled"} and calls[0]["output_config"] == {"effort": "low"}


def test_compare_speed_runs_every_setting_and_writes_the_report(monkeypatch, tmp_path, capsys):
    import anthropic

    from evals import compare_speed

    def parse(**kwargs):
        raise RuntimeError("offline")  # every hint falls back; the script still has to finish

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("DEBUGGER_MODEL", "claude-haiku-5-5")
    monkeypatch.setattr(anthropic, "Anthropic",
                        lambda: SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=parse))))
    monkeypatch.setattr(compare_speed, "__file__", str(tmp_path / "compare_speed.py"))
    assert compare_speed.main(["--settings", "medium,low:off", "--cases", "str-isvowel,sum-range"]) == 0
    out = capsys.readouterr().out
    assert "| medium | 0/2 |" in out and "| low:off | 0/2 |" in out
    report = (tmp_path / "speed-claude-haiku-5-5.md").read_text()
    assert "## str-isvowel" in report and "## sum-range" in report and "**low:off**" in report
