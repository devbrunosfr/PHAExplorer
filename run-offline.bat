@echo off
setlocal
set "ROOT=%~dp0"
if not defined PORT set "PORT=3000"
if not exist "%ROOT%dist\index.html" (
  echo Erro: build dist\index.html nao encontrado neste pacote.
  exit /b 1
)
powershell -NoProfile -Command "if ('%PORT%' -notmatch '^[0-9]+$') { exit 1 }; $n=0; if (-not [int]::TryParse('%PORT%', [ref]$n) -or $n -lt 1 -or $n -gt 65535) { exit 1 }"
if errorlevel 1 (
  echo Erro: PORT invalido. Use um numero entre 1 e 65535.
  exit /b 1
)
where python >nul 2>nul
if errorlevel 1 (
  echo Erro: Python 3 nao encontrado. Instale Python 3 e execute novamente.
  exit /b 1
)
echo PHA ^& Explorer offline disponivel em: http://localhost:%PORT%
echo Pressione Ctrl+C para encerrar.
python -m http.server %PORT% --bind 127.0.0.1 --directory "%ROOT%dist"
