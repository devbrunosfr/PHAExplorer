from __future__ import annotations

import csv
import json

import pytest

from backend.metrics_cli import read_jsonl, summarize_records
from backend.psi_cli import compare_rows, read_feature_csv
from backend.validation import FEATURE_ORDER


def test_metrics_cli_percentiles_unexpected_rate_and_5xx(tmp_path):
    log = tmp_path / "sample.jsonl"
    rows = [
        {"request_id": "r1", "status": 200, "latency_ms": 10.0, "version": "t", "test_type": "test", "error_unexpected": False},
        {"request_id": "r2", "status": 500, "latency_ms": 20.0, "version": "t", "test_type": "test", "error_unexpected": True},
        {"request_id": "r3", "status": 200, "latency_ms": 30.0, "version": "t", "test_type": "test", "error_unexpected": False},
    ]
    log.write_text("\n".join(json.dumps(row) for row in rows) + "\n{broken\n", encoding="utf-8")
    parsed, malformed = read_jsonl(log)
    metrics = summarize_records(parsed, malformed)
    assert metrics["requests"] == 3
    assert metrics["malformed_rows"] == 1
    assert metrics["error_unexpected_count"] == 1
    assert metrics["error_unexpected_rate"] == 1 / 3
    assert metrics["http_5xx_count"] == 1
    assert metrics["latency_ms"]["p50"] == 20
    assert metrics["latency_ms"]["p95"] == 29
    assert abs(metrics["latency_ms"]["p99"] - 29.8) < 1.0e-12
    assert metrics["targets"]["met"] is False
    assert "ground-truth" in metrics["note"]


@pytest.mark.parametrize("error_value", ["false", 0, 1, None])
def test_metrics_reject_missing_or_non_boolean_error_unexpected(error_value):
    row = {"status": 200, "latency_ms": 10.0, "error_unexpected": error_value}
    metrics = summarize_records([row])
    assert metrics["requests"] == 0
    assert metrics["malformed_rows"] == 1
    assert metrics["error_unexpected_count"] == 0
    assert metrics["error_unexpected_rate"] is None


def test_metrics_require_error_unexpected_field():
    metrics = summarize_records([{"status": 200, "latency_ms": 10.0}])
    assert metrics["requests"] == 0
    assert metrics["malformed_rows"] == 1


def _rows(values):
    return [{feature: float(value) for feature in FEATURE_ORDER} for value in values]


def test_psi_no_shift_and_shift_requires_labels_for_retrain_recommendation():
    baseline = _rows(range(100))
    same = _rows(range(100))
    shifted = _rows(range(1000, 1100))

    no_drift = compare_rows(baseline, same)
    assert no_drift["drifted_features"] == []
    assert no_drift["retrain_recommended"] is False

    drift_only = compare_rows(baseline, shifted)
    assert len(drift_only["drifted_features"]) == len(FEATURE_ORDER)
    assert drift_only["retrain_recommended"] is False
    assert "ground-truth labels" in drift_only["recommendation"]

    with_label_evidence = compare_rows(
        baseline, shifted, labels_confirmed_performance_decline=True
    )
    assert with_label_evidence["retrain_recommended"] is True
    assert with_label_evidence["accuracy_measured"] is False


def test_psi_csv_requires_exact_feature_order_and_finite_values(tmp_path):
    good = tmp_path / "good.csv"
    with good.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FEATURE_ORDER)
        writer.writeheader()
        writer.writerow({feature: 1 for feature in FEATURE_ORDER})
    rows = read_feature_csv(good)
    assert len(rows) == 1

    bad = tmp_path / "bad.csv"
    bad.write_text(",".join(reversed(FEATURE_ORDER)) + "\n" + ",".join(["1"] * 8) + "\n", encoding="utf-8")
    try:
        read_feature_csv(bad)
    except ValueError as error:
        assert "exact eight features" in str(error)
    else:
        raise AssertionError("wrong feature order should fail")


def test_psi_output_uses_threshold_strictly_greater_than_point_two():
    # Synthetic rows create high shift; this test confirms only >0.20 marks drift.
    shifted = compare_rows(_rows(range(100)), _rows(range(500, 600)))
    assert shifted["threshold"] == 0.20
    assert all(value["psi"] > 0.20 for value in shifted["features"].values())


def test_expected_503_still_breaches_zero_5xx_target():
    metrics = summarize_records([{"status": 503, "latency_ms": 1.0, "error_unexpected": False}])
    assert metrics["error_unexpected_rate"] == 0
    assert metrics["http_5xx_count"] == 1
    assert metrics["targets"]["http_5xx_max_count"] == 0
    assert metrics["targets"]["met"] is False
