#!/usr/bin/env python3
"""Exporta o classificador HGB verificado para inferência pura em Python.

O runtime de produção na Vercel não instala scikit-learn/numpy. Este script lê o
artefato joblib pinado, extrai as árvores e grava um JSON compacto com hash
próprio. O runtime confere esse hash antes de usar as árvores.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MODEL_PATH = ROOT / "backend" / "models" / "pha-sbdb-reconstructed-v1.joblib"
METADATA_PATH = ROOT / "backend" / "models" / "pha-sbdb-reconstructed-v1.metadata.json"
OUTPUT_PATH = ROOT / "backend" / "serverless" / "pha-sbdb-reconstructed-v1.trees.json"


def export(output_path: Path = OUTPUT_PATH) -> dict:
    import joblib
    import numpy as np

    model = joblib.load(MODEL_PATH)
    if model.__class__.__name__ != "HistGradientBoostingClassifier":
        raise SystemExit("Artefato inesperado: esperado HistGradientBoostingClassifier.")
    if hasattr(model, "n_trees_per_iteration_") and model.n_trees_per_iteration_ != 1:
        raise SystemExit("Apenas classificação binária com uma árvore por iteração é suportada.")
    classes = [int(value) for value in np.asarray(model.classes_).tolist()]
    if classes != [0, 1]:
        raise SystemExit("classes_ deve ser exatamente [0, 1].")

    trees = []
    for iteration in model._predictors:
        if len(iteration) != 1:
            raise SystemExit("Formato de árvores incompatível.")
        nodes = []
        for node in iteration[0].nodes:
            if bool(node["is_leaf"]):
                value = float(node["value"])
                if value != value or value in (float("inf"), float("-inf")):
                    raise SystemExit("Valor de folha não finito.")
                nodes.append([value])
            else:
                nodes.append([
                    int(node["feature_idx"]),
                    float(node["num_threshold"]),
                    int(node["left"]),
                    int(node["right"]),
                ])
        trees.append(nodes)

    metadata = json.loads(METADATA_PATH.read_text(encoding="utf-8"))
    artifact_sha = hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest()
    if metadata.get("sha256") != artifact_sha:
        raise SystemExit("SHA-256 do artefato diverge dos metadados.")
    exported = {
        "schema_version": 1,
        "source_artifact_sha256": artifact_sha,
        "model_version": metadata["model_version"],
        "model_name": metadata["model_name"],
        "scope": metadata["scope"],
        "threshold": metadata.get("threshold"),
        "feature_order": list(metadata["feature_order"]),
        "baseline": float(np.asarray(model._baseline_prediction).reshape(-1)[0]),
        "learning_rate": float(model.learning_rate),
        "trees": trees,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(exported, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
    output_path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    print(f"Exportado: {output_path.relative_to(ROOT)}")
    print(f"Árvores: {len(trees)} · nós: {sum(len(tree) for tree in trees)} · bytes: {len(raw)}")
    print(f"SHA-256: {digest}")
    return {"path": output_path, "sha256": digest, "trees": len(trees), "bytes": len(raw)}


if __name__ == "__main__":
    export()
