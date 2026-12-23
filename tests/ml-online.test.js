import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const projectRoot = resolve(fileURLToPath(new URL('..', import.meta.url)));
const read = (relative) => readFileSync(resolve(projectRoot, relative));
const text = (relative) => read(relative).toString('utf8');
const sha256 = (bytes) => createHash('sha256').update(bytes).digest('hex');

test('build de produção configura a URL same-origin do serviço ML', () => {
  const envProduction = text('.env.production');
  assert.match(envProduction, /^VITE_ML_API_URL=\/api\/ml$/m);
  assert.equal(envProduction.includes('VITE_ML_API_URL='), true);
  assert.ok(text('.gitignore').includes('!.env.production'), '.env.production precisa ser versionado para o build da Vercel');
  assert.ok(text('scripts/package_delivery.py').includes("'.env.production'"), 'pacote entregue deve incluir .env.production');
  assert.match(text('scripts/verify_online_ml.py'), /\/api\/ml\/health/);
  assert.match(text('package.json'), /"ml:verify:online": "python3 scripts\/verify_online_ml\.py"/);
});

test('funções Vercel ML existem e o runtime puro está pinado ao artefato', () => {
  const health = text('api/ml/health.py');
  const predict = text('api/ml/predict.py');
  const runtime = text('backend/ml_serverless_runtime.py');
  assert.match(health, /class handler\(BaseHTTPRequestHandler\)/);
  assert.match(predict, /class handler\(BaseHTTPRequestHandler\)/);
  assert.match(runtime, /class ModelRuntime/);

  const exported = read('backend/serverless/pha-sbdb-reconstructed-v1.trees.json');
  const pinMatch = runtime.match(/MODEL_DATA_SHA256 = "([0-9a-f]{64})"/);
  assert.ok(pinMatch, 'pin SHA-256 do modelo exportado ausente');
  assert.equal(sha256(exported), pinMatch[1]);

  const metadataBytes = read('backend/models/pha-sbdb-reconstructed-v1.metadata.json');
  const metadata = JSON.parse(metadataBytes.toString('utf8'));
  const exportedModel = JSON.parse(exported.toString('utf8'));
  assert.equal(metadata.threshold, 0.5);
  assert.equal(exportedModel.threshold, 0.5);
  assert.equal(exportedModel.source_artifact_sha256, metadata.sha256);
  assert.equal(metadata.sha256, sha256(read('backend/models/pha-sbdb-reconstructed-v1.joblib')));

  const metadataSha = sha256(metadataBytes);
  assert.match(text('backend/models/pha-sbdb-reconstructed-v1.metadata.sha256'), new RegExp(`^${metadataSha}\\s`));
  assert.ok(text('backend/app.py').includes(metadataSha));
  assert.ok(text('backend/.env.example').includes(metadataSha));
  assert.equal(JSON.parse(text('backend/registry.json')).entries[0].metadata_sha256, metadataSha);
});

test('vercel.json publica funções api/**/*.py sem ignorar o runtime ML', () => {
  const config = JSON.parse(text('vercel.json'));
  assert.ok(Object.hasOwn(config.functions, 'api/**/*.py'));
  assert.equal(config.outputDirectory, 'dist');
  const ignore = text('.vercelignore');
  assert.doesNotMatch(ignore, /ml_serverless_runtime/);
  assert.doesNotMatch(ignore, /backend\/serverless/);
  assert.doesNotMatch(ignore, /\.env\.production/);
});
