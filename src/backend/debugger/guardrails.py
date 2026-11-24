"""Deterministic checks that a stage 1 question follows the rules.

The model is instructed well, but a tutor that sometimes blurts out the answer
is worse than one that is slightly vague, so every question is checked here
before a student sees it.
"""

from __future__ import annotations

import re

MAX_WORDS = 45

# Phrases that turn a leading question into an instruction or a reveal.
_BANNED_PHRASES = [
    r"\byou should\b",
    r"\bshould (?:be|use|have)\b",
    r"\binstead\b",
    r"\breplace\b",
    r"\bchange (?:it|this|that|the|\w+) to\b",
    r"\bdid you mean\b",
    r"\btry (?:using|adding|changing|removing|writing)\b",
    r"\bthe (?:correct|right) (?:method|function|name|way|value)\b",
    r"\bforgot to\b",
    r"\bfix\b",
]

_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def check_question(
    question: str,
    *,
    giveaways: set[str],
    code: str,
    student_line_text: str | None = None,
) -> list[str]:
    """Return a list of problems. An empty list means the question passes."""
    problems: list[str] = []
    q = question.strip()
    if not q:
        return ["The question is empty."]

    if q.count("?") != 1 or not q.endswith("?"):
        problems.append("It must contain exactly one question, ending with a single question mark.")
    words = len(q.split())
    if words > MAX_WORDS:
        problems.append(f"It is {words} words long; keep it to {MAX_WORDS - 5} words or fewer.")
    if "`" in q or "```" in q or re.search(r"(\*\*|__|^#)", q):
        problems.append("It contains Markdown or backticks; write plain text.")
    if "\n" in q:
        problems.append("It must be a single paragraph.")

    lowered = q.lower()
    for pattern in _BANNED_PHRASES:
        if re.search(pattern, lowered):
            problems.append(
                f"It uses wording that instructs or reveals the fix (matched '{pattern.strip(chr(92) + 'b')}')."
            )

    # Words the student already wrote on the failing line are fair to quote back.
    student_tokens = set(_IDENT_RE.findall(student_line_text or ""))
    for term in sorted(giveaways):
        term = term.strip()
        if len(term) < 3 or term in student_tokens:
            continue
        # Case-insensitive, so "TRUE" or "True" is caught, but quoting the student's own
        # spelling back is fine: for `done = true` the giveaway is True, and the question
        # has to be able to say "true".
        for match in re.finditer(rf"(?<![A-Za-z0-9_]){re.escape(term)}(?![A-Za-z0-9_])", q, flags=re.IGNORECASE):
            if match.group(0) not in student_tokens:
                problems.append(f"It mentions '{term}', which gives the answer away.")
                break

    if not _is_anchored(q, code):
        problems.append(
            "It is not anchored to the student's code: mention the line number or quote an identifier "
            "or expression from their program."
        )
    return problems


def _is_anchored(question: str, code: str) -> bool:
    if re.search(r"\bline \d+\b", question, flags=re.IGNORECASE):
        return True
    code_idents = {t for t in _IDENT_RE.findall(code) if len(t) >= 3}
    q_idents = set(_IDENT_RE.findall(question))
    common_words = {"the", "and", "for", "you", "your", "are", "this", "that", "what", "does", "not", "with", "print"}
    return bool((code_idents & q_idents) - common_words)
