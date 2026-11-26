"""Tests for #73: the classifier must beat a lookup-table baseline (measured
on the same split) and a fixed regression floor.
"""

from debugger.explainability.classifier import (
    build_feature_frame,
    build_pipeline,
    fit_pipeline,
    held_out_lookup_baseline_accuracy,
    load_dataset,
    train_test_split_data,
)
from sklearn.metrics import accuracy_score

SEED = 42

# Where the model sat when #73 was closed (0.815). Set below that so ordinary
# noise does not fail the build, high enough that a real regression does.
REGRESSION_FLOOR = 0.80


def _train_and_predict():
    df = build_feature_frame(load_dataset())
    X_train, X_test, y_train, y_test, _ = train_test_split_data(
        df, test_size=0.2, random_state=SEED
    )
    pipeline = fit_pipeline(build_pipeline(random_state=SEED), X_train, y_train)
    preds = pipeline.predict(X_test)
    return X_train, y_train, X_test, y_test, preds


def test_beats_held_out_lookup_baseline():
    """The model has to beat a dict fitted on the same training rows.

    Both numbers are measured on the same split. Asserting against a
    hardcoded copy of the baseline would let the model pass while the real
    baseline climbed past it.
    """
    X_train, y_train, X_test, y_test, preds = _train_and_predict()
    accuracy = accuracy_score(y_test, preds)
    baseline = held_out_lookup_baseline_accuracy(X_train, y_train, X_test, y_test)

    assert accuracy > baseline, (
        f"classifier ({accuracy:.3f}) did not beat the held-out lookup "
        f"baseline ({baseline:.3f}), so the model is not earning its place"
    )


def test_headline_accuracy_regression_floor():
    _, _, _, y_test, preds = _train_and_predict()
    accuracy = accuracy_score(y_test, preds)

    assert accuracy >= REGRESSION_FLOOR, (
        f"headline accuracy dropped to {accuracy:.3f}, below the "
        f"{REGRESSION_FLOOR} floor"
    )
