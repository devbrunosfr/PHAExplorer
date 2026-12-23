#!/usr/bin/env python3
"""Verifica a API ML publicada na Vercel e o build servido online.

Uso:
    python3 scripts/verify_online_ml.py
    python3 scripts/verify_online_ml.py --json docs/validation/ml-online-verification.json \\
        --txt docs/validation/ml-online-verification.txt

Faz somente requisições HTTP de leitura/validação para o site informado. Não
depende de Flask, scikit-learn ou das funções locais; portanto pode ser
executado de qualquer máquina com Python 3.10+.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FEATURE_ORDER = ["e", "a", "i", "om", "w", "ma", "q", "per"]
DEFAULT_BASE_URL = "https://pha-explorer.vercel.app"
ASSET_PATTERN = re.compile(r"assets/index-[A-Za-z0-9_-]+\.js")


def _call(
    base: str,
    path: str,
    method: str = "GET",
    payload: object | None = None,
    headers: dict[str, str] | None = None,
    raw: bytes | None = None,
) -> tuple[int, object, bytes]:
    if raw is not None:
        data = raw
    elif payload is not None:
        data = json.dumps(payload).encode("utf-8")
    else:
        data = None
    request_headers = dict(headers or {})
    if payload is not None:
        request_headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(base + path, data=data, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read()


def _header(headers: object, name: str) -> str | None:
    for key, value in headers.items():  # type: ignore[union-attr]
        if key.lower() == name.lower():
            return value
    return None


def _json(raw: bytes) -> dict | None:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def build_report(base: str, commit: str | None) -> dict:
    results: list[dict] = []

    status, headers, raw = _call(base, "/api/ml/health")
    body = _json(raw)
    expected_health = {
        "status": "ok",
        "model_loaded": True,
        "available": True,
        "model_available": True,
        "model_version": "sbdb-reconstructed-v1",
    }
    results.append({
        "case": "GET /api/ml/health",
        "status": status,
        "content_type": _header(headers, "content-type"),
        "cache_control": _header(headers, "cache-control"),
        "body": body,
        "ok": status == 200 and body == expected_health,
    })

    status, headers, _raw = _call(base, "/api/ml/health", headers={"Origin": base})
    results.append({
        "case": "GET /api/ml/health CORS same-origin",
        "status": status,
        "access_control_allow_origin": _header(headers, "access-control-allow-origin"),
        "ok": status == 200 and _header(headers, "access-control-allow-origin") == base,
    })

    status, headers, _raw = _call(base, "/api/ml/health", headers={"Origin": "https://evil.example"})
    results.append({
        "case": "GET /api/ml/health origem não autorizada",
        "status": status,
        "access_control_allow_origin": _header(headers, "access-control-allow-origin"),
        "ok": _header(headers, "access-control-allow-origin") is None,
    })

    snapshot = json.loads((ROOT / "public/data/asteroids.snapshot.json").read_text(encoding="utf-8"))
    first_orbit = snapshot["objects"][0]["orbit"]
    features = {key: float(first_orbit[key]) for key in FEATURE_ORDER}

    status, headers, raw = _call(
        base, "/api/ml/predict", "POST", {"features": features}, {"Origin": base}
    )
    body = _json(raw)
    results.append({
        "case": "POST /api/ml/predict válido (1566 Icarus)",
        "status": status,
        "access_control_allow_origin": _header(headers, "access-control-allow-origin"),
        "request_id_matches_header": bool(body and _header(headers, "x-request-id") == body.get("request_id")),
        "body": body,
        "ok": bool(
            status == 200
            and body
            and body["prediction"] in (0, 1)
            and body["label"] == body["prediction"]
            and 0.0 <= body["score"] <= 1.0
            and body["threshold"] == 0.5
            and body["model_version"] == "sbdb-reconstructed-v1"
            and body["model_name"] == "HistGradientBoostingClassifier reconstructed from NASA/JPL SBDB"
            and body["is_official_label"] is False
            and body["scope"] == "classification_of_official_pha_label"
            and body["features_used"] == FEATURE_ORDER
            and str(body["inference_timestamp"]).endswith("Z")
            and _header(headers, "x-request-id") == body.get("request_id")
            and _header(headers, "access-control-allow-origin") == base
        ),
    })

    status, headers, raw = _call(
        base, "/api/ml/predict", "POST", {"features": features}, {"Origin": "https://evil.example"}
    )
    body = _json(raw)
    results.append({
        "case": "POST /api/ml/predict origem não autorizada",
        "status": status,
        "access_control_allow_origin": _header(headers, "access-control-allow-origin"),
        "error_code": (body or {}).get("error", {}).get("code"),
        "ok": bool(
            status == 403
            and (body or {}).get("error", {}).get("code") == "origin_forbidden"
            and _header(headers, "access-control-allow-origin") is None
        ),
    })

    invalid_cases = [
        ("chave extra", {"features": features, "x": 1}, "application/json", 400, "invalid_payload"),
        ("booleano em feature", {"features": {**features, "e": True}}, "application/json", 400, "invalid_payload"),
        ("q divergente", {"features": {**features, "q": 0.8}}, "application/json", 400, "invalid_payload"),
    ]
    for label, payload, content_type, expected_status, expected_code in invalid_cases:
        status, _headers, raw = _call(
            base, "/api/ml/predict", "POST", payload, {"Content-Type": content_type, "Origin": base}
        )
        body = _json(raw)
        results.append({
            "case": f"POST /api/ml/predict {label}",
            "status": status,
            "error_code": (body or {}).get("error", {}).get("code"),
            "fields": (body or {}).get("error", {}).get("fields"),
            "ok": status == expected_status and (body or {}).get("error", {}).get("code") == expected_code,
        })

    status, _headers, raw = _call(
        base,
        "/api/ml/predict",
        "POST",
        raw=b'{"features":{"e":NaN}}',
        headers={"Content-Type": "application/json", "Origin": base},
    )
    body = _json(raw)
    results.append({
        "case": "POST /api/ml/predict JSON com NaN",
        "status": status,
        "error_code": (body or {}).get("error", {}).get("code"),
        "ok": status == 400 and (body or {}).get("error", {}).get("code") == "invalid_json",
    })

    status, _headers, raw = _call(
        base, "/api/ml/predict", "POST", raw=b"{}", headers={"Content-Type": "text/plain", "Origin": base}
    )
    body = _json(raw)
    results.append({
        "case": "POST /api/ml/predict Content-Type inválido",
        "status": status,
        "error_code": (body or {}).get("error", {}).get("code"),
        "ok": status == 400 and (body or {}).get("error", {}).get("code") == "invalid_content_type",
    })

    status, headers, _raw = _call(
        base,
        "/api/ml/predict",
        "OPTIONS",
        headers={"Origin": base, "Access-Control-Request-Method": "POST"},
    )
    results.append({
        "case": "OPTIONS /api/ml/predict preflight same-origin",
        "status": status,
        "access_control_allow_origin": _header(headers, "access-control-allow-origin"),
        "access_control_allow_methods": _header(headers, "access-control-allow-methods"),
        "ok": status == 204 and _header(headers, "access-control-allow-origin") == base,
    })

    status, _headers, raw = _call(base, "/api/ml/predict")
    body = _json(raw)
    results.append({
        "case": "GET /api/ml/predict método não permitido",
        "status": status,
        "error_code": (body or {}).get("error", {}).get("code"),
        "ok": status == 405 and (body or {}).get("error", {}).get("code") == "method_not_allowed",
    })

    status, _headers, raw = _call(base, "/")
    html = raw.decode("utf-8", errors="replace")
    asset_match = ASSET_PATTERN.search(html)
    bundle: dict = {}
    if asset_match:
        asset = asset_match.group(0)
        status_js, _headers_js, raw_js = _call(base, "/" + asset)
        script = raw_js.decode("utf-8", errors="replace")
        bundle = {
            "asset": asset,
            "status": status_js,
            "bytes": len(raw_js),
            "sha256": hashlib.sha256(raw_js).hexdigest(),
            "contains_same_origin_ml_url": 'VITE_ML_API_URL:"/api/ml"' in script,
            "contains_demo_catalog": "Demonstração separada" in script or "asteroidData" in script,
        }
    results.append({
        "case": "GET / build publicado",
        "status": status,
        "index_bytes": len(raw),
        "index_has_demo_option": "Demonstração separada" in html or 'value="demo"' in html,
        "index_has_real_catalog_32": "PHA oficiais" in html,
        "bundle": bundle,
        "ok": bool(
            status == 200
            and not ("Demonstração separada" in html or 'value="demo"' in html)
            and "PHA oficiais" in html
            and bundle
            and bundle.get("status") == 200
            and bundle.get("contains_same_origin_ml_url")
            and not bundle.get("contains_demo_catalog")
        ),
    })

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "site": base,
        "commit": commit,
        "results": results,
        "all_ok": all(item["ok"] for item in results),
    }


def _text_report(report: dict) -> str:
    lines = [
        f"Site: {report['site']}",
        f"Commit: {report.get('commit') or 'não informado'}",
        f"Verificado em: {report['generated_at']}",
        "",
    ]
    for item in report["results"]:
        lines.append(f"[{'OK' if item['ok'] else 'FALHA'}] {item['case']} -> HTTP {item['status']}")
        if item.get("body"):
            lines.append("    " + json.dumps(item["body"], ensure_ascii=False, separators=(",", ":")))
        if item.get("bundle"):
            lines.append("    bundle: " + json.dumps(item["bundle"], ensure_ascii=False, separators=(",", ":")))
    lines += ["", f"all_ok: {report['all_ok']}"]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--commit", default="")
    parser.add_argument("--json", type=Path, help="grava o relatório JSON neste caminho")
    parser.add_argument("--txt", type=Path, help="grava o relatório textual neste caminho")
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    report = build_report(base, args.commit or None)
    text = _text_report(report)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="")
    if args.txt:
        args.txt.parent.mkdir(parents=True, exist_ok=True)
        args.txt.write_text(text, encoding="utf-8", newline="")
    print(text, end="")
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
