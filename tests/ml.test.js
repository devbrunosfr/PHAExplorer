import test from 'node:test';
import assert from 'node:assert/strict';
import { ML_FEATURES, ML_UNITS, getMLFeatures, validateFeatureVector } from '../js/mlContract.js';
import { createMLService, createSelectionGuard, normalizePredictionResponse } from '../js/mlService.js';
import { getMLPresentation } from '../js/mlPresentation.js';

const retrievedAt = '2026-11-26T16:00:00.000Z';
const baseFeatures = {
  e: 0.2,
  a: 1.2,
  i: 8,
  om: 45,
  w: 70,
  ma: 120,
  q: 1.2 * (1 - 0.2),
  per: 365.2568983 * (1.2 ** 1.5),
};

function eligibleObject(overrides = {}) {
  return {
    id: 'spk-123',
    name: 'Example NEO',
    dataType: 'real',
    source: {
      provider: 'NASA/JPL SBDB',
      url: 'https://ssd-api.jpl.nasa.gov/sbdb.api?sstr=123',
      retrievedAt,
      verified: true,
    },
    ...baseFeatures,
    orbitEpochJD: 2461000.5,
    orbitEpochScale: 'TDB',
    orbitUnits: { ...ML_UNITS },
    phaOfficial: true,
    ...overrides,
  };
}

function jsonResponse(raw, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    async json() { return raw; },
  };
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

test('feature contract exports exactly eight ordered orbital fields and exact units', () => {
  assert.deepEqual(ML_FEATURES, ['e', 'a', 'i', 'om', 'w', 'ma', 'q', 'per']);
  assert.deepEqual(ML_UNITS, { e: 'dimensionless', a: 'AU', i: 'deg', om: 'deg', w: 'deg', ma: 'deg', q: 'AU', per: 'day' });
});

test('valid real SBDB object yields only the canonical eight features', () => {
  const result = getMLFeatures(eligibleObject({ MOID: 0.01, H: 18.5, phaOfficial: true, irrelevant: 'ignored' }));
  assert.equal(result.eligible, true);
  assert.deepEqual(result.features, baseFeatures);
  assert.deepEqual(Object.keys(result.features), ML_FEATURES);
  assert.deepEqual(result.missing, []);
  assert.deepEqual(result.invalid, []);
  assert.equal(result.reason, null);
  assert.equal(Object.hasOwn(result.features, 'MOID'), false);
  assert.equal(Object.hasOwn(result.features, 'H'), false);
  assert.equal(Object.hasOwn(result.features, 'phaOfficial'), false);
});

test('non-real data is ineligible and classify never calls fetch for it', async () => {
  let calls = 0;
  const service = createMLService({ baseUrl: '/api/ml', fetchImpl: async () => { calls += 1; return jsonResponse({ prediction: 1 }); } });
  const result = await service.classify({ ...eligibleObject(), dataType: 'non-real' });
  assert.equal(result.status, 'ineligible');
  assert.match(result.reason, /dataType/);
  assert.equal(calls, 0);
});

test('missing URL or fetch is offline, and missing URL never fetches', async () => {
  let calls = 0;
  const noUrl = createMLService({ fetchImpl: async () => { calls += 1; return jsonResponse({}); } });
  assert.equal((await noUrl.health()).status, 'offline');
  assert.equal((await noUrl.classify(eligibleObject())).status, 'offline');
  assert.equal(calls, 0);
  const noFetch = createMLService({ baseUrl: '/api/ml', fetchImpl: null });
  assert.equal((await noFetch.health()).status, 'offline');
  assert.equal((await noFetch.classify(eligibleObject())).status, 'offline');
});

test('missing required values are reported, and null/strings/bools/NaN/Infinity are never coerced', () => {
  const empty = getMLFeatures({});
  assert.equal(empty.eligible, false);
  assert.ok(empty.missing.includes('dataType'));
  assert.ok(empty.missing.includes('e'));
  assert.match(empty.reason, /ausentes/);

  for (const bad of [null, '', '0.2', true, NaN, Infinity, -Infinity]) {
    const result = getMLFeatures(eligibleObject({ e: bad }));
    assert.equal(result.eligible, false, `expected e=${String(bad)} to be rejected`);
    assert.ok(result.invalid.includes('e'));
  }
  assert.equal(getMLFeatures(eligibleObject({ e: 0 })).eligible, false, 'inconsistent q must reject e=0 case');
  const withNull = getMLFeatures(eligibleObject({ e: 0.2, q: null }));
  assert.ok(withNull.invalid.includes('q'));
});

test('orbital numeric boundaries and physical consistency are enforced', () => {
  const validBoundary = eligibleObject({
    e: 0,
    a: 1,
    q: 1,
    per: 365.2568983,
    i: 0,
    om: 360,
    w: 0,
    ma: 360,
  });
  assert.equal(getMLFeatures(validBoundary).eligible, true);
  for (const [key, value] of [['e', 1], ['e', -0.001], ['a', 0], ['a', 100.001], ['i', 180.1], ['om', 360.1], ['w', -1], ['ma', 361], ['q', 0], ['per', 0], ['per', 10_000_001]]) {
    const result = getMLFeatures(eligibleObject({ [key]: value }));
    assert.equal(result.eligible, false, `${key}=${value} should be out of bounds or inconsistent`);
    assert.ok(result.invalid.includes(key));
  }
  assert.ok(getMLFeatures(eligibleObject({ q: 0.7 })).invalid.includes('q'));
  assert.ok(getMLFeatures(eligibleObject({ per: baseFeatures.per * 1.03 })).invalid.includes('per'));
  assert.equal(validateFeatureVector(baseFeatures).valid, true);
  assert.equal(validateFeatureVector({ ...baseFeatures, per: baseFeatures.per * 1.1 }).valid, false);
});

test('source URL, provider, verified flag, ISO timestamp, epoch, scale, and every unit are exact', () => {
  for (const url of ['http://ssd-api.jpl.nasa.gov/x', 'https://example.org/x', 'https://ssd-api.jpl.nasa.gov.evil.test/x']) {
    assert.ok(getMLFeatures(eligibleObject({ source: { ...eligibleObject().source, url } })).invalid.includes('source.url'));
  }
  assert.ok(getMLFeatures(eligibleObject({ source: { ...eligibleObject().source, provider: 'NASA' } })).invalid.includes('source.provider'));
  assert.ok(getMLFeatures(eligibleObject({ source: { ...eligibleObject().source, verified: false } })).invalid.includes('source.verified'));
  for (const timestamp of ['yesterday', '2026-02-30T16:00:00Z']) {
    assert.ok(getMLFeatures(eligibleObject({ source: { ...eligibleObject().source, retrievedAt: timestamp } })).invalid.includes('source.retrievedAt'));
  }
  for (const epoch of [1_999_999, 3_000_001, Infinity, '2461000']) {
    assert.ok(getMLFeatures(eligibleObject({ orbitEpochJD: epoch })).invalid.includes('orbitEpochJD'));
  }
  assert.ok(getMLFeatures(eligibleObject({ orbitEpochScale: 'UTC' })).invalid.includes('orbitEpochScale'));
  for (const feature of ML_FEATURES) {
    assert.ok(getMLFeatures(eligibleObject({ orbitUnits: { ...ML_UNITS, [feature]: 'wrong' } })).invalid.includes(`orbitUnits.${feature}`));
  }
});

test('relative URLs must be same-origin; HTTPS or localhost HTTP only', async () => {
  const goodRelative = createMLService({ baseUrl: '/api/ml', fetchImpl: async () => jsonResponse({ prediction: 0 }) });
  assert.equal((await goodRelative.classify(eligibleObject())).status, 'success');
  for (const url of ['//evil.test/api', 'http://example.com/api', 'javascript:alert(1)', 'https://u:p@example.com/api', 'https://example.com/api?key=secret']) {
    const service = createMLService({ baseUrl: url, fetchImpl: async () => jsonResponse({ prediction: 0 }) });
    assert.equal((await service.health()).status, 'offline', `${url} should be rejected before fetch`);
  }
  const local = createMLService({ baseUrl: 'http://localhost:5000/api/ml', fetchImpl: async () => jsonResponse({ prediction: 0 }) });
  assert.equal((await local.classify(eligibleObject())).status, 'success');
});

test('legacy prediction normalization invents no score, version, timestamp, or official label', () => {
  const legacy = normalizePredictionResponse({ prediction: 0, ignored: 'extra' });
  assert.deepEqual(legacy, {
    prediction: 0,
    label: 'não PHA',
    score: null,
    model_version: null,
    model_name: null,
    inference_timestamp: null,
    threshold: null,
    is_official_label: false,
    scope: null,
  });
  assert.equal(normalizePredictionResponse({ prediction: 1 }).label, 'PHA');
});

test('modern response validates prediction, score, optional metadata, and compatible scope', () => {
  const modern = normalizePredictionResponse({
    prediction: 1,
    score: 0.74,
    threshold: 0.5,
    model_version: 'v2',
    model_name: 'champion',
    inference_timestamp: retrievedAt,
    is_official_label: true,
    scope: 'pha_label_classification',
    ignored: 'extra',
  });
  assert.equal(modern.prediction, 1);
  assert.equal(modern.label, 'PHA');
  assert.equal(modern.score, 0.74);
  assert.equal(modern.is_official_label, false);
  assert.equal(modern.scope, 'pha_label_classification');
  for (const invalid of [
    { prediction: '1' }, { prediction: true }, { prediction: 2 }, { prediction: 0, score: -0.1 },
    { prediction: 0, score: Infinity }, { prediction: 0, score: '0.8' }, { prediction: 0, threshold: 1.2 },
    { prediction: 0, model_version: 42 }, { prediction: 0, inference_timestamp: 'nope' },
    { prediction: 0, scope: 'impact risk' },
  ]) assert.equal(normalizePredictionResponse(invalid), null);
});

test('classify posts only features and maps HTTP/network/JSON/scope errors to stable statuses', async () => {
  let observed;
  const success = createMLService({
    baseUrl: '/api/ml',
    fetchImpl: async (url, options) => { observed = { url, options }; return jsonResponse({ prediction: 1, score: 0.9 }); },
  });
  const result = await success.classify(eligibleObject());
  assert.equal(result.status, 'success');
  assert.equal(observed.url, '/api/ml/predict');
  assert.equal(observed.options.method, 'POST');
  assert.deepEqual(Object.keys(JSON.parse(observed.options.body)), ['features']);
  assert.deepEqual(JSON.parse(observed.options.body).features, baseFeatures);
  assert.equal(observed.options.headers['Content-Type'], 'application/json');

  for (const [http, status] of [[400, 'invalid_request'], [429, 'rate_limited'], [500, 'server_error'], [503, 'model_unavailable']]) {
    const service = createMLService({ baseUrl: '/api/ml', fetchImpl: async () => jsonResponse({}, http) });
    assert.equal((await service.classify(eligibleObject())).status, status);
  }
  const network = createMLService({ baseUrl: '/api/ml', fetchImpl: async () => { throw new Error('offline'); } });
  assert.equal((await network.classify(eligibleObject())).status, 'network_error');
  const badJson = createMLService({ baseUrl: '/api/ml', fetchImpl: async () => ({ status: 200, ok: true, json: async () => { throw new Error('parse'); } }) });
  assert.equal((await badJson.classify(eligibleObject())).status, 'bad_response');
  const badScope = createMLService({ baseUrl: '/api/ml', fetchImpl: async () => jsonResponse({ prediction: 0, scope: 'impact probability' }) });
  assert.equal((await badScope.classify(eligibleObject())).status, 'bad_response');
});

test('request timeout returns even when fetch ignores AbortSignal', async () => {
  const service = createMLService({ baseUrl: '/api/ml', timeoutMs: 20, fetchImpl: () => new Promise(() => {}) });
  const result = await service.classify(eligibleObject());
  assert.equal(result.status, 'timeout');
});

test('identical concurrent requests deduplicate and individual cancellation does not cancel another consumer', async () => {
  const gate = deferred();
  let calls = 0;
  const service = createMLService({ baseUrl: '/api/ml', fetchImpl: async () => { calls += 1; return gate.promise; } });
  const firstController = new AbortController();
  const first = service.classify(eligibleObject(), { signal: firstController.signal });
  const second = service.classify(eligibleObject());
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(calls, 1);
  assert.equal(service.pendingCount, 1);
  firstController.abort();
  assert.equal((await first).status, 'cancelled');
  gate.resolve(jsonResponse({ prediction: 1, score: 0.8, model_version: 'v1' }));
  assert.equal((await second).status, 'success');
  assert.equal(calls, 1);
  assert.equal(service.pendingCount, 0);
});

test('TTL cache is reused, force bypasses it, health model version changes invalidate it', async () => {
  let calls = 0;
  let currentVersion = 'v1';
  const service = createMLService({
    baseUrl: '/api/ml',
    cacheTtlMs: 10000,
    fetchImpl: async (url) => {
      calls += 1;
      if (url.endsWith('/health')) return jsonResponse({ available: true, model_version: currentVersion, model_name: 'champion' });
      return jsonResponse({ prediction: 1, score: 0.7 });
    },
  });
  assert.equal((await service.health()).status, 'success');
  assert.equal(service.modelVersion, 'v1');
  assert.equal((await service.classify(eligibleObject())).fromCache, false);
  assert.equal((await service.classify(eligibleObject())).fromCache, true);
  assert.equal(calls, 2);
  assert.equal((await service.classify(eligibleObject(), { force: true })).fromCache, false);
  assert.equal(calls, 3);
  currentVersion = 'v2';
  await service.health();
  assert.equal(service.modelVersion, 'v2');
  assert.equal(service.cacheSize, 0);
  assert.equal((await service.classify(eligibleObject())).fromCache, false);
  assert.equal(calls, 5);
  service.clearCache();
  assert.equal(service.cacheSize, 0);
});

test('cache expires after TTL', async () => {
  let calls = 0;
  const service = createMLService({ baseUrl: '/api/ml', cacheTtlMs: 10, fetchImpl: async () => { calls += 1; return jsonResponse({ prediction: 0 }); } });
  await service.classify(eligibleObject());
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.equal((await service.classify(eligibleObject())).fromCache, false);
  assert.equal(calls, 2);
});

test('selection guard invalidates stale selections and explicit invalidation', () => {
  const guard = createSelectionGuard();
  const first = guard.next('one');
  assert.equal(guard.isCurrent(first), true);
  const second = guard.next('two');
  assert.equal(guard.isCurrent(first), false);
  assert.equal(guard.isCurrent(second), true);
  guard.invalidate();
  assert.equal(guard.isCurrent(second), false);
});

test('presentation is plain Portuguese text, keeps official PHA separate, and does not claim impact probability', () => {
  const object = eligibleObject({ phaOfficial: true });
  const view = getMLPresentation({
    status: 'success',
    data: { prediction: 0, label: 'não PHA', score: 0.81, model_name: 'champion', model_version: 'v2', inference_timestamp: retrievedAt },
  }, object);
  assert.equal(view.title, 'Saída de classificação orbital assistida por ML');
  assert.equal(view.rows.find(([label]) => label === 'Predição ML (rótulo PHA)')[1], 'não PHA');
  assert.equal(view.rows.find(([label]) => label === 'PHA oficial NASA/JPL')[1], 'PHA (oficial NASA/JPL)');
  assert.equal(view.message, 'A designação oficial NASA/JPL é PHA.');
  assert.equal(view.warning, 'Classifica padrões do rótulo PHA; não é previsão de colisão ou de danos.');
  assert.equal(view.rows.find(([label]) => label === 'Score de decisão')[1], '0.8100');
  const offline = getMLPresentation({ status: 'offline' }, object);
  assert.equal(offline.title, 'Classificação ML offline');
  assert.equal(offline.rows.find(([label]) => label === 'Versão do modelo')[1], 'não disponível');
  const ineligible = getMLPresentation({ status: 'ineligible', reason: 'Campos obrigatórios ausentes.' }, object);
  assert.equal(ineligible.title, 'Objeto inelegível para classificação ML');
  assert.equal(ineligible.message, 'Campos obrigatórios ausentes.');
  assert.equal(JSON.stringify(view).includes('accuracy'), false);
});

test('cache keys include object ID and feature hash, even for equal orbital vectors', async () => {
  let calls = 0;
  const service = createMLService({ baseUrl: '/api/ml', fetchImpl: async () => { calls += 1; return jsonResponse({ prediction: 1, model_version: 'test-only' }); } });
  const first = eligibleObject({ id: 'object-one' });
  const second = eligibleObject({ id: 'object-two' });
  assert.equal((await service.classify(first)).fromCache, false);
  assert.equal((await service.classify(first)).fromCache, true);
  assert.equal((await service.classify(second)).fromCache, false);
  assert.equal(calls, 2);
  assert.equal((await service.classify({ ...first, ma: 121 })).fromCache, false);
  assert.equal(calls, 3);
});

test('health reporting no model clears cached predictions and stale model metadata', async () => {
  let available = true;
  const service = createMLService({ baseUrl: '/api/ml', fetchImpl: async (url) => {
    if (url.endsWith('/health')) return jsonResponse({ available, model_available: available, model_version: available ? 'test-only' : null });
    return available ? jsonResponse({ prediction: 1, model_version: 'test-only' }) : jsonResponse({}, 503);
  } });
  await service.health();
  await service.classify(eligibleObject());
  assert.equal(service.cacheSize, 1);
  available = false;
  assert.equal((await service.health()).status, 'model_unavailable');
  assert.equal(service.cacheSize, 0);
  assert.equal(service.modelVersion, null);
  assert.equal((await service.classify(eligibleObject())).status, 'model_unavailable');
});
