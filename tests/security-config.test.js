import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, mkdirSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { safeExternalUrl } from '../js/ui.js';

const projectRoot = resolve(fileURLToPath(new URL('..', import.meta.url)));

function pythonExecutable() {
  return process.platform === 'win32' ? 'python' : 'python3';
}

test('URLs externos aceitam somente HTTPS em hosts NASA/JPL autorizados', () => {
  const fallback = 'https://ssd.jpl.nasa.gov/tools/sbdb_lookup.html';
  assert.equal(safeExternalUrl('https://ssd.jpl.nasa.gov/sbdb.api?sstr=123'), 'https://ssd.jpl.nasa.gov/sbdb.api?sstr=123');
  assert.equal(safeExternalUrl('https://ssd.jpl.nasa.gov.evil.example/path', fallback), fallback);
  assert.equal(safeExternalUrl('javascript:alert(1)', fallback), fallback);
  assert.equal(safeExternalUrl('http://ssd.jpl.nasa.gov/', fallback), fallback);
  assert.equal(safeExternalUrl('https://user@ssd.jpl.nasa.gov/', fallback), fallback);
});

test('Vite e scripts do pacote usam loopback por padrão sem remover override explícito', () => {
  const manifest = JSON.parse(readFileSync(join(projectRoot, 'package.json'), 'utf8'));
  const config = readFileSync(join(projectRoot, 'vite.config.js'), 'utf8');
  assert.equal(manifest.scripts.dev, 'vite');
  assert.equal(manifest.scripts.preview, 'vite preview');
  assert.equal(manifest.devDependencies.vite, '^7.3.2');
  assert.match(config, /server:\s*\{\s*host:\s*'127\.0\.0\.1'/);
  assert.match(config, /preview:\s*\{\s*host:\s*'127\.0\.0\.1'/);
  assert.doesNotMatch(config, /host:\s*'0\.0\.0\.0'/);
});

test('caminhos de páginas raw aceitam arquivos internos e rejeitam traversal e absolutos externos', () => {
  const tempRoot = mkdtempSync(join(tmpdir(), 'pha-raw-path-'));
  const rawdir = join(tempRoot, 'raw');
  mkdirSync(rawdir);
  writeFileSync(join(rawdir, 'page.json'), '{}');
  const pythonCode = [
    'from scripts.collect_catalog import confined_page_path',
    'import sys',
    'print(confined_page_path(sys.argv[1], {"file": sys.argv[2]}))',
  ].join('; ');
  const call = (filename) => execFileSync(
    pythonExecutable(),
    ['-c', pythonCode, rawdir, filename],
    {
      cwd: projectRoot,
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'pipe'],
      env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1' },
    },
  ).trim();
  try {
    assert.equal(realpathSync.native(call('page.json')), realpathSync.native(join(rawdir, 'page.json')));
    assert.throws(() => call('../outside.json'));
    assert.throws(() => call(join(tempRoot, 'outside.json')));
  } finally {
    rmSync(tempRoot, { recursive: true, force: true });
  }
});

test('validação e runners não usam asserts ou interpolam ProjectRoot em comando shell', () => {
  const validator = readFileSync(join(projectRoot, 'scripts/validate_delivery.py'), 'utf8');
  const batch = readFileSync(join(projectRoot, 'run-offline.bat'), 'utf8');
  const powershell = readFileSync(join(projectRoot, 'run-ollama-windows.ps1'), 'utf8');
  assert.doesNotMatch(validator, /^\s*assert\s+/m);
  assert.match(validator, /confined_page_path\(root \/ 'data\/raw', page\)/);
  assert.match(batch, /\^\[0-9\]\+\$/);
  assert.match(batch, /\$n -lt 1 -or \$n -gt 65535/);
  assert.ok(batch.indexOf('TryParse') < batch.indexOf('python -m http.server'));
  assert.doesNotMatch(powershell, /Set-Location -LiteralPath '\$ProjectRoot'/);
  assert.match(powershell, /-WorkingDirectory \$ProjectRoot/);
});
