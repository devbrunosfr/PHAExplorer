import { getMLFeatures, ML_FEATURES } from './mlContract.js';

const DEFAULT_BASE_URL = (import.meta.env && import.meta.env.VITE_ML_API_URL) || '';
const own = (value, key) => Object.prototype.hasOwnProperty.call(value, key);
const now = () => (typeof performance !== 'undefined' && typeof performance.now === 'function' ? performance.now() : Date.now());

export function createSelectionGuard() {
  let generation = 0;
  let selectedId;
  return {
    next(id) {
      selectedId = id;
      generation += 1;
      return generation;
    },
    isCurrent(token) {
      return token === generation && selectedId !== undefined;
    },
    invalidate() {
      generation += 1;
      selectedId = undefined;
    },
  };
}

function validateBaseUrl(value) {
  if (typeof value !== 'string' || value.trim() === '') return { baseUrl: '', error: 'URL do serviço ML não configurada.' };
  const base = value.trim().replace(/\/+$/, '');
  if (/\s|\\/.test(base) || base.includes('?') || base.includes('#')) return { baseUrl: '', error: 'URL base do serviço ML inválida.' };
  if (base.startsWith('/')) {
    if (base.startsWith('//')) return { baseUrl: '', error: 'URL relativa deve ser same-origin e não pode ser protocol-relative.' };
    return { baseUrl: base, error: null };
  }
  let parsed;
  try {
    parsed = new URL(base);
  } catch {
    return { baseUrl: '', error: 'URL base do serviço ML inválida.' };
  }
  const localHttp = parsed.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(parsed.hostname.toLowerCase());
  if (parsed.protocol !== 'https:' && !localHttp) return { baseUrl: '', error: 'A URL do serviço ML deve usar HTTPS; HTTP só é permitido em localhost.' };
  if (parsed.username || parsed.password || parsed.search || parsed.hash) return { baseUrl: '', error: 'Credenciais, query strings e fragments não são permitidos na URL base.' };
  return { baseUrl: base, error: null };
}

function isIsoTimestamp(value) {
  if (typeof value !== 'string') return false;
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(Z|([+-])(\d{2}):(\d{2}))$/.exec(value);
  if (!match) return false;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const hour = Number(match[4]);
  const minute = Number(match[5]);
  const second = Number(match[6]);
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const daysInMonth = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  if (month < 1 || month > 12 || day < 1 || day > daysInMonth[month - 1] || hour > 23 || minute > 59 || second > 59) return false;
  if (match[9] && (Number(match[10]) > 23 || Number(match[11]) > 59)) return false;
  return Number.isFinite(Date.parse(value));
}

function compatibleScope(scope) {
  if (typeof scope !== 'string' || !scope.trim()) return false;
  const value = scope.trim().toLowerCase();
  if (/impact|collision|damage|hazard|risk|orbit|trajectory/.test(value)) return false;
  return value === 'pha'
    || (value.includes('pha') && (value.includes('label') || value.includes('classif') || value.includes('designation')));
}

/**
 * Normalize current and legacy prediction payloads. Invalid response shapes return null.
 * The official NASA/JPL designation is never inferred from a model response.
 */
export function normalizePredictionResponse(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw) || (raw.prediction !== 0 && raw.prediction !== 1)) return null;

  const optionalString = (key) => {
    if (!own(raw, key) || raw[key] === null) return { valid: true, value: null };
    return typeof raw[key] === 'string' ? { valid: true, value: raw[key] } : { valid: false, value: null };
  };
  const modelVersion = optionalString('model_version');
  const modelName = optionalString('model_name');
  if (!modelVersion.valid || !modelName.valid) return null;

  let score = null;
  if (own(raw, 'score') && raw.score !== null) {
    if (typeof raw.score !== 'number' || !Number.isFinite(raw.score) || raw.score < 0 || raw.score > 1) return null;
    score = raw.score;
  }

  let threshold = null;
  if (own(raw, 'threshold') && raw.threshold !== null) {
    if (typeof raw.threshold !== 'number' || !Number.isFinite(raw.threshold) || raw.threshold < 0 || raw.threshold > 1) return null;
    threshold = raw.threshold;
  }

  let timestamp = null;
  if (own(raw, 'inference_timestamp') && raw.inference_timestamp !== null) {
    if (!isIsoTimestamp(raw.inference_timestamp)) return null;
    timestamp = raw.inference_timestamp;
  }

  let scope = null;
  if (own(raw, 'scope')) {
    if (!compatibleScope(raw.scope)) return null;
    scope = raw.scope;
  }

  return {
    prediction: raw.prediction,
    label: raw.prediction === 1 ? 'PHA' : 'não PHA',
    score,
    model_version: modelVersion.value,
    model_name: modelName.value,
    inference_timestamp: timestamp,
    threshold,
    is_official_label: false,
    scope,
  };
}

function featureHash(features) {
  const canonical = JSON.stringify(ML_FEATURES.map((key) => features[key]));
  // Two independent 32-bit FNV-style hashes keep the key deterministic in browsers and Node.
  let left = 0x811c9dc5;
  let right = 0x9e3779b9;
  for (let index = 0; index < canonical.length; index += 1) {
    const code = canonical.charCodeAt(index);
    left = Math.imul(left ^ code, 0x01000193) >>> 0;
    right = Math.imul(right ^ (code + index), 0x85ebca6b) >>> 0;
  }
  return `${left.toString(16).padStart(8, '0')}${right.toString(16).padStart(8, '0')}`;
}

function cloneResult(result, overrides = {}) {
  return {
    ...result,
    ...(result.data ? { data: { ...result.data } } : {}),
    ...overrides,
  };
}

function errorResult(status, reason, latencyMs = 0) {
  return { status, reason, latencyMs, fromCache: false };
}

function mapHttpError(status, latencyMs) {
  if (status === 400) return errorResult('invalid_request', 'A solicitação foi rejeitada pelo serviço ML (HTTP 400).', latencyMs);
  if (status === 429) return errorResult('rate_limited', 'Limite de consultas do serviço ML atingido (HTTP 429).', latencyMs);
  if (status === 503) return errorResult('model_unavailable', 'O modelo ML não está disponível no serviço (HTTP 503).', latencyMs);
  if (status >= 500) return errorResult('server_error', `Erro interno do serviço ML (HTTP ${status}).`, latencyMs);
  if (status >= 400) return errorResult('invalid_request', `Solicitação não aceita pelo serviço ML (HTTP ${status}).`, latencyMs);
  return errorResult('bad_response', `Resposta HTTP inesperada (${status}).`, latencyMs);
}

async function performJsonRequest({ fetchImpl, url, options, timeoutMs, controller, externalSignal, abortedByAll }) {
  const started = now();
  let timedOut = false;
  let externallyCancelled = false;
  let timer;
  let abortListener;

  if (externalSignal?.aborted) return { error: errorResult('cancelled', 'Consulta cancelada.', 0) };
  if (externalSignal) {
    abortListener = () => {
      externallyCancelled = true;
      controller.abort();
    };
    externalSignal.addEventListener('abort', abortListener, { once: true });
  }

  const aborted = new Promise((_, reject) => {
    controller.signal.addEventListener('abort', () => reject(new Error('request aborted')), { once: true });
  });
  timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const operation = Promise.resolve()
    .then(() => fetchImpl(url, { ...options, signal: controller.signal }))
    .then(async (response) => {
      if (!response || typeof response !== 'object') {
        const error = new Error('Invalid fetch response');
        error.badResponse = true;
        throw error;
      }
      const status = Number(response.status);
      const ok = typeof response.ok === 'boolean' ? response.ok : status >= 200 && status < 300;
      if (!ok) return { response, raw: null, status };
      let raw;
      try {
        raw = await response.json();
      } catch {
        const error = new Error('Invalid JSON response');
        error.badResponse = true;
        throw error;
      }
      return { response, raw, status };
    });

  try {
    const value = await Promise.race([operation, aborted]);
    const latencyMs = Math.max(0, now() - started);
    const status = value.status;
    if (status < 200 || status >= 300) return { error: mapHttpError(status, latencyMs), latencyMs };
    return { value, latencyMs };
  } catch (error) {
    const latencyMs = Math.max(0, now() - started);
    if (timedOut) return { error: errorResult('timeout', 'Tempo limite da consulta ML excedido.', latencyMs), latencyMs };
    if (externallyCancelled || externalSignal?.aborted || abortedByAll()) return { error: errorResult('cancelled', 'Consulta cancelada.', latencyMs), latencyMs };
    if (error?.badResponse) return { error: errorResult('bad_response', 'O serviço ML retornou uma resposta inválida.', latencyMs), latencyMs };
    return { error: errorResult('network_error', 'Não foi possível conectar ao serviço ML.', latencyMs), latencyMs };
  } finally {
    clearTimeout(timer);
    if (externalSignal && abortListener) externalSignal.removeEventListener('abort', abortListener);
  }
}

export function createMLService({
  baseUrl = DEFAULT_BASE_URL,
  fetchImpl = globalThis.fetch,
  timeoutMs = 10000,
  cacheTtlMs = 300000,
} = {}) {
  const validatedUrl = validateBaseUrl(baseUrl);
  const normalizedBaseUrl = validatedUrl.baseUrl;
  const requestTimeoutMs = Number.isFinite(timeoutMs) ? Math.max(0, timeoutMs) : 10000;
  const cacheLifetimeMs = Number.isFinite(cacheTtlMs) ? Math.max(0, cacheTtlMs) : 300000;
  const cache = new Map();
  const pending = new Map();
  let currentModelVersion = null;
  let currentModelName = null;
  let lastHealthStatus = 'unknown';

  const isUsable = () => Boolean(normalizedBaseUrl && typeof fetchImpl === 'function');
  const offlineResult = () => errorResult('offline', validatedUrl.error || (!normalizedBaseUrl ? 'URL do serviço ML não configurada.' : 'fetch não está disponível neste ambiente.'));
  const updateModel = (version, name) => {
    let changed = false;
    if (typeof version === 'string' && version !== currentModelVersion) {
      currentModelVersion = version;
      changed = true;
    }
    if (typeof name === 'string') currentModelName = name;
    if (changed) cache.clear();
  };
  const modelKey = (version) => version || currentModelVersion || 'unknown';
  const cacheKey = (objectId, version, hash) => `${objectId}:${modelKey(version)}:${hash}`;

  async function health({ signal } = {}) {
    if (!isUsable()) {
      lastHealthStatus = 'offline';
      return offlineResult();
    }
    if (signal?.aborted) {
      lastHealthStatus = 'cancelled';
      return errorResult('cancelled', 'Consulta cancelada.');
    }

    const controller = new AbortController();
    const response = await performJsonRequest({
      fetchImpl,
      url: `${normalizedBaseUrl}/health`,
      options: { method: 'GET', headers: { Accept: 'application/json' } },
      timeoutMs: requestTimeoutMs,
      controller,
      externalSignal: signal,
      abortedByAll: () => false,
    });
    if (response.error) {
      lastHealthStatus = response.error.status;
      return response.error;
    }
    const raw = response.value.raw;
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
      lastHealthStatus = 'bad_response';
      return errorResult('bad_response', 'A resposta de health do serviço ML não tem o formato esperado.', response.latencyMs);
    }
    for (const key of ['model_version', 'model_name']) {
      if (own(raw, key) && raw[key] !== null && typeof raw[key] !== 'string') {
        lastHealthStatus = 'bad_response';
        return errorResult('bad_response', `Campo ${key} inválido na resposta de health.`, response.latencyMs);
      }
    }
    if ((own(raw, 'available') && typeof raw.available !== 'boolean') || (own(raw, 'model_available') && typeof raw.model_available !== 'boolean')) {
      lastHealthStatus = 'bad_response';
      return errorResult('bad_response', 'Campo de disponibilidade inválido na resposta de health.', response.latencyMs);
    }

    updateModel(raw.model_version, raw.model_name);
    const available = raw.available !== false && raw.model_available !== false && raw.status !== 'model_unavailable';
    if (!available) {
      cache.clear();
      currentModelVersion = null;
      currentModelName = null;
      lastHealthStatus = 'model_unavailable';
      return {
        status: 'model_unavailable',
        reason: 'O serviço respondeu, mas não há um modelo ML disponível.',
        data: { available: false, model_version: currentModelVersion, model_name: currentModelName },
        latencyMs: response.latencyMs,
        fromCache: false,
      };
    }
    lastHealthStatus = 'success';
    return {
      status: 'success',
      data: { available: true, model_version: currentModelVersion, model_name: currentModelName },
      latencyMs: response.latencyMs,
      fromCache: false,
    };
  }

  function joinPending(record, signal) {
    const token = {};
    record.consumers.add(token);
    return new Promise((resolve) => {
      let finished = false;
      const finish = (result) => {
        if (finished) return;
        finished = true;
        record.consumers.delete(token);
        if (signal && listener) signal.removeEventListener('abort', listener);
        resolve(cloneResult(result));
      };
      const listener = () => {
        finish(errorResult('cancelled', 'Consulta cancelada para este consumidor.'));
        if (record.consumers.size === 0 && !record.settled) {
          record.abortedByAll = true;
          if (pending.get(record.key) === record) pending.delete(record.key);
          record.controller.abort();
        }
      };
      if (signal?.aborted) {
        listener();
        return;
      }
      if (signal) signal.addEventListener('abort', listener, { once: true });
      record.promise.then(finish, () => finish(errorResult('network_error', 'Não foi possível conectar ao serviço ML.')));
    });
  }

  async function runClassification(record, features, hash, objectId) {
    const response = await performJsonRequest({
      fetchImpl,
      url: `${normalizedBaseUrl}/predict`,
      options: {
        method: 'POST',
        headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
        body: JSON.stringify({ features }),
      },
      timeoutMs: requestTimeoutMs,
      controller: record.controller,
      abortedByAll: () => record.abortedByAll,
    });

    if (response.error) return response.error;
    const data = normalizePredictionResponse(response.value.raw);
    if (!data) return errorResult('bad_response', 'O serviço ML retornou uma classificação inválida ou incompatível.', response.latencyMs);

    updateModel(data.model_version, data.model_name);
    const result = { status: 'success', data, latencyMs: response.latencyMs, fromCache: false };
    if (cacheLifetimeMs > 0 && !record.abortedByAll) {
      const version = data.model_version || currentModelVersion;
      cache.set(cacheKey(objectId, version, hash), { expiresAt: Date.now() + cacheLifetimeMs, result: cloneResult(result) });
    }
    return result;
  }

  async function classify(object, { signal, force = false } = {}) {
    const eligibility = getMLFeatures(object);
    if (!eligibility.eligible) {
      return {
        status: 'ineligible',
        reason: eligibility.reason || 'Objeto inelegível para classificação ML.',
        missing: eligibility.missing,
        invalid: eligibility.invalid,
        latencyMs: 0,
        fromCache: false,
      };
    }
    if (signal?.aborted) return errorResult('cancelled', 'Consulta cancelada.');
    if (!isUsable()) {
      lastHealthStatus = 'offline';
      return offlineResult();
    }

    const hash = featureHash(eligibility.features);
    const version = currentModelVersion;
    const id = object && object.id !== undefined && object.id !== null ? String(object.id) : 'anonymous';
    const dedupeKey = `${id}:${modelKey(version)}:${hash}`;
    const key = cacheKey(id, version, hash);
    if (!force) {
      const cached = cache.get(key);
      if (cached && cached.expiresAt > Date.now()) return cloneResult(cached.result, { latencyMs: 0, fromCache: true });
      if (cached) cache.delete(key);
    }

    let record = pending.get(dedupeKey);
    if (!record || record.controller.signal.aborted) {
      record = {
        key: dedupeKey,
        controller: new AbortController(),
        consumers: new Set(),
        settled: false,
        abortedByAll: false,
        promise: null,
      };
      pending.set(dedupeKey, record);
      record.promise = Promise.resolve().then(() => runClassification(record, eligibility.features, hash, id)).finally(() => {
        record.settled = true;
        if (pending.get(dedupeKey) === record) pending.delete(dedupeKey);
      });
    }
    return joinPending(record, signal);
  }

  function clearCache() {
    cache.clear();
  }

  return {
    health,
    classify,
    clearCache,
    get baseUrl() { return normalizedBaseUrl; },
    get modelVersion() { return currentModelVersion; },
    get modelName() { return currentModelName; },
    get healthStatus() { return lastHealthStatus; },
    get cacheSize() { return cache.size; },
    get pendingCount() { return pending.size; },
    get isConfigured() { return isUsable(); },
  };
}
