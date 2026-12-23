"""Flask API for an educational classifier of official PHA labels.

No model is bundled. Missing or invalid operator-supplied model artifacts leave the
service alive in a degraded state and make /predict return 503.
"""

from __future__ import annotations

import json
import math
import os
import sys
import threading
import time
import uuid
from collections import OrderedDict, deque
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import numpy as np
from flask import Flask, g, jsonify, request
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge, UnsupportedMediaType

from .assistant_service import AssistantService
from .model_loader import ModelBundle, ModelUnavailableError, load_model_from_config
from .validation import FEATURE_ORDER, PayloadValidationError, validate_history, validate_payload

MAX_REQUEST_BYTES = 16 * 1024
DEFAULT_ALLOWED_ORIGINS = ("http://localhost:3000",)
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL_PATH = PROJECT_ROOT / "backend" / "models" / "pha-sbdb-reconstructed-v1.joblib"
DEFAULT_METADATA_PATH = PROJECT_ROOT / "backend" / "models" / "pha-sbdb-reconstructed-v1.metadata.json"
DEFAULT_MODEL_SHA256 = "e6ed92263bc5919a9b07ff1bd1a81a9b3356423781efeb5c7ac24655987576cb"
DEFAULT_METADATA_SHA256 = "cff746dec92c7044061ee51f49d9b82be1ad553772baa2a928ead0ec3c503a38"
INFORMATIONAL_WARNING = (
    "Educational classifier output only: this is not an official PHA label, collision "
    "prediction, or damage assessment. The warning is informational and does not modify the score."
)


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return default if raw is None or raw == "" else int(raw)


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    return default if raw is None or raw == "" else float(raw)


def _normalize_origins(value: object) -> frozenset[str]:
    if isinstance(value, str):
        items = [part.strip() for part in value.split(",") if part.strip()]
    elif isinstance(value, (list, tuple, set, frozenset)):
        items = [item.strip() for item in value if isinstance(item, str) and item.strip()]
        if len(items) != len(value):
            raise ValueError("ALLOWED_ORIGINS must contain only explicit origin strings.")
    else:
        raise ValueError("ALLOWED_ORIGINS must be an explicit list of origins.")

    validated: set[str] = set()
    for origin in items:
        if origin == "*":
            raise ValueError("Wildcard CORS origins are not allowed.")
        try:
            parsed = urlsplit(origin)
        except ValueError:
            raise ValueError("ALLOWED_ORIGINS contains an invalid origin.") from None
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.netloc
            or parsed.path
            or parsed.query
            or parsed.fragment
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ValueError("ALLOWED_ORIGINS entries must be exact HTTP(S) origins without paths.")
        validated.add(origin)
    return frozenset(validated)


def _is_same_origin(origin: str) -> bool:
    """Compare Origin to the request URL, including effective default ports."""
    try:
        candidate = urlsplit(origin)
        server = urlsplit(f"{request.scheme}://{request.host}")
        if candidate.username is not None or candidate.password is not None:
            return False
        if candidate.path or candidate.query or candidate.fragment or not candidate.hostname:
            return False
        candidate_scheme = candidate.scheme.lower()
        server_scheme = server.scheme.lower()
        if candidate_scheme not in ("http", "https") or candidate_scheme != server_scheme:
            return False
        default_port = 443 if candidate_scheme == "https" else 80
        candidate_port = candidate.port or default_port
        server_port = server.port or default_port
        return candidate.hostname.lower() == (server.hostname or "").lower() and candidate_port == server_port
    except ValueError:
        return False


def _json_error(code: str, message: str, status: int, *, fields: tuple[str, ...] = ()):
    payload: dict[str, Any] = {
        "error": {"code": code, "message": message},
        "request_id": getattr(g, "request_id", None),
    }
    if fields:
        payload["error"]["fields"] = list(fields)
    response = jsonify(payload)
    response.status_code = status
    if getattr(g, "request_id", None):
        response.headers["X-Request-ID"] = g.request_id
    return response


class SlidingWindowRateLimiter:
    """Per-process, per-IP sliding-window store bounded by a maximum key count."""

    def __init__(self, limit: int, window_seconds: float, max_tracked_ips: int) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self.max_tracked_ips = max_tracked_ips
        self._lock = threading.Lock()
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()

    def is_limited(self, client_ip: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            hits = self._hits.get(client_ip)
            if hits is None:
                hits = deque()
                self._hits[client_ip] = hits
            else:
                while hits and hits[0] <= cutoff:
                    hits.popleft()
                self._hits.move_to_end(client_ip)

            if len(hits) >= self.limit:
                return True
            hits.append(now)

            # Expire only this IP's timestamps. Other stale keys are reclaimed
            # lazily on access or by the constant-time size cap below.
            while len(self._hits) > self.max_tracked_ips:
                self._hits.popitem(last=False)
            return False


class JsonlRequestLogger:
    """Write only server-generated request metadata; never orbital values or bodies."""

    def __init__(self, path: object) -> None:
        self.path = Path(path) if isinstance(path, (str, Path)) and str(path) else None
        self._lock = threading.Lock()

    def write(self, record: dict[str, Any]) -> None:
        try:
            line = json.dumps(record, separators=(",", ":"), sort_keys=True, allow_nan=False)
            with self._lock:
                if self.path is None:
                    print(line, file=sys.stdout, flush=True)
                else:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    with self.path.open("a", encoding="utf-8") as stream:
                        stream.write(line + "\n")
        except (OSError, TypeError, ValueError):
            # Logging must not turn an otherwise valid response into an API failure.
            return


def _python_scalar(value: Any) -> Any:
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, np.ndarray):
        if value.shape != ():
            raise ValueError("Prediction label must be scalar.")
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Prediction label must be finite.")
    if not isinstance(value, (str, int, float, bool)) and value is not None:
        raise ValueError("Prediction label is not JSON-compatible.")
    # Validate JSON compatibility and reject NaN/Infinity in a label.
    json.dumps(value, allow_nan=False)
    return value


def _model_prediction(model: Any, feature_row: list[float]) -> tuple[Any, float | None]:
    matrix = np.asarray([feature_row], dtype=float)
    raw_prediction = model.predict(matrix)
    predictions = np.asarray(raw_prediction)
    if predictions.ndim == 0:
        predicted_label = _python_scalar(predictions.item())
    else:
        if predictions.shape[0] != 1:
            raise ValueError("Model returned an invalid prediction count.")
        predicted_label = _python_scalar(predictions[0])

    if isinstance(predicted_label, bool) or not isinstance(predicted_label, (int, float)) or predicted_label not in (0, 1):
        raise ValueError("Model must return numeric non-PHA=0 or PHA=1.")
    predicted_label = int(predicted_label)

    score: float | None = None
    predict_proba = getattr(model, "predict_proba", None)
    if callable(predict_proba):
        try:
            probabilities = np.asarray(predict_proba(matrix), dtype=float)
            classes = np.asarray(getattr(model, "classes_", []))
            if probabilities.ndim == 2 and probabilities.shape[0] == 1 and classes.ndim == 1:
                if probabilities.shape[1] == classes.size:
                    for index, class_value in enumerate(classes):
                        python_class = _python_scalar(class_value)
                        if not isinstance(python_class, bool) and isinstance(python_class, (int, float)) and python_class == predicted_label:
                            candidate = float(probabilities[0, index])
                            if math.isfinite(candidate) and 0.0 <= candidate <= 1.0:
                                score = candidate
                            break
        except Exception:
            # Prediction remains usable; score is null unless a genuine probability
            # for the predicted class was returned and mapped to model.classes_.
            score = None
    return predicted_label, score


def _utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def create_app(config: dict[str, Any] | None = None) -> Flask:
    """Create the API with the packaged SBDB-trained classifier enabled by default."""
    app = Flask(__name__)
    app.config.from_mapping(
        MODEL_PATH=os.environ.get("MODEL_PATH", str(DEFAULT_MODEL_PATH)),
        MODEL_METADATA_PATH=os.environ.get("MODEL_METADATA_PATH", str(DEFAULT_METADATA_PATH)),
        MODEL_SHA256=os.environ.get("MODEL_SHA256", DEFAULT_MODEL_SHA256),
        MODEL_METADATA_SHA256=os.environ.get("MODEL_METADATA_SHA256", DEFAULT_METADATA_SHA256),
        ALLOWED_ORIGINS=os.environ.get("ALLOWED_ORIGINS", ",".join(DEFAULT_ALLOWED_ORIGINS)),
        RATE_LIMIT_REQUESTS=_env_int("RATE_LIMIT_REQUESTS", 60),
        RATE_LIMIT_WINDOW_SECONDS=_env_float("RATE_LIMIT_WINDOW_SECONDS", 60.0),
        RATE_LIMIT_RETRY_AFTER_SECONDS=_env_int("RATE_LIMIT_RETRY_AFTER_SECONDS", 60),
        RATE_LIMIT_MAX_TRACKED_IPS=_env_int("RATE_LIMIT_MAX_TRACKED_IPS", 10000),
        ASSISTANT_RATE_LIMIT_REQUESTS=_env_int("ASSISTANT_RATE_LIMIT_REQUESTS", 30),
        ASSISTANT_MAX_CONCURRENCY=_env_int("ASSISTANT_MAX_CONCURRENCY", 2),
        ASSISTANT_SLOT_WAIT_SECONDS=_env_float("ASSISTANT_SLOT_WAIT_SECONDS", 0.25),
        INFERENCE_MAX_CONCURRENCY=_env_int("INFERENCE_MAX_CONCURRENCY", 2),
        INFERENCE_TIMEOUT_SECONDS=_env_float("INFERENCE_TIMEOUT_SECONDS", 2.0),
        JSONL_LOG_PATH=os.environ.get("JSONL_LOG_PATH") or None,
        TEST_TYPE=os.environ.get("TEST_TYPE", "production"),
        MAX_CONTENT_LENGTH=MAX_REQUEST_BYTES,
        TESTING=False,
        OLLAMA_BASE_URL=os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
        OLLAMA_MODEL=os.environ.get("OLLAMA_MODEL", ""),
        OLLAMA_TIMEOUT_SECONDS=_env_float("OLLAMA_TIMEOUT_SECONDS", 30.0),
    )
    if config:
        app.config.update(config)

    # The contract caps the body at 16 KiB even if a deployment overrides config.
    configured_max = app.config.get("MAX_CONTENT_LENGTH", MAX_REQUEST_BYTES)
    if not isinstance(configured_max, int) or configured_max <= 0:
        raise ValueError("MAX_CONTENT_LENGTH must be a positive integer.")
    app.config["MAX_CONTENT_LENGTH"] = min(configured_max, MAX_REQUEST_BYTES)

    origins = _normalize_origins(app.config["ALLOWED_ORIGINS"])
    app.config["ALLOWED_ORIGINS"] = origins

    for key in ("RATE_LIMIT_REQUESTS", "RATE_LIMIT_RETRY_AFTER_SECONDS", "RATE_LIMIT_MAX_TRACKED_IPS", "ASSISTANT_RATE_LIMIT_REQUESTS", "ASSISTANT_MAX_CONCURRENCY", "INFERENCE_MAX_CONCURRENCY"):
        if isinstance(app.config[key], bool) or not isinstance(app.config[key], int) or app.config[key] <= 0:
            raise ValueError(f"{key} must be a positive integer.")
    for key in ("RATE_LIMIT_WINDOW_SECONDS", "ASSISTANT_SLOT_WAIT_SECONDS", "INFERENCE_TIMEOUT_SECONDS"):
        value = app.config[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) or value <= 0:
            raise ValueError(f"{key} must be a finite positive number.")
    if not isinstance(app.config["TEST_TYPE"], str) or not app.config["TEST_TYPE"].strip():
        raise ValueError("TEST_TYPE must be a non-empty trusted configuration string.")

    test_model = app.config.get("TEST_MODEL")
    if test_model is not None:
        if not app.config.get("TESTING", False):
            raise ValueError("TEST_MODEL injection is allowed only when TESTING=True.")
        test_metadata = {
            "model_version": "test-only",
            "model_name": "test-only mock estimator",
            "scope": "classification_of_official_pha_label",
            "threshold": None,
        }
        test_metadata.update(app.config.get("TEST_MODEL_METADATA", {}))
        bundle: ModelBundle | None = ModelBundle(test_model, test_metadata)
    else:
        try:
            bundle = load_model_from_config(app.config)
        except (ModelUnavailableError, Exception):
            # Health remains available and explicitly reports no loaded model. Do not
            # emit paths, hashes, metadata, or exception text to the client/logs.
            bundle = None

    app.extensions["pha_explorer_model_bundle"] = bundle
    limiter = SlidingWindowRateLimiter(
        limit=app.config["RATE_LIMIT_REQUESTS"],
        window_seconds=float(app.config["RATE_LIMIT_WINDOW_SECONDS"]),
        max_tracked_ips=app.config["RATE_LIMIT_MAX_TRACKED_IPS"],
    )
    app.extensions["pha_explorer_rate_limiter"] = limiter
    app.extensions["pha_explorer_assistant_rate_limiter"] = SlidingWindowRateLimiter(
        limit=app.config["ASSISTANT_RATE_LIMIT_REQUESTS"],
        window_seconds=float(app.config["RATE_LIMIT_WINDOW_SECONDS"]),
        max_tracked_ips=app.config["RATE_LIMIT_MAX_TRACKED_IPS"],
    )
    app.extensions["pha_explorer_assistant_slots"] = threading.BoundedSemaphore(
        app.config["ASSISTANT_MAX_CONCURRENCY"]
    )
    app.extensions["pha_explorer_inference_slots"] = threading.BoundedSemaphore(
        app.config["INFERENCE_MAX_CONCURRENCY"]
    )
    app.extensions["pha_explorer_inference_executor"] = ThreadPoolExecutor(
        max_workers=app.config["INFERENCE_MAX_CONCURRENCY"],
        thread_name_prefix="pha-inference",
    )
    app.extensions["pha_explorer_jsonl_logger"] = JsonlRequestLogger(app.config["JSONL_LOG_PATH"])
    app.extensions["pha_explorer_assistant"] = AssistantService(config=app.config)

    @app.before_request
    def prepare_request():
        g.request_id = str(uuid.uuid4())
        g.request_started = time.monotonic()
        g.unexpected_error = False
        origin = request.headers.get("Origin")
        origin_allowed = bool(origin and (origin in origins or _is_same_origin(origin)))
        g.allowed_origin = origin if origin_allowed else None
        if origin and not origin_allowed and (request.path == "/predict" or request.path.startswith("/api/assistant") or request.method == "OPTIONS"):
            return _json_error("origin_forbidden", "Origin is not allowed.", 403)
        return None

    @app.after_request
    def add_headers_and_log(response):
        request_id = getattr(g, "request_id", None)
        if request_id:
            response.headers["X-Request-ID"] = request_id

        allowed_origin = getattr(g, "allowed_origin", None)
        if allowed_origin:
            response.headers["Access-Control-Allow-Origin"] = allowed_origin
            response.headers.add("Vary", "Origin")
            if request.method == "OPTIONS":
                response.headers["Access-Control-Allow-Methods"] = "GET, HEAD, POST, OPTIONS"
                response.headers["Access-Control-Allow-Headers"] = "Content-Type"
                response.headers["Access-Control-Max-Age"] = "600"

        if request.path == "/predict":
            elapsed_ms = max(0.0, (time.monotonic() - getattr(g, "request_started", time.monotonic())) * 1000.0)
            current_bundle = app.extensions.get("pha_explorer_model_bundle")
            version = current_bundle.metadata.get("model_version") if current_bundle else None
            app.extensions["pha_explorer_jsonl_logger"].write(
                {
                    "request_id": request_id,
                    "status": response.status_code,
                    "latency_ms": round(elapsed_ms, 3),
                    "version": version,
                    "test_type": app.config["TEST_TYPE"],
                    "error_unexpected": bool(getattr(g, "unexpected_error", False)),
                }
            )
        return response

    @app.errorhandler(HTTPException)
    def http_error(error: HTTPException):
        status = error.code or 500
        if isinstance(error, RequestEntityTooLarge) or status == 413:
            return _json_error("payload_too_large", "Request body exceeds 16 KiB.", 413)
        if isinstance(error, UnsupportedMediaType) or status == 415:
            return _json_error("invalid_content_type", "Content-Type must be application/json.", 400)
        if status == 404:
            return _json_error("not_found", "Resource not found.", 404)
        if status == 405:
            return _json_error("method_not_allowed", "Method not allowed.", 405)
        return _json_error("http_error", "Request could not be completed.", status)

    @app.errorhandler(Exception)
    def unexpected_error(error: Exception):
        if isinstance(error, HTTPException):
            return http_error(error)
        g.unexpected_error = True
        return _json_error("internal_error", "An unexpected server error occurred.", 500)

    @app.get("/health")
    def health():
        current_bundle = app.extensions.get("pha_explorer_model_bundle")
        if current_bundle is None:
            return jsonify(
                {
                    "status": "degraded",
                    "model_loaded": False,
                    "available": False,
                    "model_available": False,
                    "model_version": None,
                }
            ), 200
        return jsonify(
            {
                "status": "ok",
                "model_loaded": True,
                "available": True,
                "model_available": True,
                "model_version": current_bundle.metadata.get("model_version"),
            }
        ), 200

    @app.get("/api/assistant/health")
    def assistant_health():
        return jsonify(app.extensions["pha_explorer_assistant"].health())

    @app.route("/api/assistant/chat", methods=["POST", "OPTIONS"])
    def assistant_chat():
        if request.method == "OPTIONS":
            return "", 204
        if not request.is_json:
            return _json_error("invalid_content_type", "Content-Type must be application/json.", 400)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return _json_error("invalid_payload", "JSON body must be an object.", 400)
        message = payload.get("message")
        if not isinstance(message, str) or not message.strip():
            return _json_error("invalid_payload", "message must be a non-empty string.", 400, fields=("message",))
        if len(message) > 4000:
            return _json_error("invalid_payload", "message exceeds 4000 characters.", 400, fields=("message",))
        try:
            history = validate_history(payload.get("history", []))
        except PayloadValidationError as error:
            return _json_error("invalid_payload", str(error), 400, fields=error.fields)
        assistant_limiter = app.extensions["pha_explorer_assistant_rate_limiter"]
        if assistant_limiter.is_limited(request.remote_addr or "unknown"):
            return _json_error("rate_limited", "Assistant rate limit exceeded.", 429)
        slots = app.extensions["pha_explorer_assistant_slots"]
        if not slots.acquire(timeout=float(app.config["ASSISTANT_SLOT_WAIT_SECONDS"])):
            response = _json_error("assistant_busy", "The assistant is busy. Try again shortly.", 503)
            response.headers["Retry-After"] = "1"
            return response
        try:
            return jsonify(app.extensions["pha_explorer_assistant"].chat(message, payload.get("conversation_id"), history))
        finally:
            slots.release()

    @app.route("/predict", methods=["POST", "OPTIONS"])
    def predict():
        if request.method == "OPTIONS":
            return "", 204

        client_ip = request.remote_addr or "unknown"
        if limiter.is_limited(client_ip):
            response = _json_error("rate_limited", "Request rate limit exceeded.", 429)
            response.headers["Retry-After"] = str(app.config["RATE_LIMIT_RETRY_AFTER_SECONDS"])
            return response

        if not request.is_json:
            return _json_error("invalid_content_type", "Content-Type must be application/json.", 400)
        try:
            payload = request.get_json(cache=False, silent=False)
        except RequestEntityTooLarge:
            raise
        except UnsupportedMediaType:
            return _json_error("invalid_content_type", "Content-Type must be application/json.", 400)
        except Exception:
            return _json_error("invalid_json", "Request body is not valid JSON.", 400)

        try:
            feature_values = validate_payload(payload)
        except PayloadValidationError as validation_error:
            return _json_error(
                "invalid_payload",
                str(validation_error),
                400,
                fields=validation_error.fields,
            )

        current_bundle = app.extensions.get("pha_explorer_model_bundle")
        if current_bundle is None:
            return _json_error(
                "model_unavailable",
                "No verified operator-supplied model is loaded.",
                503,
            )

        deadline = time.monotonic() + float(app.config["INFERENCE_TIMEOUT_SECONDS"])
        slots = app.extensions["pha_explorer_inference_slots"]
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not slots.acquire(timeout=max(0.0, remaining)):
            return _json_error("inference_deadline_exceeded", "Inference deadline exceeded.", 504)

        executor: ThreadPoolExecutor = app.extensions["pha_explorer_inference_executor"]
        try:
            future: Future[tuple[Any, float | None]] = executor.submit(
                _model_prediction,
                current_bundle.model,
                [feature_values[name] for name in FEATURE_ORDER],
            )
        except Exception:
            slots.release()
            g.unexpected_error = True
            return _json_error("internal_error", "An unexpected server error occurred.", 500)

        # Keep the slot occupied until the underlying call actually finishes, even
        # after a request deadline response, so timed-out work cannot exceed the cap.
        future.add_done_callback(lambda _future: slots.release())
        remaining = deadline - time.monotonic()
        try:
            if remaining <= 0:
                raise FutureTimeoutError()
            predicted_label, score = future.result(timeout=remaining)
        except FutureTimeoutError:
            return _json_error("inference_deadline_exceeded", "Inference deadline exceeded.", 504)
        except Exception:
            g.unexpected_error = True
            return _json_error("internal_error", "An unexpected server error occurred.", 500)

        return jsonify(
            {
                "request_id": g.request_id,
                "model_version": current_bundle.metadata.get("model_version"),
                "model_name": current_bundle.metadata.get("model_name"),
                "prediction": predicted_label,
                "label": predicted_label,
                "score": score,
                # Contract: threshold is informational metadata; predict() decides the label.
                "threshold": current_bundle.metadata.get("threshold"),
                "is_official_label": False,
                "scope": "classification_of_official_pha_label",
                "features_used": list(FEATURE_ORDER),
                "inference_timestamp": _utc_timestamp(),
                "warning": INFORMATIONAL_WARNING,
            }
        ), 200

    return app
