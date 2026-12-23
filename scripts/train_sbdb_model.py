#!/usr/bin/env python3
"""Treina um classificador PHA com dados rotulados da NASA/JPL SBDB.

Este modelo é uma reconstrução reproduzível a partir da fonte oficial SBDB e constitui o classificador desta entrega.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import accuracy_score, classification_report, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parents[1]
ENDPOINT = "https://ssd-api.jpl.nasa.gov/sbdb_query.api"
FEATURES = ["e", "a", "i", "om", "w", "ma", "q", "per"]
FIELDS = ["spkid", "kind", "neo", "pha", "epoch", *FEATURES]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fetch(url: str) -> tuple[bytes, dict]:
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "PHAExplorer/2.0 educational model rebuild"})
            with urllib.request.urlopen(req, timeout=60) as response:
                raw = response.read(12 * 1024 * 1024)
            return raw, json.loads(raw)
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
            if attempt == 3:
                raise
            delay = min(2 ** attempt, 15)
            print(f"retry após {type(exc).__name__}: {delay}s", flush=True)
            time.sleep(delay)
    raise RuntimeError("fetch failed")


def collect(out: Path, page_size: int) -> tuple[list[dict], dict]:
    out.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat()
    first_params = {"fields": ",".join(FIELDS), "sb-group": "neo", "sort": "spkid", "full-prec": "true", "limit": 1}
    first_url = ENDPOINT + "?" + urllib.parse.urlencode(first_params)
    _, first = fetch(first_url)
    if first.get("fields") != FIELDS or first.get("signature", {}).get("version") != "1.0":
        raise RuntimeError("contrato SBDB inesperado")
    total = int(first["count"])
    pages: list[dict] = []
    rows: list[dict] = []
    for offset in range(0, total, page_size):
        params = {"fields": ",".join(FIELDS), "sb-group": "neo", "sort": "spkid", "full-prec": "true", "limit": page_size, "limit-from": offset}
        url = ENDPOINT + "?" + urllib.parse.urlencode(params)
        raw, payload = fetch(url)
        if payload.get("fields") != FIELDS:
            raise RuntimeError("campos SBDB alterados")
        path = out / f"sbdb-neo-{offset:05d}.json"
        path.write_bytes(raw)
        pages.append({"file": path.name, "url": url, "retrievedAt": datetime.now(timezone.utc).isoformat(), "sha256": sha256_bytes(raw), "received": len(payload.get("data", []))})
        for values in payload.get("data", []):
            if len(values) == len(FIELDS):
                rows.append(dict(zip(FIELDS, values)))
        print(f"SBDB: {offset + len(payload.get('data', []))}/{total}", flush=True)
        if offset + len(payload.get("data", [])) < total:
            time.sleep(1)
    manifest = {"source": "NASA/JPL SBDB Query API", "endpoint": ENDPOINT, "query": first_params, "count": total, "startedAt": started, "finishedAt": datetime.now(timezone.utc).isoformat(), "pages": pages, "fields": FIELDS}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return rows, manifest


def finite(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def prepare(rows: list[dict]) -> tuple[np.ndarray, np.ndarray, dict]:
    prepared: list[list[float]] = []
    labels: list[int] = []
    dropped = 0
    unlabeled = 0
    for row in rows:
        if row.get("kind") not in {"an", "au"} or row.get("neo") != "Y" or row.get("pha") not in {"Y", "N"}:
            if row.get("pha") not in {"Y", "N"}:
                unlabeled += 1
            dropped += 1
            continue
        values = [finite(row.get(field)) for field in FEATURES]
        if any(value is None for value in values):
            dropped += 1
            continue
        e, a, i, om, w, ma, q, per = values
        if not (0 <= e < 1 and 0 < a <= 100 and 0 <= i <= 180 and all(0 <= value <= 360 for value in (om, w, ma)) and q > 0 and 0 < per <= 1e7):
            dropped += 1
            continue
        prepared.append([float(value) for value in values])
        labels.append(1 if row["pha"] == "Y" else 0)
    return np.asarray(prepared, dtype=np.float64), np.asarray(labels, dtype=np.int8), {"dropped": dropped, "unlabeled": unlabeled}


def train(x: np.ndarray, y: np.ndarray, out: Path, manifest: dict) -> dict:
    x_train, x_test, y_train, y_test = train_test_split(x, y, test_size=0.2, random_state=42, stratify=y)
    model = HistGradientBoostingClassifier(max_iter=250, learning_rate=0.08, max_leaf_nodes=31, l2_regularization=0.2, random_state=42)
    model.fit(x_train, y_train)
    predictions = model.predict(x_test)
    probabilities = model.predict_proba(x_test)[:, 1]
    metrics = {
        "test_size": int(len(y_test)), "train_size": int(len(y_train)),
        "accuracy": float(accuracy_score(y_test, predictions)),
        "precision_pha": float(precision_score(y_test, predictions, zero_division=0)),
        "recall_pha": float(recall_score(y_test, predictions, zero_division=0)),
        "f1_pha": float(f1_score(y_test, predictions, zero_division=0)),
        "roc_auc": float(roc_auc_score(y_test, probabilities)),
        "classification_report": classification_report(y_test, predictions, target_names=["não PHA", "PHA"], output_dict=True, zero_division=0),
    }
    out.mkdir(parents=True, exist_ok=True)
    model_path = out / "pha-sbdb-reconstructed-v1.joblib"
    metadata_path = out / "pha-sbdb-reconstructed-v1.metadata.json"
    joblib.dump(model, model_path, compress=3)
    model_hash = sha256_bytes(model_path.read_bytes())
    metadata = {
        "sha256": model_hash, "sklearn_version": __import__("sklearn").__version__, "feature_order": FEATURES,
        "model_version": "sbdb-reconstructed-v1", "model_name": "HistGradientBoostingClassifier reconstructed from NASA/JPL SBDB",
        "scope": "classification_of_official_pha_label", "threshold": None,
        "provenance": {"source": "NASA/JPL SBDB Query API", "source_manifest": manifest, "label_field": "pha", "selection": "kind in {an,au}, neo=Y, pha in {Y,N}, finite supported orbital features", "split": "stratified random_state=42, test_size=0.20", "warning": "This is a project-trained model for educational PHA-label classification."},
        "dataset": {"rows": int(len(x)), "pha": int(y.sum()), "non_pha": int((y == 0).sum())}, "metrics": metrics,
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }
    metadata_bytes = (json.dumps(metadata, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
    metadata_path.write_bytes(metadata_bytes)
    (out / "pha-sbdb-reconstructed-v1.sha256").write_text(f"{model_hash}  {model_path.name}\n", encoding="utf-8")
    (out / "pha-sbdb-reconstructed-v1.metadata.sha256").write_text(f"{sha256_bytes(metadata_bytes)}  {metadata_path.name}\n", encoding="utf-8")
    return {"model_path": str(model_path), "metadata_path": str(metadata_path), "model_sha256": model_hash, "metadata_sha256": sha256_bytes(metadata_bytes), "metrics": metrics, "dataset": metadata["dataset"]}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh", action="store_true", help="baixar novamente as páginas SBDB")
    parser.add_argument("--page-size", type=int, default=1000)
    args = parser.parse_args()
    raw_dir = ROOT / "data" / "ml_training" / "raw"
    manifest_path = raw_dir / "manifest.json"
    if args.refresh or not manifest_path.exists():
        rows, manifest = collect(raw_dir, args.page_size)
        (raw_dir / "rows.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    else:
        rows = json.loads((raw_dir / "rows.json").read_text(encoding="utf-8"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    x, y, prep = prepare(rows)
    result = train(x, y, ROOT / "backend" / "models", manifest)
    result["prepared"] = prep
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
