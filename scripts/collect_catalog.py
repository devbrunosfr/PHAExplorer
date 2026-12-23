#!/usr/bin/env python3
"""Coleta NASA/JPL SBDB sequencial. Não acessa o JPL por AJAX no navegador."""
import argparse
import hashlib
import json
import math
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import cast

ROOT = Path(__file__).resolve().parents[1]
ENDPOINT = 'https://ssd-api.jpl.nasa.gov/sbdb_query.api'
FEATURES = ['e', 'a', 'i', 'om', 'w', 'ma', 'q', 'per']
UNITS = dict(e='dimensionless', a='AU', i='deg', om='deg', w='deg', ma='deg', q='AU', per='day')
FIELDS = ['spkid', 'full_name', 'pdes', 'kind', 'neo', 'pha', 'epoch', 'equinox', *FEATURES, 'diameter', 'H', 'moid']
MODE = 'first_32_eligible_sorted_by_spkid'


def sha(data):
    return 'sha256:' + hashlib.sha256(data).hexdigest()


def numeric(value):
    if value is None or isinstance(value, bool) or (isinstance(value, str) and not value.strip()):
        return None
    try:
        result = float(value)
    except (ValueError, TypeError):
        return None
    return result if math.isfinite(result) else None


def normalize(row, retrieved_at, query_url):
    reasons = []
    spkid = str(row.get('spkid', '')).strip()
    if not spkid.isdigit():
        reasons.append('invalid_spkid')
    if row.get('kind') not in ('an', 'au') or row.get('neo') != 'Y':
        reasons.append('not_nea_asteroid')
    if row.get('pha') != 'Y':
        reasons.append('not_official_pha')
    orbit = {key: numeric(row.get(key)) for key in FEATURES}
    epoch = numeric(row.get('epoch'))
    if epoch is None or not 2000000 <= epoch <= 3000000:
        reasons.append('invalid_epoch')
    if any(value is None for value in orbit.values()):
        reasons.append('incomplete_or_nonfinite_features')
    else:
        e, a, i, om, w, ma, q, per = [cast(float, orbit[k]) for k in FEATURES]
        if not (0 <= e < 1 and 0 < a <= 100 and 0 <= i <= 180 and
                all(0 <= v <= 360 for v in (om, w, ma)) and q > 0 and 0 < per <= 1e7):
            reasons.append('out_of_supported_elliptical_bounds')
        if abs(q - a * (1 - e)) > max(1e-6, a * .005):
            reasons.append('inconsistent_perihelion')
        if abs(per - 365.2568983 * a ** 1.5) > per * .02:
            reasons.append('inconsistent_period')
    if reasons:
        return None, reasons
    return {
        'id': spkid.lstrip('0') or '0', 'spkid': spkid.lstrip('0') or '0',
        'designation': str(row.get('pdes', '')).strip(), 'name': str(row.get('full_name', '')).strip(),
        'kind': row['kind'], 'neoOfficial': True, 'phaOfficial': True, 'dataType': 'real',
        'source': {'provider': 'NASA/JPL SBDB', 'url': 'https://ssd.jpl.nasa.gov/tools/sbdb_lookup.html#/?sstr=' + spkid,
                   'queryUrl': query_url, 'retrievedAt': retrieved_at, 'verified': True},
        'orbit': orbit, 'orbitUnits': UNITS, 'orbitEpochJD': epoch, 'orbitEpochScale': 'TDB',
        'orbitReferenceFrame': row.get('equinox'), 'diameterKm': numeric(row.get('diameter')),
        'velocityKmS': None, 'currentDistanceAU': None, 'approachDistanceAU': None,
        'moidAU': numeric(row.get('moid')), 'absoluteMagnitudeH': numeric(row.get('H')),
        'positionPolicy': 'propagated_two_body',
        'visual': {'representation': 'illustrative', 'size': .12, 'color': '#b99a78'},
        'ml': {'eligible': True, 'status': 'not_requested'},
    }, []


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    content = (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode()
    path.write_bytes(content)
    return content


def confined_page_path(rawdir, page):
    filename = page.get('file') if isinstance(page, dict) else None
    if not isinstance(filename, str) or not filename or '\x00' in filename:
        raise ValueError('Nome de página raw inválido')
    root = Path(rawdir).resolve()
    target = (root / filename).resolve()
    try:
        target.relative_to(root)
    except ValueError as error:
        raise ValueError(f'Caminho de página raw fora de data/raw: {filename!r}') from error
    if target == root:
        raise ValueError(f'Caminho de página raw inválido: {filename!r}')
    return target


def fetch_page(url):
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'PHAExplorer/2.0 educational-snapshot'})
            with urllib.request.urlopen(req, timeout=30) as response:
                raw = response.read(6 * 1024 * 1024)
            data = json.loads(raw)
            signature = data.get('signature', {})
            if signature.get('source') != 'NASA/JPL SBDB (Small-Body DataBase) Query API' or signature.get('version') != '1.0':
                raise ValueError('NASA/JPL signature/version não reconhecida; atualização exige revisão')
            if data.get('fields') != FIELDS:
                raise ValueError('Contrato de campos da SBDB alterado')
            return raw, data
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 503) or attempt == 2:
                raise
            time.sleep(min(float(error.headers.get('Retry-After') or str(2 ** attempt)), 15))
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError('Falha de coleta')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--page-size', type=int, default=1000)
    parser.add_argument('--from-raw', action='store_true', help='Reproduzir seleção sem rede a partir de data/raw/collection.json')
    args = parser.parse_args()
    rawdir = ROOT / 'data' / 'raw'
    public = ROOT / 'public' / 'data'
    rawdir.mkdir(parents=True, exist_ok=True)
    if args.from_raw:
        collection = json.loads((rawdir / 'collection.json').read_text())
    else:
        collection = {'startedAt': datetime.now(timezone.utc).isoformat(), 'pages': []}
        offset = 0
        while True:
            params = {'fields': ','.join(FIELDS), 'sb-kind': 'a', 'sb-group': 'pha', 'sort': 'spkid',
                      'full-prec': 'true', 'limit': args.page_size, 'limit-from': offset}
            url = ENDPOINT + '?' + urllib.parse.urlencode(params)
            raw, payload = fetch_page(url)
            retrieved_at = datetime.now(timezone.utc).isoformat()
            filename = f'sbdb-pha-{offset:05d}.json'
            (rawdir / filename).write_bytes(raw)
            collection['pages'].append({'file': filename, 'url': url, 'retrievedAt': retrieved_at,
                                         'hash': sha(raw), 'countAtQuery': int(payload.get('count', 0)),
                                         'receivedCount': len(payload.get('data', [])), 'signature': payload['signature']})
            print(f'SBDB: offset={offset} recebidos={len(payload.get("data", []))} total={payload.get("count")}', flush=True)
            rows = payload.get('data', [])
            offset += len(rows)
            if not rows or offset >= int(payload.get('count', 0)):
                break
            time.sleep(1)  # Uma única requisição por vez, inclusive retentativas.
        collection['finishedAt'] = datetime.now(timezone.utc).isoformat()
        write_json(rawdir / 'collection.json', collection)

    objects, discarded, seen = [], [], set()
    received = 0
    for page in collection['pages']:
        raw = confined_page_path(rawdir, page).read_bytes()
        if sha(raw) != page['hash']:
            raise ValueError('Hash de resposta raw divergente')
        payload = json.loads(raw)
        if payload.get('signature') != page['signature'] or payload.get('fields') != FIELDS:
            raise ValueError('Proveniência raw divergente')
        for values in payload.get('data', []):
            received += 1
            if len(values) != len(FIELDS):
                discarded.append({'id': str(values[0]) if values else None, 'reasons': ['invalid_row_shape']})
                continue
            row = dict(zip(FIELDS, values))
            obj, reasons = normalize(row, page['retrievedAt'], page['url'])
            if obj and obj['id'] in seen:
                reasons = ['duplicate_spkid']
                obj = None
            if obj:
                seen.add(obj['id'])
                objects.append(obj)
            else:
                discarded.append({'id': str(row.get('spkid')), 'reasons': reasons})
    objects.sort(key=lambda obj: int(obj['spkid']))
    eligible_count = len(objects)
    invalid_count = len(discarded)
    selected = objects[:32]
    discarded.extend({'id': obj['id'], 'reasons': ['outside_visual_limit_after_sort']} for obj in objects[32:])
    snapshot = {'schemaVersion': 2, 'objects': selected}
    content = write_json(public / 'asteroids.snapshot.json', snapshot)
    manifest = {
        'schemaVersion': 2, 'selectionMode': MODE, 'requestedCount': 32, 'returnedCount': len(selected),
        'source': 'NASA/JPL SBDB', 'endpoint': ENDPOINT, 'retrievedAt': collection['finishedAt'],
        'queryStartedAt': collection['startedAt'], 'filters': {'sb-kind': 'a', 'sb-group': 'pha', 'sort': 'spkid', 'full-prec': True},
        'receivedCount': received, 'eligibleCount': eligible_count, 'invalidCount': invalid_count,
        'discardedCount': len(discarded), 'discardReasons': dict(Counter(reason for item in discarded for reason in item['reasons'])),
        'discarded': discarded, 'finalIds': [obj['id'] for obj in selected], 'snapshotHash': sha(content),
        'snapshotFile': 'asteroids.snapshot.json', 'pages': collection['pages'], 'featureOrder': FEATURES,
        'units': UNITS, 'eligibility': ['official_nea_asteroid', 'official_pha_Y', 'complete_finite_eight_features',
                                     'validated_units_and_epoch_TDB', 'plausible_elliptical_bounds', 'consistent_q_and_period'],
        'transformations': ['numeric strings to finite numbers only; missing values remain null',
                            'SPK ID normalized as integer string; ordering numeric ascending',
                            'no angular normalization; degrees retained', 'no H or MOID in ML feature vector'],
        'positionPolicy': 'two-body Kepler propagation; epoch TDB compared to approximate JD from UTC clock; not operational ephemeris',
        'visualRepresentation': 'artistic shared rocky mesh, enlarged size, compressed distances; not photographs',
        'insufficientReason': None if len(selected) == 32 else 'NASA/JPL snapshot contained fewer than 32 eligible official PHAs',
        'paginationCaveat': 'SBDB may change between sequential pages; exact query responses are frozen and hashed for replay',
    }
    write_json(public / 'asteroids.manifest.json', manifest)
    (public / 'asteroids.snapshot.sha256').write_text(hashlib.sha256(content).hexdigest() + '  asteroids.snapshot.json\n')
    embedded = ROOT / 'data' / 'snapshot'
    embedded.mkdir(parents=True, exist_ok=True)
    shutil.copy2(public / 'asteroids.snapshot.json', embedded / 'asteroids.snapshot.json')
    shutil.copy2(public / 'asteroids.manifest.json', embedded / 'asteroids.manifest.json')
    print(f'Selecionados {len(selected)}/{received}; hash={manifest["snapshotHash"]}', flush=True)


if __name__ == '__main__':
    main()
