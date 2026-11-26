"""Tests for #73: probabilities map to the right labels, and failures are
logged rather than passed off as a low-confidence prediction.
"""

import logging

import pandas as pd
import pytest

from debugger.explainability.classifier import (
    MisconceptionClassifier,
    build_feature_frame,
    build_pipeline,
    fit_pipeline,
    load_dataset,
)

SEED = 42

SAMPLE = {
    "code": "for i in range(len(nums)):\n    print(nums[i + 1])",
    "error_type": "IndexError",
    "message": "list index out of range",
    "timed_out": False,
}


@pytest.fixture(scope="module")
def pipeline():
    df = build_feature_frame(load_dataset())
    X = df.drop(columns=["misconception_label"])
    y = df["misconception_label"]
    return fit_pipeline(build_pipeline(random_state=SEED), X, y)


def test_labels_are_taken_from_the_fitted_pipeline(pipeline):
    """The caller cannot supply a label order, so it cannot supply a wrong one."""
    classifier = MisconceptionClassifier(pipeline)

    assert classifier.labels == list(pipeline.classes_)


def test_probabilities_are_attached_to_the_right_labels(pipeline):
    """The most likely label must be the one the pipeline actually predicts.

    A zip against a mis-ordered label list breaks exactly this, and it is
    invisible to any assertion that only checks the set of keys.
    """
    classifier = MisconceptionClassifier(pipeline)

    probabilities = classifier.predict_proba(**SAMPLE)
    most_likely = max(probabilities, key=probabilities.get)

    expected = pipeline.predict(build_feature_frame(pd.DataFrame([SAMPLE])))[0]

    assert most_likely == expected


def test_a_failed_prediction_is_logged_rather_than_silently_uniform(pipeline, caplog):
    """A uniform distribution is a legitimate output, so the fault needs a record.

    Without a log line a broken pipeline looks exactly like an uncertain one
    and can sit in production indefinitely.
    """
    classifier = MisconceptionClassifier(pipeline)

    with caplog.at_level(logging.ERROR):
        result = classifier.predict_proba(
            code=None,
            error_type="NameError",
            message="name 'x' is not defined",
            timed_out=False,
        )

    assert (
        abs(sum(result.values()) - 1.0) < 1e-6
    ), "fallback must still be a distribution"
    assert caplog.records, "the fallback was taken but nothing was logged"
