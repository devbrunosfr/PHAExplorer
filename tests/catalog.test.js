import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { selectCatalog, loadCatalog, demonstrationCatalog, CATALOG_LIMIT } from '../js/asteroidCatalog.js';
import { ML_FEATURES, getMLFeatures } from '../js/mlContract.js';
import { positionAtTrueAnomaly, solveKepler, trueAnomalyAt, propagatedPosition, visualOrbit } from '../js/orbitalMechanics.js';
import { createAsteroid, disposeBody } from '../js/celestialBodies.js';
import { createOrbitLine } from '../js/scene.js';

const bytes = readFileSync(new URL('../public/data/asteroids.snapshot.json', import.meta.url));
const snapshot = JSON.parse(bytes);
const manifest = JSON.parse(readFileSync(new URL('../public/data/asteroids.manifest.json', import.meta.url)));
const first = snapshot.objects[0];

test('snapshot contém exatamente32 IDs reais oficiais NEA/PHA elegíveis e fonte/época/unidades', () => {
  assert.equal(snapshot.objects.length, CATALOG_LIMIT);
  assert.equal(new Set(snapshot.objects.map((obj) => obj.id)).size,32);
  for (const obj of snapshot.objects) {
    assert.equal(obj.dataType,'real'); assert.equal(obj.phaOfficial,true); assert.equal(obj.neoOfficial,true);
    assert.equal(getMLFeatures(obj).eligible,true);
    assert.deepEqual(Object.keys(obj.orbit), ML_FEATURES);
  }
});

test('SHA-256 verifica bytes exatos e cópia embutida idêntica', () => {
  assert.equal('sha256:' + createHash('sha256').update(bytes).digest('hex'),manifest.snapshotHash);
  assert.deepEqual(readFileSync(new URL('../data/snapshot/asteroids.snapshot.json', import.meta.url)), bytes);
  assert.deepEqual(manifest.finalIds,snapshot.objects.map((obj) => obj.id));
  assert.ok(manifest.retrievedAt); assert.ok(manifest.endpoint); assert.ok(manifest.pages.length >= 1);
  assert.equal(manifest.receivedCount - manifest.discardedCount,32);
});

test('payload>32 recebe ordenação numérica estável e limite32 sem simulado', () => {
  const rows = Array.from({length:80},(_,i) => ({...structuredClone(first),id:String(90000000+i),spkid:String(90000000+i)}));
  const expected = rows.slice(0,32).map((obj) => obj.id);
  rows.reverse(); rows.push(demonstrationCatalog().objects[0]);
  const result = selectCatalog(rows);
  assert.deepEqual(result.dataset.finalIds,expected);
  assert.equal(result.objects.length,32); assert.equal(result.dataset.clientDiscarded.length,49);
});

test('menos de32 mantém contagem real sem completar com fictícios e descarta duplicados', () => {
  const result = selectCatalog([...snapshot.objects.slice(0,4),first,demonstrationCatalog().objects[0]]);
  assert.equal(result.objects.length,4); assert.ok(result.dataset.insufficientReason);
  assert.equal(result.dataset.clientDiscarded.length,2);
});

test('registro sem feature ou rótulo oficial inválido não entra no conjunto real', () => {
  const invalid = structuredClone(first); delete invalid.orbit.w;
  const notOfficial = {...first,phaOfficial:false};
  assert.equal(selectCatalog([invalid,notOfficial]).objects.length,0);
});

test('fallback offline usa snapshot real embutido e nunca mistura os5 demonstrativos', async () => {
  const catalog = await loadCatalog({ fetchImpl: async () => { throw new Error('network offline'); }});
  assert.equal(catalog.objects.length,32); assert.equal(catalog.mode,'real');
  assert.equal(catalog.origin,'embedded_validated_snapshot');
  assert.ok(catalog.objects.every((obj) => obj.dataType === 'real'));
  assert.equal(demonstrationCatalog().objects.length,5);
  assert.equal(demonstrationCatalog().dataset.returnedCount,0);
});

test('carregamento do snapshot valida hash SHA-256 antes de usá-lo', async () => {
  const catalog = await loadCatalog({fetchImpl: async (url) => {
    if (url.includes('manifest')) return {ok:true,json:async () => manifest};
    return {ok:true,arrayBuffer:async () => bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength)};
  }});
  assert.equal(catalog.integrityVerified,true); assert.equal(catalog.objects.length,32);
});

test('Kepler resolve excentricidade alta, mantém período e rotação ω/nodo/inclinação', () => {
  for (const eccentricity of [0,.2,.9,.99]) {
    const E = solveKepler(1.2,eccentricity);
    assert.ok(Math.abs(E-eccentricity*Math.sin(E)-1.2)<1e-9);
  }
  const o = {a:1,e:0,i:0,om:0,w:90,ma:0,per:365.2568983};
  const p = positionAtTrueAnomaly(o,0,1);
  assert.ok(Math.abs(p.x)<1e-10); assert.ok(Math.abs(p.z+1)<1e-10);
  const epoch = first.orbitEpochJD;
  const a = propagatedPosition(first.orbit,epoch,epoch);
  const b = propagatedPosition(first.orbit,epoch,epoch+first.orbit.per);
  assert.ok(Math.hypot(a.x-b.x,a.y-b.y,a.z-b.z)<1e-8);
});

test('cada órbita e corpo mantêm ID; 32 meshes compartilham geometria e material', () => {
  const bodies=snapshot.objects.map(createAsteroid);
  assert.equal(bodies.length,32);
  for (const [index,body] of bodies.entries()) {
    assert.equal(body.name,manifest.finalIds[index]);
    assert.equal(body.children[0].geometry,bodies[0].children[0].geometry);
    assert.equal(body.children[0].material,bodies[0].children[0].material);
    const orbit = createOrbitLine(visualOrbit(body.userData.neo.orbit));
    orbit.userData.objectId=body.name;
    assert.equal(orbit.userData.objectId,body.userData.neo.id);
    assert.equal(orbit.geometry.attributes.position.count,161);
    orbit.geometry.dispose();orbit.material.dispose();disposeBody(body);
  }
});

test('orquestração não solicita rede no loop e UI declara posição/limitação/acessibilidade', () => {
  const main=readFileSync(new URL('../js/main.js',import.meta.url),'utf8');
  const animation=main.slice(main.indexOf('function animate('),main.indexOf('async function initialize('));
  assert.doesNotMatch(animation,/fetch\(|classify\(|health\(/);
  assert.match(main,/slice\(0, CATALOG_LIMIT\)/);
  const html=readFileSync(new URL('../index.html',import.meta.url),'utf8');
  assert.match(html,/aria-live="polite"/);assert.match(html,/Selecionar um corpo por nome/);
  assert.match(html,/PHA oficial e predição ML são campos distintos/);
  assert.match(html,/não é efeméride operacional/);
});
