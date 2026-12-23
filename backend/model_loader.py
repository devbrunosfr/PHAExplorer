"""Trusted-operator model loading with integrity and compatibility checks.

Never expose this loader to user uploads: joblib/pickle deserialization can execute
arbitrary code. An artifact is loaded only from a configured operator-controlled path
and only after its bytes and metadata have been checked.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, TypeGuard

import joblib
import numpy as np
import sklearn

from .validation import FEATURE_ORDER

EXPECTED_SCOPE = "classification_of_official_pha_label"
_SHA256_PATTERN = re.compile(r"^[0-9a-fA-F]{64}$")
_METADATA_MAX_BYTES = 128 * 1024


class ModelUnavailableError(RuntimeError):
    """Configured artifact is absent, untrusted, incompatible, or unusable."""


@dataclass(frozen=True)
class ModelBundle:
    model: Any
    metadata: Mapping[str, Any]


def _valid_hash(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and _SHA256_PATTERN.fullmatch(value) is not None


def _safe_metadata_text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 128:
        raise ModelUnavailableError(f"Invalid model metadata field: {field}.")
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise ModelUnavailableError(f"Invalid model metadata field: {field}.")
    return value.strip()


def _read_regular_file(path_value: object, field: str) -> bytes:
    if not isinstance(path_value, (str, Path)) or not str(path_value).strip():
        raise ModelUnavailableError(f"Missing configured {field}.")
    path = Path(path_value)
    try:
        if not path.is_file():
            raise ModelUnavailableError(f"Configured {field} is unavailable.")
        return path.read_bytes()
    except OSError:
        raise ModelUnavailableError(f"Configured {field} is unavailable.") from None


def _parse_metadata(metadata_bytes: bytes) -> dict[str, Any]:
    if len(metadata_bytes) > _METADATA_MAX_BYTES:
        raise ModelUnavailableError("Model metadata exceeds the allowed size.")
    try:
        metadata = json.loads(metadata_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ModelUnavailableError("Model metadata is not valid UTF-8 JSON.") from None
    if not isinstance(metadata, dict):
        raise ModelUnavailableError("Model metadata must be a JSON object.")
    return metadata


def load_model_from_config(config: Mapping[str, Any]) -> ModelBundle:
    """Validate configured bytes and metadata before calling ``joblib.load``."""
    artifact_path = config.get("MODEL_PATH")
    metadata_path = config.get("MODEL_METADATA_PATH")
    expected_artifact_hash = config.get("MODEL_SHA256")
    expected_metadata_hash = config.get("MODEL_METADATA_SHA256")

    if not _valid_hash(expected_artifact_hash):
        raise ModelUnavailableError("A valid external MODEL_SHA256 pin is required.")
    if not _valid_hash(expected_metadata_hash):
        raise ModelUnavailableError("A valid external MODEL_METADATA_SHA256 pin is required.")

    artifact_bytes = _read_regular_file(artifact_path, "MODEL_PATH")
    metadata_bytes = _read_regular_file(metadata_path, "MODEL_METADATA_PATH")
    actual_artifact_hash = hashlib.sha256(artifact_bytes).hexdigest()
    if actual_artifact_hash.lower() != expected_artifact_hash.lower():
        raise ModelUnavailableError("Model artifact SHA-256 does not match the external pin.")

    actual_metadata_hash = hashlib.sha256(metadata_bytes).hexdigest()
    if actual_metadata_hash.lower() != expected_metadata_hash.lower():
        raise ModelUnavailableError("Model metadata SHA-256 does not match its external pin.")

    metadata = _parse_metadata(metadata_bytes)
    metadata_hash = metadata.get("sha256")
    if not _valid_hash(metadata_hash) or metadata_hash.lower() != expected_artifact_hash.lower():
        raise ModelUnavailableError("Metadata SHA-256 does not match the external artifact pin.")

    required_fields = ("sklearn_version", "feature_order", "model_version", "model_name", "scope")
    missing = [field for field in required_fields if field not in metadata]
    if missing:
        raise ModelUnavailableError("Model metadata is missing required compatibility fields.")

    metadata_sklearn_version = _safe_metadata_text(metadata["sklearn_version"], "sklearn_version")
    if metadata_sklearn_version != sklearn.__version__:
        raise ModelUnavailableError("Model scikit-learn version does not match the runtime.")

    feature_order = metadata["feature_order"]
    if not isinstance(feature_order, list) or tuple(feature_order) != FEATURE_ORDER:
        raise ModelUnavailableError("Model feature_order does not match the API contract.")

    model_version = _safe_metadata_text(metadata["model_version"], "model_version")
    model_name = _safe_metadata_text(metadata["model_name"], "model_name")
    scope = _safe_metadata_text(metadata["scope"], "scope")
    if scope != EXPECTED_SCOPE:
        raise ModelUnavailableError("Model scope is not the supported classification scope.")

    threshold = metadata.get("threshold")
    if threshold is not None:
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
            raise ModelUnavailableError("Model threshold metadata must be numeric or null.")
        threshold = float(threshold)
        if not math.isfinite(threshold) or not 0.0 <= threshold <= 1.0:
            raise ModelUnavailableError("Model threshold metadata must be within [0, 1].")

    # All integrity, provenance-format, feature, scope and runtime checks above are
    # completed against exactly these in-memory bytes before deserialization.
    try:
        model = joblib.load(io.BytesIO(artifact_bytes))
    except Exception:
        raise ModelUnavailableError("Trusted model artifact could not be loaded.") from None

    predict = getattr(model, "predict", None)
    predict_proba = getattr(model, "predict_proba", None)
    if not callable(predict) or (predict_proba is not None and not callable(predict_proba)):
        raise ModelUnavailableError("Artifact must expose predict and optional predict_proba.")

    classes = np.asarray(getattr(model, "classes_", []))
    if classes.ndim != 1 or classes.size != 2:
        raise ModelUnavailableError("Artifact classes_ must encode numeric non-PHA=0 and PHA=1.")
    if any(isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, float, np.integer, np.floating)) or not np.isfinite(value) for value in classes):
        raise ModelUnavailableError("Artifact classes_ must encode numeric non-PHA=0 and PHA=1.")
    if set(classes.tolist()) != {0, 1}:
        raise ModelUnavailableError("Artifact classes_ must encode numeric non-PHA=0 and PHA=1.")

    sanitized_metadata = {
        "sha256": actual_artifact_hash.lower(),
        "sklearn_version": metadata_sklearn_version,
        "feature_order": list(FEATURE_ORDER),
        "model_version": model_version,
        "model_name": model_name,
        "scope": scope,
        "threshold": threshold,
    }
    return ModelBundle(model=model, metadata=sanitized_metadata)
