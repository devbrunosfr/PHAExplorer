import { escapeText, safeExternalUrl } from './ui.js';

const fmt = (value) => value === null || value === undefined || value === '' ? 'não disponível' : String(value);
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const GENERIC_RANKING_DELAY_MS = 450;
const waitWithAbort = (ms, signal) => new Promise((resolve, reject) => {
  if (signal?.aborted) {
    const error = new DOMException('Consulta cancelada.', 'AbortError');
    reject(error);
    return;
  }
  const timer = setTimeout(resolve, ms);
  signal?.addEventListener('abort', () => {
    clearTimeout(timer);
    reject(new DOMException('Consulta cancelada.', 'AbortError'));
  }, { once: true });
});
const renderAssistantText = (value) => escapeText(value).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
const AUTH_ACCOUNT_KEY = 'pha-explorer-assistant-account-v1';
const AUTH_SESSION_KEY = 'pha-explorer-assistant-session-v1';
const DEFAULT_ACCOUNT = { email: 'admin', username: 'admin', passwordHash: '8d969eef6ecad3c29a3a629280e686cf0c3f5d5a86aff3ca12020c923adc6c92' };
const normalizeAuthValue = (value) => String(value || '').trim().toLowerCase();
const isValidEmail = (value) => /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(value);
const hashPassword = async (password) => {
  if (globalThis.crypto?.subtle && globalThis.TextEncoder) {
    const bytes = new TextEncoder().encode(password);
    const digest = await crypto.subtle.digest('SHA-256', bytes);
    return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('');
  }
  return btoa(unescape(encodeURIComponent(password)));
};
const readLocalAccounts = () => {
  try {
    const stored = JSON.parse(localStorage.getItem(AUTH_ACCOUNT_KEY) || 'null');
    const customAccounts = Array.isArray(stored) ? stored : stored ? [stored] : [];
    return [DEFAULT_ACCOUNT, ...customAccounts.filter((account) => account?.username !== DEFAULT_ACCOUNT.username || account?.passwordHash !== DEFAULT_ACCOUNT.passwordHash)];
  } catch { return [DEFAULT_ACCOUNT]; }
};
const writeLocalAccount = (account) => {
  const stored = (() => { try { return JSON.parse(localStorage.getItem(AUTH_ACCOUNT_KEY) || 'null'); } catch { return null; } })();
  const customAccounts = Array.isArray(stored) ? stored : stored ? [stored] : [];
  const accounts = customAccounts.filter((current) => current.username !== account.username && current.email !== account.email);
  accounts.push(account);
  localStorage.setItem(AUTH_ACCOUNT_KEY, JSON.stringify(accounts));
};
const getSessionIdentifier = () => sessionStorage.getItem(AUTH_SESSION_KEY) || '';
const hasAssistantSession = () => Boolean(getSessionIdentifier());

export function createAssistantUI({ onFocus, onCreate }) {
  const button = document.querySelector('#assistant-button');
  const panel = document.querySelector('#assistant-panel');
  const messages = document.querySelector('#assistant-messages');
  const form = document.querySelector('#assistant-form');
  const input = document.querySelector('#assistant-input');
  const status = document.querySelector('#assistant-status');
  const cancelButton = panel.querySelector('[data-assistant-cancel]');
  const resetButton = panel.querySelector('[data-assistant-reset]');
  const layout = document.querySelector('.explorer-layout');
  const suggestionsToggle = panel.querySelector('[data-assistant-suggestions-toggle]');
  const suggestionsPanel = panel.querySelector('.assistant-suggestions');
  const suggestionQuestion = panel.querySelector('[data-assistant-suggestion-question]');
  const suggestionCategory = panel.querySelector('[data-assistant-suggestion-category]');
  const suggestionAnother = panel.querySelector('[data-assistant-suggestion-another]');
  if (!button || !panel || !messages || !form || !input || !status || !layout) {
    console.warn('Assistente: elementos da interface não encontrados; cena 3D preservada.');
    return { setOpen: () => {} };
  }
  const authDialog = document.querySelector('#assistant-auth-dialog');
  const authClose = document.querySelector('#assistant-auth-close');
  const loginTab = document.querySelector('#assistant-login-tab');
  const registerTab = document.querySelector('#assistant-register-tab');
  const loginForm = document.querySelector('#assistant-login-form');
  const registerForm = document.querySelector('#assistant-register-form');
  const authMessage = document.querySelector('#assistant-auth-message');
  const userButton = document.querySelector('#assistant-user-button');
  const userMenu = document.querySelector('#assistant-user-menu');
  const logoutButton = document.querySelector('#assistant-logout');
  let conversationId = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  let controller = null;
  let activeRequest = null;
  let activeRender = null;
  let history = [];
  let lastSuggestionIndex = -1;
  const welcomeMessage = 'Olá. Posso consultar os 2.554 registros locais NASA/JPL e explicar os 19 campos disponíveis. Só 32 asteroides aparecem na cena 3D; pesquise por nome, designação ou SPK ID. Também posso explicar Sol, Terra, PHA, órbitas, escala e o painel ML.';
  const suggestionPool = [
    { category: 'CATÁLOGO', text: 'Qual é o asteroide mais próximo da Terra nesta cena?' },
    { category: 'ÓRBITA', text: 'O que é MOID e por que esse campo é importante?' },
    { category: 'VISUALIZAÇÃO', text: 'Por que a cena não está em escala real?' },
    { category: 'MODELO ML', text: 'A classificação ML prevê uma colisão?' },
  ];

  const setOpen = (open) => {
    panel.hidden = !open;
    layout.classList.toggle('assistant-open', open);
    button.setAttribute('aria-expanded', String(open));
    if (open) { input.focus(); messages.scrollTop = messages.scrollHeight; }
  };

  const updateUserMenu = () => {
    const authenticated = hasAssistantSession();
    const account = readLocalAccounts().find((candidate) => candidate.username === getSessionIdentifier()) || DEFAULT_ACCOUNT;
    userButton.hidden = !authenticated;
    userButton.textContent = (account?.username || account?.email || 'USUÁRIO').toUpperCase();
    if (!authenticated) userMenu.hidden = true;
    userButton.setAttribute('aria-expanded', String(authenticated && !userMenu.hidden));
  };

  const showAuthMessage = (text, success = false) => {
    authMessage.textContent = text;
    authMessage.classList.toggle('is-success', success);
  };
  const switchAuthMode = (mode) => {
    const register = mode === 'register';
    loginForm.hidden = register;
    registerForm.hidden = !register;
    loginTab.classList.toggle('is-active', !register);
    registerTab.classList.toggle('is-active', register);
    loginTab.setAttribute('aria-selected', String(!register));
    registerTab.setAttribute('aria-selected', String(register));
    showAuthMessage('');
  };
  const openAuth = () => {
    if (!authDialog) return;
    switchAuthMode('login');
    if (typeof authDialog.showModal === 'function') authDialog.showModal();
    else authDialog.setAttribute('open', '');
    document.querySelector('#assistant-login-identifier')?.focus();
  };
  const finishAuth = (account) => {
    sessionStorage.setItem(AUTH_SESSION_KEY, account.username);
    authDialog?.close();
    updateUserMenu();
    setOpen(true);
  };
  const submitLogin = async (event) => {
    event.preventDefault();
    const accounts = readLocalAccounts();
    const data = new FormData(loginForm);
    const identifier = normalizeAuthValue(data.get('identifier'));
    const password = String(data.get('password') || '');
    const account = accounts.find((candidate) => candidate.email === identifier || candidate.username === identifier);
    if (!account || (identifier !== account.email && identifier !== account.username) || (await hashPassword(password)) !== account.passwordHash) {
      showAuthMessage('E-mail, usuário ou senha inválidos.');
      return;
    }
    loginForm.reset();
    finishAuth(account);
  };
  const submitRegister = async (event) => {
    event.preventDefault();
    const data = new FormData(registerForm);
    const email = normalizeAuthValue(data.get('email'));
    const username = normalizeAuthValue(data.get('username'));
    const password = String(data.get('password') || '');
    if (!isValidEmail(email)) {
      showAuthMessage('Informe um e-mail válido, como nome@dominio.com.');
      return;
    }
    if (!username || password.length < 6) {
      showAuthMessage('Preencha o usuário e use uma senha com pelo menos 6 caracteres.');
      return;
    }
    const account = { email, username, passwordHash: await hashPassword(password) };
    writeLocalAccount(account);
    registerForm.reset();
    finishAuth(account);
  };

  const renderCard = (card) => {
    const facts = (card.facts || []).map((fact) =>
      `<div><span>${escapeText(fact.label)}</span><strong>${escapeText(fmt(fact.value))}${fact.unit ? ` ${escapeText(fact.unit)}` : ''}</strong></div>`
    ).join('');
    const cardEl = document.createElement('section');
    cardEl.className = 'assistant-card';
    const membership = card.catalog_membership_label || (card.in_scene ? 'Exibido na cena 3D' : 'No banco local; não exibido na cena');
    const identity = [card.designation ? `Designação: ${card.designation}` : '', card.provisional_designation ? `Provisória: ${card.provisional_designation}` : '', card.spk_id ? `SPK ID: ${card.spk_id}` : ''].filter(Boolean).join(' · ');
    const focusButton = card.focus_available
      ? `<button class="focus-button assistant-focus" type="button" data-object-id="${escapeText(card.object_id)}">FOCAR NA CENA</button>`
      : '';
    const createButton = card.create_available
      ? `<button class="create-button assistant-create" type="button" data-object-id="${escapeText(card.object_id)}">CRIAR ASTEROIDE</button>`
      : '';
    const sourceUrl = safeExternalUrl(card.source?.url, 'https://ssd.jpl.nasa.gov/tools/sbdb_lookup.html');
    cardEl.innerHTML = `<div class="assistant-card-orb" aria-hidden="true">✦</div><div class="assistant-card-body"><strong>${escapeText(card.display_name)}</strong><small>${escapeText(membership)}</small><button class="assistant-more" type="button" aria-expanded="false">MAIS INFORMAÇÕES <span aria-hidden="true">＋</span></button><div class="assistant-card-details" hidden>${identity ? `<small>${escapeText(identity)}</small>` : ''}<div class="assistant-facts">${facts}</div></div>${focusButton}${createButton}<a href="${escapeText(sourceUrl)}" target="_blank" rel="noopener noreferrer">Abrir registro NASA/JPL</a>${card.source?.retrieved_at ? `<small>Coleta: ${escapeText(card.source.retrieved_at)}</small>` : ''}</div>`;
    cardEl._assistantCard = card;
    return cardEl;
  };

  const appendExtras = (item, cards, disclaimer) => {
    if (cards.length) {
      const list = document.createElement('div');
      list.className = 'assistant-cards';
      cards.forEach((card) => list.append(renderCard(card)));
      item.append(list);
    }
    if (disclaimer) {
      const note = document.createElement('small');
      note.className = 'assistant-disclaimer';
      note.textContent = disclaimer;
      item.append(note);
    }
  };

  const addMessage = (role, text, cards = [], disclaimer = '', progressive = false) => {
    const item = document.createElement('article');
    item.className = `assistant-message assistant-${role}`;
    const label = role === 'user' ? 'VOCÊ' : 'ASSISTENTE';
    item.innerHTML = `<span class="assistant-role">${label}</span><p></p>`;
    messages.append(item);
    const paragraph = item.querySelector('p');
    messages.scrollTop = messages.scrollHeight;
    if (!progressive) {
      paragraph.innerHTML = renderAssistantText(text);
      appendExtras(item, cards, disclaimer);
      return Promise.resolve(item);
    }
    const token = { cancelled: false, item };
    activeRender = token;
    return (async () => {
      const chunks = Math.max(1, Math.ceil(text.length / 18));
      for (let index = 0; index < text.length; index += chunks) {
        if (token.cancelled) return null;
        paragraph.innerHTML = renderAssistantText(text.slice(0, index + chunks));
        messages.scrollTop = messages.scrollHeight;
        await wait(16);
      }
      if (token.cancelled) return null;
      paragraph.innerHTML = renderAssistantText(text);
      appendExtras(item, cards, disclaimer);
      messages.scrollTop = messages.scrollHeight;
      if (activeRender === token) activeRender = null;
      return item;
    })();
  };

  const createLoadingMessage = () => {
    const item = document.createElement('article');
    item.className = 'assistant-message assistant assistant-message-loading';
    item.setAttribute('role', 'status');
    item.innerHTML = '<span class="assistant-role">ASSISTENTE</span><div class="assistant-thinking"><span class="thinking-orbit" aria-hidden="true">✦</span><span>PROCESSANDO</span><i></i><i></i><i></i></div><small class="assistant-loading-label">Consultando o observatório local…</small>';
    messages.append(item);
    messages.scrollTop = messages.scrollHeight;
    return item;
  };

  const setBusy = (busy, text = '') => {
    form.querySelector('button[type="submit"]').disabled = busy;
    input.disabled = busy;
    cancelButton.disabled = !busy;
    resetButton.disabled = busy || !history.some((entry) => entry.role === 'assistant');
    panel.classList.toggle('is-busy', busy);
  };

  button.addEventListener('click', () => {
    if (!hasAssistantSession()) { openAuth(); return; }
    setOpen(panel.hidden);
  });
  loginTab?.addEventListener('click', () => switchAuthMode('login'));
  registerTab?.addEventListener('click', () => switchAuthMode('register'));
  loginForm?.addEventListener('submit', submitLogin);
  registerForm?.addEventListener('submit', submitRegister);
  authClose?.addEventListener('click', () => authDialog?.close());
  userButton?.addEventListener('click', () => {
    userMenu.hidden = !userMenu.hidden;
    userButton.setAttribute('aria-expanded', String(!userMenu.hidden));
  });
  logoutButton?.addEventListener('click', () => {
    sessionStorage.removeItem(AUTH_SESSION_KEY);
    userMenu.hidden = true;
    updateUserMenu();
    setOpen(false);
  });
  panel.querySelector('[data-assistant-close]').addEventListener('click', () => setOpen(false));
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape' && !panel.hidden) setOpen(false); });
  messages.addEventListener('click', (event) => {
    const focus = event.target.closest('.assistant-focus');
    if (focus && focus.dataset.objectId) onFocus(focus.dataset.objectId);
    const create = event.target.closest('.assistant-create');
    if (create) {
      const card = create.closest('.assistant-card')?._assistantCard;
      if (card) onCreate?.(card);
    }
    const more = event.target.closest('.assistant-more');
    if (more) {
      const details = more.parentElement.querySelector('.assistant-card-details');
      const expanded = more.getAttribute('aria-expanded') === 'true';
      more.setAttribute('aria-expanded', String(!expanded));
      details.hidden = expanded;
      more.innerHTML = `${expanded ? 'MAIS INFORMAÇÕES' : 'OCULTAR INFORMAÇÕES'} <span aria-hidden="true">${expanded ? '＋' : '−'}</span>`;
    }
  });
  const showRandomSuggestion = () => {
    let index = Math.floor(Math.random() * suggestionPool.length);
    while (suggestionPool.length > 1 && index === lastSuggestionIndex) index = Math.floor(Math.random() * suggestionPool.length);
    lastSuggestionIndex = index;
    const suggestion = suggestionPool[index];
    suggestionCategory.textContent = suggestion.category;
    suggestionQuestion.textContent = suggestion.text;
    suggestionQuestion.dataset.assistantPrompt = suggestion.text;
  };
  const closeSuggestions = () => {
    suggestionsPanel.hidden = true;
    suggestionsToggle.setAttribute('aria-expanded', 'false');
  };
  suggestionQuestion?.addEventListener('click', () => {
    input.value = suggestionQuestion.dataset.assistantPrompt;
    closeSuggestions();
    form.requestSubmit();
  });
  suggestionAnother?.addEventListener('click', showRandomSuggestion);

  const resetConversation = () => {
    if (activeRequest) cancelRequest(activeRequest);
    activeRender && (activeRender.cancelled = true);
    controller = null;
    history = [];
    messages.replaceChildren();
    addMessage('assistant', welcomeMessage);
    setBusy(false);
    input.focus();
  };
  resetButton?.addEventListener('click', resetConversation);
  suggestionsToggle?.addEventListener('click', () => {
    const expanded = suggestionsToggle.getAttribute('aria-expanded') === 'true';
    if (!expanded) showRandomSuggestion();
    suggestionsToggle.setAttribute('aria-expanded', String(!expanded));
    suggestionsPanel.hidden = expanded;
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message || activeRequest) return;
    input.value = '';
    const requestController = new AbortController();
    const request = { controller: requestController, cancelled: false, userItem: null, renderItem: null };
    activeRequest = request;
    controller = requestController;
    request.userItem = await addMessage('user', message);
    const loadingMessage = createLoadingMessage();
    setBusy(true, 'PROCESSANDO…');
    try {
      const response = await fetch('/api/assistant/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ conversation_id: conversationId, message, history: [...history, { role: 'user', content: message }].slice(-8) }),
        signal: requestController.signal,
      });
      if (request.cancelled || activeRequest !== request) return;
      let payload = null;
      try {
        payload = await response.json();
      } catch {
        throw new Error(`Resposta inválida do servidor (HTTP ${response.status}).`);
      }
      if (request.cancelled || activeRequest !== request) return;
      if (!response.ok) throw new Error(payload?.error?.message || `HTTP ${response.status}`);
      if (!payload || typeof payload.answer !== 'string') throw new Error('O servidor retornou uma resposta sem texto.');
      const cards = Array.isArray(payload.cards) ? payload.cards : [];
      if (payload.intent === 'field_ranking') {
        setBusy(true, 'ORGANIZANDO RANKING…');
        await waitWithAbort(GENERIC_RANKING_DELAY_MS, requestController.signal);
        if (request.cancelled || activeRequest !== request) return;
      }
      loadingMessage.remove();
      setBusy(true, 'MONTANDO RESPOSTA…');
      request.renderItem = await addMessage('assistant', payload.answer, cards, typeof payload.disclaimer === 'string' ? payload.disclaimer : '', true);
      if (request.cancelled || activeRequest !== request || !request.renderItem) return;
      conversationId = payload.conversation_id || conversationId;
      history.push({ role: 'user', content: message }, { role: 'assistant', content: payload.answer });
      cards.filter((card) => (card.actions || []).some((action) => action.type === 'create_temporary')).forEach((card) => onCreate?.(card));
      setBusy(false);
    } catch (error) {
      loadingMessage.remove();
      if (request.cancelled || activeRequest !== request) return;
      if (error.name !== 'AbortError') await addMessage('assistant', 'O assistente está indisponível no momento. A cena 3D continua funcionando normalmente. Verifique se o backend Flask está em execução.', [], error.message);
      setBusy(false, error.name === 'AbortError' ? 'CONSULTA CANCELADA' : 'ASSISTENTE INDISPONÍVEL');
    } finally {
      if (activeRequest === request) {
        activeRequest = null;
        controller = null;
      }
    }
  });

  function cancelRequest(request) {
    request.cancelled = true;
    request.controller.abort();
    if (activeRender) {
      activeRender.cancelled = true;
      if (activeRender.item !== request.renderItem) activeRender.item.remove();
      activeRender = null;
    }
    request.userItem?.remove();
    request.renderItem?.remove();
    if (activeRequest === request) {
      activeRequest = null;
      controller = null;
      setBusy(false, 'CONSULTA CANCELADA');
    }
  }
  panel.querySelector('[data-assistant-cancel]').addEventListener('click', () => {
    if (activeRequest) cancelRequest(activeRequest);
  });
  updateUserMenu();
  addMessage('assistant', welcomeMessage);
  return { setOpen };
}
