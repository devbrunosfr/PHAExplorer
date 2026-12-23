"""Vercel Function: GET /api/assistant/health.

Expõe o estado público e minimizado do assistente (base carregada, modelo
configurado) sem sondar o Ollama, sem revelar URL, modelo, chaves ou contagens.
Aplica a mesma verificação de origem da função de chat.
"""
from __future__ import annotations

import importlib.util
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Mapping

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

_SERVICE = None


def _service():
    global _SERVICE
    if _SERVICE is None:
        import os

        _SERVICE = _ASSISTANT.AssistantService(root=PROJECT_ROOT, config={
            "OLLAMA_BASE_URL": os.getenv("OLLAMA_BASE_URL", "https://ollama.com"),
            "OLLAMA_MODEL": os.getenv("OLLAMA_MODEL", ""),
            "OLLAMA_API_KEY": os.getenv("OLLAMA_API_KEY", ""),
            "OLLAMA_TIMEOUT_SECONDS": float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "30")),
        })
    return _SERVICE


def origin_status(headers: Mapping[str, str]) -> tuple[str | None, int | None]:
    origin = headers.get("Origin")
    allowed = _GUARD.resolve_allowed_origin(origin, headers, _GUARD.configured_origins())
    if origin and not allowed:
        return None, 403
    return allowed, None


class handler(BaseHTTPRequestHandler):
    """Vercel's supported BaseHTTPRequestHandler entry point."""

    def log_message(self, _format: str, *_args: object) -> None:
        return

    def _send(self, status: int, payload: dict, *, allowed_origin: str | None = None) -> None:
        import json

        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        if allowed_origin:
            self.send_header("Access-Control-Allow-Origin", allowed_origin)
            self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:  # noqa: N802
        allowed, blocked = origin_status(self.headers)
        if blocked:
            self._send(blocked, {"error": {"code": "origin_forbidden", "message": "Origin is not allowed."}})
            return
        self.send_response(204)
        if allowed:
            self.send_header("Access-Control-Allow-Origin", allowed)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        allowed, blocked = origin_status(self.headers)
        if blocked:
            self._send(blocked, {"error": {"code": "origin_forbidden", "message": "Origin is not allowed."}})
            return
        self._send(200, _service().health(), allowed_origin=allowed)

    def do_POST(self) -> None:  # noqa: N802
        self._send(405, {"error": {"code": "method_not_allowed", "message": "Method not allowed."}})
