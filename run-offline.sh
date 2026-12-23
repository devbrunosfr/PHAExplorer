#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PORT="${PORT:-3000}"
if command -v python3 >/dev/null 2>&1; then
  PYTHON=python3
elif command -v python >/dev/null 2>&1; then
  PYTHON=python
else
  echo "Erro: Python 3 não encontrado. Instale Python 3 e execute novamente." >&2
  exit 1
fi
if [ ! -f "$ROOT/dist/index.html" ]; then
  echo "Erro: build dist/index.html não encontrado neste pacote." >&2
  exit 1
fi
echo "PHA & Explorer offline disponível em: http://localhost:${PORT}"
echo "Pressione Ctrl+C para encerrar."
exec "$PYTHON" -m http.server "$PORT" --bind 127.0.0.1 --directory "$ROOT/dist"
