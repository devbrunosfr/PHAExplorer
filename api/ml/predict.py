"""Vercel Function: POST /api/ml/predict para o classificador PHA."""
from __future__ import annotations

import importlib.util
import sys
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

_RUNTIME_SPEC = importlib.util.spec_from_file_location(
    "pha_explorer_ml_serverless_runtime", PROJECT_ROOT / "backend" / "ml_serverless_runtime.py"
)
if _RUNTIME_SPEC is None or _RUNTIME_SPEC.loader is None:
    raise RuntimeError("Não foi possível carregar o runtime ML sem dependências.")
_RUNTIME = importlib.util.module_from_spec(_RUNTIME_SPEC)
_RUNTIME_SPEC.loader.exec_module(_RUNTIME)


class handler(BaseHTTPRequestHandler):
    """Entrypoint suportado pela Vercel (BaseHTTPRequestHandler)."""

    def log_message(self, _format: str, *_args: object) -> None:
        return

    def _allowed_origin(self) -> str | None:
        return _RUNTIME.resolve_allowed_origin(
            self.headers.get("Origin"), self.headers, _RUNTIME._configured_origins()
        )

    def do_OPTIONS(self) -> None:  # noqa: N802
        request_id = _RUNTIME.new_request_id()
        origin = self.headers.get("Origin")
        allowed = self._allowed_origin()
        if origin and not allowed:
            _RUNTIME.send_json(
                self,
                403,
                _RUNTIME.error_payload("origin_forbidden", "Origin is not allowed.", request_id),
                request_id=request_id,
            )
            return
        _RUNTIME.send_preflight(self, allowed_origin=allowed, request_id=request_id)

    def do_GET(self) -> None:  # noqa: N802
        request_id = _RUNTIME.new_request_id()
        _RUNTIME.send_json(
            self,
            405,
            _RUNTIME.error_payload("method_not_allowed", "Method not allowed.", request_id),
            request_id=request_id,
            allowed_origin=self._allowed_origin(),
        )

    def do_POST(self) -> None:  # noqa: N802
        request_id = _RUNTIME.new_request_id()
        origin = self.headers.get("Origin")
        allowed = self._allowed_origin()
        if origin and not allowed:
            _RUNTIME.send_json(
                self,
                403,
                _RUNTIME.error_payload("origin_forbidden", "Origin is not allowed.", request_id),
                request_id=request_id,
            )
            return

        started = time.monotonic()
        status = 500
        unexpected = False
        extra_headers: dict[str, str] = {}
        try:
            status, payload, extra_headers, unexpected = _RUNTIME.process_predict(
                self.headers, self.rfile.read, request_id
            )
        except Exception:
            unexpected = True
            status = 500
            payload = _RUNTIME.error_payload("internal_error", "An unexpected server error occurred.", request_id)
        _RUNTIME.log_prediction(request_id, status, started, error_unexpected=unexpected)
        _RUNTIME.send_json(
            self,
            status,
            payload,
            request_id=request_id,
            allowed_origin=allowed,
            extra_headers=extra_headers,
        )
