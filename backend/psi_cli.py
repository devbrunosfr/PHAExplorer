"""Calculate population stability index (PSI) for the eight API features.

The tool does not measure accuracy or infer ground-truth degradation. A retraining
review is recommended only when PSI exceeds 0.20 and the operator explicitly confirms
an independently label-backed performance decline.
"""

from __future__ import annotations

import argparse
import bisect
import csv
import json
import math
import sys
from pathlib import Path
from typing import Any

from .validation import FEATURE_ORDER

PSI_THRESHOLD = 0.20
SMOOTHING_EPSILON = 1.0e-6


def read_feature_csv(path: str | Path) -> list[dict[str, float]]:
    rows: list[dict[str, float]] = []
    with Path(path).open("r", encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != FEATURE_ORDER:
            raise ValueError("CSV header must contain the exact eight features in API order.")
        for row_number, row in enumerate(reader, start=2):
            if None in row or set(row) != set(FEATURE_ORDER):
                raise ValueError(f"CSV row {row_number} does not contain exactly eight columns.")
            parsed: dict[str, float] = {}
            for feature in FEATURE_ORDER:
                raw = row[feature]
                if raw is None or raw.strip() == "":
                    raise ValueError(f"CSV row {row_number} contains a missing feature.")
                try:
                    value = float(raw)
                except (TypeError, ValueError):
                    raise ValueError(f"CSV row {row_number} contains a non-numeric feature.") from None
                if not math.isfinite(value):
                    raise ValueError(f"CSV row {row_number} contains a non-finite feature.")
                parsed[feature] = value
            rows.append(parsed)
    if not rows:
        raise ValueError("CSV must contain at least one observation.")
    return rows


def _quantile(sorted_values: list[float], probability: float) -> float:
    position = (len(sorted_values) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[lower]
    fraction = position - lower
    return sorted_values[lower] * (1.0 - fraction) + sorted_values[upper] * fraction


def _psi_for_feature(baseline: list[float], current: list[float]) -> float:
    ordered = sorted(baseline)
    # Ten baseline quantiles define fixed bins; duplicate boundaries are removed.
    boundaries = sorted(
        {
            _quantile(ordered, step / 10.0)
            for step in range(1, 10)
        }
    )
    bin_count = len(boundaries) + 1
    baseline_counts = [0] * bin_count
    current_counts = [0] * bin_count
    for value in baseline:
        baseline_counts[bisect.bisect_right(boundaries, value)] += 1
    for value in current:
        current_counts[bisect.bisect_right(boundaries, value)] += 1

    base_denominator = len(baseline) + SMOOTHING_EPSILON * bin_count
    current_denominator = len(current) + SMOOTHING_EPSILON * bin_count
    total = 0.0
    for base_count, current_count in zip(baseline_counts, current_counts):
        base_share = (base_count + SMOOTHING_EPSILON) / base_denominator
        current_share = (current_count + SMOOTHING_EPSILON) / current_denominator
        total += (current_share - base_share) * math.log(current_share / base_share)
    return total


def compare_rows(
    baseline_rows: list[dict[str, float]],
    current_rows: list[dict[str, float]],
    *,
    labels_confirmed_performance_decline: bool = False,
) -> dict[str, Any]:
    if not baseline_rows or not current_rows:
        raise ValueError("Both baseline and current datasets must contain rows.")
    expected = set(FEATURE_ORDER)
    for rows in (baseline_rows, current_rows):
        for row in rows:
            if set(row) != expected:
                raise ValueError("Each observation must contain exactly the eight API features.")
            for value in row.values():
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                    raise ValueError("Feature values must be finite numbers.")

    by_feature: dict[str, dict[str, Any]] = {}
    drifted: list[str] = []
    for feature in FEATURE_ORDER:
        value = _psi_for_feature(
            [float(row[feature]) for row in baseline_rows],
            [float(row[feature]) for row in current_rows],
        )
        is_drifted = value > PSI_THRESHOLD
        if is_drifted:
            drifted.append(feature)
        by_feature[feature] = {"psi": round(value, 8), "drifted": is_drifted}

    retrain_recommended = bool(drifted and labels_confirmed_performance_decline)
    if retrain_recommended:
        recommendation = (
            "Review retraining: at least one feature has PSI > 0.20 and an operator "
            "confirmed an independently measured performance decline using ground-truth labels."
        )
    elif drifted:
        recommendation = (
            "No retraining recommendation from PSI alone; first verify a performance decline with ground-truth labels."
        )
    else:
        recommendation = "No retraining recommendation: no feature has PSI > 0.20."

    return {
        "baseline_rows": len(baseline_rows),
        "current_rows": len(current_rows),
        "threshold": PSI_THRESHOLD,
        "features": by_feature,
        "drifted_features": drifted,
        "retrain_recommended": retrain_recommended,
        "recommendation": recommendation,
        "accuracy_measured": False,
        "note": "PSI measures input-distribution shift only; it is not model accuracy or evidence of label-backed degradation.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, help="CSV baseline dataset")
    parser.add_argument("--current", required=True, help="CSV current dataset")
    parser.add_argument(
        "--labels-confirmed-performance-decline",
        action="store_true",
        help="Operator attestation that a separate ground-truth-labeled evaluation proves degradation.",
    )
    args = parser.parse_args(argv)
    try:
        baseline_rows = read_feature_csv(args.baseline)
        current_rows = read_feature_csv(args.current)
        result = compare_rows(
            baseline_rows,
            current_rows,
            labels_confirmed_performance_decline=args.labels_confirmed_performance_decline,
        )
    except (OSError, ValueError) as error:
        print(json.dumps({"error": "invalid_psi_input", "message": str(error)}), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
