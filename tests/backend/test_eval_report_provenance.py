"""Tests for #73: the eval report records the dataset hash and scikit-learn
version, so a stale committed classifier.joblib is visible.
"""

import hashlib
import json

import sklearn

from debugger.explainability.classifier import DEFAULT_DATA_PATH
from debugger.explainability.trainer import write_eval_report

METRICS = {"headline_accuracy": 0.815, "headline_n": 54}


def _write(tmp_path):
    path = tmp_path / "eval_report.json"
    write_eval_report(
        METRICS, path, seed=42, test_size=0.2, data_path=DEFAULT_DATA_PATH
    )
    return json.loads(path.read_text())


def test_report_records_the_dataset_it_was_trained_on(tmp_path):
    report = _write(tmp_path)

    expected = hashlib.sha256(DEFAULT_DATA_PATH.read_bytes()).hexdigest()
    assert report["dataset_sha256"] == expected
    assert report["dataset_rows"] == sum(
        1 for line in DEFAULT_DATA_PATH.read_text().splitlines() if line.strip()
    )


def test_report_records_the_sklearn_version_that_pickled_the_artifact(tmp_path):
    """A joblib artifact is not guaranteed to load across scikit-learn versions."""
    report = _write(tmp_path)

    assert report["sklearn_version"] == sklearn.__version__


def test_report_keeps_the_metrics_it_was_given(tmp_path):
    report = _write(tmp_path)

    assert report["headline_accuracy"] == 0.815
    assert report["seed"] == 42


def test_report_is_byte_identical_across_runs(tmp_path):
    """No timestamp, so retraining unchanged inputs produces no diff."""
    first = tmp_path / "a.json"
    second = tmp_path / "b.json"
    write_eval_report(
        METRICS, first, seed=42, test_size=0.2, data_path=DEFAULT_DATA_PATH
    )
    write_eval_report(
        METRICS, second, seed=42, test_size=0.2, data_path=DEFAULT_DATA_PATH
    )

    assert first.read_bytes() == second.read_bytes()
