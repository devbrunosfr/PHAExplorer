"""Vercel Function para o assistente PHA & Explorer.

A chave da Ollama Cloud é lida somente do ambiente do servidor.
O frontend chama esta função pelo mesmo domínio em /api/assistant/chat.
"""
from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import importlib.util  # noqa: E402

_ASSISTANT_MODULE = importlib.util.spec_from_file_location(
    "pha_explorer_assistant_service", PROJECT_ROOT / "backend" / "assistant_service.py"
)
if _ASSISTANT_MODULE is None or _ASSISTANT_MODULE.loader is None:
    raise RuntimeError("Não foi possível carregar o serviço do assistente.")
_ASSISTANT = importlib.util.module_from_spec(_ASSISTANT_MODULE)
_ASSISTANT_MODULE.loader.exec_module(_ASSISTANT)
AssistantService = _ASSISTANT.AssistantService

_SERVICE: AssistantService | None = None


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


def _json_bytes(value: dict[str, Any]) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def _read_json(handler: BaseHTTPRequestHandler) -> dict[str, Any] | None:
    try:
        length = int(handler.headers.get("Content-Length", "0"))
    except ValueError:
        return None
    if length <= 0 or length > 16 * 1024:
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

    def _send(self, status: int, payload: dict[str, Any]) -> None:
        body = _json_bytes(payload)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        self._send(200, _service().health())

    def do_POST(self) -> None:  # noqa: N802
        payload = _read_json(self)
        if payload is None:
            self._send(400, {"error": {"code": "invalid_payload", "message": "Envie um JSON válido de até 16 KiB."}})
            return
        message = payload.get("message")
        if not isinstance(message, str) or not message.strip() or len(message) > 4000:
            self._send(400, {"error": {"code": "invalid_payload", "message": "message deve ser um texto de 1 a 4000 caracteres."}})
            return
        history = payload.get("history", [])
        if not isinstance(history, list):
            self._send(400, {"error": {"code": "invalid_payload", "message": "history deve ser uma lista."}})
            return
        try:
            result = _service().chat(message, payload.get("conversation_id"), history)
        except Exception:
            self._send(500, {"error": {"code": "internal_error", "message": "Não foi possível concluir a consulta."}})
            return
        self._send(200, result)
