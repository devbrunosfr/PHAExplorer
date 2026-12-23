import { getMLFeatures } from './mlContract.js';
import { NEO_DATA } from './asteroidData.js';
import embeddedSnapshot from '../data/snapshot/asteroids.snapshot.json' with { type: 'json' };
import embeddedManifest from '../data/snapshot/asteroids.manifest.json' with { type: 'json' };

export const CATALOG_LIMIT = 32;
export const SELECTION_MODE = 'first_32_eligible_sorted_by_spkid';

export function normalizeSpkid(value) {
  const text = String(value ?? '').trim();
  if (!/^\d+$/.test(text)) return null;
  return text.replace(/^0+(?=\d)/, '');
}

export function selectCatalog(records, manifest = {}) {
  const valid = [], discarded = [], ids = new Set();
  for (const record of records) {
    const id = normalizeSpkid(record?.spkid ?? record?.id);
    const eligibility = getMLFeatures(record);
    let reasons = [];
    if (record?.dataType !== 'real') reasons.push('not_real');
    if (!id) reasons.push('invalid_spkid');
    if (record?.phaOfficial !== true || record?.neoOfficial !== true || !['an', 'au'].includes(record?.kind)) reasons.push('not_official_nea_pha');
    if (!eligibility.eligible) reasons.push(eligibility.reason || 'ineligible_features');
    if (id && ids.has(id)) reasons.push('duplicate_spkid');
    if (reasons.length) discarded.push({ id, reasons });
    else {
      ids.add(id);
      valid.push({ ...record, id, spkid: id });
    }
  }
  valid.sort((a, b) => {
    const left = BigInt(a.spkid), right = BigInt(b.spkid);
    return left < right ? -1 : left > right ? 1 : 0;
  });
  const objects = valid.slice(0, CATALOG_LIMIT);
  for (const obj of valid.slice(CATALOG_LIMIT)) discarded.push({ id: obj.id, reasons: ['outside_visual_limit_after_sort'] });
  return {
    objects,
    dataset: {
      ...manifest, selectionMode: SELECTION_MODE, requestedCount: CATALOG_LIMIT,
      returnedCount: objects.length, finalIds: objects.map((obj) => obj.id),
      clientReceivedCount: records.length, clientDiscarded: discarded,
      insufficientReason: objects.length < CATALOG_LIMIT ? 'Menos de 32 PHAs reais elegíveis; nenhum objeto fictício foi acrescentado.' : null,
    },
  };
}

async function readSnapshot(fetchImpl, signal) {
  const manifestResponse = await fetchImpl('./data/asteroids.manifest.json', { signal, cache: 'no-cache' });
  if (!manifestResponse.ok) throw new Error(`manifest_http_${manifestResponse.status}`);
  const manifest = await manifestResponse.json();
  const snapshotResponse = await fetchImpl('./data/asteroids.snapshot.json', { signal, cache: 'no-cache' });
  if (!snapshotResponse.ok) throw new Error(`snapshot_http_${snapshotResponse.status}`);
  const bytes = await snapshotResponse.arrayBuffer();
  const digest = await globalThis.crypto.subtle.digest('SHA-256', bytes);
  const actual = 'sha256:' + [...new Uint8Array(digest)].map((v) => v.toString(16).padStart(2, '0')).join('');
  if (actual !== manifest.snapshotHash) throw new Error('snapshot_hash_mismatch');
  const snapshot = JSON.parse(new TextDecoder().decode(bytes));
  if (snapshot.schemaVersion !== 2 || !Array.isArray(snapshot.objects)) throw new Error('snapshot_schema_invalid');
  const result = selectCatalog(snapshot.objects, manifest);
  if (JSON.stringify(result.dataset.finalIds) !== JSON.stringify(manifest.finalIds)) throw new Error('snapshot_ids_mismatch');
  return { ...result, mode: 'real', origin: 'local_verified_snapshot', integrityVerified: true };
}

export async function loadCatalog({ fetchImpl = globalThis.fetch, timeoutMs = 3500 } = {}) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await readSnapshot(fetchImpl, controller.signal);
  } catch (error) {
    // Cópia embutida gerada do MESMO snapshot validado no build: permite reload sem servidor de dados.
    const result = selectCatalog(embeddedSnapshot.objects, embeddedManifest);
    if (result.objects.length) return {
      ...result, mode: 'real', origin: 'embedded_validated_snapshot', integrityVerified: false,
      warning: `Snapshot datado embutido no build; consulta de arquivos indisponível (${error.message}).`,
    };
    return { ...result, mode: 'real', origin: 'insufficient', warning: 'Nenhum PHA real elegível disponível.' };
  } finally {
    clearTimeout(timeout);
  }
}

export function demonstrationCatalog() {
  return {
    objects: NEO_DATA.map((obj) => ({ ...obj, phaOfficial: null, neoOfficial: null, ml: { eligible: false, status: 'ineligible' } })),
    mode: 'demonstration', origin: 'separate_demonstration_fallback',
    dataset: { requestedCount: 32, returnedCount: 0, demonstrationCount: NEO_DATA.length, finalIds: [], selectionMode: 'explicit_demonstration', snapshotHash: null },
    warning: 'Modo demonstrativo separado. Não contém observações reais e não envia objetos à API ML.',
  };
}
