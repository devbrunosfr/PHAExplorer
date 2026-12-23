"""Strict validation of the educational PHA-label classifier input."""

from __future__ import annotations

import math
from collections.abc import Mapping

FEATURE_ORDER = ("e", "a", "i", "om", "w", "ma", "q", "per")
EXPECTED_TOP_LEVEL_KEYS = frozenset({"features"})
MAX_HISTORY_MESSAGES = 10
HISTORY_ROLES = frozenset({"user", "assistant"})


class PayloadValidationError(ValueError):
    """A safe, client-facing validation failure (never contains input values)."""

    def __init__(self, message: str, *, fields: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.fields = fields


def validate_history(history: object, *, max_messages: int = MAX_HISTORY_MESSAGES) -> list[dict[str, str]]:
    """Return a bounded, normalized chat history or raise a safe validation error."""
    if history is None:
        return []
    if not isinstance(history, list):
        raise PayloadValidationError("'history' must be a list of messages.", fields=("history",))
    if len(history) > max_messages:
        raise PayloadValidationError(
            f"'history' must contain at most {max_messages} messages.", fields=("history",)
        )
    normalized: list[dict[str, str]] = []
    for index, item in enumerate(history):
        if not isinstance(item, Mapping):
            raise PayloadValidationError("Every history item must be an object.", fields=(f"history[{index}]",))
        role = item.get("role")
        content = item.get("content")
        if not isinstance(role, str) or role not in HISTORY_ROLES or not isinstance(content, str) or not content.strip():
            raise PayloadValidationError(
                "History items require role 'user' or 'assistant' and non-empty string content.",
                fields=(f"history[{index}]",),
            )
        if len(content) > 4000:
            raise PayloadValidationError(
                "History message exceeds 4000 characters.", fields=(f"history[{index}]",)
            )
        normalized.append({"role": role, "content": content.strip()})
    return normalized


def validate_payload(payload: object) -> dict[str, float]:
    """Return normalized finite float features or raise a safe validation error."""
    if not isinstance(payload, Mapping):
        raise PayloadValidationError("JSON body must be an object.")

    actual_top_keys = set(payload.keys())
    if actual_top_keys != EXPECTED_TOP_LEVEL_KEYS:
        unexpected = actual_top_keys - EXPECTED_TOP_LEVEL_KEYS
        missing = EXPECTED_TOP_LEVEL_KEYS - actual_top_keys
        fields = tuple(sorted(str(key) for key in unexpected | missing))
        raise PayloadValidationError(
            "Body must contain exactly one 'features' object.", fields=fields
        )

    features = payload.get("features")
    if not isinstance(features, Mapping):
        raise PayloadValidationError("'features' must be an object.", fields=("features",))

    actual_features = set(features.keys())
    expected_features = set(FEATURE_ORDER)
    if actual_features != expected_features:
        fields = tuple(sorted(str(key) for key in actual_features ^ expected_features))
        raise PayloadValidationError(
            "'features' must contain exactly the eight documented fields.", fields=fields
        )

    normalized: dict[str, float] = {}
    for name in FEATURE_ORDER:
        value = features[name]
        # bool is a subclass of int in Python; explicitly disallow it.
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise PayloadValidationError(
                "Every feature must be a finite JSON number (booleans and strings are rejected).",
                fields=(name,),
            )
        try:
            number = float(value)
        except (OverflowError, ValueError):
            raise PayloadValidationError("Every feature must be finite.", fields=(name,)) from None
        if not math.isfinite(number):
            raise PayloadValidationError("Every feature must be finite.", fields=(name,))
        normalized[name] = number

    f = normalized
    checks = (
        (f["e"] >= 0.0 and f["e"] < 1.0, "e must satisfy 0 <= e < 1.", "e"),
        (f["a"] > 0.0 and f["a"] <= 100.0, "a must satisfy 0 < a <= 100.", "a"),
        (0.0 <= f["i"] <= 180.0, "i must be in [0, 180].", "i"),
        (0.0 <= f["om"] <= 360.0, "om must be in [0, 360].", "om"),
        (0.0 <= f["w"] <= 360.0, "w must be in [0, 360].", "w"),
        (0.0 <= f["ma"] <= 360.0, "ma must be in [0, 360].", "ma"),
        (f["q"] > 0.0, "q must be greater than zero.", "q"),
        (f["per"] > 0.0 and f["per"] <= 1.0e7, "per must satisfy 0 < per <= 1e7.", "per"),
    )
    for valid, message, field in checks:
        if not valid:
            raise PayloadValidationError(message, fields=(field,))

    expected_q = f["a"] * (1.0 - f["e"])
    q_tolerance = max(1.0e-6, f["a"] * 0.005)
    q_difference = abs(f["q"] - expected_q)
    if q_difference > q_tolerance and not math.isclose(
        q_difference, q_tolerance, rel_tol=1.0e-12, abs_tol=1.0e-12
    ):
        raise PayloadValidationError(
            "q must approximately equal a * (1 - e) within max(1e-6, a * 0.005).",
            fields=("a", "e", "q"),
        )

    expected_period = 365.2568983 * (f["a"] ** 1.5)
    period_tolerance = expected_period * 0.02
    period_difference = abs(f["per"] - expected_period)
    if period_difference > period_tolerance and not math.isclose(
        period_difference, period_tolerance, rel_tol=1.0e-12, abs_tol=1.0e-12
    ):
        raise PayloadValidationError(
            "per must approximately equal 365.2568983 * a**1.5 within 2%.",
            fields=("a", "per"),
        )

    return normalized
