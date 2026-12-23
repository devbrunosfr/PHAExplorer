"""Runtime sem dependências externas para a API ML nas Vercel Functions.

O frontend publicado usa a mesma origem (`/api/ml`). Em vez de instalar
scikit-learn/numpy no runtime Python da Vercel, este módulo executa exatamente
as árvores exportadas do artefato joblib verificado por
`scripts/export_serverless_model.py`. O JSON exportado tem SHA-256 fixado
abaixo e é conferido antes do uso. O contrato de entrada/saída e a validação
são os mesmos de `backend/validation.py` e `backend/app.py`.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import threading
import time
import uuid
from collections import OrderedDict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import urlsplit

MAX_REQUEST_BYTES = 16 * 1024
FEATURE_ORDER = ("e", "a", "i", "om", "w", "ma", "q", "per")
EXPECTED_TOP_LEVEL_KEYS = frozenset({"features"})
SCOPE = "classification_of_official_pha_label"
DEFAULT_ALLOWED_ORIGINS = ("http://localhost:3000",)
INFORMATIONAL_WARNING = (
    "Educational classifier output only: this is not an official PHA label, collision "
    "prediction, or damage assessment. The warning is informational and does not modify the score."
)

MODEL_DATA_PATH = Path(__file__).resolve().parent / "serverless" / "pha-sbdb-reconstructed-v1.trees.json"
MODEL_DATA_SHA256 = "fa0e86d983dd691da21541deaf05e68951be583b8a17559394b3edd8f3c15985"


class PayloadValidationError(ValueError):
    """Falha de validação segura para o cliente (nunca contém valores de entrada)."""

    def __init__(self, message: str, *, fields: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.fields = fields


def new_request_id() -> str:
    return str(uuid.uuid4())


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def validate_payload(payload: object) -> dict[str, float]:
    """Espelho exato de backend.validation.validate_payload (somente stdlib)."""
    if not isinstance(payload, Mapping):
        raise PayloadValidationError("JSON body must be an object.")

    actual_top_keys = set(payload.keys())
    if actual_top_keys != EXPECTED_TOP_LEVEL_KEYS:
        unexpected = actual_top_keys - EXPECTED_TOP_LEVEL_KEYS
        missing = EXPECTED_TOP_LEVEL_KEYS - actual_top_keys
        fields = tuple(sorted(str(key) for key in unexpected | missing))
        raise PayloadValidationError("Body must contain exactly one 'features' object.", fields=fields)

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


def _finite_number(value: object) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(float(value))


def _sigmoid(value: float) -> float:
    if value >= 0.0:
        z = math.exp(-value)
        return 1.0 / (1.0 + z)
    z = math.exp(value)
    return z / (1.0 + z)


class ModelRuntime:
    """Inferência pura das árvores exportadas do HistGradientBoostingClassifier."""

    def __init__(self, data: Mapping[str, Any]) -> None:
        if data.get("schema_version") != 1:
            raise ValueError("Unsupported serverless model schema.")
        if tuple(data.get("feature_order") or ()) != FEATURE_ORDER:
            raise ValueError("Serverless model feature order mismatch.")
        if data.get("scope") != SCOPE:
            raise ValueError("Serverless model scope mismatch.")
        for field in ("model_version", "model_name"):
            value = data.get(field)
            if not isinstance(value, str) or not value.strip() or len(value) > 128:
                raise ValueError(f"Invalid serverless model {field}.")
        threshold = data.get("threshold")
        if threshold is not None and (not _finite_number(threshold) or not 0.0 <= float(threshold) <= 1.0):
            raise ValueError("Invalid serverless model threshold.")
        baseline = data.get("baseline")
        if not _finite_number(baseline):
            raise ValueError("Invalid serverless model baseline.")
        trees = data.get("trees")
        if not isinstance(trees, list) or not trees:
            raise ValueError("Serverless model has no trees.")
        for tree in trees:
            if not isinstance(tree, list) or not tree:
                raise ValueError("Invalid serverless tree.")
            for node in tree:
                if not isinstance(node, list) or not node:
                    raise ValueError("Invalid serverless tree node.")
                if len(node) == 1:
                    if not _finite_number(node[0]):
                        raise ValueError("Invalid serverless leaf value.")
                elif len(node) == 4:
                    feature_index, threshold_value, left, right = node
                    if (
                        isinstance(feature_index, bool) or not isinstance(feature_index, int)
                        or not 0 <= feature_index < len(FEATURE_ORDER)
                        or not _finite_number(threshold_value)
                        or isinstance(left, bool) or not isinstance(left, int) or not 0 <= left < len(tree)
                        or isinstance(right, bool) or not isinstance(right, int) or not 0 <= right < len(tree)
                    ):
                        raise ValueError("Invalid serverless internal node.")
                else:
                    raise ValueError("Invalid serverless tree node width.")

        self.model_version = data["model_version"]
        self.model_name = data["model_name"]
        self.threshold = None if threshold is None else float(threshold)
        self.scope = data["scope"]
        self._baseline = float(baseline)
        self._trees = trees

    def predict(self, features: Mapping[str, float]) -> tuple[int, float]:
        row = [features[name] for name in FEATURE_ORDER]
        raw = self._baseline
        for tree in self._trees:
            index = 0
            while True:
                node = tree[index]
                if len(node) == 1:
                    raw += node[0]
                    break
                feature_index, threshold, left, right = node
                index = left if row[feature_index] <= threshold else right
        proba_pha = _sigmoid(raw)
        label = 1 if raw > 0.0 else 0
        score = proba_pha if label == 1 else 1.0 - proba_pha
        score = min(1.0, max(0.0, score))
        return label, score


def load_model_runtime(path: Path = MODEL_DATA_PATH, expected_sha256: str = MODEL_DATA_SHA256) -> ModelRuntime:
    raw = path.read_bytes()
    actual = hashlib.sha256(raw).hexdigest()
    if not isinstance(expected_sha256, str) or len(expected_sha256) != 64 or actual != expected_sha256.lower():
        raise ValueError("Serverless model data SHA-256 mismatch.")
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Serverless model data must be an object.")
    return ModelRuntime(data)


_RUNTIME: ModelRuntime | None = None
_RUNTIME_FAILED = False
_RUNTIME_LOCK = threading.Lock()


def get_model_runtime() -> ModelRuntime | None:
    global _RUNTIME, _RUNTIME_FAILED
    if _RUNTIME is not None:
        return _RUNTIME
    if _RUNTIME_FAILED:
        return None
    with _RUNTIME_LOCK:
        if _RUNTIME is not None:
            return _RUNTIME
        try:
            _RUNTIME = load_model_runtime()
        except Exception:
            _RUNTIME_FAILED = True
            _RUNTIME = None
    return _RUNTIME


def health_payload() -> dict[str, Any]:
    runtime = get_model_runtime()
    if runtime is None:
        return {
            "status": "degraded",
            "model_loaded": False,
            "available": False,
            "model_available": False,
            "model_version": None,
        }
    return {
        "status": "ok",
        "model_loaded": True,
        "available": True,
        "model_available": True,
        "model_version": runtime.model_version,
    }


def error_payload(code: str, message: str, request_id: str, *, fields: tuple[str, ...] = ()) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "error": {"code": code, "message": message},
        "request_id": request_id,
    }
    if fields:
        payload["error"]["fields"] = list(fields)
    return payload


def _configured_origins() -> frozenset[str]:
    raw = os.environ.get("ALLOWED_ORIGINS")
    items = [part.strip() for part in (raw if raw is not None else ",".join(DEFAULT_ALLOWED_ORIGINS)).split(",") if part.strip()]
    validated: set[str] = set()
    for origin in items:
        if origin == "*":
            continue
        try:
            parsed = urlsplit(origin)
        except ValueError:
            continue
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.netloc
            or parsed.path
            or parsed.query
            or parsed.fragment
            or parsed.username is not None
            or parsed.password is not None
        ):
            continue
        validated.add(origin)
    return frozenset(validated)


def resolve_allowed_origin(origin: object, headers: Mapping[str, str], configured: frozenset[str] | None = None) -> str | None:
    """Retorna a origem exata permitida (allowlist ou same-origin) ou None."""
    if not isinstance(origin, str) or not origin:
        return None
    configured = _configured_origins() if configured is None else configured
    if origin in configured:
        return origin
    try:
        candidate = urlsplit(origin)
        if candidate.username is not None or candidate.password is not None:
            return None
        if candidate.path or candidate.query or candidate.fragment or not candidate.hostname:
            return None
        scheme = (headers.get("x-forwarded-proto") or "https").split(",")[0].strip().lower()
        host_header = (headers.get("x-forwarded-host") or headers.get("host") or "").split(",")[0].strip().lower()
        if not host_header:
            return None
        if host_header.startswith("["):
            closing = host_header.find("]")
            if closing == -1:
                return None
            server_host = host_header[1:closing]
            remainder = host_header[closing + 1:]
            server_port_text = remainder[1:] if remainder.startswith(":") else ""
        else:
            server_host, separator, server_port_text = host_header.partition(":")
            if not separator:
                server_port_text = ""
        if candidate.scheme.lower() not in ("http", "https") or candidate.scheme.lower() != scheme:
            return None
        default_port = 443 if scheme == "https" else 80
        candidate_port = candidate.port or default_port
        server_port = int(server_port_text) if server_port_text else default_port
        if candidate.hostname.lower() == server_host and candidate_port == server_port:
            return origin
    except (ValueError, TypeError):
        return None
    return None


class SlidingWindowRateLimiter:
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
            while len(self._hits) > self.max_tracked_ips:
                self._hits.popitem(last=False)
            return False


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    try:
        value = default if raw is None or raw == "" else int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    try:
        value = default if raw is None or raw == "" else float(raw)
    except ValueError:
        return default
    return value if math.isfinite(value) and value > 0 else default


_RATE_LIMITER: SlidingWindowRateLimiter | None = None
_RATE_LIMITER_LOCK = threading.Lock()


def get_rate_limiter() -> SlidingWindowRateLimiter:
    global _RATE_LIMITER
    if _RATE_LIMITER is None:
        with _RATE_LIMITER_LOCK:
            if _RATE_LIMITER is None:
                _RATE_LIMITER = SlidingWindowRateLimiter(
                    limit=_env_int("RATE_LIMIT_REQUESTS", 60),
                    window_seconds=_env_float("RATE_LIMIT_WINDOW_SECONDS", 60.0),
                    max_tracked_ips=_env_int("RATE_LIMIT_MAX_TRACKED_IPS", 10000),
                )
    return _RATE_LIMITER


def client_ip(headers: Mapping[str, str]) -> str:
    real_ip = (headers.get("x-real-ip") or "").strip()
    if real_ip:
        return real_ip
    forwarded = (headers.get("x-forwarded-for") or "").split(",")[0].strip()
    return forwarded or "unknown"


def _reject_json_constant(_token: str) -> None:
    raise ValueError("Non-finite JSON number.")


def process_predict(headers: Mapping[str, str], read_body: Callable[[int], bytes], request_id: str) -> tuple[int, dict[str, Any], dict[str, str], bool]:
    """Processa POST /predict. Retorna (status, payload, headers extras, erro inesperado)."""
    limiter = get_rate_limiter()
    if limiter.is_limited(client_ip(headers)):
        retry_after = _env_int("RATE_LIMIT_RETRY_AFTER_SECONDS", 60)
        return (
            429,
            error_payload("rate_limited", "Request rate limit exceeded.", request_id),
            {"Retry-After": str(retry_after)},
            False,
        )

    content_type = (headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        return 400, error_payload("invalid_content_type", "Content-Type must be application/json.", request_id), {}, False

    raw_length = headers.get("Content-Length")
    try:
        length = int(raw_length) if raw_length not in (None, "") else 0
    except (TypeError, ValueError):
        return 400, error_payload("invalid_json", "Request body is not valid JSON.", request_id), {}, False
    if length < 0:
        return 400, error_payload("invalid_json", "Request body is not valid JSON.", request_id), {}, False
    if length > MAX_REQUEST_BYTES:
        return 413, error_payload("payload_too_large", "Request body exceeds 16 KiB.", request_id), {}, False

    raw = read_body(length) if length else b""
    try:
        payload = json.loads(raw.decode("utf-8"), parse_constant=_reject_json_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return 400, error_payload("invalid_json", "Request body is not valid JSON.", request_id), {}, False

    try:
        feature_values = validate_payload(payload)
    except PayloadValidationError as validation_error:
        return (
            400,
            error_payload("invalid_payload", str(validation_error), request_id, fields=validation_error.fields),
            {},
            False,
        )

    runtime = get_model_runtime()
    if runtime is None:
        return 503, error_payload("model_unavailable", "No verified operator-supplied model is loaded.", request_id), {}, False

    try:
        predicted_label, score = runtime.predict(feature_values)
    except Exception:
        return 500, error_payload("internal_error", "An unexpected server error occurred.", request_id), {}, True

    body: dict[str, Any] = {
        "request_id": request_id,
        "model_version": runtime.model_version,
        "model_name": runtime.model_name,
        "prediction": int(predicted_label),
        "label": int(predicted_label),
        "score": score,
        "threshold": runtime.threshold,
        "is_official_label": False,
        "scope": runtime.scope,
        "features_used": list(FEATURE_ORDER),
        "inference_timestamp": utc_timestamp(),
        "warning": INFORMATIONAL_WARNING,
    }
    return 200, body, {}, False


def log_prediction(request_id: str, status: int, started: float, *, error_unexpected: bool = False) -> None:
    try:
        runtime = get_model_runtime()
        record = {
            "request_id": request_id,
            "status": status,
            "latency_ms": round(max(0.0, (time.monotonic() - started) * 1000.0), 3),
            "version": runtime.model_version if runtime is not None else None,
            "test_type": os.environ.get("TEST_TYPE", "production"),
            "error_unexpected": bool(error_unexpected),
        }
        print(json.dumps(record, separators=(",", ":"), sort_keys=True, allow_nan=False), flush=True)
    except Exception:
        return


def send_json(
    handler: Any,
    status: int,
    payload: Mapping[str, Any],
    *,
    request_id: str | None = None,
    allowed_origin: str | None = None,
    extra_headers: Mapping[str, str] | None = None,
) -> None:
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(body)))
    if request_id:
        handler.send_header("X-Request-ID", request_id)
    if allowed_origin:
        handler.send_header("Access-Control-Allow-Origin", allowed_origin)
        handler.send_header("Vary", "Origin")
    for name, value in (extra_headers or {}).items():
        handler.send_header(name, value)
    handler.end_headers()
    if getattr(handler, "command", "") != "HEAD":
        handler.wfile.write(body)


def send_preflight(handler: Any, *, allowed_origin: str | None, request_id: str | None = None) -> None:
    handler.send_response(204)
    if request_id:
        handler.send_header("X-Request-ID", request_id)
    if allowed_origin:
        handler.send_header("Access-Control-Allow-Origin", allowed_origin)
        handler.send_header("Vary", "Origin")
        handler.send_header("Access-Control-Allow-Methods", "GET, HEAD, POST, OPTIONS")
        handler.send_header("Access-Control-Allow-Headers", "Content-Type")
        handler.send_header("Access-Control-Max-Age", "600")
    handler.send_header("Content-Length", "0")
    handler.end_headers()
