import { getMLPresentation } from './mlPresentation.js';

const $ = (selector) => document.querySelector(selector);
export const escapeText = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
const TRUSTED_EXTERNAL_HOSTS = ['ssd.jpl.nasa.gov', 'jpl.nasa.gov', 'nasa.gov'];
export function safeExternalUrl(value, fallback = '') {
  if (typeof value !== 'string' || !value.trim() || /[\u0000-\u0020\\]/.test(value)) return fallback;
  try {
    const url = new URL(value.trim());
    const host = url.hostname.toLowerCase().replace(/\.$/, '');
    const trusted = TRUSTED_EXTERNAL_HOSTS.some((domain) => host === domain || host.endsWith(`.${domain}`));
    if (url.protocol !== 'https:' || !trusted || url.username || url.password || (url.port && url.port !== '443')) return fallback;
    return url.href;
  } catch {
    return fallback;
  }
}
const fmtDate = (value) => value ? new Date(value).toLocaleString('pt-BR', { timeZone: 'UTC' }) + ' UTC' : 'não disponível';

const THEME_KEY = 'pha-explorer-theme';
const THEME_COLORS = { dark: '#050914', light: '#F4F8FF' };
const readStoredTheme = () => {
  try { return localStorage.getItem(THEME_KEY) === 'light' ? 'light' : 'dark'; } catch { return 'dark'; }
};
function applyTheme(theme, persist = true) {
  const next = theme === 'light' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', THEME_COLORS[next]);
  const switchButton = $('#theme-switch');
  if (switchButton) {
    switchButton.setAttribute('aria-checked', String(next === 'dark'));
    switchButton.title = next === 'dark' ? 'Ativar modo claro' : 'Ativar modo escuro';
  }
  if (persist) {
    try { localStorage.setItem(THEME_KEY, next); } catch { /* armazenamento indisponível */ }
  }
}
export function initTheme() {
  applyTheme(readStoredTheme(), false);
  $('#theme-switch')?.addEventListener('click', () => {
    applyTheme(document.documentElement.dataset.theme === 'light' ? 'dark' : 'light');
  });
}

export function createUI(callbacks) {
  const infoPanel = $('#info-panel');
  const picker = $('#object-picker');
  const dialog = $('#dataset-dialog');
  let selectedObject = null;
  let currentCatalog = null;
  let cameraFocus = () => {};
  let mlAvailability = { status: 'loading' };
  const cards = (items) => items.map(([label, value, note]) => `<div class="detail-card"><span class="detail-label">${escapeText(label)}</span><strong>${escapeText(value)}</strong>${note ? `<small>${escapeText(note)}</small>` : ''}</div>`).join('');

  function updateSelection(body) {
    selectedObject = body?.userData?.neo || null;
    $('#ml-section').hidden = !selectedObject;
    $('#object-source').hidden = !selectedObject?.source;
    if (!body) {
      $('#selected-name').textContent = 'Visão geral';
      $('#object-class').innerHTML = '<span class="class-dot"></span><span>OBSERVATÓRIO · CATÁLOGO REAL</span>';
      $('#selected-description').textContent = 'Explore 32 PHAs oficiais em trajetórias heliocêntricas individuais. Selecione pela cena ou pela lista. A aparência é artística; os elementos são um snapshot NASA/JPL.';
      const mlAvailable = mlAvailability.status === 'success' && mlAvailability.data?.available === true;
      const mlValue = mlAvailable ? 'Disponível' : mlAvailability.status === 'loading' ? 'Verificando…' : 'Não disponível';
      const mlNote = mlAvailable ? `Modelo ${mlAvailability.data.model_version || 'carregado'}` : mlAvailability.status === 'loading' ? 'Consultando o serviço de classificação' : mlAvailability.reason || 'API ou modelo não respondeu como disponível';
      $('#object-details').innerHTML = cards([['CATÁLOGO', currentCatalog?.mode === 'demonstration' ? 'Demonstração separada' : 'NASA/JPL SBDB'], ['ML', mlValue, mlNote]]);
      $('#focus-object').disabled = true;
      picker.value = '';
      return;
    }
    const info = body.userData.info;
    $('#selected-name').textContent = info.name;
    $('#object-class').innerHTML = `<span class="class-dot"></span><span>${escapeText(info.classLabel)}</span>`;
    $('#object-class').style.color = info.color;
    $('#selected-description').textContent = info.description;
    $('#object-details').innerHTML = cards(info.details);
    $('#focus-object').disabled = false;
    picker.value = body.name;
    if (selectedObject?.source) {
      const source = selectedObject.source;
      const sourceUrl = safeExternalUrl(source.url, 'https://ssd.jpl.nasa.gov/tools/sbdb_lookup.html');
      $('#object-source').innerHTML = `<span class="eyebrow">FONTE DOS ELEMENTOS</span><a href="${escapeText(sourceUrl)}" target="_blank" rel="noopener noreferrer">NASA/JPL SBDB · ID ${escapeText(selectedObject.id)}</a><small>Consulta: ${escapeText(fmtDate(source.retrievedAt))}</small><small>Época: JD ${escapeText(selectedObject.orbitEpochJD)} TDB · ${escapeText(selectedObject.orbitReferenceFrame || 'não disponível')}</small><small>Forma, cor, rotação e tamanho aparente são ilustrativos.</small>`;
    }
  }

  function updateML(result, object = selectedObject) {
    if (!object || selectedObject?.id !== object.id) return;
    const presentation = getMLPresentation(result, object);
    const state = $('#ml-state');
    state.dataset.state = result.status;
    state.className = `ml-state tone-${presentation.tone || 'info'}`;
    state.innerHTML = `<strong>${escapeText(presentation.title)}</strong><p>${escapeText(presentation.message)}</p>`;
    $('#ml-details').innerHTML = cards(presentation.rows || []);
    $('#ml-analyze').disabled = object.dataType !== 'real' || result.status === 'loading' || result.status === 'ineligible';
    $('#ml-analyze').textContent = result.status === 'success' ? 'CONSULTAR NOVAMENTE' : 'ANALISAR / TENTAR NOVAMENTE';
  }

  function setMLAvailability(result) {
    mlAvailability = result && typeof result === 'object' ? result : { status: 'bad_response' };
    if (!selectedObject) updateSelection(null);
  }

  function setCatalog(catalog, bodies) {
    currentCatalog = catalog;
    picker.replaceChildren();
    const initial = new Option('Selecione um objeto', '');
    picker.add(initial);
    for (const body of bodies) picker.add(new Option(body.userData.info.name, body.name));
    $('#catalog-count').textContent = catalog.mode === 'real'
      ? `${catalog.objects.length}/32 PHA OFICIAIS · NASA/JPL`
      : `${catalog.objects.length} EXEMPLOS SIMULADOS · MODO SEPARADO`;
    $('#position-policy').textContent = catalog.mode === 'real'
      ? 'Órbitas: elementos reais · posição Kepleriana aproximada · não é efeméride operacional'
      : 'Órbitas e posições demonstrativas · objetos fictícios · ML não aplicável';
    const d = catalog.dataset;
    const rows = [
      ['MODO', d.selectionMode], ['ORIGEM', catalog.origin], ['CONTAGEM', `${d.returnedCount}/${d.requestedCount} reais`],
      ['RECEBIDOS', d.receivedCount ?? 'não disponível'], ['ELEGÍVEIS', d.eligibleCount ?? 'não disponível'],
      ['DESCARTADOS', d.discardedCount ?? 'não disponível'], ['CONSULTA', fmtDate(d.retrievedAt)],
      ['HASH DO SNAPSHOT', d.snapshotHash || 'não aplicável'],
    ];
    $('#dataset-content').innerHTML = cards(rows) + `<p>${escapeText(catalog.warning || d.insufficientReason || 'Snapshot real validado. Seleção numérica crescente por SPK ID; nunca se completa insuficiência com fictícios.')}</p><h3>IDs oficiais finais</h3><p class="dataset-ids">${escapeText((d.finalIds || []).join(' · ') || 'Não aplicável ao modo demonstrativo')}</p><p>Fonte: <a href="${escapeText(safeExternalUrl('https://ssd-api.jpl.nasa.gov/doc/sbdb_query.html'))}" target="_blank" rel="noopener noreferrer">NASA/JPL SBDB Query API</a>. Razões de descarte e consultas paginadas estão no manifesto.</p>`;
    updateSelection(null);
  }

  function setTemporaryScene(bodies) {
    picker.replaceChildren();
    picker.add(new Option('Selecione um objeto temporário', ''));
    for (const body of bodies) picker.add(new Option(body.userData.info.name, body.name));
    const count = bodies.filter((body) => body.userData.type === 'neo').length;
    $('#catalog-count').textContent = `CENA TEMPORÁRIA · ${count} asteroide${count === 1 ? '' : 's'}`;
    $('#position-policy').textContent = 'Representações solicitadas · dados NASA/JPL · órbitas aproximadas';
    updateSelection(null);
  }

  function setPaused(paused) {
    const state = $('#simulation-state');
    state.classList.toggle('is-paused', paused);
    state.innerHTML = `<span class="state-dot"></span> ${paused ? 'PAUSADO' : 'EM EXECUÇÃO'}`;
    $('#pause-toggle').setAttribute('aria-pressed', String(paused));
    $('#pause-toggle').setAttribute('aria-label', paused ? 'Retomar simulação' : 'Pausar simulação');
    $('#pause-icon').textContent = paused ? '▶' : 'Ⅱ';
    $('#pause-label').textContent = paused ? 'RETOMAR' : 'PAUSAR';
  }
  function setPanelCollapsed(collapsed) {
    infoPanel.classList.toggle('is-collapsed', collapsed);
    $('.explorer-layout').classList.toggle('panel-collapsed', collapsed);
    $('#toggle-panel').setAttribute('aria-expanded', String(!collapsed));
    $('#toggle-panel-label').textContent = collapsed ? 'ABRIR PAINEL' : 'RECOLHER PAINEL';
    cameraFocus();
  }
  function setConnectionStatus(text, mode = 'local') {
    const status = $('#connection-status');
    if (!status) return;
    status.querySelector('span:last-child').textContent = text;
    status.classList.toggle('is-warning', mode === 'warning');
  }

  $('#pause-toggle').addEventListener('click', callbacks.onPauseToggle);
  $('#speed-slider').addEventListener('input', (event) => {
    $('#speed-output').textContent = `${Number(event.target.value).toFixed(1)}×`;
    callbacks.onSpeedChange(Number(event.target.value));
  });
  $('#reset-view').addEventListener('click', callbacks.onReset);
  $('#focus-object').addEventListener('click', callbacks.onFocus);
  $('#ml-analyze').addEventListener('click', callbacks.onAnalyze);
  $('#close-panel').addEventListener('click', () => setPanelCollapsed(true));
  $('#toggle-panel').addEventListener('click', () => setPanelCollapsed(!infoPanel.classList.contains('is-collapsed')));
  picker.addEventListener('change', () => callbacks.onPick(picker.value));
  $('#catalog-mode').addEventListener('change', (event) => callbacks.onModeChange(event.target.value));
  $('#dataset-button').addEventListener('click', () => dialog.showModal());
  $('#close-dataset').addEventListener('click', () => dialog.close());
  $('#legend-button').addEventListener('click', () => {
    $('#legend-panel').hidden = !$('#legend-panel').hidden;
    $('#legend-button').setAttribute('aria-expanded', String(!$('#legend-panel').hidden));
  });
  $('#close-legend').addEventListener('click', () => {
    $('#legend-panel').hidden = true;
    $('#legend-button').setAttribute('aria-expanded', 'false');
  });
  document.querySelectorAll('[data-toggle]').forEach((button) => button.addEventListener('click', () => callbacks.onLayerToggle(button.dataset.toggle, button)));

  return {
    updateSelection, updateML, setMLAvailability, setCatalog, setTemporaryScene, setPaused, setPanelCollapsed, setConnectionStatus,
    finishLoading: () => setTimeout(() => $('#loading-screen').classList.add('is-hidden'), 200),
    setLoadingLabel: (text) => { $('#loading-label').textContent = text; },
    setSimulationDate: (date) => { $('#simulation-date').textContent = `Posição propagada para ${fmtDate(date)}`; },
    setLayerState: (button, active) => { button.classList.toggle('is-active', active); button.setAttribute('aria-pressed', String(active)); },
    onResize: (callback) => { cameraFocus = callback; },
  };
}
