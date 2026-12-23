"""Vercel Function para o assistente PHA & Explorer.

A chave da Ollama Cloud é lida somente do ambiente do servidor.
O frontend chama esta função pelo mesmo domínio em /api/assistant/chat.
A função aplica lista de origens permitidas, CORS e limite de requisições
por IP (o servidor Flask mantém o equivalente em backend/app.py).
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any, Mapping

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Não foi possível carregar {path.name}.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_ASSISTANT = _load("pha_explorer_assistant_service", PROJECT_ROOT / "backend" / "assistant_service.py")
_GUARD = _load("pha_explorer_http_guard", PROJECT_ROOT / "backend" / "http_guard.py")
AssistantService = _ASSISTANT.AssistantService

_SERVICE: AssistantService | None = None
_RATE_LIMITER = None
_RATE_LIMITER_LOCK = threading.Lock()


def _service() -> AssistantService:
    global _SERVICE
    if _SERVICE is None:
        _SERVICE = AssistantService(root=PROJECT_ROOT, config={
            "OLLAMA_BASE_URL": os.getenv("OLLAMA_BASE_URL", "https://ollama.com"),
            "OLLAMA_MODEL": os.getenv("OLLAMA_MODEL", ""),
            "OLLAMA_API_KEY": os.getenv("OLLAMA_API_KEY", ""),
            "OLLAMA_TIMEOUT_SECONDS": float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "30")),
        })
    return _SERVICE


def _rate_limiter():
    global _RATE_LIMITER
    if _RATE_LIMITER is None:
        with _RATE_LIMITER_LOCK:
            if _RATE_LIMITER is None:
                _RATE_LIMITER = _GUARD.SlidingWindowRateLimiter(
                    limit=_GUARD.env_int("ASSISTANT_RATE_LIMIT_REQUESTS", 30),
                    window_seconds=_GUARD.env_float("RATE_LIMIT_WINDOW_SECONDS", 60.0),
                    max_tracked_ips=_GUARD.env_int("RATE_LIMIT_MAX_TRACKED_IPS", 10000),
                )
    return _RATE_LIMITER


def guard(headers: Mapping[str, str], *, limit: bool = True) -> tuple[str | None, int | None, int | None]:
    """Retorna (origem permitida, status de bloqueio, Retry-After em segundos)."""
    origin = headers.get("Origin")
    allowed = _GUARD.resolve_allowed_origin(origin, headers, _GUARD.configured_origins())
    if origin and not allowed:
        return None, 403, None
    if limit and _rate_limiter().is_limited(_GUARD.client_ip(headers)):
        return allowed, 429, _GUARD.env_int("RATE_LIMIT_RETRY_AFTER_SECONDS", 60)
    return allowed, None, None


def _json_bytes(value: dict[str, Any]) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def _read_json(handler: BaseHTTPRequestHandler) -> dict[str, Any] | None:
    try:
        length = int(handler.headers.get("Content-Length", "0"))
    except ValueError:
        return None
    if length <= 0 or length > _GUARD.MAX_REQUEST_BYTES:
        return None
    try:
        payload = json.loads(handler.rfile.read(length).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


class handler(BaseHTTPRequestHandler):
    """Vercel's supported BaseHTTPRequestHandler entry point."""

    def log_message(self, _format: str, *_args: object) -> None:
        return

    def _send(
        self,
        status: int,
        payload: dict[str, Any],
        *,
        allowed_origin: str | None = None,
        extra_headers: Mapping[str, str] | None = None,
    ) -> None:
        body = _json_bytes(payload)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        if allowed_origin:
            self.send_header("Access-Control-Allow-Origin", allowed_origin)
            self.send_header("Vary", "Origin")
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:  # noqa: N802
        allowed, blocked, _retry = guard(self.headers, limit=False)
        if blocked:
            self._send(blocked, {"error": {"code": "origin_forbidden", "message": "Origin is not allowed."}})
            return
        self.send_response(204)
        if allowed:
            self.send_header("Access-Control-Allow-Origin", allowed)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Max-Age", "600")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        allowed, blocked, _retry = guard(self.headers, limit=False)
        if blocked:
            self._send(blocked, {"error": {"code": "origin_forbidden", "message": "Origin is not allowed."}})
            return
        self._send(200, _service().health(), allowed_origin=allowed)

    def do_POST(self) -> None:  # noqa: N802
        allowed, blocked, retry_after = guard(self.headers, limit=True)
        if blocked:
            payload = (
                {"error": {"code": "rate_limited", "message": "Assistant rate limit exceeded."}}
                if blocked == 429
                else {"error": {"code": "origin_forbidden", "message": "Origin is not allowed."}}
            )
            self._send(
                blocked,
                payload,
                extra_headers={"Retry-After": str(retry_after)} if retry_after else None,
            )
            return
        content_type = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            self._send(400, {"error": {"code": "invalid_content_type", "message": "Content-Type deve ser application/json."}}, allowed_origin=allowed)
            return
        payload = _read_json(self)
        if payload is None:
            self._send(400, {"error": {"code": "invalid_payload", "message": "Envie um JSON válido de até 16 KiB."}}, allowed_origin=allowed)
            return
        message = payload.get("message")
        if not isinstance(message, str) or not message.strip() or len(message) > 4000:
            self._send(400, {"error": {"code": "invalid_payload", "message": "message deve ser um texto de 1 a 4000 caracteres."}}, allowed_origin=allowed)
            return
        history = payload.get("history", [])
        if not isinstance(history, list):
            self._send(400, {"error": {"code": "invalid_payload", "message": "history deve ser uma lista."}}, allowed_origin=allowed)
            return
        try:
            result = _service().chat(message, payload.get("conversation_id"), history)
        except Exception:
            self._send(500, {"error": {"code": "internal_error", "message": "Não foi possível concluir a consulta."}}, allowed_origin=allowed)
            return
        self._send(200, result, allowed_origin=allowed)
