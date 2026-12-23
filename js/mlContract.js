export const ML_FEATURES = Object.freeze(['e', 'a', 'i', 'om', 'w', 'ma', 'q', 'per']);

export const ML_UNITS = Object.freeze({
  e: 'dimensionless',
  a: 'AU',
  i: 'deg',
  om: 'deg',
  w: 'deg',
  ma: 'deg',
  q: 'AU',
  per: 'day',
});

const RANGES = Object.freeze({
  e: (value) => value >= 0 && value < 1,
  a: (value) => value > 0 && value <= 100,
  i: (value) => value >= 0 && value <= 180,
  om: (value) => value >= 0 && value <= 360,
  w: (value) => value >= 0 && value <= 360,
  ma: (value) => value >= 0 && value <= 360,
  q: (value) => value > 0,
  per: (value) => value > 0 && value <= 1e7,
});

const OWN = (value, key) => Object.prototype.hasOwnProperty.call(value, key);

function isValidIsoTimestamp(value) {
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

function reasonFor(missing, invalid) {
  const parts = [];
  if (missing.length) parts.push(`Campos obrigatórios ausentes: ${missing.join(', ')}.`);
  if (invalid.length) parts.push(`Campos inválidos ou inconsistentes: ${invalid.join(', ')}.`);
  return parts.join(' ') || null;
}

function valueFromObject(object, key) {
  if (OWN(object, key)) return object[key];
  if (object.orbit && typeof object.orbit === 'object' && OWN(object.orbit, key)) return object.orbit[key];
  return undefined;
}

/**
 * Valida a proveniência, época, unidades e os oito elementos orbitais esperados pelo serviço ML.
 * Nenhuma coerção de strings, booleanos ou null para Number é feita.
 */
export function getMLFeatures(object) {
  const missing = [];
  const invalid = [];
  const input = object && typeof object === 'object' && !Array.isArray(object) ? object : {};

  if (input.dataType === undefined) missing.push('dataType');
  else if (input.dataType !== 'real') invalid.push('dataType');

  const source = input.source;
  if (source === undefined) {
    missing.push('source');
  } else if (!source || typeof source !== 'object' || Array.isArray(source)) {
    invalid.push('source');
  } else {
    if (source.provider === undefined) missing.push('source.provider');
    else if (source.provider !== 'NASA/JPL SBDB') invalid.push('source.provider');

    if (source.url === undefined) {
      missing.push('source.url');
    } else {
      let sourceUrl;
      try {
        sourceUrl = new URL(source.url);
      } catch {
        invalid.push('source.url');
      }
      if (sourceUrl && (sourceUrl.protocol !== 'https:' || !['ssd-api.jpl.nasa.gov', 'ssd.jpl.nasa.gov'].includes(sourceUrl.hostname.toLowerCase()))) {
        invalid.push('source.url');
      }
    }

    if (source.retrievedAt === undefined) missing.push('source.retrievedAt');
    else if (!isValidIsoTimestamp(source.retrievedAt)) invalid.push('source.retrievedAt');

    if (source.verified === undefined) missing.push('source.verified');
    else if (source.verified !== true) invalid.push('source.verified');
  }

  if (input.orbitEpochJD === undefined) missing.push('orbitEpochJD');
  else if (typeof input.orbitEpochJD !== 'number' || !Number.isFinite(input.orbitEpochJD) || input.orbitEpochJD < 2_000_000 || input.orbitEpochJD > 3_000_000) invalid.push('orbitEpochJD');

  if (input.orbitEpochScale === undefined) missing.push('orbitEpochScale');
  else if (input.orbitEpochScale !== 'TDB') invalid.push('orbitEpochScale');

  if (input.orbitUnits === undefined) {
    for (const feature of ML_FEATURES) missing.push(`orbitUnits.${feature}`);
  } else if (!input.orbitUnits || typeof input.orbitUnits !== 'object' || Array.isArray(input.orbitUnits)) {
    invalid.push('orbitUnits');
  } else {
    for (const feature of ML_FEATURES) {
      const unit = input.orbitUnits[feature];
      if (unit === undefined) missing.push(`orbitUnits.${feature}`);
      else if (unit !== ML_UNITS[feature]) invalid.push(`orbitUnits.${feature}`);
    }
  }

  const features = {};
  for (const feature of ML_FEATURES) {
    const value = valueFromObject(input, feature);
    if (value === undefined) {
      missing.push(feature);
      continue;
    }
    if (typeof value !== 'number' || !Number.isFinite(value)) {
      invalid.push(feature);
      continue;
    }
    features[feature] = value;
    if (!RANGES[feature](value)) invalid.push(feature);
  }

  const hasFinite = (key) => typeof features[key] === 'number' && Number.isFinite(features[key]);
  if (hasFinite('q') && hasFinite('a') && hasFinite('e') && RANGES.q(features.q) && RANGES.a(features.a) && RANGES.e(features.e)) {
    const expectedQ = features.a * (1 - features.e);
    const toleranceQ = Math.max(1e-6, features.a * 0.005);
    if (Math.abs(features.q - expectedQ) > toleranceQ) invalid.push('q');
  }
  if (hasFinite('per') && hasFinite('a') && RANGES.per(features.per) && RANGES.a(features.a)) {
    const expectedPeriod = 365.2568983 * features.a ** 1.5;
    if (Math.abs(features.per - expectedPeriod) / expectedPeriod > 0.02) invalid.push('per');
  }

  const uniqueMissing = [...new Set(missing)];
  const uniqueInvalid = [...new Set(invalid)];
  const eligible = uniqueMissing.length === 0 && uniqueInvalid.length === 0;
  const result = {
    eligible,
    missing: uniqueMissing,
    invalid: uniqueInvalid,
    reason: reasonFor(uniqueMissing, uniqueInvalid),
  };
  if (eligible) result.features = Object.fromEntries(ML_FEATURES.map((key) => [key, features[key]]));
  return result;
}

/** Validate a standalone ordered feature vector without provenance metadata. */
export function validateFeatureVector(features) {
  const missing = [];
  const invalid = [];
  if (!features || typeof features !== 'object' || Array.isArray(features)) {
    return { valid: false, missing: [], invalid: ['features'], reason: 'O vetor de features deve ser um objeto.' };
  }

  for (const feature of ML_FEATURES) {
    if (!OWN(features, feature) || features[feature] === undefined) {
      missing.push(feature);
      continue;
    }
    const value = features[feature];
    if (typeof value !== 'number' || !Number.isFinite(value) || !RANGES[feature](value)) invalid.push(feature);
  }
  if (['a', 'e', 'q'].every((key) => typeof features[key] === 'number' && Number.isFinite(features[key]) && RANGES[key](features[key]))) {
    const tolerance = Math.max(1e-6, features.a * 0.005);
    if (Math.abs(features.q - features.a * (1 - features.e)) > tolerance) invalid.push('q');
  }
  if (['a', 'per'].every((key) => typeof features[key] === 'number' && Number.isFinite(features[key]) && RANGES[key](features[key]))) {
    const expected = 365.2568983 * features.a ** 1.5;
    if (Math.abs(features.per - expected) / expected > 0.02) invalid.push('per');
  }
  const uniqueMissing = [...new Set(missing)];
  const uniqueInvalid = [...new Set(invalid)];
  return {
    valid: uniqueMissing.length === 0 && uniqueInvalid.length === 0,
    missing: uniqueMissing,
    invalid: uniqueInvalid,
    reason: reasonFor(uniqueMissing, uniqueInvalid),
  };
}
