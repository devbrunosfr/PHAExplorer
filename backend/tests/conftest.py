from __future__ import annotations

import threading
import time

import numpy as np
import pytest

from backend.app import create_app


class FakeModel:
    """Explicit test-only estimator; never shipped or used as a production fallback."""

    classes_ = np.asarray([0, 1])

    def predict(self, matrix):
        assert matrix.shape == (1, 8)
        return np.asarray([1])

    def predict_proba(self, matrix):
        return np.asarray([[0.25, 0.75]])


class NoProbabilityModel:
    """Test-only classifier without predict_proba."""

    classes_ = np.asarray([0, 1])

    def predict(self, matrix):
        return np.asarray([1])


class SlowTrackingModel(FakeModel):
    def __init__(self, delay: float = 0.18):
        self.delay = delay
        self.started = threading.Event()
        self._lock = threading.Lock()
        self.active = 0
        self.max_active = 0

    def predict(self, matrix):
        with self._lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            self.started.set()
        try:
            time.sleep(self.delay)
            return np.asarray([1])
        finally:
            with self._lock:
                self.active -= 1


@pytest.fixture

def valid_features():
    return {
        "e": 0.1,
        "a": 1.0,
        "i": 10.0,
        "om": 20.0,
        "w": 30.0,
        "ma": 40.0,
        "q": 0.9,
        "per": 365.2568983,
    }


@pytest.fixture

def make_app(tmp_path):
    def factory(model=None, **overrides):
        config = {
            "TESTING": True,
            "MODEL_PATH": None,
            "MODEL_METADATA_PATH": None,
            "MODEL_SHA256": None,
            "MODEL_METADATA_SHA256": None,
            "JSONL_LOG_PATH": str(tmp_path / "api.jsonl"),
            "RATE_LIMIT_REQUESTS": 100,
            "RATE_LIMIT_WINDOW_SECONDS": 60,
            "RATE_LIMIT_RETRY_AFTER_SECONDS": 17,
            "INFERENCE_MAX_CONCURRENCY": 2,
            "INFERENCE_TIMEOUT_SECONDS": 1.0,
        }
        if model is not None:
            config["TEST_MODEL"] = model
        config.update(overrides)
        return create_app(config)

    return factory
