"""Tests for #71: the synthetic misconception training set.

These guard the dataset's shape, not a model's accuracy. They exist so a
malformed or unbalanced row is caught here rather than surfacing as a confusing
training failure in #73.
"""

import json
from pathlib import Path

import pytest

DATASET = (
    Path(__file__).resolve().parents[2]
    / "src"
    / "backend"
    / "debugger"
    / "explainability"
    / "data"
    / "misconceptions.jsonl"
)

TAXONOMY = {
    # how the code is written
    "missing-colon",
    "unclosed-bracket",
    "indentation",
    "assignment-vs-comparison",
    "invalid-syntax-other",
    # loops and repetition
    "off-by-one",
    "empty-collection",
    "infinite-loop",
    "runaway-recursion",
    "collection-mutation",
    # names and values
    "name-typo",
    "use-before-assignment",
    "variable-scope",
    "none-value",
    # types and data
    "text-number-mix",
    "conversion-failure",
    "wrong-container-operation",
    "attribute-misuse",
    "missing-member",
    "unpacking-mismatch",
    "argument-count",
    "division-by-zero",
    # not a misconception
    "slow-but-correct",
    "environment",
}

REQUIRED_FIELDS = {
    "code",
    "error_type",
    "message",
    "timed_out",
    "misconception_label",
    "ambiguous",
}

# Enough to train on and still hold out a meaningful test split.
MIN_PER_CLASS = 10


@pytest.fixture(scope="module")
def rows():
    assert DATASET.exists(), f"dataset missing at {DATASET}"
    parsed = []
    for number, line in enumerate(DATASET.read_text().splitlines(), start=1):
        if not line.strip():
            continue
        try:
            parsed.append((number, json.loads(line)))
        except json.JSONDecodeError as exc:
            pytest.fail(f"line {number} is not valid JSON: {exc}")
    return parsed


def test_every_row_has_the_required_fields(rows):
    for number, row in rows:
        missing = REQUIRED_FIELDS - row.keys()
        assert not missing, f"line {number} is missing {sorted(missing)}"


def test_field_types_are_correct(rows):
    for number, row in rows:
        assert (
            isinstance(row["code"], str) and row["code"].strip()
        ), f"line {number}: empty code"
        assert isinstance(
            row["error_type"], str
        ), f"line {number}: error_type not a string"
        assert isinstance(row["message"], str), f"line {number}: message not a string"
        assert isinstance(
            row["timed_out"], bool
        ), f"line {number}: timed_out not a bool"
        assert isinstance(
            row["ambiguous"], bool
        ), f"line {number}: ambiguous not a bool"


def test_every_label_is_in_the_taxonomy(rows):
    for number, row in rows:
        label = row["misconception_label"]
        assert label in TAXONOMY, f"line {number} has unknown label {label!r}"


def test_every_category_has_enough_examples(rows):
    counts = {label: 0 for label in TAXONOMY}
    for _, row in rows:
        counts[row["misconception_label"]] += 1

    thin = {label: n for label, n in counts.items() if n < MIN_PER_CLASS}
    assert not thin, f"categories below {MIN_PER_CLASS} examples: {thin}"


def test_the_ambiguous_subset_is_populated(rows):
    """The ambiguous cases are the ones that justify having a classifier."""
    ambiguous = [row for _, row in rows if row["ambiguous"]]
    assert (
        len(ambiguous) >= 10
    ), f"only {len(ambiguous)} ambiguous rows; need at least 10"


def test_timed_out_rows_are_a_loop_problem_or_ambiguous(rows):
    """A timeout means the program never finished, so it is either a
    non-terminating loop or one of the deliberately ambiguous slow-code cases."""
    for number, row in rows:
        if row["timed_out"]:
            assert (
                row["misconception_label"] == "infinite-loop" or row["ambiguous"]
            ), f"line {number}: timed out but labelled {row['misconception_label']!r} and not ambiguous"


def test_no_duplicate_snippets(rows):
    seen = {}
    for number, row in rows:
        code = row["code"]
        assert (
            code not in seen
        ), f"line {number} duplicates the snippet on line {seen[code]}"
        seen[code] = number
