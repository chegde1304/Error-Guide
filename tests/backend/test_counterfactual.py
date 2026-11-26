"""Tests for #75: counterfactual questions only render from safe,
direction-aware templates; anything else returns None.
"""

import pytest

# DiCE is an offline tool (requirements-explain.txt), not a runtime dependency.
pytest.importorskip("dice_ml")

from debugger.explainability.classifier import (
    build_feature_frame,
    build_pipeline,
    fit_pipeline,
    load_dataset,
)
from debugger.explainability.counterfactual import (
    CONFIDENCE_GATE,
    QUESTION_TEMPLATES,
    CounterfactualExplainer,
)

SEED = 42

# Verbs that turn a question into an instruction. If one of these opens a
# rendered template, it is telling the student what to type.
IMPERATIVES = (
    "remove",
    "delete",
    "add",
    "unnest",
    "change",
    "replace",
    "fix",
    "use",
    "make",
    "move",
    "rename",
    "swap",
    "wrap",
    "set",
)

MUTATION_CASE = {
    "code": "xs = [1, 2, 3]\nfor x in xs:\n    xs.remove(x)",
    "error_type": "IndexError",
    "message": "list index out of range",
    "timed_out": False,
}


@pytest.fixture(scope="module")
def explainer():
    df = build_feature_frame(load_dataset())
    X = df.drop(columns=["misconception_label"])
    y = df["misconception_label"]
    pipeline = fit_pipeline(build_pipeline(random_state=SEED), X, y)
    return CounterfactualExplainer(pipeline, background=df)


def test_every_template_is_phrased_as_a_question():
    for key, template in QUESTION_TEMPLATES.items():
        assert template.rstrip().endswith("?"), f"{key} is not a question: {template!r}"


def test_no_template_opens_with_an_instruction():
    """ "What would change if..." is Socratic. "Remove the..." is the answer."""
    for key, template in QUESTION_TEMPLATES.items():
        first_word = template.strip().split()[0].lower().strip(",")
        assert (
            first_word not in IMPERATIVES
        ), f"{key} reads as an instruction: {template!r}"


def test_no_template_names_a_concrete_code_edit():
    """A question may point at a property, never at the fix for it."""
    banned = ("you should", "you need to", "instead of writing", "try using")
    for key, template in QUESTION_TEMPLATES.items():
        lowered = template.lower()
        for phrase in banned:
            assert phrase not in lowered, f"{key} leaks a fix: {template!r}"


def test_templates_only_describe_removing_a_trait_never_adding_one():
    """DiCE will happily suggest introducing a bug; we must never render it."""
    assert all(direction == "decrease" for _, direction in QUESTION_TEMPLATES)


def test_a_confident_prediction_yields_a_question_or_nothing(explainer):
    question = explainer.question(**MUTATION_CASE, confidence=0.9)

    assert question is None or question.rstrip().endswith("?")


def test_a_weak_prediction_yields_no_question(explainer):
    """Collision accuracy is 7/13. A shaky prediction must not be dressed up."""
    question = explainer.question(**MUTATION_CASE, confidence=CONFIDENCE_GATE - 0.01)

    assert question is None


def test_a_question_never_refers_to_a_loop_the_program_does_not_have(explainer):
    """The nesting template presupposes nesting.

    MUTATION_CASE has one flat loop. Rendering "what would have to be true
    for the inner loop to finish" there describes a program the student is
    not looking at, which is worse than saying nothing.
    """
    question = explainer.question(**MUTATION_CASE, confidence=0.9)

    if question is not None:
        assert "inner loop" not in question.lower(), question


def test_the_question_follows_the_most_diagnostic_change_available(explainer):
    """A flat loop that mutates its list is a collection-mutation, and the
    mutation is what SHAP weights heaviest. The question should follow that
    rather than whichever feature happens to come first in a list."""
    question = explainer.question(**MUTATION_CASE, confidence=0.9)

    assert question is not None
    assert "same length" in question.lower(), question


def test_a_broken_input_yields_none_rather_than_raising(explainer):
    assert (
        explainer.question(
            code=None,
            error_type="NameError",
            message="name 'x' is not defined",
            timed_out=False,
            confidence=0.9,
        )
        is None
    )


def test_no_rendered_question_across_the_dataset_reads_as_an_instruction(explainer):
    """#75 DoD: nothing in the synthetic set may render as a direct fix."""
    rows = build_feature_frame(load_dataset()).head(40)

    rendered = [
        q
        for _, row in rows.iterrows()
        if (
            q := explainer.question(
                code=row.code,
                error_type=row.error_type,
                message=row.message,
                timed_out=row.timed_out,
                confidence=0.9,
            )
        )
    ]

    for question in rendered:
        assert question.rstrip().endswith("?"), question
        assert question.strip().split()[0].lower() not in IMPERATIVES, question
