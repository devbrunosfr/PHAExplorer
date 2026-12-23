#!/usr/bin/env python3
"""Verifica o runtime ML sem Flask: hash, validação, predições e contrato HTTP."""
from __future__ import annotations

import importlib.util
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RUNTIME_PATH = ROOT / "backend" / "ml_serverless_runtime.py"
_spec = importlib.util.spec_from_file_location("pha_explorer_ml_serverless_runtime", RUNTIME_PATH)
if _spec is None or _spec.loader is None:
    raise SystemExit("Não foi possível carregar o runtime ML.")
runtime_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runtime_module)


def _request(payload=None, *, raw=None, content_type="application/json", client="127.0.0.1"):
    body = raw if raw is not None else json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": content_type,
        "Content-Length": str(len(body)),
        "x-real-ip": client,
    }
    return runtime_module.process_predict(headers, lambda length: body[:length], runtime_module.new_request_id())


def main() -> int:
    runtime = runtime_module.load_model_runtime()
    print(f"Modelo: {runtime.model_version} · {runtime.model_name} · threshold={runtime.threshold}")
    health = runtime_module.health_payload()
    assert health == {
        "status": "ok",
        "model_loaded": True,
        "available": True,
        "model_available": True,
        "model_version": "sbdb-reconstructed-v1",
    }, health
    print("Health: OK")

    snapshot = json.loads((ROOT / "public/data/asteroids.snapshot.json").read_text(encoding="utf-8"))
    objects = snapshot["objects"]
    assert len(objects) == 32
    order = list(runtime_module.FEATURE_ORDER)

    try:
        import joblib
        import numpy as np
        model = joblib.load(ROOT / "backend/models/pha-sbdb-reconstructed-v1.joblib")
    except Exception as error:  # ambiente sem sklearn/joblib: ainda valida o runtime puro
        print(f"Referência scikit-learn indisponível ({type(error).__name__}); comparação binária omitida.")
        model = None

    predictions = 0
    max_diff = 0.0
    mismatches = 0
    for obj in objects:
        features = {key: float(obj["orbit"][key]) for key in order}
        normalized = runtime_module.validate_payload({"features": features})
        label, score = runtime.predict(normalized)
        assert label in (0, 1) and 0.0 <= score <= 1.0
        predictions += 1
        if model is not None:
            matrix = np.asarray([[features[key] for key in order]], dtype=float)
            reference_label = int(model.predict(matrix)[0])
            reference_score = float(model.predict_proba(matrix)[0, reference_label])
            mismatches += int(label != reference_label)
            max_diff = max(max_diff, abs(score - reference_score))

    random_mismatches = 0
    if model is not None:
        rng = random.Random(20261223)
        for _ in range(5_000):
            e = rng.uniform(0.0, 0.995)
            a = rng.uniform(0.2, 8.0)
            features = {
                "e": e,
                "a": a,
                "i": rng.uniform(0.0, 180.0),
                "om": rng.uniform(0.0, 360.0),
                "w": rng.uniform(0.0, 360.0),
                "ma": rng.uniform(0.0, 360.0),
                "q": a * (1.0 - e),
                "per": 365.2568983 * (a ** 1.5),
            }
            normalized = runtime_module.validate_payload({"features": features})
            label, score = runtime.predict(normalized)
            matrix = np.asarray([[features[key] for key in order]], dtype=float)
            reference_label = int(model.predict(matrix)[0])
            reference_score = float(model.predict_proba(matrix)[0, reference_label])
            random_mismatches += int(label != reference_label)
            max_diff = max(max_diff, abs(score - reference_score))
        assert mismatches == 0 and random_mismatches == 0, (mismatches, random_mismatches)
        assert max_diff < 1e-12, max_diff

    first = objects[0]["orbit"]
    valid_features = {key: float(first[key]) for key in order}
    status, body, _, unexpected = _request({"features": valid_features})
    assert status == 200 and not unexpected
    assert body["prediction"] == body["label"] and body["is_official_label"] is False
    assert body["scope"] == "classification_of_official_pha_label"
    assert body["features_used"] == order
    assert body["threshold"] == 0.5
    assert body["model_version"] == "sbdb-reconstructed-v1"
    assert body["inference_timestamp"].endswith("Z")
    assert body["request_id"]
    print(f"Snapshot: {predictions} objetos · mismatches={mismatches} · max_diff={max_diff:.3g}")
    print(f"Predição de exemplo: {body['prediction']} · score={body['score']:.6f}")

    invalid_cases = [
        ("json inválido", _request(raw=b"{"), 400, "invalid_json"),
        ("NaN rejeitado", _request(raw=b'{"features":{"e":NaN}}'), 400, "invalid_json"),
        ("Content-Type inválido", _request({}, content_type="text/plain"), 400, "invalid_content_type"),
        ("chave extra", _request({"features": valid_features, "x": 1}), 400, "invalid_payload"),
        ("booleano rejeitado", _request({"features": {**valid_features, "e": True}}), 400, "invalid_payload"),
        ("relação q divergente", _request({"features": {**valid_features, "q": 0.8}}), 400, "invalid_payload"),
    ]
    for name, (status, payload, _, _unexpected), expected_status, expected_code in invalid_cases:
        assert status == expected_status, (name, status)
        assert payload["error"]["code"] == expected_code, (name, payload)
        print(f"Validação: {name} → {status} {expected_code}")

    raw_len_headers = {"Content-Type": "application/json", "Content-Length": str(16 * 1024 + 1), "x-real-ip": "127.0.0.1"}
    status, payload, _, _ = runtime_module.process_predict(raw_len_headers, lambda _n: b"", runtime_module.new_request_id())
    assert status == 413 and payload["error"]["code"] == "payload_too_large"
    print("Validação: corpo > 16 KiB → 413 payload_too_large")

    configured = frozenset({"http://localhost:3000"})
    vercel_headers = {"host": "pha-explorer.vercel.app", "x-forwarded-proto": "https"}
    assert runtime_module.resolve_allowed_origin("https://pha-explorer.vercel.app", vercel_headers, configured) == "https://pha-explorer.vercel.app"
    assert runtime_module.resolve_allowed_origin("https://evil.example", vercel_headers, configured) is None
    assert runtime_module.resolve_allowed_origin("http://localhost:3000", vercel_headers, configured) == "http://localhost:3000"
    print("CORS: same-origin Vercel permitido; origem externa não listada negada")
    print("OK: runtime ML serverless verificado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
