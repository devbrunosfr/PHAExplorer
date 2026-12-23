#!/usr/bin/env python3
"""Build the local SQLite knowledge base from the project's preserved NASA/JPL pages."""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import sqlite3
import unicodedata
from pathlib import Path
from typing import Any
from collect_catalog import confined_page_path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
KNOWLEDGE_JSON = ROOT / "data" / "assistant" / "project_knowledge.json"
OUTPUT = ROOT / "data" / "assistant" / "pha_explorer_knowledge.sqlite3"
EXPECTED_FIELDS = [
    "spkid", "full_name", "pdes", "kind", "neo", "pha", "epoch", "equinox",
    "e", "a", "i", "om", "w", "ma", "q", "per", "diameter", "H", "moid",
]
NUMERIC_FIELDS = ("epoch", "e", "a", "i", "om", "w", "ma", "q", "per", "diameter", "H", "moid")
PROVISIONAL_RE = re.compile(r"(?<!\w)(\d{4})\s*([A-Z])\s*([A-Z])\s*(\d*)(?!\w)", re.IGNORECASE)


def normalize(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").lower())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"[^\w]+", " ", text, flags=re.UNICODE).strip()


def finite_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool) or (isinstance(value, str) and not value.strip()):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def read_source_pages() -> tuple[list[tuple[dict[str, Any], dict[str, Any]]], dict[str, Any]]:
    collection_path = RAW_DIR / "collection.json"
    collection = json.loads(collection_path.read_text(encoding="utf-8"))
    rows: list[tuple[dict[str, Any], dict[str, Any]]] = []
    page_summaries = []
    for page in collection.get("pages", []):
        filename = str(page.get("file", ""))
        raw_path = confined_page_path(RAW_DIR, page)
        raw_bytes = raw_path.read_bytes()
        actual_hash = "sha256:" + hashlib.sha256(raw_bytes).hexdigest()
        if actual_hash != page.get("hash"):
            raise ValueError(f"Hash divergente na página {filename}")
        payload = json.loads(raw_bytes.decode("utf-8"))
        if payload.get("signature") != page.get("signature"):
            raise ValueError(f"Assinatura NASA/JPL divergente na página {filename}")
        signature = payload.get("signature") or {}
        if signature.get("source") != "NASA/JPL SBDB (Small-Body DataBase) Query API" or signature.get("version") != "1.0":
            raise ValueError(f"Assinatura NASA/JPL não reconhecida na página {filename}")
        if payload.get("fields") != EXPECTED_FIELDS:
            raise ValueError(f"Contrato de campos divergente na página {filename}")
        values = payload.get("data", [])
        if len(values) != int(page.get("receivedCount", -1)):
            raise ValueError(f"Contagem raw divergente na página {filename}")
        page_summaries.append({
            "file": filename,
            "receivedCount": len(values),
            "retrievedAt": page.get("retrievedAt"),
            "queryUrl": page.get("url"),
            "hash": actual_hash,
            "countAtQuery": page.get("countAtQuery"),
        })
        for position, raw_row in enumerate(values):
            if not isinstance(raw_row, list) or len(raw_row) != len(EXPECTED_FIELDS):
                raise ValueError(f"Formato de linha inválido em {filename}, registro {position}")
            raw = dict(zip(EXPECTED_FIELDS, raw_row))
            spkid_value = raw.get("spkid")
            if isinstance(spkid_value, bool) or not str(spkid_value or "").strip().isdigit():
                raise ValueError(f"SPK ID inválido em {filename}, registro {position}")
            obj = {key: raw.get(key) for key in EXPECTED_FIELDS}
            obj["spkid"] = str(int(str(spkid_value)))
            obj["name"] = str(raw.get("full_name") or "").strip()
            obj["designation"] = str(raw.get("pdes") or "").strip()
            obj["kind"] = str(raw.get("kind") or "").strip()
            obj["neo"] = str(raw.get("neo") or "").strip()
            obj["pha"] = str(raw.get("pha") or "").strip()
            for key in NUMERIC_FIELDS:
                obj[key] = finite_number(raw.get(key))
            obj["retrieved_at"] = page.get("retrievedAt")
            obj["query_url"] = page.get("url")
            obj["source_url"] = "https://ssd.jpl.nasa.gov/tools/sbdb_lookup.html#/?sstr=" + obj["spkid"]
            obj["raw_json"] = json.dumps(raw, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            obj["normalized_name"] = normalize(obj["name"])
            obj["normalized_designation"] = normalize(obj["designation"])
            provisional = ""
            # A provisional designation is either the query's own pdes or a code
            # enclosed in full_name (for numbered asteroids such as 1566 Icarus).
            pdes_match = PROVISIONAL_RE.search(obj["designation"])
            name_match = PROVISIONAL_RE.search(obj["name"])
            match = pdes_match or name_match
            if match:
                provisional = "".join(match.groups()[:3]) + (match.group(4) or "")
                provisional = f"{match.group(1)} {match.group(2).upper()}{match.group(3).upper()}{match.group(4)}"
            obj["provisional_designation"] = provisional
            rows.append((obj, page))
    if not rows:
        raise ValueError("Nenhum registro NASA/JPL foi encontrado nas páginas raw.")
    ids = [obj["spkid"] for obj, _ in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("Há SPK IDs repetidos nas respostas raw; base não foi gerada.")
    return rows, {"collection": collection, "pages": page_summaries}


def build() -> dict[str, Any]:
    knowledge = json.loads(KNOWLEDGE_JSON.read_text(encoding="utf-8"))
    if knowledge.get("schemaVersion") != 1 or not isinstance(knowledge.get("documents"), list):
        raise ValueError("Versão ou estrutura de project_knowledge.json inválida.")
    objects_with_pages, source_info = read_source_pages()
    collection = source_info["collection"]
    total_received = sum(item["receivedCount"] for item in source_info["pages"])
    declared_counts = {int(item.get("countAtQuery", 0)) for item in collection.get("pages", []) if item.get("countAtQuery") is not None}
    if declared_counts and (len(declared_counts) != 1 or total_received != next(iter(declared_counts))):
        raise ValueError(f"Contagem total das páginas ({total_received}) não confere com a consulta SBDB {declared_counts}.")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(".tmp")
    temporary.unlink(missing_ok=True)
    connection = sqlite3.connect(temporary)
    try:
        connection.execute("PRAGMA journal_mode=DELETE")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.executescript("""
            CREATE TABLE asteroids (
                spkid TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                normalized_name TEXT NOT NULL,
                designation TEXT NOT NULL,
                normalized_designation TEXT NOT NULL,
                provisional_designation TEXT,
                kind TEXT,
                neo TEXT,
                pha TEXT,
                epoch_jd_tdb REAL,
                equinox TEXT,
                e REAL,
                a_au REAL,
                i_deg REAL,
                om_deg REAL,
                w_deg REAL,
                ma_deg REAL,
                q_au REAL,
                period_days REAL,
                diameter_km REAL,
                absolute_magnitude_h REAL,
                moid_au REAL,
                retrieved_at TEXT NOT NULL,
                query_url TEXT NOT NULL,
                source_url TEXT NOT NULL,
                raw_json TEXT NOT NULL
            );
            CREATE INDEX asteroids_name_idx ON asteroids(normalized_name);
            CREATE INDEX asteroids_designation_idx ON asteroids(normalized_designation);
            CREATE INDEX asteroids_provisional_idx ON asteroids(provisional_designation);
            CREATE INDEX asteroids_moid_idx ON asteroids(moid_au);
            CREATE INDEX asteroids_diameter_idx ON asteroids(diameter_km);
            CREATE TABLE aliases (
                alias_id INTEGER PRIMARY KEY,
                spkid TEXT NOT NULL REFERENCES asteroids(spkid) ON DELETE CASCADE,
                alias TEXT NOT NULL,
                normalized_alias TEXT NOT NULL,
                alias_type TEXT NOT NULL
            );
            CREATE INDEX aliases_normalized_idx ON aliases(normalized_alias);
            CREATE INDEX aliases_spkid_idx ON aliases(spkid);
            CREATE TABLE knowledge (
                doc_id TEXT PRIMARY KEY,
                topic TEXT NOT NULL,
                keywords_json TEXT NOT NULL,
                content TEXT NOT NULL,
                sources_json TEXT NOT NULL
            );
            CREATE INDEX knowledge_topic_idx ON knowledge(topic);
            CREATE TABLE metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
        """)
        asteroid_insert = """INSERT INTO asteroids VALUES (
            :spkid,:name,:normalized_name,:designation,:normalized_designation,:provisional_designation,
            :kind,:neo,:pha,:epoch,:equinox,:e,:a,:i,:om,:w,:ma,:q,:per,:diameter,:H,:moid,
            :retrieved_at,:query_url,:source_url,:raw_json
        )"""
        alias_rows = []
        missing: dict[str, int] = {field: 0 for field in ("diameter", "H", "moid", *NUMERIC_FIELDS[:9])}
        for obj, _page in objects_with_pages:
            connection.execute(asteroid_insert, obj)
            candidates = [
                (obj["name"], "full_name"),
                (obj["designation"], "pdes"),
                (obj["provisional_designation"], "provisional_designation"),
                (obj["spkid"], "spkid"),
            ]
            seen_aliases = set()
            for alias, alias_type in candidates:
                normalized = normalize(alias)
                if normalized and normalized not in seen_aliases:
                    alias_rows.append((obj["spkid"], alias, normalized, alias_type))
                    seen_aliases.add(normalized)
            for field in missing:
                if obj[field] is None:
                    missing[field] += 1
        connection.executemany(
            "INSERT INTO aliases(spkid,alias,normalized_alias,alias_type) VALUES(?,?,?,?)",
            alias_rows,
        )
        connection.executemany(
            "INSERT INTO knowledge(doc_id,topic,keywords_json,content,sources_json) VALUES(?,?,?,?,?)",
            [(
                item["id"], item["topic"], json.dumps(item.get("keywords", []), ensure_ascii=False),
                item["content"], json.dumps(item.get("sources", []), ensure_ascii=False),
            ) for item in knowledge["documents"]],
        )
        obj_count = len(objects_with_pages)
        pha_count = connection.execute("SELECT COUNT(*) FROM asteroids WHERE kind IN ('an','au') AND neo='Y' AND pha='Y'").fetchone()[0]
        moid_count = connection.execute("SELECT COUNT(*) FROM asteroids WHERE moid_au IS NOT NULL").fetchone()[0]
        diameter_count = connection.execute("SELECT COUNT(*) FROM asteroids WHERE diameter_km IS NOT NULL").fetchone()[0]
        metadata = {
            "schema_version": "1",
            "record_count": str(obj_count),
            "official_pha_count": str(pha_count),
            "records_with_moid": str(moid_count),
            "records_with_diameter": str(diameter_count),
            "knowledge_document_count": str(len(knowledge["documents"])),
            "top_question_count": str(len(knowledge.get("topQuestions", []))),
            "snapshot_retrieved_at": str(collection.get("finishedAt", "")),
            "source_name": "NASA/JPL SBDB Query API",
            "source_url": "https://ssd-api.jpl.nasa.gov/sbdb_query.api",
            "source_field_order": json.dumps(EXPECTED_FIELDS),
            "page_manifest": json.dumps(source_info["pages"], ensure_ascii=False),
            "missing_field_counts": json.dumps(missing, sort_keys=True),
            "visual_scene_count": str(json.loads((ROOT / "data/snapshot/asteroids.snapshot.json").read_text(encoding="utf-8")).get("objects", []).__len__()),
            "knowledge_top_questions": json.dumps(knowledge.get("topQuestions", []), ensure_ascii=False),
            "source_collection_hash": "sha256:" + hashlib.sha256((RAW_DIR / "collection.json").read_bytes()).hexdigest(),
        }
        connection.executemany("INSERT INTO metadata(key,value) VALUES(?,?)", metadata.items())
        connection.commit()
        connection.execute("PRAGMA optimize")
    finally:
        connection.close()
    temporary.replace(OUTPUT)
    digest = hashlib.sha256(OUTPUT.read_bytes()).hexdigest()
    return {
        "database": str(OUTPUT),
        "sha256": digest,
        "records": len(objects_with_pages),
        "official_pha_records": int(pha_count),
        "records_with_moid": int(moid_count),
        "records_with_diameter": int(diameter_count),
        "aliases": len(alias_rows),
        "knowledge_documents": len(knowledge["documents"]),
        "top_questions": len(knowledge.get("topQuestions", [])),
        "source_pages": len(source_info["pages"]),
    }


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False, indent=2))
