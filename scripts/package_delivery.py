#!/usr/bin/env python3
"""Cria ZIP de fonte/build/dados/docs, com checksums internos e teste de integridade."""
from __future__ import annotations

import argparse
import hashlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_DIRS = {'.git', 'node_modules', '.venv', '.vite', '.pytest_cache', '__pycache__', '.idea', '.vscode'}


def eligible(path: Path) -> bool:
    relative = path.relative_to(ROOT)
    if relative.as_posix() == 'SHA256SUMS.txt':
        return False
    if any(part in EXCLUDED_DIRS for part in relative.parts):
        return False
    if path.name.startswith('.env') and path.name not in {'.env.example', '.env.production', '.env.vercel.example'}:
        return False
    if path.suffix.lower() in {'.pyc', '.zip', '.pkl', '.log'}:
        return False
    if relative.parts[:2] == ('backend', 'logs'):
        return False
    return path.is_file() and not path.is_symlink()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT.parent/'PHA_Explorer_32_PHA.zip')
    args = parser.parse_args()
    required = ['README.md', 'dist/index.html', 'public/data/asteroids.snapshot.json',
                'public/data/asteroids.manifest.json', 'docs/VALIDATION.md', 'backend/app.py']
    for relative in required:
        if not (ROOT/relative).is_file():
            raise SystemExit('Arquivo obrigatório ausente: '+relative)
    prefix = 'PHA_Explorer'
    files = sorted(path for path in ROOT.rglob('*') if eligible(path) and path.resolve() != args.output.resolve())
    sums = []
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.output, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            relative = path.relative_to(ROOT).as_posix()
            content = path.read_bytes()
            sums.append(hashlib.sha256(content).hexdigest()+'  '+relative)
            archive.writestr(prefix+'/'+relative, content)
        archive.writestr(prefix+'/SHA256SUMS.txt', '\n'.join(sums)+'\n')
    with zipfile.ZipFile(args.output) as archive:
        damaged = archive.testzip()
        if damaged:
            raise SystemExit('CRC inválido: '+damaged)
        for entry in sums:
            expected, relative = entry.split('  ', 1)
            if hashlib.sha256(archive.read(prefix+'/'+relative)).hexdigest() != expected:
                raise SystemExit('Hash interno inválido: '+relative)
    digest = hashlib.sha256(args.output.read_bytes()).hexdigest()
    checksum = args.output.with_suffix('.zip.sha256')
    checksum.write_text(digest+'  '+args.output.name+'\n', encoding='utf-8')
    print('ZIP íntegro:', args.output)
    print('Arquivos:', len(files)+1)
    print('Bytes:', args.output.stat().st_size)
    print('SHA-256:', digest)
    print('Checksum:', checksum)


if __name__ == '__main__':
    main()
