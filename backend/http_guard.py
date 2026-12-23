"""Guarda HTTP sem dependências externas para funções serverless do projeto.

Centraliza comparação de origem (allowlist explícita + mesma origem),
limite de requisições por IP e leitura de configuração por ambiente. É usada
pela função Vercel `api/assistant/chat.py`; o servidor Flask mantém a sua
própria implementação equivalente em `backend/app.py`.
"""
from __future__ import annotations

import math
import os
import threading
import time
from collections import OrderedDict, deque
from typing import Mapping
from urllib.parse import urlsplit

MAX_REQUEST_BYTES = 16 * 1024
DEFAULT_ALLOWED_ORIGINS = ("http://localhost:3000",)


def env_int(name: str, default: int, environ: Mapping[str, str] | None = None) -> int:
    raw = (environ or os.environ).get(name)
    try:
        value = default if raw in (None, "") else int(raw)
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def env_float(name: str, default: float, environ: Mapping[str, str] | None = None) -> float:
    raw = (environ or os.environ).get(name)
    try:
        value = default if raw in (None, "") else float(raw)
    except (TypeError, ValueError):
        return default
    return value if math.isfinite(value) and value > 0 else default


def configured_origins(environ: Mapping[str, str] | None = None) -> frozenset[str]:
    """Origens explícitas válidas; curingas e entradas com caminho são descartados."""
    raw = (environ or os.environ).get("ALLOWED_ORIGINS")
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


def _server_host_port(headers: Mapping[str, str]) -> tuple[str, int, str] | None:
    headers = {str(key).lower(): value for key, value in headers.items()}
    scheme = (headers.get("x-forwarded-proto") or "https").split(",")[0].strip().lower()
    if scheme not in ("http", "https"):
        return None
    host_header = (headers.get("x-forwarded-host") or headers.get("host") or "").split(",")[0].strip().lower()
    if not host_header:
        return None
    default_port = 443 if scheme == "https" else 80
    if host_header.startswith("["):
        closing = host_header.find("]")
        if closing == -1:
            return None
        host = host_header[1:closing]
        remainder = host_header[closing + 1:]
        port_text = remainder[1:] if remainder.startswith(":") else ""
    else:
        host, separator, port_text = host_header.partition(":")
        if not separator:
            port_text = ""
    try:
        port = int(port_text) if port_text else default_port
    except ValueError:
        return None
    return host, port, scheme


def resolve_allowed_origin(
    origin: object,
    headers: Mapping[str, str],
    configured: frozenset[str] | None = None,
) -> str | None:
    """Retorna a origem exata permitida (allowlist ou same-origin) ou None."""
    if not isinstance(origin, str) or not origin:
        return None
    configured = configured_origins() if configured is None else configured
    if origin in configured:
        return origin
    try:
        candidate = urlsplit(origin)
        if candidate.username is not None or candidate.password is not None:
            return None
        if candidate.path or candidate.query or candidate.fragment or not candidate.hostname:
            return None
        server = _server_host_port(headers)
        if server is None:
            return None
        server_host, server_port, server_scheme = server
        if candidate.scheme.lower() not in ("http", "https") or candidate.scheme.lower() != server_scheme:
            return None
        default_port = 443 if server_scheme == "https" else 80
        candidate_port = candidate.port or default_port
        if candidate.hostname.lower() == server_host and candidate_port == server_port:
            return origin
    except (ValueError, TypeError):
        return None
    return None


def client_ip(headers: Mapping[str, str]) -> str:
    headers = {str(key).lower(): value for key, value in headers.items()}
    real_ip = (headers.get("x-real-ip") or "").strip()
    if real_ip:
        return real_ip
    forwarded = (headers.get("x-forwarded-for") or "").split(",")[0].strip()
    return forwarded or "unknown"


class SlidingWindowRateLimiter:
    """Janela deslizante por IP, com memória limitada.

    Em funções serverless cada instância tem memória própria; para um limite
    compartilhado entre instâncias, o firewall/WAF da plataforma deve ser
    configurado. Este limite por instância já barra rajadas no mesmo processo.
    """

    def __init__(self, limit: int, window_seconds: float, max_tracked_ips: int) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self.max_tracked_ips = max_tracked_ips
        self._lock = threading.Lock()
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()

    def is_limited(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            hits = self._hits.get(key)
            if hits is None:
                hits = deque()
                self._hits[key] = hits
            else:
                while hits and hits[0] <= cutoff:
                    hits.popleft()
                self._hits.move_to_end(key)
            if len(hits) >= self.limit:
                return True
            hits.append(now)
            while len(self._hits) > self.max_tracked_ips:
                self._hits.popitem(last=False)
            return False
