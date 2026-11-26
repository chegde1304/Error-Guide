"""Tests for #74: attributions are labelled, report only features that
pushed towards the prediction, and match the shap library.
"""

import time

import pytest

from debugger.explainability.classifier import (
    build_feature_frame,
    build_pipeline,
    fit_pipeline,
    load_dataset,
)
from debugger.explainability.explainer import AttributionExplainer
from debugger.explainability.labels import AGGREGATE_FEATURES, FEATURE_LABELS

SEED = 42

TIMEOUT_CASE = {
    "code": "i = 0\nwhile i < 10:\n    print(i)",
    "error_type": "TimeoutError",
    "message": "execution timed out",
    "timed_out": True,
}

INDEX_CASE = {
    "code": "nums = [1, 2]\nfor i in range(len(nums)):\n    print(nums[i + 1])",
    "error_type": "IndexError",
    "message": "list index out of range",
    "timed_out": False,
}

DIVISION_CASE = {
    "code": "total = 5\ncount = 0\nprint(total / count)",
    "error_type": "ZeroDivisionError",
    "message": "division by zero",
    "timed_out": False,
}

# No loops, conditionals or functions: every structural count is zero.
MODULE_TYPO_CASE = {
    "code": "import numty as np\n\narr = np.array([1, 2, 3])\nprint(arr.mean())",
    "error_type": "ModuleNotFoundError",
    "message": "No module named 'numty'",
    "timed_out": False,
}


@pytest.fixture(scope="module")
def explainer():
    df = build_feature_frame(load_dataset())
    X = df.drop(columns=["misconception_label"])
    y = df["misconception_label"]
    pipeline = fit_pipeline(build_pipeline(random_state=SEED), X, y)
    return AttributionExplainer(pipeline, background=X)


def test_every_aggregate_feature_has_a_plain_english_label():
    """No raw feature name may reach a user, so the map has to be complete."""
    missing = [f for f in AGGREGATE_FEATURES if f not in FEATURE_LABELS]
    assert not missing, f"no plain-English label for {missing}"


def test_labels_are_not_just_the_feature_name_reformatted():
    """A label like "max loop depth" is still jargon to a first-year."""
    for feature, label in FEATURE_LABELS.items():
        assert label != feature.replace("_", " "), f"{feature} has a placeholder label"
        assert "_" not in label, f"{label!r} still contains a raw feature name"


def test_attributions_are_returned_for_a_prediction(explainer):
    attributions = explainer.attributions(**TIMEOUT_CASE)

    assert attributions, "expected at least one attribution"
    assert all(a.feature in AGGREGATE_FEATURES for a in attributions)
    assert all(a.label == FEATURE_LABELS[a.feature] for a in attributions)


def test_attributions_are_ordered_strongest_first(explainer):
    attributions = explainer.attributions(**TIMEOUT_CASE, top_n=5)

    weights = [a.weight for a in attributions]
    assert weights == sorted(weights, reverse=True)


def test_only_features_pointing_towards_the_prediction_are_reported(explainer):
    """The panel says "what pointed there", so a negative weight would lie."""
    attributions = explainer.attributions(**TIMEOUT_CASE, top_n=12)

    assert all(a.weight > 0 for a in attributions)


def test_top_n_is_respected(explainer):
    assert len(explainer.attributions(**TIMEOUT_CASE, top_n=2)) <= 2


def test_the_text_blocks_are_aggregated_not_reported_per_column(explainer):
    """218 TF-IDF columns collapse into one attribution, not 218."""
    attributions = explainer.attributions(**TIMEOUT_CASE, top_n=99)

    features = [a.feature for a in attributions]
    assert len(features) == len(set(features)), "duplicate features in output"
    assert len(features) <= len(AGGREGATE_FEATURES)


def test_a_broken_input_yields_no_attributions_rather_than_raising(explainer):
    """The hint still ships when the explanation layer fails."""
    assert (
        explainer.attributions(
            code=None,
            error_type="NameError",
            message="name 'x' is not defined",
            timed_out=False,
        )
        == []
    )


@pytest.mark.parametrize("case", [TIMEOUT_CASE, INDEX_CASE, DIVISION_CASE])
def test_lime_and_shap_overlap_in_the_top_three(explainer, case):
    """The two rank differently on purpose, but they cannot be unrelated.

    SHAP scores ``coef x (x - mean)``, so an active one-hot column always
    scores highly and ``error_type`` leads almost every ranking. LIME
    perturbs columns independently, which discounts the sparse correlated
    one-hot and TF-IDF blocks and surfaces the code features instead.
    Neither is wrong; they answer different questions.

    What would signal a misconfiguration is the two sharing nothing at
    all, so that is what this asserts rather than an exact match.
    """
    pytest.importorskip("lime")  # offline tool, requirements-explain.txt
    shap_features = {a.feature for a in explainer.attributions(**case, top_n=3)}
    lime_features = {a.feature for a in explainer.lime_attributions(**case, top_n=3)}

    assert shap_features & lime_features, (
        f"SHAP {sorted(shap_features)} and LIME {sorted(lime_features)} "
        "share no feature; one of them is misconfigured"
    )


def test_context_features_can_be_excluded_for_the_student_panel(explainer):
    """The student already sees the error, so repeating it is not an explanation.

    SHAP's top two are almost always the error type and the message
    wording. True, and useless to the person who just read them off the
    screen. The served path asks for code features only.
    """
    attributions = explainer.attributions(
        **TIMEOUT_CASE, code_features_only=True, top_n=3
    )

    assert attributions, "expected code features to remain"
    assert not {a.feature for a in attributions} & {"error_type", "message_text"}


def test_shap_attribution_is_fast_enough_for_the_synchronous_path(explainer):
    """#3 allows five seconds for the whole hint. SHAP must be a rounding error."""
    start = time.perf_counter()
    explainer.attributions(**TIMEOUT_CASE)
    elapsed = time.perf_counter() - start

    assert elapsed < 1.0, f"SHAP attribution took {elapsed:.2f}s"


@pytest.mark.parametrize(
    "case", [TIMEOUT_CASE, INDEX_CASE, DIVISION_CASE, MODULE_TYPO_CASE]
)
def test_traits_the_program_has_none_of_are_never_reported(explainer, case):
    # A program with no loops scores below the average on num_loops, and SHAP
    # credits that gap. Shown as "how many loops your program has", it sends
    # the student looking for loops that are not there. The same holds for
    # yes/no features: "your program divides two values" must not appear for
    # a program that never divides.
    from debugger.explainability.features import extract_features

    present = extract_features(case["code"], case["error_type"], case["timed_out"])
    reported = explainer.attributions(**case, code_features_only=True, top_n=99)

    for attribution in reported:
        assert present[
            attribution.feature
        ], f"{attribution.feature} reported but the program has none"


def test_numpy_shap_values_match_the_shap_library(explainer):
    # The served path computes linear SHAP itself so shap is not a runtime
    # dependency; this pins it to what shap.LinearExplainer returns.
    shap = pytest.importorskip("shap")
    import numpy as np

    from debugger.explainability.classifier import build_feature_frame, load_dataset

    background = explainer._transform(
        build_feature_frame(load_dataset()).drop(columns=["misconception_label"])
    )
    reference = shap.LinearExplainer(
        explainer._model,
        shap.maskers.Independent(background, max_samples=len(background)),
    )
    expected = np.asarray(reference.shap_values(background[:20]))

    for row in range(20):
        for class_index in range(len(explainer.classes)):
            np.testing.assert_allclose(
                explainer.shap_values(background[row], class_index),
                expected[row, :, class_index],
                atol=1e-9,
            )
