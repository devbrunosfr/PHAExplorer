from __future__ import annotations

import importlib.util
import io
import json
import threading
import time
from collections import OrderedDict
from pathlib import Path

import pytest

from backend.tests.conftest import FakeModel, NoProbabilityModel, SlowTrackingModel

ROOT = Path(__file__).resolve().parents[2]


def _load_vercel_assistant():
    path = ROOT / "api" / "assistant" / "chat.py"
    spec = importlib.util.spec_from_file_location("pha_vercel_assistant_for_tests", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_vercel_health():
    path = ROOT / "api" / "assistant" / "health.py"
    spec = importlib.util.spec_from_file_location("pha_vercel_health_for_tests", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _invoke_handler(module, method: str, headers: dict, body: bytes = b""):
    handler = module.handler.__new__(module.handler)
    handler.headers = headers
    handler.rfile = io.BytesIO(body)
    handler.wfile = io.BytesIO()
    handler.command = method
    handler.request_version = "HTTP/1.1"
    handler.requestline = f"{method} /api/assistant/chat HTTP/1.1"
    handler.log_message = lambda *args, **kwargs: None
    recorded = {"headers": {}}
    handler.send_response = lambda code, message=None: recorded.update(status=code)
    handler.send_header = lambda name, value: recorded["headers"].__setitem__(name, value)
    handler.end_headers = lambda: None
    getattr(handler, f"do_{method}")()
    return recorded


def _body(features):
    return {"features": features}


def test_health_is_public_and_degraded_without_artifact(make_app):
    client = make_app().test_client()
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {
        "status": "degraded",
        "model_loaded": False,
        "available": False,
        "model_available": False,
        "model_version": None,
    }


def test_health_reports_loaded_model_available_for_test_fixture(make_app):
    response = make_app(FakeModel()).test_client().get("/health")
    assert response.status_code == 200
    assert response.get_json() == {
        "status": "ok",
        "model_loaded": True,
        "available": True,
        "model_available": True,
        "model_version": "test-only",
    }


def test_predict_is_unavailable_without_artifact(make_app, valid_features):
    response = make_app().test_client().post("/predict", json=_body(valid_features))
    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "model_unavailable"


def test_predict_success_reports_non_official_output_and_real_score(make_app, valid_features):
    app = make_app(FakeModel(), TEST_MODEL_METADATA={
        "model_version": "ephemeral-test-v1",
        "model_name": "FakeModel test-only",
        "threshold": 0.6,
    })
    response = app.test_client().post("/predict", json=_body(valid_features))
    body = response.get_json()
    assert response.status_code == 200
    assert body["prediction"] == body["label"] == 1
    assert body["score"] == 0.75
    assert body["threshold"] == 0.6
    assert body["is_official_label"] is False
    assert body["scope"] == "classification_of_official_pha_label"
    assert body["features_used"] == ["e", "a", "i", "om", "w", "ma", "q", "per"]
    assert body["model_version"] == "ephemeral-test-v1"
    assert "not an official PHA label" in body["warning"]
    assert response.headers["X-Request-ID"] == body["request_id"]


def test_threshold_is_informational_and_does_not_override_estimator_label(make_app, valid_features):
    class EstimatorDecidesZero(FakeModel):
        def predict(self, matrix):
            return [0]

    app = make_app(EstimatorDecidesZero(), TEST_MODEL_METADATA={"threshold": 0.6})
    response = app.test_client().post("/predict", json=_body(valid_features))
    body = response.get_json()
    assert response.status_code == 200
    assert body["prediction"] == body["label"] == 0
    assert body["score"] == 0.25
    assert body["threshold"] == 0.6


def test_score_is_null_if_model_does_not_return_probabilities(make_app, valid_features):
    response = make_app(NoProbabilityModel()).test_client().post("/predict", json=_body(valid_features))
    assert response.status_code == 200
    assert response.get_json()["score"] is None


def test_exact_payload_structure_rejects_missing_and_extra_keys(make_app, valid_features):
    client = make_app(FakeModel()).test_client()
    cases = [
        [],
        "not an object",
        7,
        {},
        {"features": valid_features, "extra": 1},
        {"features": {key: value for key, value in valid_features.items() if key != "ma"}},
        {"features": {**valid_features, "extra": 1}},
        {"features": None},
    ]
    for payload in cases:
        response = client.post("/predict", json=payload)
        assert response.status_code == 400
        assert response.get_json()["error"]["code"] == "invalid_payload"
        assert "request_id" in response.get_json()

    null_json = client.post("/predict", data="null", content_type="application/json")
    assert null_json.status_code == 400
    assert null_json.get_json()["error"]["code"] == "invalid_payload"


@pytest.mark.parametrize("bad_value", [True, "0.1", None, float("nan"), float("inf"), -float("inf")])
def test_feature_rejects_boolean_string_null_and_nonfinite(make_app, valid_features, bad_value):
    invalid = dict(valid_features)
    invalid["e"] = bad_value
    response = make_app(FakeModel()).test_client().post("/predict", json=_body(invalid))
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_payload"


def test_json_nonfinite_token_and_malformed_json_are_rejected(make_app):
    client = make_app(FakeModel()).test_client()
    nan_body = b'{"features":{"e":NaN,"a":1,"i":10,"om":20,"w":30,"ma":40,"q":0.9,"per":365.2568983}}'
    infinity_body = b'{"features":{"e":0.1,"a":1,"i":10,"om":20,"w":30,"ma":40,"q":0.9,"per":Infinity}}'
    for data in (nan_body, infinity_body, b"{not-json"):
        response = client.post("/predict", data=data, content_type="application/json")
        assert response.status_code == 400
        assert "error" in response.get_json()


def test_domain_bounds_and_orbital_relationships(make_app, valid_features):
    client = make_app(FakeModel()).test_client()
    invalid_cases = []
    for field, value in (("e", 1.0), ("e", -0.001), ("a", 0), ("a", 100.01),
                         ("i", 180.01), ("om", 360.01), ("w", -0.01), ("ma", 361),
                         ("q", 0), ("per", 0), ("per", 1e7 + 1)):
        candidate = dict(valid_features)
        candidate[field] = value
        invalid_cases.append(candidate)
    candidate = dict(valid_features)
    candidate["q"] = 0.8
    invalid_cases.append(candidate)
    candidate = dict(valid_features)
    candidate["per"] = 400
    invalid_cases.append(candidate)
    for candidate in invalid_cases:
        response = client.post("/predict", json=_body(candidate))
        assert response.status_code == 400


def test_orbital_relationship_tolerances_are_inclusive(make_app, valid_features):
    # q tolerance is max(1e-6, a*0.005); period tolerance is 2%.
    candidate = dict(valid_features)
    candidate["q"] += 0.005
    candidate["per"] *= 1.02
    response = make_app(FakeModel()).test_client().post("/predict", json=_body(candidate))
    assert response.status_code == 200


def test_payload_over_16k_returns_json_413(make_app, valid_features):
    client = make_app(FakeModel()).test_client()
    payload = {"features": valid_features, "padding": "x" * 17000}
    response = client.post("/predict", json=payload)
    assert response.status_code == 413
    assert response.is_json
    assert response.get_json()["error"]["code"] == "payload_too_large"


def test_wrong_content_type_and_invalid_json_return_json_400(make_app):
    client = make_app(FakeModel()).test_client()
    wrong_type = client.post("/predict", data="{}", content_type="text/plain")
    malformed = client.post("/predict", data="{", content_type="application/json")
    for response in (wrong_type, malformed):
        assert response.status_code == 400
        assert response.is_json
        assert "error" in response.get_json()


def test_cors_allowlist_and_no_origin_behavior(make_app, valid_features):
    app = make_app(FakeModel(), ALLOWED_ORIGINS=["http://localhost:3000", "https://explorer.example"])
    client = app.test_client()
    allowed = client.post(
        "/predict", json=_body(valid_features), headers={"Origin": "https://explorer.example"}
    )
    assert allowed.status_code == 200
    assert allowed.headers["Access-Control-Allow-Origin"] == "https://explorer.example"

    denied = client.post(
        "/predict", json=_body(valid_features), headers={"Origin": "https://evil.example"}
    )
    assert denied.status_code == 403
    assert denied.get_json()["error"]["code"] == "origin_forbidden"
    assert "Access-Control-Allow-Origin" not in denied.headers

    no_origin = client.post("/predict", json=_body(valid_features))
    assert no_origin.status_code == 200
    assert "Access-Control-Allow-Origin" not in no_origin.headers

    same_origin = client.post(
        "/predict", json=_body(valid_features), headers={"Origin": "http://localhost"}
    )
    assert same_origin.status_code == 200
    assert same_origin.headers["Access-Control-Allow-Origin"] == "http://localhost"

    # Health is public, but an unapproved browser origin receives no CORS permission.
    health = client.get("/health", headers={"Origin": "https://evil.example"})
    assert health.status_code == 200
    assert "Access-Control-Allow-Origin" not in health.headers


def test_cors_preflight_allowed_and_denied(make_app):
    client = make_app(FakeModel()).test_client()
    allowed = client.options(
        "/predict",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert allowed.status_code == 204
    assert allowed.headers["Access-Control-Allow-Origin"] == "http://localhost:3000"
    assert "POST" in allowed.headers["Access-Control-Allow-Methods"]

    denied = client.options(
        "/predict", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"}
    )
    assert denied.status_code == 403
    assert denied.is_json


def test_wildcard_origin_configuration_is_rejected(make_app):
    from backend.app import create_app

    with pytest.raises(ValueError):
        create_app({"TESTING": True, "ALLOWED_ORIGINS": ["*"]})


def test_rate_limit_is_per_ip_and_retry_after_is_configurable(make_app, valid_features):
    client = make_app(FakeModel(), RATE_LIMIT_REQUESTS=1, RATE_LIMIT_RETRY_AFTER_SECONDS=17).test_client()
    first = client.post("/predict", json=_body(valid_features), environ_base={"REMOTE_ADDR": "192.0.2.1"})
    limited = client.post("/predict", json=_body(valid_features), environ_base={"REMOTE_ADDR": "192.0.2.1"})
    other_ip = client.post("/predict", json=_body(valid_features), environ_base={"REMOTE_ADDR": "192.0.2.2"})
    assert first.status_code == 200
    assert limited.status_code == 429
    assert limited.is_json
    assert limited.headers["Retry-After"] == "17"
    assert other_ip.status_code == 200


def test_rate_limiter_does_not_iterate_all_ip_buckets_per_request():
    from backend.app import SlidingWindowRateLimiter

    class NoScanOrderedDict(OrderedDict):
        def keys(self):
            raise AssertionError("per-request full-table scan")

        def __iter__(self):
            raise AssertionError("per-request full-table scan")

    limiter = SlidingWindowRateLimiter(limit=5, window_seconds=60, max_tracked_ips=2)
    limiter._hits = NoScanOrderedDict()
    assert limiter.is_limited("192.0.2.1") is False
    assert limiter.is_limited("192.0.2.2") is False
    assert limiter.is_limited("192.0.2.3") is False
    assert len(limiter._hits) == 2


def test_assistant_history_is_optional_and_validated(make_app):
    client = make_app().test_client()
    without_history = client.post("/api/assistant/chat", json={"message": "O que é o Sol?"})
    assert without_history.status_code == 200
    invalid = client.post(
        "/api/assistant/chat",
        json={"message": "Qual a massa dele?", "history": [{"role": "system", "content": "x"}]},
    )
    assert invalid.status_code == 400
    assert invalid.get_json()["error"]["code"] == "invalid_payload"


@pytest.mark.parametrize("payload", [[], "text", 7])
def test_assistant_chat_rejects_non_object_json_before_field_access(make_app, payload):
    response = make_app().test_client().post("/api/assistant/chat", json=payload)
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_payload"


def test_assistant_chat_rejects_json_null_before_field_access(make_app):
    response = make_app().test_client().post(
        "/api/assistant/chat", data="null", content_type="application/json"
    )
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_payload"


@pytest.mark.parametrize("role", [[], {}, 1, None])
def test_assistant_history_rejects_non_string_roles_without_type_error(make_app, role):
    response = make_app().test_client().post(
        "/api/assistant/chat",
        json={"message": "O que é o Sol?", "history": [{"role": role, "content": "x"}]},
    )
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_payload"


def test_inference_deadline_returns_504(make_app, valid_features):
    slow = SlowTrackingModel(delay=0.15)
    response = make_app(slow, INFERENCE_TIMEOUT_SECONDS=0.02).test_client().post(
        "/predict", json=_body(valid_features)
    )
    assert response.status_code == 504
    assert response.get_json()["error"]["code"] == "inference_deadline_exceeded"
    time.sleep(0.16)  # let the bounded worker finish; timed-out Python work is not killable


def test_inference_concurrency_remains_bounded_after_timeout(make_app, valid_features):
    slow = SlowTrackingModel(delay=0.22)
    app = make_app(slow, INFERENCE_MAX_CONCURRENCY=1, INFERENCE_TIMEOUT_SECONDS=0.09)
    first_result = []

    def first_request():
        first_result.append(app.test_client().post("/predict", json=_body(valid_features)))

    thread = threading.Thread(target=first_request)
    thread.start()
    assert slow.started.wait(timeout=1.0)
    second = app.test_client().post("/predict", json=_body(valid_features))
    thread.join(timeout=1.0)
    time.sleep(0.15)
    assert not thread.is_alive()
    assert first_result[0].status_code == 504
    assert second.status_code == 504
    assert slow.max_active == 1


def test_unexpected_model_error_returns_500_and_jsonl_has_no_orbit_values(make_app, valid_features, tmp_path):
    class BrokenModel(FakeModel):
        def predict(self, matrix):
            raise RuntimeError("test secret and orbital payload must not leak")

    log_path = tmp_path / "requests.jsonl"
    app = make_app(BrokenModel(), JSONL_LOG_PATH=str(log_path), TEST_TYPE="unit-test")
    response = app.test_client().post("/predict", json=_body(valid_features))
    assert response.status_code == 500
    assert response.is_json
    assert response.get_json()["error"]["code"] == "internal_error"
    record = json.loads(log_path.read_text(encoding="utf-8").strip())
    assert set(record) == {"request_id", "status", "latency_ms", "version", "test_type", "error_unexpected"}
    assert record["status"] == 500
    assert record["error_unexpected"] is True
    assert record["version"] == "test-only"
    assert record["test_type"] == "unit-test"
    assert not any(str(value) in log_path.read_text(encoding="utf-8") for value in valid_features.values())
    assert "secret" not in log_path.read_text(encoding="utf-8")


def test_test_model_injection_is_test_only():
    from backend.app import create_app

    with pytest.raises(ValueError):
        create_app({"TESTING": False, "TEST_MODEL": FakeModel()})


def test_runtime_rejects_invalid_prediction_class_with_safe_json_error(make_app, valid_features):
    import numpy as np

    class InvalidClass(FakeModel):
        def predict(self, matrix):
            return np.asarray(["Y"])

    response = make_app(InvalidClass()).test_client().post("/predict", json=_body(valid_features))
    assert response.status_code == 500
    assert response.get_json()["error"]["code"] == "internal_error"


def test_assistant_rate_limit_returns_429(make_app):
    client = make_app(ASSISTANT_RATE_LIMIT_REQUESTS=1).test_client()
    first = client.post("/api/assistant/chat", json={"message": "O que é o Sol?"})
    assert first.status_code == 200
    limited = client.post("/api/assistant/chat", json={"message": "O que é o Sol?"})
    assert limited.status_code == 429
    assert limited.get_json()["error"]["code"] == "rate_limited"


def test_vercel_assistant_function_applies_origin_allowlist():
    module = _load_vercel_assistant()
    headers = {
        "Origin": "https://pha-explorer.vercel.app",
        "Host": "pha-explorer.vercel.app",
        "x-forwarded-proto": "https",
    }
    assert module.guard(headers, limit=False) == ("https://pha-explorer.vercel.app", None, None)
    assert module.guard({**headers, "Origin": "https://evil.example"}, limit=False) == (None, 403, None)


def test_vercel_assistant_function_returns_429_above_limit(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "")
    module = _load_vercel_assistant()
    module._RATE_LIMITER = module._GUARD.SlidingWindowRateLimiter(limit=1, window_seconds=60, max_tracked_ips=10)
    headers = {
        "Origin": "https://pha-explorer.vercel.app",
        "Host": "pha-explorer.vercel.app",
        "x-forwarded-proto": "https",
    }
    body = json.dumps({"message": "O que é o Sol?"}).encode("utf-8")
    headers = {**headers, "Content-Type": "application/json", "Content-Length": str(len(body))}
    first = _invoke_handler(module, "POST", headers, body)
    assert first["status"] == 200
    second = _invoke_handler(module, "POST", headers, body)
    assert second["status"] == 429
    assert second["headers"].get("Retry-After")
    forbidden = _invoke_handler(module, "POST", {**headers, "Origin": "https://evil.example"}, body)
    assert forbidden["status"] == 403


def test_vercel_assistant_preflight_and_health_keep_cors():
    module = _load_vercel_assistant()
    headers = {
        "Origin": "https://pha-explorer.vercel.app",
        "Host": "pha-explorer.vercel.app",
        "x-forwarded-proto": "https",
    }
    options = _invoke_handler(module, "OPTIONS", headers)
    assert options["status"] == 204
    assert options["headers"].get("Access-Control-Allow-Origin") == headers["Origin"]
    health = _invoke_handler(module, "GET", headers)
    assert health["status"] == 200


def test_vercel_assistant_health_function_is_public_and_cors_limited():
    module = _load_vercel_health()
    headers = {
        "Origin": "https://pha-explorer.vercel.app",
        "Host": "pha-explorer.vercel.app",
        "x-forwarded-proto": "https",
    }
    allowed = _invoke_handler(module, "GET", headers)
    assert allowed["status"] == 200
    assert allowed["headers"].get("Access-Control-Allow-Origin") == headers["Origin"]
    forbidden = _invoke_handler(module, "GET", {**headers, "Origin": "https://evil.example"})
    assert forbidden["status"] == 403
