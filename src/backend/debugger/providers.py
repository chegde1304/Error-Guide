"""The language models that can write the stage 1 question.

Pick one with DEBUGGER_PROVIDER:

* claude (default): Anthropic's Claude, needs ANTHROPIC_API_KEY.
  Model from DEBUGGER_MODEL (default claude-opus-5-5, or claude-haiku-5-5 for
  a cheaper option), effort from DEBUGGER_EFFORT.
* gemini: Google's Gemini API, needs GEMINI_API_KEY. Has a free tier.
  Model from GEMINI_MODEL (default gemini-3.5-flash).

Both get the same prompt and must return the same structured HintDraft, so the
guardrails, retry and rule-based fallback in hints.py work the same for both.
"""

from __future__ import annotations

import os
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel, Field

from .analysis import ErrorReport
from .prompts import SYSTEM_PROMPT, build_user_message

DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"


class HintDraft(BaseModel):
    """What the model returns. Only `question` is shown to the student."""

    root_cause: str = Field(description="One sentence for teachers and later stages. Never shown to the student.")
    misconception: str = Field(description="The wrong belief the student most likely holds.")
    cause_line: int = Field(description="Line number the student should look at.")
    concept: str = Field(description="Short lowercase concept tag.")
    giveaways: list[str] = Field(description="Words or identifiers that would give away the fix.")
    question: str = Field(description="The single stage 1 leading question shown to the student.")


T = TypeVar("T", bound=BaseModel)


class HintModel(Protocol):
    name: str  # e.g. "claude:claude-opus-5-5", recorded with each hint

    def draft(self, code: str, report: ErrorReport, feedback: str | None) -> HintDraft: ...

    def structured(self, system: str, user: str, schema: type[T]) -> T: ...


class ClaudeHintModel:
    def __init__(self, client: Any, model: str = DEFAULT_CLAUDE_MODEL, effort: str = "medium"):
        self.client = client
        self.model = model
        self.effort = effort
        self.name = f"claude:{model}"

    def draft(self, code: str, report: ErrorReport, feedback: str | None) -> HintDraft:
        return self.structured(SYSTEM_PROMPT, build_user_message(code, report, feedback), HintDraft)

    def structured(self, system: str, user: str, schema: type[T]) -> T:
        """One request whose answer must fit `schema` (a pydantic model)."""
        # Server-side refusal fallback exists for Opus/Sonnet/Fable, not for Haiku.
        fallback = {} if "haiku" in self.model else {
            "betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        response = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=16000,
            **fallback,
            thinking={"type": "adaptive"},
            output_config={"effort": self.effort},
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
            output_format=schema,
        )
        if response.stop_reason == "refusal":
            raise RuntimeError("model declined the request")
        if response.stop_reason == "max_tokens":
            raise RuntimeError("model output was cut off")
        if response.parsed_output is None:
            raise RuntimeError("model returned no structured output")
        return response.parsed_output


class GeminiHintModel:
    def __init__(self, client: Any, model: str = DEFAULT_GEMINI_MODEL):
        self.client = client
        self.model = model
        self.name = f"gemini:{model}"

    def draft(self, code: str, report: ErrorReport, feedback: str | None) -> HintDraft:
        return self.structured(SYSTEM_PROMPT, build_user_message(code, report, feedback), HintDraft)

    def structured(self, system: str, user: str, schema: type[T]) -> T:
        from google.genai import types

        response = self.client.models.generate_content(
            model=self.model,
            contents=user,
            config=types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                response_schema=schema,
            ),
        )
        parsed = response.parsed
        if isinstance(parsed, schema):
            return parsed
        if response.text:  # some SDK versions leave parsing to the caller
            return schema.model_validate_json(response.text)
        raise RuntimeError("model returned no structured output (possibly blocked by a safety filter)")


def default_hint_model() -> HintModel | None:
    """The model chosen by the environment, or None when its API key is missing."""
    provider = os.environ.get("DEBUGGER_PROVIDER", "claude").strip().lower()
    if provider == "gemini":
        key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not key:
            return None
        from google import genai

        return GeminiHintModel(
            genai.Client(api_key=key), os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
        )
    if provider != "claude":
        raise ValueError(f"Unknown DEBUGGER_PROVIDER {provider!r}; use 'claude' or 'gemini'.")
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        return None
    import anthropic

    return ClaudeHintModel(
        anthropic.Anthropic(),
        os.environ.get("DEBUGGER_MODEL", DEFAULT_CLAUDE_MODEL),
        os.environ.get("DEBUGGER_EFFORT", "medium"),
    )
