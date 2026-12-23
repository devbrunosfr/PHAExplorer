#!/usr/bin/env python3
"""Valida dados entregues sem consultar a internet."""
import hashlib
import json
from pathlib import Path
from collect_catalog import normalize, FIELDS, confined_page_path

root = Path(__file__).resolve().parents[1]
manifest = json.loads((root / 'public/data/asteroids.manifest.json').read_text())
raw_snapshot = (root / 'public/data/asteroids.snapshot.json').read_bytes()
snapshot = json.loads(raw_snapshot)


def require(condition, message):
    if not condition:
        raise ValueError(message)


require(
    manifest.get('snapshotHash') == 'sha256:' + hashlib.sha256(raw_snapshot).hexdigest(),
    'Hash SHA-256 do snapshot público divergente',
)
require(
    raw_snapshot == (root / 'data/snapshot/asteroids.snapshot.json').read_bytes(),
    'Snapshot público diverge da cópia embutida',
)
require(isinstance(manifest.get('pages'), list), 'Manifesto sem lista de páginas raw')
records = []
for page in manifest['pages']:
    raw = confined_page_path(root / 'data/raw', page).read_bytes()
    require(
        page.get('hash') == 'sha256:' + hashlib.sha256(raw).hexdigest(),
        f"Hash divergente na página raw {page.get('file')!r}",
    )
    data = json.loads(raw)
    require(
        data.get('fields') == FIELDS and data.get('signature') == page.get('signature'),
        f"Campos ou assinatura divergentes na página raw {page.get('file')!r}",
    )
    for row in data.get('data', []):
        obj, _reasons = normalize(dict(zip(FIELDS, row)), page['retrievedAt'], page['url'])
        if obj:
            records.append(obj)
records.sort(key=lambda obj: int(obj['id']))
expected = [obj['id'] for obj in records[:32]]
require(
    expected == manifest.get('finalIds') == [obj['id'] for obj in snapshot.get('objects', [])],
    'IDs finais não correspondem à seleção reproduzível',
)
require(len(expected) == 32 and manifest.get('returnedCount') == 32, 'A entrega não contém exatamente 32 registros')
require(
    all(obj.get('dataType') == 'real' and obj.get('phaOfficial') for obj in snapshot['objects']),
    'O snapshot contém registros que não são PHA reais oficiais',
)
require(
    manifest.get('receivedCount') == len(records) + manifest.get('invalidCount'),
    'Contagem recebida/inválida não confere',
)
require(
    manifest.get('discardedCount') == manifest.get('receivedCount') - 32,
    'Contagem descartada não confere',
)
print('OK: snapshot SHA-256, respostas raw confinadas, 32 IDs reais, ordenação, unidades, época e seleção reproduzível.')
print(manifest['snapshotHash'])
