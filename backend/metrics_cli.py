"""Summarize service metrics from the API's privacy-minimized JSONL log."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile / 100.0
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    fraction = position - lower
    return ordered[lower] * (1.0 - fraction) + ordered[upper] * fraction


def summarize_records(records: list[dict[str, Any]], malformed_rows: int = 0) -> dict[str, Any]:
    latencies: list[float] = []
    statuses: list[int] = []
    unexpected_count = 0
    for record in records:
        latency = record.get("latency_ms")
        status = record.get("status")
        unexpected = record.get("error_unexpected")
        if (
            isinstance(latency, bool)
            or not isinstance(latency, (int, float))
            or not math.isfinite(float(latency))
            or latency < 0
            or isinstance(status, bool)
            or not isinstance(status, int)
            or not 100 <= status <= 599
            or not isinstance(unexpected, bool)
        ):
            malformed_rows += 1
            continue
        latencies.append(float(latency))
        statuses.append(status)
        if unexpected:
            unexpected_count += 1

    request_count = len(statuses)
    unexpected_rate = unexpected_count / request_count if request_count else None
    p95 = _percentile(latencies, 95.0)
    http_5xx_count = sum(500 <= status <= 599 for status in statuses)
    targets_met = None
    if request_count:
        targets_met = unexpected_rate is not None and unexpected_rate <= 0.01 and p95 is not None and p95 <= 500.0 and http_5xx_count == 0

    return {
        "requests": request_count,
        "malformed_rows": malformed_rows,
        "error_unexpected_count": unexpected_count,
        "error_unexpected_rate": unexpected_rate,
        "http_5xx_count": http_5xx_count,
        "latency_ms": {
            "p50": _percentile(latencies, 50.0),
            "p95": p95,
            "p99": _percentile(latencies, 99.0),
        },
        "targets": {
            "error_unexpected_max_rate": 0.01,
            "p95_latency_max_ms": 500.0,
            "http_5xx_max_count": 0,
            "met": targets_met,
        },
        "note": "Service metrics only; production accuracy is not measured without ground-truth labels.",
    }


def read_jsonl(path: str | Path) -> tuple[list[dict[str, Any]], int]:
    records: list[dict[str, Any]] = []
    malformed = 0
    with Path(path).open("r", encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                malformed += 1
                continue
            if not isinstance(item, dict):
                malformed += 1
                continue
            records.append(item)
    return records, malformed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", help="Path to JSONL requests log")
    parser.add_argument(
        "--fail-on-breach",
        action="store_true",
        help="Return exit status 2 if metrics miss a target or there are no valid requests.",
    )
    args = parser.parse_args(argv)
    try:
        records, malformed = read_jsonl(args.log)
    except OSError as error:
        print(json.dumps({"error": "log_unavailable", "message": str(error)}), file=sys.stderr)
        return 2
    result = summarize_records(records, malformed)
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
    if args.fail_on_breach and result["targets"]["met"] is not True:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
