"""#73"""

from debugger.explainability.classifier import (
    build_feature_frame,
    build_pipeline,
    fit_pipeline,
    load_dataset,
)

import pandas as pd

SEED = 42


def test_determinism():
    df = build_feature_frame(load_dataset())

    X = df.drop(columns=["misconception_label"])
    y = df["misconception_label"]

    p1 = fit_pipeline(build_pipeline(random_state=SEED), X, y)
    p2 = fit_pipeline(build_pipeline(random_state=SEED), X, y)

    sample = build_feature_frame(
        pd.DataFrame(
            [
                {
                    "code": "print(x)",
                    "error_type": "NameError",
                    "message": "name 'x' is not defined",
                    "timed_out": False,
                },
                {
                    "code": "1/0",
                    "error_type": "ZeroDivisionError",
                    "message": "division by zero",
                    "timed_out": False,
                },
            ]
        )
    )

    preds_1 = p1.predict(sample)
    preds_2 = p2.predict(sample)

    assert list(preds_1) == list(preds_2), "predictions diverged across retrains"
