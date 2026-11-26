"""#73:"""

from debugger.explainability.classifier import (
    MisconceptionClassifier,
    build_feature_frame,
    build_pipeline,
    fit_pipeline,
    load_dataset,
)

SEED = 42


def _build_classifier():
    df = build_feature_frame(load_dataset())
    X = df.drop(columns=["misconception_label"])
    y = df["misconception_label"]

    pipeline = fit_pipeline(build_pipeline(random_state=SEED), X, y)
    return MisconceptionClassifier(pipeline)


def test_unknown_fallback_on_malformed_code():
    classifier = _build_classifier()

    result = classifier.predict_proba(
        code=None,
        error_type="NameError",
        message="name 'x' is not defined",
        timed_out=False,
    )

    assert isinstance(result, dict)
    assert set(result.keys()) == set(classifier.labels)
    assert all(isinstance(p, float) for p in result.values())
    assert abs(sum(result.values()) - 1.0) < 1e-6


def test_unseen_error_type_does_not_raise():
    classifier = _build_classifier()

    result = classifier.predict_proba(
        code="print('hi')",
        error_type="SomeBrandNewError",
        message="a message never seen in training",
        timed_out=False,
    )

    assert isinstance(result, dict)
    assert set(result.keys()) == set(classifier.labels)
    assert abs(sum(result.values()) - 1.0) < 1e-6
