import * as THREE from 'three';
import { createExplorerScene, createOrbitLine, resizeRenderer, disposeScene } from './scene.js';
import { createCamera, focusCameraOn, resetCamera } from './camera.js';
import { createSun, createEarth, createAsteroid, createMarker, disposeBody } from './celestialBodies.js';
import { createInteractionController } from './interactions.js';
import { createUI, initTheme } from './ui.js';
import { loadCatalog, demonstrationCatalog, CATALOG_LIMIT } from './asteroidCatalog.js';
import { createMLService, createSelectionGuard } from './mlService.js';
import { visualOrbit, dateToJulian, propagatedPosition, positionAtTrueAnomaly, SIMULATION_DAYS_PER_SECOND } from './orbitalMechanics.js';
import { createZoomSignature } from './zoomSignature.js';
import { createAssistantUI } from './assistant.js';

const container = document.querySelector('#scene-container');
const labelsContainer = document.querySelector('#scene-labels');
const catalogMode = document.querySelector('#catalog-mode');
const temporaryModeOption = document.querySelector('#temporary-mode-option');
const clearTemporaryButton = document.querySelector('#clear-temporary');
const reloadButton = document.querySelector('#reload-app');
const MAX_TEMPORARY_BODIES = 12;
// O navegador pode restaurar o valor antigo de um <select> durante o refresh.
// A cena é volátil, portanto cada carregamento começa obrigatoriamente nos PHAs oficiais.
if (catalogMode) catalogMode.value = 'real';
if (temporaryModeOption) {
  temporaryModeOption.hidden = true;
  temporaryModeOption.disabled = true;
}
const state = {
  // A preferência de movimento reduzido não deve deixar a experiência parada.
  // O usuário ainda pode pausar explicitamente pelo dock ou pela tecla espaço.
  paused: false, speed: 1, orbits: true, labels: true, markers: true, autoRotate: false,
  selected: null, elapsedDays: 0, baseDate: new Date(), mode: 'real', following: null,
};
let camera, controls, renderer, scene, celestialGroup, orbitsGroup, markersGroup;
let bodies = [], neoBodies = [], realCatalog, animationId, lastTime = 0, selectionController, zoomSignature;
let temporaryBodies = [];
const temporaryCreationQueue = [];
let temporaryCreationBusy = false;
let temporaryCreationTimer = null;
let temporaryWaitResolve = null;
let temporaryGeneration = 0;
let temporaryCurrentId = null;
let temporaryNotice = '';
let modeChangeVersion = 0;
let activeCatalog = null;
const labels = new Map();
const ml = createMLService();
const selectionGuard = createSelectionGuard();
const scratch = new THREE.Vector3();
const projection = new THREE.Vector3();
const targetDelta = new THREE.Vector3();
const followTarget = new THREE.Vector3();

initTheme();
const ui = createUI({
  onPauseToggle: () => { state.paused = !state.paused; ui.setPaused(state.paused); },
  onSpeedChange: (value) => { state.speed = value; },
  onReset: () => { state.following = null; state.elapsedDays = 0; if (controls) resetCamera(camera, controls); },
  onFocus: () => focusSelected(),
  onAnalyze: () => analyzeSelected(true),
  onPick: (id) => selectBody(bodies.find((body) => body.name === id) || null),
  onModeChange: (mode) => {
    modeChangeVersion += 1;
    if (!realCatalog) return;
    if (mode === 'temporary') showTemporaryScene();
    else {
      hideTemporaryScene();
      installCatalog(mode === 'demo' ? demonstrationCatalog() : realCatalog);
    }
  },
  onLayerToggle: (layer, button) => {
    state[layer] = !state[layer];
    ui.setLayerState(button, state[layer]);
    if (layer === 'orbits' && orbitsGroup) orbitsGroup.visible = state.orbits;
    if (layer === 'markers' && markersGroup) markersGroup.visible = state.markers;
    if (layer === 'labels') labelsContainer.style.display = state.labels ? '' : 'none';
  },
});
ui.setPaused(state.paused);
let assistantUI = { setOpen: () => {} };
try {
  assistantUI = createAssistantUI({ onFocus: focusAssistantObject, onCreate: createTemporaryAsteroid });
} catch (error) {
  console.warn('Assistente indisponível; mantendo a cena 3D ativa.', error);
}

function focusAssistantObject(objectId) {
  const body = bodies.find((candidate) => candidate?.userData?.neo?.id === String(objectId));
  if (!body) return;
  selectBody(body);
  focusSelected();
  assistantUI?.setOpen(false);
}

function enterTemporaryScene() {
  if (state.mode === 'temporary') return;
  state.mode = 'temporary';
  selectBody(null);
  for (const body of neoBodies) {
    body.visible = false;
    body.userData.orbitLine.visible = false;
    body.userData.marker.visible = false;
    labels.get(body).style.display = 'none';
  }
  bodies = [sun, earth, ...temporaryBodies];
  const status = document.querySelector('#temporary-scene-status');
  status.hidden = false;
  status.textContent = 'CENA 3D TEMPORÁRIA · somente Sol, Terra e solicitações';
}

function hideTemporaryScene() {
  if (state.mode !== 'temporary') return;
  selectBody(null);
  for (const body of temporaryBodies) {
    body.visible = false;
    body.userData.orbitLine.visible = false;
    body.userData.marker.visible = false;
    labels.get(body).style.display = 'none';
  }
  for (const body of neoBodies) {
    body.visible = true;
    body.userData.orbitLine.visible = state.orbits;
    body.userData.marker.visible = state.markers;
    labels.get(body).style.display = '';
  }
  state.mode = activeCatalog?.mode || realCatalog?.mode || 'real';
  bodies = [sun, earth, ...neoBodies];
  document.querySelector('#temporary-scene-status').hidden = true;
  ui.updateSelection(null);
}

function showTemporaryScene() {
  if (!temporaryBodies.length) return;
  enterTemporaryScene();
  for (const body of temporaryBodies) {
    body.visible = true;
    body.userData.orbitLine.visible = state.orbits;
    body.userData.marker.visible = state.markers;
    labels.get(body).style.display = '';
  }
  bodies = [sun, earth, ...temporaryBodies];
  ui.setTemporaryScene(bodies);
}

function setTemporaryLoading(visible, object = null) {
  const loading = document.querySelector('#temporary-loading');
  const label = document.querySelector('#temporary-loading-label');
  if (!loading) return;
  loading.hidden = !visible;
  loading.setAttribute('aria-busy', String(visible));
  if (visible && label) label.textContent = `Calculando órbita NASA/JPL · ${object?.name || object?.id || 'objeto'}…`;
}

function validateTemporaryObject(object) {
  if (!object || typeof object !== 'object' || Array.isArray(object)) throw new Error('O resultado temporário não é um objeto válido.');
  const id = String(object.id ?? '');
  if (!/^\d{1,20}$/.test(id) || typeof object.name !== 'string' || !object.name.trim() || object.name.length > 160) {
    throw new Error('A identidade NASA/JPL do objeto temporário é inválida.');
  }
  if (object.dataType !== 'real' || !object.orbit || typeof object.orbit !== 'object' || Array.isArray(object.orbit)) {
    throw new Error('O esquema de dados reais ou os elementos orbitais estão ausentes.');
  }
  const orbit = object.orbit;
  const fields = ['a', 'e', 'i', 'om', 'w', 'ma', 'q', 'per'];
  if (!fields.every((field) => typeof orbit[field] === 'number' && Number.isFinite(orbit[field]))) {
    throw new Error('Os elementos orbitais estão incompletos ou não são numéricos.');
  }
  if (orbit.a <= 0 || orbit.e < 0 || orbit.e >= 1 || orbit.q <= 0 || orbit.per <= 0 ||
      typeof object.orbitEpochJD !== 'number' || !Number.isFinite(object.orbitEpochJD)) {
    throw new Error('Os elementos orbitais estão fora do intervalo suportado.');
  }
  const spkid = String(object.spkid ?? id);
  if (!/^\d{1,20}$/.test(spkid)) throw new Error('O SPK ID do objeto temporário é inválido.');
  return { ...object, id, spkid, name: object.name.trim(), dataType: 'real' };
}

function updateTemporaryControls(message = temporaryNotice) {
  const count = temporaryBodies.length;
  const pending = temporaryCreationQueue.length + (temporaryCreationBusy ? 1 : 0);
  const status = document.querySelector('#temporary-scene-status');
  if (status) {
    status.hidden = !(count || pending || message);
    status.textContent = message || `${count} objeto${count === 1 ? '' : 's'} temporário${count === 1 ? '' : 's'} · limite ${MAX_TEMPORARY_BODIES}${pending ? ` · ${pending} em fila` : ''}`;
  }
  if (clearTemporaryButton) clearTemporaryButton.hidden = !(count || pending);
  if (temporaryModeOption) {
    temporaryModeOption.hidden = !(count || pending);
    temporaryModeOption.disabled = !(count || pending);
    temporaryModeOption.textContent = `Temporária · ${count} objeto${count === 1 ? '' : 's'}`;
  }
}

async function processTemporaryCreationQueue() {
  if (temporaryCreationBusy || !temporaryCreationQueue.length) return;
  temporaryCreationBusy = true;
  const task = temporaryCreationQueue.shift();
  const { card, modeVersion } = task;
  const object = card?.temporary_object;
  temporaryCurrentId = String(object?.id ?? '');
  const generation = temporaryGeneration;
  setTemporaryLoading(true, object);
  try {
    // A pequena espera torna visível a preparação orbital em vez de criar o corpo instantaneamente.
    await new Promise((resolve) => {
      temporaryWaitResolve = resolve;
      temporaryCreationTimer = setTimeout(() => {
        temporaryCreationTimer = null;
        temporaryWaitResolve = null;
        resolve();
      }, 1700);
    });
    if (generation !== temporaryGeneration) return;
    const validated = validateTemporaryObject(object);
    if (temporaryBodies.some((body) => body.userData.neo?.id === validated.id)) return;
    if (temporaryBodies.length >= MAX_TEMPORARY_BODIES) throw new Error(`Limite de ${MAX_TEMPORARY_BODIES} objetos temporários atingido. Limpe a cena antes de adicionar outros.`);
    const body = createAsteroid(validated);
    temporaryNotice = '';
    body.userData.temporary = true;
    body.userData.orbit = visualOrbit(validated.orbit);
    body.userData.orbitLine = createOrbitLine(body.userData.orbit, 0x79e0b2);
    body.userData.orbitLine.userData.objectId = validated.id;
    celestialGroup.add(body);
    orbitsGroup.add(body.userData.orbitLine);
    addPresentation(body);
    temporaryBodies.push(body);
    const shouldShowTemporary = catalogMode.value === 'temporary' || modeChangeVersion === modeVersion;
    if (shouldShowTemporary) {
      catalogMode.value = 'temporary';
      showTemporaryScene();
      // O corpo fica selecionado para preencher o painel, mas a câmera entra na visão inicial.
      selectBody(body);
      state.following = null;
      if (controls) resetCamera(camera, controls);
    } else {
      body.visible = false;
      body.userData.orbitLine.visible = false;
      body.userData.marker.visible = false;
      labels.get(body).style.display = 'none';
    }
    updateTemporaryControls();
  } catch (error) {
    console.warn('Criação temporária recusada:', error);
    temporaryNotice = error.message || 'Não foi possível criar o objeto temporário.';
    updateTemporaryControls();
  } finally {
    if (generation === temporaryGeneration) {
      setTemporaryLoading(false);
      temporaryCreationBusy = false;
      temporaryCurrentId = null;
      updateTemporaryControls();
      if (temporaryCreationQueue.length) processTemporaryCreationQueue();
    }
  }
}

function createTemporaryAsteroid(card) {
  const object = card?.temporary_object;
  if (!object?.id || String(object.id) === temporaryCurrentId || temporaryBodies.some((body) => body.userData.neo?.id === String(object.id)) || temporaryCreationQueue.some((item) => String(item.card?.temporary_object?.id) === String(object.id))) return;
  if (temporaryBodies.length + temporaryCreationQueue.length + Number(temporaryCreationBusy) >= MAX_TEMPORARY_BODIES) {
    updateTemporaryControls(`Limite de ${MAX_TEMPORARY_BODIES} objetos temporários atingido. Limpe a cena antes de adicionar outros.`);
    return;
  }
  temporaryNotice = '';
  temporaryCreationQueue.push({ card, modeVersion: modeChangeVersion });
  updateTemporaryControls();
  processTemporaryCreationQueue();
}

function discardTemporaryObjects() {
  temporaryGeneration += 1;
  if (temporaryCreationTimer) clearTimeout(temporaryCreationTimer);
  temporaryCreationTimer = null;
  temporaryWaitResolve?.();
  temporaryWaitResolve = null;
  temporaryCreationQueue.length = 0;
  temporaryCreationBusy = false;
  temporaryCurrentId = null;
  temporaryNotice = '';
  setTemporaryLoading(false);
  if (temporaryBodies.includes(state.selected)) selectBody(null);
  for (const body of temporaryBodies) {
    celestialGroup?.remove(body);
    const line = body.userData.orbitLine;
    if (line) {
      orbitsGroup?.remove(line);
      line.geometry?.dispose();
      line.material?.dispose();
    }
    const marker = body.userData.marker;
    if (marker) {
      markersGroup?.remove(marker);
      marker.material?.dispose();
    }
    labels.get(body)?.remove();
    labels.delete(body);
    disposeBody(body);
  }
  temporaryBodies = [];
  const restoreCatalog = activeCatalog || realCatalog;
  if (state.mode === 'temporary' && restoreCatalog) {
    state.mode = restoreCatalog.mode;
    installCatalog(restoreCatalog);
    catalogMode.value = restoreCatalog.mode === 'demonstration' ? 'demo' : 'real';
  } else {
    if (state.mode === 'temporary') state.mode = restoreCatalog?.mode || 'real';
    bodies = [sun, earth, ...neoBodies];
    updateTemporaryControls();
  }
  updateTemporaryControls();
}
clearTemporaryButton?.addEventListener('click', discardTemporaryObjects);
reloadButton?.addEventListener('click', () => window.location.reload());

function focusSelected() {
  if (!state.selected || !camera) return;
  // Focar reposiciona e mantém o objeto no enquadramento enquanto ele orbita.
  state.following = state.selected;
  focusCameraOn(camera, controls, state.selected);
}

async function analyzeSelected(force = false) {
  const object = state.selected?.userData.neo;
  if (!object) return;
  selectionController?.abort();
  selectionController = new AbortController();
  const token = selectionGuard.next(object.id);
  ui.updateML({ status: 'loading' }, object);
  const result = await ml.classify(object, { signal: selectionController.signal, force });
  if (!selectionGuard.isCurrent(token) || state.selected?.name !== object.id) return;
  ui.updateML(result, object);
  if (result.status === 'success') ui.setConnectionStatus(`ML ${result.data.model_version || 'DISPONÍVEL'}`);
  else if (result.status !== 'ineligible') ui.setConnectionStatus('ML INDISPONÍVEL', 'warning');
}

function selectBody(body) {
  if (state.selected === body) return;  // Deduplicar cliques repetidos, inclusive durante loading.
  selectionController?.abort();
  selectionGuard.invalidate();
  state.following = null;
  const oldHalo = state.selected?.children.find((child) => child.userData.isSelectionHalo);
  if (oldHalo) oldHalo.visible = false;
  state.selected = body;
  const halo = body?.children.find((child) => child.userData.isSelectionHalo);
  if (halo) halo.visible = true;
  ui.updateSelection(body);
  if (body) ui.setPanelCollapsed(false);
  if (body?.userData.neo) void analyzeSelected();
}

function addPresentation(body) {
  const label = document.createElement('div');
  label.className = `scene-label ${body.userData.type === 'neo' ? 'is-neo' : 'is-primary'}`;
  label.textContent = body.userData.label;
  labelsContainer.append(label);
  labels.set(body, label);
  const marker = createMarker();
  body.userData.marker = marker;
  marker.userData.offsetY = body.userData.radius + .14;
  markersGroup.add(marker);
}

function removeAsteroids() {
  for (const body of neoBodies) {
    celestialGroup.remove(body);
    orbitsGroup.remove(body.userData.orbitLine);
    body.userData.orbitLine.geometry.dispose();
    body.userData.orbitLine.material.dispose();
    markersGroup.remove(body.userData.marker);
    body.userData.marker.material.dispose();
    labels.get(body)?.remove();
    labels.delete(body);
    disposeBody(body);
  }
  neoBodies = [];
}

function installCatalog(catalog) {
  if (state.mode === 'temporary') hideTemporaryScene();
  selectBody(null);
  removeAsteroids();
  activeCatalog = catalog;
  state.mode = catalog.mode;
  for (const object of catalog.objects.slice(0, CATALOG_LIMIT)) {
    const body = createAsteroid(object);
    body.userData.orbit = visualOrbit(object.orbit);
    body.userData.orbitLine = createOrbitLine(body.userData.orbit, 0x4c8daf);
    body.userData.orbitLine.userData.objectId = object.id;
    celestialGroup.add(body);
    orbitsGroup.add(body.userData.orbitLine);
    neoBodies.push(body);
    addPresentation(body);
  }
  bodies = [sun, earth, ...neoBodies];
  ui.setCatalog(catalog, bodies);
  if (matchMedia('(max-width: 780px)').matches) ui.setPanelCollapsed(true);
}

let sun, earth;
const earthOrbit = { a: 1, e: .0167, i: 0, om: 0, w: 0, ma: 100, per: 365.2568983 };
const earthEpoch = 2451545;

function animate(now) {
  animationId = requestAnimationFrame(animate);
  const delta = Math.min((now - (lastTime || now)) / 1000, .05);
  lastTime = now;
  const simulationDelta = state.paused ? 0 : delta * state.speed;
  state.elapsedDays += simulationDelta * SIMULATION_DAYS_PER_SECOND;
  const jd = dateToJulian(state.baseDate) + state.elapsedDays;
  sun.rotation.y += simulationDelta * .045;
  propagatedPosition(earthOrbit, earthEpoch, jd, 5.7, earth.position);
  earth.children[0].rotation.y += simulationDelta * .55;
  const activeAsteroids = state.mode === 'temporary' ? temporaryBodies : neoBodies;
  for (const body of activeAsteroids) {
    const object = body.userData.neo;
    if (object.dataType === 'real') propagatedPosition(object.orbit, object.orbitEpochJD, jd, 5.7, body.position);
    else positionAtTrueAnomaly(body.userData.orbit, (object.orbit.phaseDeg * Math.PI / 180) + state.elapsedDays * object.orbit.speed / 5, 5.7, body.position);
    body.children[0].rotation.y += simulationDelta * .18;
    body.children[0].rotation.x += simulationDelta * .12;
  }
  if (state.following) {
    state.following.getWorldPosition(followTarget);
    targetDelta.copy(followTarget).sub(controls.target);
    camera.position.add(targetDelta);
    controls.target.copy(followTarget);
  }
  // A rotação automática só pode ser habilitada pelo botão da interface.
  // A ativação explícita do usuário tem precedência sobre a preferência de
  // movimento reduzido; sem o botão, a câmera permanece parada por padrão.
  controls.autoRotate = state.autoRotate && !state.paused;
  controls.update();
  zoomSignature?.update({
    distance: camera.position.distanceTo(controls.target),
    minDistance: controls.minDistance,
    maxDistance: controls.maxDistance,
    time: now,
  });
  let index = 0;
  for (const body of bodies) {
    body.userData.marker.position.copy(body.position);
    body.userData.marker.position.y += body.userData.marker.userData.offsetY;
    const element = labels.get(body);
    body.getWorldPosition(scratch);
    projection.copy(scratch).project(camera);
    const show = state.labels && projection.z > -1 && projection.z < 1 &&
      (body.userData.type !== 'neo' || body === state.selected || index < (matchMedia('(max-width: 780px)').matches ? 4 : 7));
    element.style.display = show ? '' : 'none';
    if (show) {
      element.style.left = `${(projection.x * .5 + .5) * container.clientWidth}px`;
      element.style.top = `${(-projection.y * .5 + .5) * container.clientHeight}px`;
      element.classList.toggle('is-selected', body === state.selected);
    }
    index += 1;
  }
  if (now - (state.lastDateUpdate || 0) > 500) {
    ui.setSimulationDate(new Date(state.baseDate.getTime() + state.elapsedDays * 86400000));
    state.lastDateUpdate = now;
  }
  renderer.render(scene, camera);
}

async function initialize() {
  ui.setLoadingLabel('Validando snapshot NASA/JPL…');
  realCatalog = await loadCatalog();
  const api = createExplorerScene(container);
  if (!api.renderer) {
    document.querySelector('#webgl-fallback').hidden = false;
    ui.setConnectionStatus('WEBGL INDISPONÍVEL', 'warning');
    ui.finishLoading();
    return;
  }
  ({ scene, renderer, celestialGroup, orbitsGroup, markersGroup } = api);
  ({ camera, controls } = createCamera(api.canvas));
  scene.add(camera);
  camera.position.set(24, 19, 28);
  controls.maxDistance = 110;
  camera.far = 250;
  controls.saveState();
  const resize = () => {
    resizeRenderer(renderer, camera, container);
    zoomSignature?.updateTargets();
  };
  new ResizeObserver(resize).observe(container);
  window.addEventListener('resize', resize);
  ui.onResize(resize);
  resize();
  zoomSignature = createZoomSignature({ camera });
  sun = createSun();
  earth = createEarth();
  celestialGroup.add(sun, earth);
  orbitsGroup.add(createOrbitLine(earthOrbit, 0x6cdbff));
  addPresentation(sun);
  addPresentation(earth);
  installCatalog(realCatalog);
  createInteractionController({ canvas: api.canvas, camera, getPickables: () => bodies,
    onSelect: selectBody, onFocus: (body) => { selectBody(body); focusSelected(); } });
  api.canvas.setAttribute('aria-label', 'Cena 3D. Setas esquerda e direita selecionam cada corpo. F foca; R retorna; espaço pausa. Todos os corpos também estão na lista acessível.');
  api.canvas.setAttribute('aria-keyshortcuts', 'ArrowLeft ArrowRight F R Space');
  api.canvas.addEventListener('keydown', (event) => {
    let index = bodies.indexOf(state.selected);
    if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
      event.preventDefault();
      index = (index + (event.key === 'ArrowRight' ? 1 : -1) + bodies.length) % bodies.length;
      selectBody(bodies[index]);
    } else if (event.key.toLowerCase() === 'f') { event.preventDefault(); focusSelected(); }
    else if (event.key.toLowerCase() === 'r') { event.preventDefault(); state.following = null; resetCamera(camera, controls); }
    else if (event.key === ' ') { event.preventDefault(); state.paused = !state.paused; ui.setPaused(state.paused); }
  });
  ui.finishLoading();
  requestAnimationFrame(animate);
  const health = await ml.health();
  ui.setMLAvailability(health);
  if (health.status === 'success' && health.data?.available === true) ui.setConnectionStatus(`ML ${health.data.model_version || 'DISPONÍVEL'}`);
  else ui.setConnectionStatus('ML INDISPONÍVEL', 'warning');
}

initialize().catch((error) => {
  console.error('Inicialização:', error);
  const fallback = document.querySelector('#webgl-fallback');
  const title = fallback?.querySelector('h2');
  const description = fallback?.querySelector('p');
  if (title) title.textContent = 'Falha ao iniciar o observatório';
  if (description) description.textContent = `A cena não pôde ser preparada. ${error?.message || 'Verifique a conexão e tente novamente.'}`;
  if (fallback) fallback.hidden = false;
  ui.setConnectionStatus('INICIALIZAÇÃO FALHOU', 'warning');
  ui.setLoadingLabel('Falha ao inicializar. Use TENTAR NOVAMENTE para recarregar.');
  ui.finishLoading();
});

window.addEventListener('pagehide', (event) => {
  if (event.persisted) return;
  temporaryGeneration += 1;
  if (temporaryCreationTimer) clearTimeout(temporaryCreationTimer);
  temporaryWaitResolve?.();
  cancelAnimationFrame(animationId);
  selectionController?.abort();
  selectionGuard.invalidate();
  controls?.dispose();
  if (scene) disposeScene(scene);
  zoomSignature?.dispose();
  renderer?.dispose();
});
