from __future__ import annotations

import hashlib
import json

import joblib
import numpy as np
import pytest
import sklearn
from sklearn.dummy import DummyClassifier

from backend import model_loader
from backend.model_loader import ModelUnavailableError, load_model_from_config
from backend.validation import FEATURE_ORDER


def _write_artifact(tmp_path, *, metadata_overrides=None, external_metadata_hash=True):
    model_path = tmp_path / "ephemeral-test-model.joblib"
    estimator = DummyClassifier(strategy="most_frequent")
    estimator.fit(np.asarray([[0.0] * 8, [1.0] * 8]), np.asarray([0, 1]))
    joblib.dump(estimator, model_path)
    model_bytes = model_path.read_bytes()
    artifact_hash = hashlib.sha256(model_bytes).hexdigest()
    metadata = {
        "sha256": artifact_hash,
        "sklearn_version": sklearn.__version__,
        "feature_order": list(FEATURE_ORDER),
        "model_version": "ephemeral-test-v1",
        "model_name": "test-only DummyClassifier",
        "scope": "classification_of_official_pha_label",
        "threshold": 0.5,
    }
    if metadata_overrides:
        metadata.update(metadata_overrides)
    metadata_path = tmp_path / "model-metadata.json"
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    config = {
        "MODEL_PATH": str(model_path),
        "MODEL_METADATA_PATH": str(metadata_path),
        "MODEL_SHA256": artifact_hash,
    }
    if external_metadata_hash:
        config["MODEL_METADATA_SHA256"] = hashlib.sha256(metadata_path.read_bytes()).hexdigest()
    return config, metadata_path


def test_load_ephemeral_sklearn_model_after_hash_and_metadata_verification(tmp_path):
    config, _ = _write_artifact(tmp_path)
    bundle = load_model_from_config(config)
    assert bundle.metadata["model_version"] == "ephemeral-test-v1"
    assert bundle.metadata["model_name"] == "test-only DummyClassifier"
    assert bundle.metadata["feature_order"] == list(FEATURE_ORDER)
    assert callable(bundle.model.predict)
    assert callable(bundle.model.predict_proba)


def test_external_artifact_hash_mismatch_never_calls_joblib_load(tmp_path, monkeypatch):
    config, _ = _write_artifact(tmp_path)
    config["MODEL_SHA256"] = "0" * 64
    monkeypatch.setattr(model_loader.joblib, "load", lambda _stream: pytest.fail("load called before hash check"))
    with pytest.raises(ModelUnavailableError, match="SHA-256"):
        load_model_from_config(config)


def test_metadata_hash_mismatch_never_calls_joblib_load(tmp_path, monkeypatch):
    config, metadata_path = _write_artifact(tmp_path)
    metadata_path.write_text(metadata_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    monkeypatch.setattr(model_loader.joblib, "load", lambda _stream: pytest.fail("load called before metadata check"))
    with pytest.raises(ModelUnavailableError, match="metadata SHA-256"):
        load_model_from_config(config)


@pytest.mark.parametrize(
    "override",
    [
        {"sklearn_version": "0.0.0"},
        {"feature_order": list(reversed(FEATURE_ORDER))},
        {"scope": "collision_prediction"},
        {"threshold": float("nan")},
    ],
)
def test_invalid_metadata_never_reaches_deserializer(tmp_path, monkeypatch, override):
    config, _ = _write_artifact(tmp_path, metadata_overrides=override)
    monkeypatch.setattr(model_loader.joblib, "load", lambda _stream: pytest.fail("load called before metadata checks"))
    with pytest.raises(ModelUnavailableError):
        load_model_from_config(config)


def test_metadata_artifact_sha_must_match_external_pin(tmp_path, monkeypatch):
    config, _ = _write_artifact(tmp_path, metadata_overrides={"sha256": "1" * 64})
    monkeypatch.setattr(model_loader.joblib, "load", lambda _stream: pytest.fail("load called before SHA checks"))
    with pytest.raises(ModelUnavailableError, match="Metadata SHA-256"):
        load_model_from_config(config)


def test_required_external_hash_and_paths_are_enforced():
    with pytest.raises(ModelUnavailableError):
        load_model_from_config({})


def test_external_metadata_checksum_is_mandatory_and_checked_before_load(tmp_path, monkeypatch):
    config, _ = _write_artifact(tmp_path, external_metadata_hash=False)
    monkeypatch.setattr(model_loader.joblib, "load", lambda _stream: pytest.fail("load called without metadata pin"))
    with pytest.raises(ModelUnavailableError, match="MODEL_METADATA_SHA256"):
        load_model_from_config(config)


def test_model_checksum_remains_mandatory(tmp_path):
    config, _ = _write_artifact(tmp_path)
    del config["MODEL_SHA256"]
    with pytest.raises(ModelUnavailableError, match="MODEL_SHA256"):
        load_model_from_config(config)


@pytest.mark.parametrize("classes", [["N", "Y"], [False, True], [0, 1, 2], [10, 20]])
def test_loader_rejects_nonbinary_or_non_numeric_class_encoding(tmp_path, monkeypatch, classes):
    config, _ = _write_artifact(tmp_path)
    estimator = DummyClassifier().fit(np.zeros((2, 8)), np.asarray([0, 1]))
    estimator.classes_ = np.asarray(classes)
    monkeypatch.setattr(model_loader.joblib, "load", lambda _stream: estimator)
    with pytest.raises(ModelUnavailableError, match="classes_"):
        load_model_from_config(config)
