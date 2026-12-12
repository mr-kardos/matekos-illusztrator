// The window: first-run setup → sign-up / key → the illustrator, laid out as Manim AI: the rail (the figures:
// search, pin, duplicate, delete; Könyvtár and Beállítások at the bottom), the stage (a start screen with the
// earlier web page's category pills, task card and options, without the assistant; or a figure: its task on
// top, the preview with its version chips, the dock below with Kézi szerkesztő, Export, Teljes képernyő and
// Továbbiak: Megoldás és ellenőrzés, Napló) and the assistant on the right (modifications of the open figure; its history
// as a chat). The app uses Sonnet only (MODEL).
// Talks to Rust via `invoke` (setup, keychain, engine process) and to the Python engine through
// `agent_send` / `agent-event`. Protocol: engine/mi_engine/bridge.py.
import './style.css';
import { invoke } from '@tauri-apps/api/core';
import { listen } from '@tauri-apps/api/event';
import { downloadDir, join } from '@tauri-apps/api/path';
import { save } from '@tauri-apps/plugin-dialog';
import { revealItemInDir } from '@tauri-apps/plugin-opener';
import { checkForUpdate, openLink, APP_VERSION } from './updates.js';
import { icon, hydrateIcons } from './icons.js';
import { esc, richText, installTexCopy } from './text.js';
import { setupMathLook } from './mathkit/setup.js';
import { Wys, reorder } from './wysiwyg.js';
import APP_ICON from '../src-tauri/icons/128x128.png?inline';

const $ = s => document.querySelector(s);
const $$ = s => document.querySelectorAll(s);

// ================================================================== APP CONFIG (change per app)
// The shared-key proxy (proxy/README.md): the URL `npm run deploy` printed, without a trailing slash.
// Empty = no proxy: only own API keys work and the sign-up window is hidden.
const PROXY_URL = 'https://matekos-illusztrator-proxy.manim-ai-krisz.workers.dev';
// Must match CODE_PREFIX in proxy/src/index.js + admin.mjs and INVITE_PREFIX in src-tauri/src/keys.rs.
const INVITE_PREFIX = 'mi_';
const MODEL = 'claude-sonnet-5-5';
const LS = { bg: 'mi.bg', colors: 'mi.colors', mode: 'mi.mode', panels: 'mi.panels',
  pins: 'mi.pins', dock: 'mi.dock' };
// Setup steps from src-tauri/src/setup.rs: [weight in the overall %, typical seconds]
const SETUP_STEPS = { python: [25, 40], packages: [60, 120], test: [15, 15] };
// ================================================================== end of APP CONFIG

const DOCKS = ['editor', 'export', 'solution', 'log'];   // the dock's panels (the last two in Továbbiak)

const ls = {
  get(k, d) { try { return localStorage.getItem(k) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
};

const state = {
  pid: null, ready: null, env: null, info: null, rows: [],
  page: 'start',                 // 'start' (a new figure) | 'figure' | 'library'
  view: null,                    // the open figure's folder
  thread: null,                  // its data from the engine
  viewK: null,                   // the version shown in the preview (null: the current one)
  dock: null,                    // the dock tab open (null: none; a figure opens with none)
  taskOpen: false,               // the task bar shows the whole task
  ed: null,                      // Kézi szerkesztő: {folder, data, edits: {_k: {column: value}}, moves: {label: [x, y] | null},
                                 //   order (layer order, bottom first; null: unchanged), bg, tab, canvas (the live
                                 //   drawing), past / future (undo), seq}
  mode: ls.get(LS.mode, 'geometry'), task: '', own: '', ownOpen: false,
  bg: ls.get(LS.bg, 'white'), colors: ls.get(LS.colors, 'color'), busy: false,
  job: null,                     // the model job running now: {kind, folder, task, request, lines, start}
  libShown: 24,
  pins: (() => { try { return JSON.parse(ls.get(LS.pins, '[]')); } catch { return []; } })(),
};

/* ------------------------------------------------------------------ helpers */
function toast(text, ms = 4200) {
  const t = $('#toast');
  t.textContent = text; t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => (t.hidden = true), ms);
}
// Costs are shown in credits, not dollars: 100 kredit = $1 at the API's list price (1 kredit = 1 cent).
const CREDITS_PER_USD = 100;
/** A number of credits: whole ones, with one decimal below 10 when `exact` (a single figure's cost). */
const creditNum = (usd, exact = false) => {
  const c = Number(usd || 0) * CREDITS_PER_USD;
  const digits = exact && c > 0 && c < 10 ? 1 : 0;
  return c.toFixed(digits).replace('.', ',').replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
};
const money = v => `${creditNum(v)} kredit`;               // budgets, totals
const money4 = v => `${creditNum(v, true)} kredit`;        // one figure or one modification
const fmtLimit = x => x == null ? 'korlátlan' : money(x);
const CREDIT_NOTE = '1 kredit = 1 cent az Anthropic API listaárán (100 kredit = 1 dollár).';
const fmtClock = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const fieldName = k => (state.info?.fields.find(f => f.key === k) || {}).name || '';
const note = (kind, html) => `<div class="note ${kind}">${html}</div>`;
const btn = (id, label, ic, cls = '', extra = '') =>
  `<button type="button" class="${cls}" ${id ? `id="${id}"` : ''} ${extra}>${ic ? icon(ic) : ''}${label ? `<span>${label}</span>` : ''}</button>`;
function expander(title, body, { open = false, ic = '', id = '' } = {}) {
  return `<details class="exp" ${open ? 'open' : ''} ${id ? `id="${id}"` : ''}><summary>${ic ? icon(ic) : ''}${title}</summary><div class="body">${body}</div></details>`;
}
function wireEyeToggle(btnId, inpId) {
  $(btnId).onclick = () => {
    const inp = $(inpId);
    const show = inp.type === 'password';
    inp.type = show ? 'text' : 'password';
    $(btnId).innerHTML = icon(show ? 'eyeOff' : 'eye');
  };
}

// the earlier web page's line drawing: triangle, circle, graph, cube
const DECO_SVG = `<svg viewBox="0 0 190 58" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
 <path d="M6 50 L30 10 L52 50 Z"/><path d="M30 10 L30 50" stroke-dasharray="3 3"/>
 <circle cx="80" cy="30" r="18"/><path d="M62 30 Q80 38 98 30" stroke-dasharray="3 3"/><path d="M62 30 Q80 22 98 30"/>
 <path d="M112 50 L112 8 M108 46 L150 46"/><path d="M116 12 Q131 74 146 12"/>
 <path d="M158 22 L176 22 L176 46 L158 46 Z"/><path d="M158 22 L166 14 L184 14 L176 22 M184 14 L184 38 L176 46"/>
 <path d="M158 46 L166 38 L184 38 M166 38 L166 14" stroke-dasharray="3 3"/></svg>`;

/* ------------------------------------------------------------------ boot */
async function boot() {
  setupMathLook();                              // Matekos Doksi's formulas and mathematical text (src/mathkit)
  installTexCopy();                             // copied text keeps its formulas as TeX ($…$)
  hydrateIcons();
  $('#ver').textContent = 'v' + APP_VERSION;
  $('#logo').src = APP_ICON;
  $('#setupLogo').src = APP_ICON;
  $('#headDeco').innerHTML = DECO_SVG;
  applyPanels();
  if (!window.__TAURI_INTERNALS__) {
    // opened in a plain browser (e.g. `npx vite`): show the layout so the design can be checked
    $('#app').hidden = false;
    renderRail();
    return;
  }
  await listen('setup-progress', e => onSetupProgress(e.payload));
  await listen('agent-event', e => onEvent(e.payload));
  state.env = await invoke('env_status');
  if (state.env.ready) return afterEnv();
  showSetup();
  if (state.env.engine_outdated) {
    // the app was updated: only the engine is reinstalled (packages + test)
    $('#setupLead').textContent = 'Frissült az alkalmazás – frissítem a rajzolómotort is. Ez csak egy-két perc.';
    document.querySelector('[data-step="python"]').classList.add('done');
    runInstall(false);
  }
}

/* ------------------------------------------------------------------ setup */
function showSetup() {
  $('#setup').hidden = false; $('#app').hidden = true;
  $('#setupInstall').hidden = false; $('#setupKey').hidden = true;
}

const setupRun = { pct: {}, since: {}, timer: null };
function paintSetup() {
  let total = 0;
  for (const [step, [w, typical]] of Object.entries(SETUP_STEPS)) {
    const li = document.querySelector(`[data-step="${step}"]`);
    if (!li) continue;
    if (li.classList.contains('done')) total += w;
    else if (li.classList.contains('running')) {
      // steps without a real % creep forward by time, so the bar never looks stuck
      const real = setupRun.pct[step];
      const guess = 95 * (1 - Math.exp(-(Date.now() - (setupRun.since[step] ||= Date.now())) / 1000 / typical));
      total += w * Math.min(99, real ?? guess) / 100;
    }
  }
  const pct = Math.min(100, Math.floor(total));
  $('#setupProgress i').style.width = pct + '%';
  $('#setupProgress .pbar').setAttribute('aria-valuenow', String(pct));
  $('#setupPct').textContent = pct + '%';
}

async function runInstall(full) {
  $('#setupProgress').hidden = false;
  setupRun.pct = {}; setupRun.since = {}; clearInterval(setupRun.timer);
  paintSetup(); setupRun.timer = setInterval(paintSetup, 500);
  $('#btnInstall').disabled = true;
  $('#btnInstall span').textContent = 'Telepítés folyamatban…';
  $('#setupStatus').classList.remove('err');
  $('#setupStatus').textContent = 'Telepítés folyamatban – nyugodtan hagyd futni.';
  try {
    await invoke('env_install', { full });
    state.env = await invoke('env_status');
    $$('.steps li').forEach(li => li.classList.add('done'));
    paintSetup(); clearInterval(setupRun.timer);
    $('#setupStatus').textContent = 'Kész!';
    afterEnv();
  } catch (e) {
    clearInterval(setupRun.timer);
    $('#setupStatus').classList.add('err');
    $('#setupStatus').textContent = 'Nem sikerült: ' + String(e).split('\n')[0] +
      '\nNézd meg a Részleteket, ellenőrizd az internetkapcsolatot, majd próbáld újra.';
    $('#btnInstall span').textContent = 'Újrapróbálás';
    $('#btnInstall').disabled = false;
  }
}

function onSetupProgress(p) {
  const li = document.querySelector(`[data-step="${p.step}"]`);
  const log = $('#setupLog');
  if (p.msg) { log.textContent += p.msg + '\n'; if (log.textContent.length > 60000) log.textContent = log.textContent.slice(-40000); log.scrollTop = log.scrollHeight; }
  if (!li) return;
  if (p.state === 'running' || p.state === 'log') {
    li.classList.add('running');
    if (p.state === 'running' && p.msg) $('#setupStatus').textContent = p.msg;
    if (p.pct != null) setupRun.pct[p.step] = p.pct;
  }
  if (p.state === 'done') { li.classList.remove('running'); li.classList.add('done'); }
  if (p.state === 'error') li.classList.add('error');
  paintSetup();
}

async function afterEnv() {
  if (!(await invoke('has_api_key'))) return showSignin();
  // no working access (an invite code revoked or unknown): the sign-in window at once, with the reason
  // (offline or a busy server is no reason: the app opens, and says so when it is used)
  const kind = await invoke('key_kind').catch(() => 'none');
  if (kind === 'invite') {
    const code = await invoke('get_invite_code').catch(() => null);
    const r = await inviteInfo(code || '');
    if (r.dead) return showSignin(r.problem);
  }
  $('#setup').hidden = true; $('#app').hidden = false;
  $('#signinBack').hidden = true;
  applyPanels();
  await startEngine();
  try {
    state.info = await call('info');
  } catch (e) {
    $('#starter').innerHTML = note('error', 'A rajzolómotor nem indult el: ' + esc(e.message) +
      '<br>Beállítások → Python-környezet → Újratelepítés.');
    return;
  }
  if (!state.info.fields.some(f => f.key === state.mode)) state.mode = 'geometry';
  await refreshRows();
  state.page = 'start';                // the app always opens on a new figure
  render();
  refreshCredit();
  if (kind === 'own') {          // an own key Anthropic refuses: the sign-in window (a network problem is no reason)
    call('check_key').then(async r => {
      if (r?.ok !== false || state.busy) return;
      await stopEngineQuietly();
      showSignin('Az Anthropic nem fogadja el a mentett API-kulcsot. Lépj be a csoportkóddal, vagy adj meg másik kulcsot.');
    }).catch(() => {});
  }
  checkForUpdate().then(u => {
    if (!u) return;
    const box = $('#update');
    box.innerHTML = `${esc(u.message || 'Új verzió érhető el')} <b>v${esc(u.version)}</b><button class="small">${icon('download')}<span>Letöltés</span></button>`;
    box.querySelector('button').onclick = () => openLink(u.url);
    box.hidden = false;
  });
}

/* ------------------------------------------------------------------ sign-up and keys */
/** First-run window: sign-up (name + group code) or pasting an invite code / own API key. */
function showKeyForm(keyForm) {
  $('#signupForm').hidden = keyForm; $('#keyForm').hidden = !keyForm;
  $('#backToSignup').hidden = !PROXY_URL;
  (keyForm ? $('#keyInput') : $('#signupName')).focus();
}

/** Self sign-up on the shared server: it creates this person's invite code, which goes straight into the keychain. */
async function signup() {
  const st = $('#signupStatus'), b = $('#btnSignup');
  const name = $('#signupName').value.replace(/\s+/g, ' ').trim(), group = $('#signupGroup').value.trim();
  const problem = m => { st.classList.add('err'); st.textContent = m; };
  st.classList.remove('err');
  if (!name.includes(' ') || name.length < 5) return problem('Add meg a teljes neved (vezetéknév és keresztnév).');
  if (!group) return problem('Add meg a csoportkódot.');
  b.disabled = true; st.textContent = 'Hozzáférés létrehozása…';
  try {
    const r = await fetch(PROXY_URL + '/v1/register', {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ name, group_code: group }),
    }).catch(() => null);
    if (!r) return problem('Nem érem el a közös szervert. Van internetkapcsolat?');
    const j = await r.json().catch(() => ({}));
    if (!r.ok || !j.code) {
      const msg = (j.error && j.error.message) || `A közös szerver hibát jelzett (${r.status}).`;
      return problem(msg.replace(/^\[proxy:\w+\]\s*/, ''));
    }
    await invoke('set_api_key', { key: j.code });
    $('#signupGroup').value = '';
    st.textContent = `Kész, ${j.name}! Napi keret: ${fmtLimit(j.daily_usd)}, havi: ${fmtLimit(j.monthly_usd)}.`;
    toast(`Üdv, ${j.name}! A hozzáférésed elkészült.`);
    afterEnv();
  } finally {
    b.disabled = false;
  }
}

/** From the settings: the sign-up window (name + group code, or an invite code / key), keeping the present key
 *  until a new one is saved; „Vissza az alkalmazásba” returns to the app unchanged. */
async function openSignin() {
  if (state.busy) return toast('Előbb várd meg, amíg a mostani munka elkészül.');
  $('#settings').close();
  await stopEngineQuietly();                          // started again by afterEnv (new key, or Vissza)
  showSignin('', true);
}

/** The sign-in window: name + group code (or, without the shared server, the key form). reason: why it is shown
 *  (a revoked code…); canGoBack: „Vissza az alkalmazásba” (the present access works, the user only looks). */
function showSignin(reason = '', canGoBack = false) {
  showSetup();
  $('#setupInstall').hidden = true; $('#setupKey').hidden = false;
  $('#signinBack').hidden = !canGoBack;
  for (const st of [$('#signupStatus'), $('#keyStatus')]) { st.textContent = reason; st.classList.toggle('err', !!reason); }
  showKeyForm(!PROXY_URL);   // sign-up needs the shared server; without it only the key form makes sense
}

/** Stop the engine on purpose: its exit is no crash (not restarted, not counted), its jobs are told why. */
async function stopEngineQuietly() {
  state.pid = null;
  await invoke('agent_stop').catch(() => {});
  rejectAll('Belépés.');
}

/** After a revoked / unknown invite code: forget it and show the sign-up window again. */
async function reRegister() {
  if (state.busy) return toast('Előbb várd meg, amíg a mostani munka elkészül.');
  await stopEngineQuietly();
  await invoke('delete_api_key').catch(() => {});
  afterEnv();
}

/** The invite code's owner and remaining budget from the proxy: {info} or {problem}. */
async function inviteInfo(code) {
  // dead: the code will never work (unknown, revoked, no shared server) – unlike being offline
  if (!PROXY_URL) return { dead: true, problem: 'Ebben a verzióban nincs beállítva a közös szerver, ezért a meghívókód nem használható.' };
  if (!code) return { dead: true, problem: 'Nincs meghívókód.' };
  const r = await fetch(PROXY_URL + '/v1/me', { headers: { 'x-api-key': code } }).catch(() => null);
  if (!r) return { problem: 'Nem érem el a közös szervert. Van internetkapcsolat?' };
  if (r.status === 401) return { dead: true, problem: 'Ez a meghívókód nem érvényes. Lépj be újra a csoportkóddal.' };
  if (r.status === 403) return { dead: true, problem: 'Ezt a meghívókódot letiltották. Lépj be újra a csoportkóddal, vagy kérj új kódot.' };
  if (!r.ok) return { problem: `A közös szerver hibát jelzett (${r.status}). Próbáld újra később.` };
  return { info: await r.json() };
}

const budgetText = i => `Mai keret: ${fmtLimit(i.today_usd)} / ${fmtLimit(i.daily_usd)}, havi: ${fmtLimit(i.month_usd)} / ${fmtLimit(i.monthly_usd)}.`;

/** null when the secret works, otherwise a Hungarian problem description. */
async function verifyKey(key) {
  if (key.startsWith(INVITE_PREFIX)) return (await inviteInfo(key)).problem || null;
  const r = await fetch('https://api.anthropic.com/v1/models?limit=1', {
    headers: { 'x-api-key': key, 'anthropic-version': '2023-06-01', 'anthropic-dangerous-direct-browser-access': 'true' },
  }).catch(() => null);
  if (!r) return 'Nem érem el az Anthropic szerverét. Van internetkapcsolat?';
  if (r.status === 401) return 'Ez a kulcs nem érvényes. Másold be újra a console.anthropic.com oldalról.';
  if (r.status === 403) return 'A kulcs érvényes, de nincs jogosultsága. Nézd meg a fiókod beállításait.';
  return null;
}

async function saveKey(input, statusEl) {
  const key = input.value.trim();
  if (!key) return false;
  const invite = key.startsWith(INVITE_PREFIX);
  statusEl.classList.remove('err'); statusEl.textContent = invite ? 'Meghívókód ellenőrzése…' : 'Kulcs ellenőrzése…';
  let problem, info;
  if (invite) ({ problem, info } = await inviteInfo(key));
  else problem = await verifyKey(key);
  if (problem) { statusEl.classList.add('err'); statusEl.textContent = problem; return false; }
  await invoke('set_api_key', { key });
  input.value = '';
  statusEl.textContent = info ? `Elmentve. Szia, ${info.name}! ${budgetText(info)}` : 'Elmentve.';
  return true;
}

/* ------------------------------------------------------------------ the engine */
let rpcId = 0;
const pending = new Map();
let readyResolve = null;
let crashes = [];
const engineTail = [];          // the engine's last error lines: kept with a figure whose run it broke off

/** Why a new figure's run did not finish ("stopped" / "crashed"), kept in its folder: its page and a bug
 *  report say so (otherwise only „A futás megszakadt”). */
function noteInterrupted(folder, how, details = '') {
  call('note_interrupted', { folder, how, details })
    .then(() => { refreshRows(); if (state.view === folder) render(); }).catch(() => {});
}

async function startEngine() {
  engineTail.length = 0;
  state.ready = new Promise(res => { readyResolve = res; });
  try {
    state.pid = await invoke('agent_start', { model: MODEL, proxyUrl: PROXY_URL || null });
  } catch (e) {
    if (e === 'no_api_key') return afterEnv();
    if (e === 'env_not_ready') { showSetup(); return; }
    readyResolve(false);
    toast('A rajzolómotor nem indult el: ' + e, 8000);
  }
}

function rejectAll(message) {
  for (const [, p] of pending) p.reject(Object.assign(new Error(message), { user: true, cancelled: true }));
  pending.clear();
}

/** One command to the engine; resolves with its data. onProgress gets the job's progress events. */
async function call(cmd, args = {}, onProgress = null) {
  if (state.ready && !(await state.ready)) throw Object.assign(new Error('A rajzolómotor nem fut.'), { user: true });
  return new Promise((resolve, reject) => {
    const id = ++rpcId;
    pending.set(id, { resolve, reject, onProgress });
    invoke('agent_send', { msg: { id, cmd, ...args } }).catch(e => {
      pending.delete(id);
      reject(Object.assign(new Error('A rajzolómotor nem fut: ' + e), { user: true }));
    });
  });
}

function onEvent(ev) {
  if (ev.pid != null && ev.pid !== state.pid) return;   // events of an engine we already replaced
  switch (ev.type) {
    case 'ready':
      if (ev.engine_version && ev.engine_version !== APP_VERSION)
        toast(`A motor verziója (${ev.engine_version}) nem egyezik az appéval (${APP_VERSION}). Beállítások → Újratelepítés.`, 10000);
      readyResolve?.(true);
      break;
    case 'fatal': readyResolve?.(false); toast('A rajzolómotor nem indult el: ' + ev.message, 10000); break;
    case 'reply': {
      const p = pending.get(ev.id);
      if (!p) break;
      pending.delete(ev.id);
      if (ev.ok) p.resolve(ev.data);
      else p.reject(Object.assign(new Error(ev.error), { user: !!ev.user }));
      break;
    }
    case 'progress': pending.get(ev.id)?.onProgress?.(ev); break;
    case 'busy': state.busy = ev.busy; $('#btnNew').disabled = false; break;
    case 'stderr':
      console.warn('[engine]', ev.line);
      engineTail.push(ev.line); if (engineTail.length > 60) engineTail.shift();
      break;
    case 'log': console.log('[engine]', ev.line); break;
    case 'exited':
      if (ev.pid === state.pid) {
        state.pid = null;
        const lost = state.job?.kind === 'generate' ? state.job.folder : null;   // a new figure half made
        const tail = engineTail.join('\n');
        rejectAll('A rajzolómotor leállt.');
        readyResolve?.(false);
        crashes = crashes.filter(t => Date.now() - t < 30000).concat(Date.now());
        if (crashes.length <= 2)                          // restart quietly, but not in a loop
          startEngine().then(() => { if (lost) noteInterrupted(lost, 'crashed', tail); });
        else toast('A rajzolómotor többször leállt. Beállítások → Python-környezet → Újratelepítés.', 10000);
      }
      break;
  }
}

/** The error of a failed command, shown as a toast. */
function showError(e) {
  if (e?.cancelled) return;
  toast(e?.user ? e.message : 'Programhiba: ' + (e?.message || e), 8000);
}

/** An API error message from the pipeline, in the window's words (with an action when there is one). */
function apiProblem(message) {
  const m = String(message);
  const proxy = m.match(/\[proxy:(\w+)\]\s*([^'"\n}]+)/);
  if (proxy) return { text: proxy[2].trim(), ...(proxy[1] === 'bad_code' || proxy[1] === 'revoked' ? { label: 'Újra regisztrálok', action: reRegister } : {}) };
  if (/authentication|401|invalid x-api-key/i.test(m)) return { text: 'Az API-kulcs nem működik.', label: 'Beállítások', action: openSettings };
  if (/credit balance|billing/i.test(m)) return { text: 'Elfogyott az API-egyenleg. Tölts fel a console.anthropic.com oldalon.' };
  if (/overloaded|529|rate.?limit|429/i.test(m)) return { text: 'Az API most túlterhelt. Próbáld újra egy perc múlva.' };
  return { text: 'A modell elérése nem sikerült (' + m + '). Ellenőrizd az API-kulcsot és az internetkapcsolatot.' };
}

async function stopJob() {
  const lost = state.job?.kind === 'generate' ? state.job.folder : null;
  state.pid = null;                                   // (its exit is no crash: not counted, not noted as one)
  await invoke('agent_stop').catch(() => {});
  rejectAll('Leállítva.');
  state.job = null; state.busy = false; setBusy(false);
  await startEngine();
  if (lost) noteInterrupted(lost, 'stopped');
  await refreshRows();
  render();
  toast('Leállítva.');
}

/* ------------------------------------------------------------------ credits (stage head) */
// the credits are fetched from the proxy at start-up and after every job (once more a little later: the proxy records
// a job's cost when its answer has ended); no polling
async function refreshCredit() {
  if ($('#app').hidden) return;                  // not signed in yet
  const num = $('#creditNum'), lbl = $('#creditLbl'), pop = $('#creditPop');
  const perFigure = money(state.info?.figure_cost_usd ?? 0.06);
  const kind = await invoke('key_kind').catch(() => 'none');
  if (kind === 'invite') {
    const code = await invoke('get_invite_code').catch(() => null);
    const { info, problem } = code ? await inviteInfo(code) : { problem: 'Nincs meghívókód.' };
    if (!info) {
      num.textContent = '–'; lbl.textContent = 'elérhető kreditek';
      pop.innerHTML = `<p>${esc(problem)}</p>`;
      return;
    }
    const left = info.daily_usd != null ? Math.max(0, info.daily_usd - info.today_usd)
      : info.monthly_usd != null ? Math.max(0, info.monthly_usd - info.month_usd) : null;
    num.textContent = left == null ? 'korlátlan' : creditNum(Math.floor(left * CREDITS_PER_USD + 1e-9) / CREDITS_PER_USD);   // what is left: rounded down
    lbl.textContent = left == null ? 'kredit' : info.daily_usd != null ? 'kredit ma elérhető' : 'kredit e hónapban';
    pop.innerHTML = `<p><b>Ez a te kereted a közös fiókban (${esc(info.name)}).</b></p>
      <p>Ma: ${fmtLimit(info.today_usd)} / ${fmtLimit(info.daily_usd)} · e hónapban: ${fmtLimit(info.month_usd)} / ${fmtLimit(info.monthly_usd)}.</p>
      <p>Egy ábra elkészítése átlagosan kb. <b>${perFigure}</b>; egy módosítás ennél jóval kevesebb, a kézi szerkesztés ingyenes.</p>
      <p class="caption">${CREDIT_NOTE}</p>`;
  } else {
    const s = await call('spent').catch(() => null);
    num.textContent = s ? creditNum(s.month) : '–';
    lbl.textContent = 'kredit e hónapban';
    pop.innerHTML = `<p><b>Saját Anthropic API-kulcsot használsz.</b></p>
      <p>Az ezen a gépen készült ábrák költsége: ma ${money(s?.today)}, e hónapban ${money(s?.month)}, összesen ${money(s?.total)}.</p>
      <p class="caption">${CREDIT_NOTE}</p>
      <p>Egy ábra elkészítése átlagosan kb. <b>${perFigure}</b>; egy módosítás ennél jóval kevesebb, a kézi szerkesztés ingyenes.</p>
      <p>A pontos egyenleg a <a href="#" data-link="https://console.anthropic.com/settings/billing">Claude Console Billing</a> oldalán látható.</p>`;
  }
}

/* ------------------------------------------------------------------ the rail (Manim AI's project list) */
async function refreshRows() {
  try { state.rows = await call('list'); } catch (e) { state.rows = []; }
  renderRail();
}

function savePins() { ls.set(LS.pins, JSON.stringify(state.pins)); }

function renderRail() {
  const ul = $('#projects');
  const q = $('#search').value.trim().toLowerCase();
  const rows = state.rows;
  state.pins = state.pins.filter(f => rows.some(r => r.folder === f));
  const match = r => !q || r.title.toLowerCase().includes(q) || fieldName(r.mode).toLowerCase().includes(q);
  const pinned = state.pins.map(f => rows.find(r => r.folder === f)).filter(r => r && match(r));
  const rest = rows.filter(r => !state.pins.includes(r.folder) && match(r)).slice(0, 200);
  ul.innerHTML = '';
  if (!pinned.length && !rest.length) {
    ul.innerHTML = `<li class="projects-empty">${q ? 'Nincs találat.' : 'Itt jelennek meg az elkészült ábráid.'}</li>`;
    return;
  }
  const row = r => {
    const li = document.createElement('li');
    const isPinned = state.pins.includes(r.folder);
    const running = state.job && state.job.folder === r.folder;
    li.className = (state.page === 'figure' && state.view === r.folder ? 'active ' : '') + (isPinned ? 'pinned' : '');
    li.title = r.title;
    li.innerHTML = `<div class="p-name"><span class="p-title"></span><span class="p-meta"><span class="p-ar">${esc(fieldName(r.mode))}</span><span>${esc(r.when.slice(0, 12))}</span>${running ? '<span class="p-run">készül…</span>' : r.ok ? (r.versions > 1 ? `<span>${r.versions} változat</span>` : '') : '<span class="p-fail">nincs ábra</span>'}</span></div>
      <div class="p-tools">
        <button class="pin" title="${isPinned ? 'Rögzítés megszüntetése' : 'Rögzítés felülre'}">${icon(isPinned ? 'pinFilled' : 'pin')}</button>
        <button class="dup" title="Feladat másolása új ábrába">${icon('duplicate')}</button>
        <button class="del" title="Törlés">${icon('trash')}</button>
      </div>`;
    li.querySelector('.p-title').textContent = r.title;
    li.onclick = () => openFigure(r.folder);
    li.querySelector('.pin').onclick = e => {
      e.stopPropagation();
      state.pins = isPinned ? state.pins.filter(f => f !== r.folder) : [r.folder, ...state.pins];
      savePins(); renderRail();
    };
    li.querySelector('.dup').onclick = e => { e.stopPropagation(); duplicateFigure(r.folder); };
    li.querySelector('.del').onclick = e => { e.stopPropagation(); deleteFigure(r.folder); };
    return li;
  };
  pinned.forEach(r => ul.appendChild(row(r)));
  if (pinned.length && rest.length) { const s = document.createElement('li'); s.className = 'sep'; ul.appendChild(s); }
  rest.forEach(r => ul.appendChild(row(r)));
}

function openFigure(folder) {
  if (state.view !== folder) { state.viewK = null; state.ed = null; state.taskOpen = false; state.dock = null; }
  state.page = 'figure'; state.view = folder;
  render();
}

function newFigure(keepText = false) {
  if (!keepText) { state.task = ''; state.own = ''; state.ownOpen = false; }
  state.page = 'start'; state.view = null; state.thread = null; state.ed = null;
  render();
  $('#task')?.focus();
}

/** A figure's task (and own solution) copied into a new figure's task card. */
async function duplicateFigure(folder) {
  try {
    const t = folder === state.view && state.thread ? state.thread : await call('thread', { folder });
    Object.assign(state, { task: t.task, own: t.solution_given, ownOpen: !!t.solution_given, mode: t.mode });
    newFigure(true);
    toast('A feladat bemásolva; módosítsd, majd Generál!');
  } catch (e) { showError(e); }
}

/** The app's own yes / no question; resolves true on yes. */
function askConfirm(title, text, yes = 'Törlés') {
  const d = $('#confirmBox');
  $('#confirmTitle').textContent = title;
  $('#confirmText').textContent = text;
  $('#confirmYes').textContent = yes;
  d.showModal();
  $('#confirmNo').focus();                         // the safe answer is the default
  return new Promise(res => {                      // answered by the buttons themselves (Esc: no)
    const done = yes => { $('#confirmYes').onclick = $('#confirmNo').onclick = d.oncancel = null; d.close(); res(yes); };
    $('#confirmYes').onclick = e => { e.preventDefault(); done(true); };
    $('#confirmNo').onclick = e => { e.preventDefault(); done(false); };
    d.oncancel = e => { e.preventDefault(); done(false); };
  });
}

async function deleteFigure(folder) {
  if (state.job && state.job.folder === folder) return toast('Ez az ábra most készül; előbb állítsd le.');
  const row = state.rows.find(r => r.folder === folder);
  const name = (row?.title || row?.task || '').trim();
  if (!await askConfirm('Törlöd az ábrát?', `${name ? `„${name.length > 80 ? name.slice(0, 79) + '…' : name}” ` : 'Az ábra '}`
      + 'minden változatával, a feladat szövegével és az összes fájljával együtt törlődik. Ez nem vonható vissza.')) return;
  try {
    await call('delete', { folder });
    state.pins = state.pins.filter(f => f !== folder); savePins();
    if (state.view === folder) { state.page = 'start'; state.view = null; state.thread = null; }
    await refreshRows();
    render();
    toast('Az ábra törölve.');
  } catch (e) { showError(e); }
}

/* ------------------------------------------------------------------ the stage */
/** The stage head: a title (start screen, library) or, with a figure open, its category with its icon. */
function setHead(title, meta = '', cat = null) {
  $('#title').hidden = !!cat;
  $('#title').textContent = title;
  $('#title').title = title;
  $('#catBadge').hidden = !cat;
  if (cat) $('#catBadge').innerHTML = `${icon(cat)}<span>${esc(fieldName(cat))}</span>`;
  $('#projMeta').hidden = !meta;
  $('#projMeta').textContent = meta;
}

/** Height (px) of a text's first two lines when it has more than two, else 0. */
function twoLinesHeight(el) {
  const range = document.createRange();
  range.selectNodeContents(el);
  const lines = [];
  for (const q of range.getClientRects()) {
    if (q.height <= 0 || q.width <= 0) continue;
    const l = lines.find(L => q.top < L.bottom - 2 && q.bottom > L.top + 2);     // overlapping: the same line
    if (l) { l.top = Math.min(l.top, q.top); l.bottom = Math.max(l.bottom, q.bottom); }
    else lines.push({ top: q.top, bottom: q.bottom });
  }
  if (lines.length <= 2) return 0;
  lines.sort((a, b) => a.top - b.top);
  return Math.ceil(lines[1].bottom - el.getBoundingClientRect().top + el.scrollTop) + 3;
}

/** A text to the clipboard as it was typed: formulas as TeX between $…$. */
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); toast('Szöveg kimásolva (a képletek $…$ között).'); }
  catch (e) { showError(e); }
}

/** The figure's task under the head: two lines when long, the button opens the whole text. */
function paintTaskbar(task) {
  const bar = $('#taskbar');
  bar.hidden = !task;
  if (!task) return;
  const text = $('#taskText');
  if (text.dataset.src !== task) { text.innerHTML = richText(task); text.dataset.src = task; }
  text.classList.toggle('open', state.taskOpen);
  // closed: exactly the first two lines (however tall their formulas are), measured on the drawn text
  const two = twoLinesHeight(text);
  text.style.maxHeight = state.taskOpen ? '' : (two ? two + 'px' : 'none');
  const long = state.taskOpen || !!two;
  bar.classList.toggle('clamped', long && !state.taskOpen);
  $('#btnTaskMore').hidden = !long;
  $('#btnTaskMore').innerHTML = icon(state.taskOpen ? 'chevronUp' : 'chevronDown');
  $('#btnTaskMore').title = state.taskOpen ? 'Kevesebb' : 'Teljes szöveg';
}

function render() {
  renderRail();
  const fig = state.page === 'figure' && state.view;
  if (!fig) dropWys();
  $('#app').classList.toggle('no-chat', state.page === 'start' || state.page === 'library');   // the assistant: a figure's only
  $('#starter').hidden = !!fig;
  $('#workspace').hidden = !fig;
  // the credits: in the assistant's corner on a figure's page, in the stage head elsewhere
  if (fig) $('.chat-head').append($('.credit')); else $('.stage-head-tools').prepend($('.credit'));
  $('.credit').classList.toggle('in-chat', !!fig);
  if (!fig) paintTaskbar('');
  if (state.page === 'library') renderLibrary();
  else if (fig) renderFigure();
  else renderStart();
  renderChat();
}

/* --- the start screen: the earlier page's category pills, task card and options, in Manim AI's cards */
const PILLS = {
  bg: { white: ['Fehér háttér', 'square'], transparent: ['Átlátszó háttér', 'checker'] },
  colors: { color: ['Színes', 'palette'], gray: ['Fekete-fehér', 'contrast'] },
};
const seg = (name, current, attr) => `<div class="seg big">${Object.entries(PILLS[name]).map(([k, [label, ic]]) =>
  `<button type="button" class="${k === current ? 'on' : ''}" data-${attr}="${k}">${icon(ic)}<span>${label}</span></button>`).join('')}</div>`;

function renderStart() {
  setHead('Új ábra');
  const el = $('#starter');
  const fields = state.info.fields;
  const cur = fields.find(f => f.key === state.mode) || fields[0];
  const busy = !!state.job || state.busy;
  el.innerHTML = `<div class="start">
    <div class="catbar">${fields.map(f => `<button type="button" class="${f.key === state.mode ? 'on' : ''}" data-cat="${f.key}">${icon(f.key)}<span>${esc(f.name)}</span></button>`).join('')}</div>
    <div class="subfields">${esc(cur.help.charAt(0).toUpperCase() + cur.help.slice(1))}</div>
    <div class="starter-col">
        <div class="starter-card prompt-card">
          <div class="card-head">
            <div><h2 class="serif">Mit ábrázoljunk?</h2>
              <p class="hint">Illeszd be a feladat szövegét. Az ábrára vonatkozó kéréseidet „Utasítás:” kezdetű sorba írhatod, pl. „Utasítás: ne mutasd a megoldást”.</p></div>
          </div>
          <textarea id="task" rows="7" placeholder="Pl.: Az ABCD húrnégyszögben AB = 20 cm, BC = 18 cm…">${esc(state.task)}</textarea>
          <div style="margin-top:10px">${expander('Adj hozzá saját megoldásmenetet itt!', '<textarea id="own" rows="5" style="width:100%;resize:vertical" placeholder="Ha megadod, az ábra a te jelöléseidet és megoldási menetedet követi.">' + esc(state.own) + '</textarea>', { open: state.ownOpen, ic: 'plus', id: 'ownExp' })}</div>
          <div class="prompt-foot">
            <span class="hint">Általában fél–két perc; a program ellenőrzi az ábrát, hibás ábra nem készül.</span>
            ${btn('btnGenerate', 'Generál!', 'sparkles', 'primary', busy ? 'disabled' : '')}
          </div>
        </div>
        <div class="starter-card opts">
          <div class="opt-split">
            <div class="opt"><span class="opt-label">Háttér</span>${seg('bg', state.bg, 'bg')}</div>
            <div class="opt"><span class="opt-label">Színmód</span>${seg('colors', state.colors, 'col')}</div>
          </div>
          <div class="opt"><span class="opt-label">Kategória</span><span class="hint" style="margin:0">${esc(cur.name)}: ${esc(cur.help)}. Ha a feladat máshová tartozik, az alkalmazás szól, és egy kattintással átteheted.</span></div>
        </div>
    </div></div>`;
  $$('[data-cat]').forEach(b => b.onclick = () => { state.mode = b.dataset.cat; ls.set(LS.mode, state.mode); render(); });
  $('#task').oninput = e => { state.task = e.target.value; };
  $('#own').oninput = e => { state.own = e.target.value; };
  $('#ownExp').ontoggle = e => { state.ownOpen = e.target.open; };
  $$('[data-bg]').forEach(b => b.onclick = () => { state.bg = b.dataset.bg; ls.set(LS.bg, state.bg); renderStart(); });
  $$('[data-col]').forEach(b => b.onclick = () => { state.colors = b.dataset.col; ls.set(LS.colors, state.colors); renderStart(); });
  $('#btnGenerate').onclick = () => {
    if (!state.task.trim()) { toast('Írd be vagy illeszd be a feladat szövegét, majd kattints a Generál! gombra.'); $('#task').focus(); return; }
    generate(state.task, state.own, state.mode);
  };
}

/* --- a figure: preview on top (white paper), version chips, the dock below */
async function renderFigure() {
  const folder = state.view;
  let t;
  try {
    t = await call('thread', { folder });
  } catch (e) {
    if (state.view !== folder) return;
    state.page = 'start'; state.view = null; render(); showError(e);
    return;
  }
  if (state.view !== folder || state.page !== 'figure') return;          // the user moved on meanwhile
  state.thread = t;
  const job = state.job && state.job.folder === folder ? state.job : null;
  const n = t.versions?.length || 0;
  if (state.viewK && (state.viewK > n || state.viewK < 1)) state.viewK = null;
  const k = state.viewK || n;
  setHead('', t.ok ? `${k}. változat` : job ? 'készül' : 'nincs ábra', t.mode);
  paintTaskbar(t.task);

  // the preview
  dropWys();
  const screen = $('#screen');
  screen.classList.toggle('dark', !t.ok);
  screen.classList.toggle('checker', t.ok && t.background === 'transparent');
  if (t.ok) {
    const v = t.versions[k - 1];
    screen.innerHTML = `<img alt="ábra" title="Teljes képernyő" />${job ? `<div class="working"><span class="spinner"></span><span>${job.kind === 'edit' ? 'A módosítás készül…' : 'Készül…'}</span></div>` : ''}`;
    const img = screen.querySelector('img');
    img.onload = () => screen.style.setProperty('--fig-ar', `${img.naturalWidth} / ${img.naturalHeight}`);
    call('image', { folder, rel: v.png }).then(b64 => { if (b64 && state.view === folder) img.src = 'data:image/png;base64,' + b64; }).catch(() => {});
    img.onclick = () => fullScreen(folder, v, `abra_${folder}_v${k}`);
  } else if (job) {
    screen.style.setProperty('--fig-ar', '4 / 3');
    screen.innerHTML = `<div class="empty"><div class="empty-ico"><span class="spinner"></span></div><h2 class="serif">Az ábra készül</h2><p>A modell megoldja a feladatot és megtervezi az ábrát, a program ellenőrzi. Általában fél–két perc; a lépéseket jobb oldalt látod.</p></div>`;
  } else {
    const f = t.failure;
    screen.style.setProperty('--fig-ar', '4 / 3');
    const wrong = f.kind === 'wrong_field';
    const p = f.kind === 'api' ? apiProblem(f.text) : null;
    screen.innerHTML = `<div class="empty"><div class="empty-ico">${icon(wrong ? 'sparkles' : 'alert')}</div><h2 class="serif">Nem készült ábra</h2>
      <p>${esc(p ? p.text : f.text)}</p>
      <div class="row">${wrong ? btn('btnRerun', `Futtatás: ${esc(fieldName(f.wrong_field))}`, 'play', 'primary') : ''}${p?.label ? btn('btnApiAction', esc(p.label), '', 'primary') : ''}${!wrong ? btn('btnShowLog', 'Mi volt a hiba?', 'terminal', 'ghost small') : ''}</div></div>`;
    if (wrong) $('#btnRerun').onclick = () => generate(t.task, t.solution_given, f.wrong_field, folder);
    if (p?.action) $('#btnApiAction').onclick = p.action;
    if ($('#btnShowLog')) $('#btnShowLog').onclick = () => setDock('log');
  }

  // the version chips (Manim AI's strip): current in yellow, the one shown framed
  $('#versions').hidden = !t.ok;
  if (t.ok) {
    $('#chips').innerHTML = t.versions.map(v => `<button type="button" class="${v.k === n ? 'current' : ''} ${v.k === k ? 'view' : ''}" data-k="${v.k}" title="${esc(versionTitle(v))}">v${v.k}</button>`).join('');
    $$('#chips button').forEach(b => b.onclick = () => { state.viewK = Number(b.dataset.k) === n ? null : Number(b.dataset.k); renderFigure(); });
    $('#btnRevert').hidden = k === n || !!job;
    $('#verCost').textContent = `összesen ${money4(t.versions[n - 1].total_usd)}`;
  }

  // the dock
  $('#logDot').hidden = t.ok;
  $$('.dock-tab').forEach(b => { b.disabled = !t.ok && b.id !== 'btnMore'; });
  $('[data-more="solution"]').disabled = !t.ok;
  renderDock();
  renderChat();
}

function versionTitle(v) {
  if (v.k === 1) return `1. változat: az eredeti ábra (${money4(v.cost_usd)})`;
  const what = { manual: 'Kézi szerkesztés', restyle: 'Színmód/háttér', restore: 'Visszatérés' }[v.kind] || 'Módosítás';
  return `${v.k}. változat – ${what}: ${v.request}${v.kind === 'edit' ? ` (${money4(v.cost_usd)})` : ''}`;
}

function setDock(tab) {
  const was = state.dock;
  if (tab === was) tab = null;                    // a second click on the open tab closes it
  state.dock = tab;
  if ((was === 'editor') !== (tab === 'editor') && state.thread?.ok) renderFigure();   // the preview: picture or editor
  else renderDock();
}

/** Továbbiak: a small menu under its button (fixed, so the scrolling tab row does not clip it). */
function toggleMore(open = $('#moreMenu').hidden) {
  const menu = $('#moreMenu'), b = $('#btnMore');
  menu.hidden = !open;
  b.setAttribute('aria-expanded', String(open));
  if (!open) return;
  const r = b.getBoundingClientRect();
  menu.style.left = Math.min(r.left, window.innerWidth - 240) + 'px';
  const h = menu.offsetHeight;                       // below the button, or above it when there is no room
  menu.style.top = (r.bottom + 4 + h > window.innerHeight - 8 ? Math.max(8, r.top - 4 - h) : r.bottom + 4) + 'px';
  menu.querySelectorAll('[data-more]').forEach(x => x.classList.toggle('on', x.dataset.more === state.dock));
}

function fullScreenNow() {
  const t = state.thread;
  if (!t || !t.ok) return;
  const k = state.viewK || t.versions.length;
  fullScreen(t.folder, t.versions[k - 1], `abra_${t.folder}_v${k}`);
}

function renderDock() {
  const t = state.thread;
  if (!t) return;
  $$('.dock-tab[data-dock]').forEach(b => { b.classList.toggle('on', b.dataset.dock === state.dock); b.setAttribute('aria-selected', String(b.dataset.dock === state.dock)); });
  $('#btnMore').classList.toggle('on', ['solution', 'log'].includes(state.dock));
  const panel = $('#dockPanel');
  const folder = t.folder;
  const n = t.versions?.length || 0;
  const k = state.viewK || n;
  const v = t.ok ? t.versions[k - 1] : null;
  paintPending();
  if (!state.dock) { panel.innerHTML = ''; return; }
  if (state.dock === 'editor' && t.ok) return renderEditor(panel);
  let h = '';
  if (state.dock === 'solution') {
    h = `<p class="opt-label">Megoldás${t.solution && t.solution_given ? ' (a megadott megoldás szerint)' : ''}</p>` +
      (t.solution ? `<div class="md">${richText(t.solution)}</div>` : '<p class="dock-empty">Ehhez az ábrához nem tartozik kidolgozott megoldás.</p>') +
      '<p class="opt-label sec">Ellenőrzés</p>' +
      (t.checks.length ? `<div class="log-list">${t.checks.map(c => `<div class="act ${c.ok ? 'ok' : 'err'}">${esc(c.text)}</div>`).join('')}</div>`
        : '<p class="hint">Ehhez az ábrához nem tartozik számszerű ellenőrzés; a szerkesztés pontosságát a program a felépítéskor ellenőrizte.</p>') +
      `<p class="caption">Próbálkozások: ${t.attempts} · modell: ${esc(t.models.join(', ') || '–')} · idő: ${t.seconds} s</p>`;
  } else if (state.dock === 'export') {
    h = `<div class="export-row">
        ${btn('exPng', 'PNG', 'image', 'small', 'title="600 dpi, 6 cm széles nyomatra"')}
        ${btn('exSvg', 'SVG', 'download', 'small', 'title="Vektoros, veszteség nélkül nagyítható"')}
        ${btn('exDir', 'Mappa', 'folder', 'small ghost', 'title="Az ábra összes fájlja és változata"')}
        <span class="caption">${k}. változat${k !== n ? ' (nem az aktuális)' : ''}</span>
      </div>`;
  } else if (state.dock === 'log') {
    const att = t.log.length ? t.log.map(a => `<div class="act ${a.problems.length ? 'warn' : 'ok'}">${a.attempt}. próbálkozás (${esc(a.model)}${a.effort ? ', ' + esc(a.effort) : ''}): ${a.problems.length ? a.problems.length + ' probléma' : 'rendben'}</div>
        ${a.problems.slice(0, 8).map(p => `<div class="caption"><code>${esc(p)}</code></div>`).join('')}${a.problems.length > 8 ? `<p class="caption">… és még ${a.problems.length - 8}</p>` : ''}`).join('')
      : `<p class="hint">${esc(t.message || 'Nincs részletes napló.')}</p>`;
    h = `<div class="log-list">${att}</div>
      <div class="row">${btn('btnBug', 'Hibajelentés mentése (zip)', 'bug', 'ghost small')}${btn('btnDelFig', 'Ábra törlése', 'trash', 'ghost small danger')}</div>
      <p class="caption">A zip a futás teljes naplóját tartalmazza (feladat, a modell válaszai, az ellenőrzés eredménye); ezt érdemes továbbítani, ha egy feladatnál nem készül ábra.</p>`;
  }
  panel.innerHTML = `<div class="dock-pad">${h}</div>`;
  if ($('#exPng')) {
    $('#exPng').onclick = () => saveFile(folder, v.png, `abra_${folder}_v${k}.png`, 'png');
    $('#exSvg').onclick = () => saveFile(folder, v.svg, `abra_${folder}_v${k}.svg`, 'svg');
    $('#exDir').onclick = revealFigure;
  }
  if ($('#btnBug')) $('#btnBug').onclick = () => saveZip('bug_report', { folder }, `hibajelentes_${folder}.zip`);
  if ($('#btnDelFig')) $('#btnDelFig').onclick = () => deleteFigure(folder);
}

function revealFigure() {
  const t = state.thread;
  if (t) revealItemInDir(t.path + (t.path.includes('\\') ? '\\' : '/') + (t.ok ? 'abra.png' : 'task.txt')).catch(showError);
}

/* --- Kézi szerkesztő (free): the figure itself is the editor (wysiwyg.js); the tab holds the background, Új felirat
   and the hidden elements (they cannot be clicked on the figure); changes collect in the pending bar */
async function renderEditor(panel) {
  const folder = state.view;
  const t = state.thread;
  const sig = t.versions.length;
  if (!state.ed || state.ed.folder !== folder || state.ed.sig !== sig) {
    panel.innerHTML = '<div class="dock-pad"><div class="act live"><span class="txt">A szerkesztő készül…</span></div></div>';
    let d;
    try { d = await call('editor', { folder }); } catch (e) { panel.innerHTML = `<div class="dock-pad">${note('error', esc(e.message))}</div>`; return; }
    if (state.view !== folder || state.dock !== 'editor') return;
    state.ed = { folder, sig, data: d, edits: {}, moves: {}, order: null, texts: structuredClone(d.texts || []), bg: d.background,
      canvas: d.canvas, past: [], future: [], seq: 0 };
  }
  const ed = state.ed;
  const canEdit = !!(ed.canvas && !ed.canvas.error);
  const shownK = new Set(canEdit ? ed.canvas.hits.items.map(h => h._k).filter(k => k != null) : []);
  const hidden = canEdit ? Object.values(ed.data.rows).filter(r => HIDE[r.Típus] && !shownK.has(r._k)) : [];
  let h = `<section class="editor"><header class="ed-head">
      ${canEdit ? `<div class="ed-tools">${btn('edUndo', '', 'undo', 'small icon-btn', `title="Visszavonás (Ctrl+Z)" ${ed.past.length ? '' : 'disabled'}`)}${btn('edRedo', '', 'redo', 'small icon-btn', `title="Újra (Ctrl+Y)" ${ed.future.length ? '' : 'disabled'}`)}${btn('edAddText', 'Új felirat', 'type', 'small', 'title="Szöveg az ábrára, bárhová (T)"')}</div>` : '<span></span>'}
      <div class="ed-bg"><span class="opt-label">Háttér</span>${seg('bg', ed.bg, 'edbg')}</div>
    </header><div class="ed-body">`;
  if (state.viewK && state.viewK !== t.versions.length) h += note('info', 'A kézi szerkesztés mindig az aktuális változatból indul (a sárga chip).');
  if (!canEdit) h += note('info', ed.canvas?.error ? esc(ed.canvas.error) : 'Ezen az ábrán nincs külön szerkeszthető elem; a háttér itt is cserélhető.');
  else h += '<p class="hint" style="margin-top:0">Kattints az ábrán egy elemre vagy feliratra: mellette megjelennek a beállításai. A feliratokat húzással mozgathatod.</p>';
  if (hidden.length) {
    h += `<p class="opt-label sec">Rejtett elemek</p><ul class="layers">${hidden.map(r => `<li class="hidden" data-k="${esc(r._k)}">
      <span class="sw" style="--sw:${LIST_SWATCH[cellOf(ed, r._k, 'Szín')] || 'transparent'}"></span>
      <span class="nm">${esc(r.Elem)}</span><small>${esc(KIND_WORD[r.Típus] || '')}</small>
      <button type="button" class="ghost small" data-show title="Megjelenítés">${icon('eye')}<span>Megjelenítés</span></button></li>`).join('')}</ul>`;
  }
  h += '</div></section>';
  panel.innerHTML = h;
  panel.querySelectorAll('[data-edbg]').forEach(b => b.onclick = () => {
    if (ed.bg === b.dataset.edbg) return;
    remember(ed); ed.bg = b.dataset.edbg; renderEditor(panel); edChanged(ed);
  });
  if ($('#edAddText')) $('#edAddText').onclick = () => addText(ed);
  if ($('#edUndo')) $('#edUndo').onclick = () => stepHistory(ed, ed.past, ed.future);
  if ($('#edRedo')) $('#edRedo').onclick = () => stepHistory(ed, ed.future, ed.past);
  panel.querySelectorAll('[data-show]').forEach(b => b.onclick = () => setShown(ed, b.closest('li').dataset.k, true));
  paintCanvas();
}

const HIDE = { vonal: 'rejtett', 'szög': 'rejtett', 'terület': 'kitöltés nélkül', pont: 'pötty nélkül', 'határ': 'rejtett', tengely: 'rejtett' };
const SHOW = { vonal: 'normál', 'szög': 'normál', 'terület': 'kitöltéssel', pont: 'pöttyel', 'határ': 'látható', tengely: 'látható' };
const KIND_WORD = { pont: 'pont', vonal: 'vonal', 'szög': 'szög', 'terület': 'terület', 'határ': 'határvonal', tengely: 'tengelypont', halmaz: 'halmaz' };
const curOrder = ed => ed.order || ed.canvas.hits.order || [];
const LIST_SWATCH = { fekete: '#1b1b1b', piros: '#DA291C', 'zöld': '#2D8A2D', 'kék': '#2A5DB0', 'szürke': '#BFBFBF' };
const cellOf = (ed, k, col) => (ed.edits[k] && col in ed.edits[k]) ? ed.edits[k][col] : ed.data.rows[k]?.[col];

/** Show a hidden element again, or hide one (a point: its dot and its name together). */
function setShown(ed, k, show) {
  const r = ed.data.rows[k];
  if (!r) return;
  const cells = {};
  if (show) {
    cells['Megjelenés'] = HIDE[r.Típus] === r['Megjelenés'] ? SHOW[r.Típus] : r['Megjelenés'];
    if (r.Típus === 'pont' && !cellOf(ed, k, 'Felirat')) cells.Felirat = r.Felirat || r.Elem;
  } else {
    cells['Megjelenés'] = HIDE[r.Típus];
    if (r.Típus === 'pont') cells.Felirat = '';
  }
  remember(ed);
  for (const [col, v] of Object.entries(cells)) {
    const c = (ed.edits[k] ||= {});
    if (String(r[col] ?? '') === String(v)) delete c[col]; else c[col] = v;
    if (!Object.keys(c).length) delete ed.edits[k];
  }
  if (!show && wys?.sel?._k === k) wys.select(null);
  edChanged(ed);
}

function setOrder(ed, order) {
  const was = curOrder(ed);
  if (order.length === was.length && order.every((k, i) => k === was[i])) return;
  remember(ed);
  ed.order = order;
  edChanged(ed);
}

/** A transparent background shows as a light checkerboard (the editor's choice while it is open). */
function paintChecker() {
  const ed = state.ed;
  const bg = state.dock === 'editor' && ed && ed.folder === state.view ? ed.bg : state.thread?.background;
  $('#screen')?.classList.toggle('checker', bg === 'transparent');
}

/* --- the figure as the editor (wysiwyg.js): click to select, pop-up beside it, drag labels */
let wys = null;

function dropWys() {
  if (wys) { wys.destroy(); wys = null; }
  $('#editBadge').hidden = true;
}

/** The editable figure in the preview, when the editor is open on the current version. */
function paintCanvas() {
  const ed = state.ed, t = state.thread;
  const current = !state.viewK || state.viewK === t?.versions?.length;
  const job = state.job && state.job.folder === state.view;
  if (!ed || ed.folder !== state.view || state.dock !== 'editor' || !current || job || !ed.canvas || ed.canvas.error) {
    if (ed?.canvas?.error && state.dock === 'editor') toast(ed.canvas.error);
    return;
  }
  if (wys && wys.alive && wys.screen.isConnected && wys.ed === ed) return;   // already there: drafts update it
  dropWys();                                    // (or wired to an earlier edit session: opened twice quickly)
  const screen = $('#screen');
  screen.classList.remove('dark');
  wys = new Wys(screen, {
    tables: ed.data.tables,
    rows: ed.data.rows,
    value: (k, col) => (ed.edits[k] && col in ed.edits[k]) ? ed.edits[k][col] : ed.data.rows[k]?.[col],
    setCell: (k, col, v, typing) => {
      setCell(ed, k, col, v, typing);
      if (state.dock === 'editor' && !typing) renderEditor($('#dockPanel'));        // the hidden list
    },
    move: (key, at) => {
      remember(ed);
      ed.moves[key] = at;                            // null: back to an automatic place
      if (at === null && !ed.data.canvas.hits.labels.find(l => l.key === key)?.custom) delete ed.moves[key];   // as it was
      edChanged(ed);
      wys?.refreshPopover();                         // its place: egyéni now (or auto)
    },
    labelMode: key => {                              // 'custom': placed by hand; 'auto': where the program puts it
      if (key in ed.moves) return ed.moves[key] ? 'custom' : 'auto';
      return ed.canvas.hits.labels.find(l => l.key === key)?.custom ? 'custom' : 'auto';
    },
    moved: key => key in ed.moves,
    layer: (key, how) => setOrder(ed, reorder(curOrder(ed), key, how, ed.canvas.hits.items)),
    text: id => ed.texts.find(t => t.id === id) || null,
    addText: () => addText(ed),
    setText: (id, patch, typing) => {
      const t = ed.texts.find(x => x.id === id);
      if (!t || Object.entries(patch).every(([k, v]) => t[k] === v)) return;
      const key = `text:${id}|${Object.keys(patch).join()}`;
      if (!typing || ed.typingFrom !== key) remember(ed);
      ed.typingFrom = typing ? key : null;
      Object.assign(t, patch);
      edChanged(ed, typing);
    },
    deleteText: id => {
      remember(ed);
      ed.texts = ed.texts.filter(t => t.id !== id);
      delete ed.moves[`text:${id}`];
      wys?.select(null);
      edChanged(ed);
    },
    undo: () => stepHistory(ed, ed.past, ed.future),
    redo: () => stepHistory(ed, ed.future, ed.past),
  });
  wys.ed = ed;
  wys.setCanvas(ed.canvas);
  $('#editBadge').hidden = false;                     // the pencil: the figure is being edited
  paintChecker();
}

/** Új felirat: a new free text in the middle of the figure, selected with its text box ready for typing. */
function addText(ed) {
  const h = ed.canvas.hits;
  const at = [(h.box[0] + h.box[1]) / 2, (h.box[2] + h.box[3]) / 2 / h.ysc];
  const id = 't' + Date.now().toString(36);
  remember(ed);
  ed.texts.push({ id, text: 'Szöveg', at, color: 'black' });
  ed.selectAfterDraft = `text:${id}`;
  edChanged(ed);
}

const textsChanged = ed => JSON.stringify(ed.texts) !== JSON.stringify(ed.data.texts || []);

/** One cell edited (pop-up or table); typing in a text box is one undo step until the box is left. */
function setCell(ed, k, col, value, typing) {
  const now = (ed.edits[k] && col in ed.edits[k]) ? ed.edits[k][col] : ed.data.rows[k]?.[col];
  if (String(now ?? '') === String(value)) { if (!typing) ed.typingFrom = null; return; }   // e.g. leaving a text box
  const key = `${k}|${col}`;
  if (!typing || ed.typingFrom !== key) remember(ed);
  ed.typingFrom = typing ? key : null;
  const row = ed.data.rows[k] || {};
  const cells = (ed.edits[k] ||= {});
  if (String(row[col] ?? '') === String(value)) delete cells[col];
  else cells[col] = value;
  if (!Object.keys(cells).length) delete ed.edits[k];
  if (col === 'Felirat helye') {                    // the other side: the program places the label again
    for (const l of ed.canvas?.hits?.labels || []) if (l._k === k) ed.moves[l.key] = null;
  }
  edChanged(ed, typing);
}

function snapshot(ed) { return JSON.stringify({ edits: ed.edits, moves: ed.moves, order: ed.order, texts: ed.texts, bg: ed.bg }); }

function remember(ed) {
  ed.past.push(snapshot(ed));
  if (ed.past.length > 200) ed.past.shift();
  ed.future = [];
}

function stepHistory(ed, from, to) {
  if (!from.length) return;
  to.push(snapshot(ed));
  Object.assign(ed, JSON.parse(from.pop()));
  ed.typingFrom = null;
  if (state.dock === 'editor') renderEditor($('#dockPanel'));
  wys?.refreshPopover();
  edChanged(ed);
}

/** Something changed: the pending bar, and the figure drawn again (after a short pause while typing). */
function edChanged(ed, typing = false) {
  paintPending();
  clearTimeout(ed.timer);
  ed.timer = setTimeout(() => drawDraft(ed), typing ? 350 : 0);
}

async function drawDraft(ed) {
  const seq = ++ed.seq;
  if (!Object.keys(ed.edits).length && !Object.keys(ed.moves).length && !ed.order && !textsChanged(ed)
      && ed.bg === ed.data.background) {
    ed.canvas = ed.data.canvas;                      // back to the start: nothing to draw
    if (wys) { wys.setCanvas(ed.canvas); wys.showError(null); }
    if (state.dock === 'editor') renderEditor($('#dockPanel'));
    return;
  }
  wys?.busy(true);
  try {
    const c = await call('draft', { folder: ed.folder, background: ed.bg, edited: ed.edits, moves: ed.moves, order: ed.order,
      texts: textsChanged(ed) ? ed.texts : null });
    if (seq !== ed.seq || state.ed !== ed) return;                 // a newer change is being drawn
    if (c.error) { wys?.showError(c.error); return; }
    ed.canvas = c;
    if (wys) { wys.setCanvas(c); wys.showError(null); }
    if (ed.selectAfterDraft && wys) {                  // a new text: selected, ready to type
      wys.select({ type: 'label', key: ed.selectAfterDraft, _k: null });
      wys.focusText();
      ed.selectAfterDraft = null;
    }
    if (state.dock === 'editor') renderEditor($('#dockPanel'));                        // the hidden ones
  } catch (e) {
    if (seq === ed.seq) wys?.showError(e.message);
  } finally {
    if (seq === ed.seq) wys?.busy(false);
  }
}

function pendingCount() {
  const ed = state.ed;
  if (!ed || ed.folder !== state.view) return 0;
  return Object.keys(ed.edits).length + Object.keys(ed.moves || {}).length + (ed.order ? 1 : 0) + (textsChanged(ed) ? 1 : 0)
    + (ed.bg !== ed.data.background ? 1 : 0);
}

function paintPending() {
  const n = pendingCount();
  const editing = state.dock === 'editor' && !!state.thread?.ok;
  $('#pending').hidden = !n && !editing;             // while the editor tab is open: always there
  $('#edApply').disabled = !n;
  $('#edDiscard').disabled = !n;
  paintChecker();
  $('#edBadge').hidden = !n;
  $('#edBadge').textContent = n;
  $('#edCount').textContent = `${n} módosítás`;
  const ed = state.ed;                               // the editor tab's undo / redo buttons
  if ($('#edUndo') && ed) { $('#edUndo').disabled = !ed.past.length; $('#edRedo').disabled = !ed.future.length; }
}

async function applyManual() {
  const ed = state.ed;
  if (!ed) return;
  $('#edApply').disabled = true;
  try {
    await call('manual', { folder: ed.folder, background: ed.bg, edited: ed.edits, moves: ed.moves, order: ed.order,
      texts: textsChanged(ed) ? ed.texts : null });
    dropWys();
    state.ed = null; state.viewK = null;
    await refreshRows();
    renderFigure();
    toast('Kész: új változat, kredit nélkül.');
  } catch (e) { showError(e); } finally { $('#edApply').disabled = false; }
}

async function restoreVersion() {
  const t = state.thread;
  if (!t || !state.viewK) return;
  try {
    await call('restore', { folder: t.folder, version: state.viewK });
    state.viewK = null; state.ed = null;
    await refreshRows();
    renderFigure();
    toast('Ez a változat lett az aktuális (új változatként).');
  } catch (e) { showError(e); }
}

/* --- jobs: a new figure, a modification */
/** Pipeline log lines in the teacher's words, with Manim AI's status-line kind (others are not shown). */
function friendly(line) {
  let m = line.match(/attempt (\d+): asking/);
  if (m && !/edit attempt/.test(line)) return [`${m[1]}. próbálkozás: a modell megoldja a feladatot és megtervezi az ábrát`, ''];
  m = line.match(/edit attempt (\d+): asking/);
  if (m) return [`${m[1]}. próbálkozás: a modell módosítja az ábrát`, ''];
  if (/temporarily unavailable/.test(line)) return ['A szolgáltatás most túlterhelt, rövid várakozás után újrapróbálom…', 'warn'];
  if (/\]\s+OK/.test(line)) return ['Ellenőrzés: a megoldás és az ábra egyezik.', 'ok'];
  if (/FAILED/.test(line)) return ['Az ellenőrzés hibát talált, a modell javítja…', 'warn'];
  if (/layout warning/.test(line)) return ['Az ábra helyes, de zsúfolt; a modell rendezi…', 'warn'];
  return null;
}

function jobProgress(ev) {
  if (!state.job) return;
  if (ev.folder && !state.job.folder) {             // the new figure's folder: show it at once
    state.job.folder = ev.folder;
    refreshRows().then(() => { if (state.page === 'start') openFigure(ev.folder); });
    return;
  }
  const t = ev.line && friendly(ev.line);
  if (t) { state.job.lines.push(t); renderChat(); }
}

function setBusy(busy) {
  $('#btnStop').hidden = !busy;
  $('#btnSend').hidden = busy;
  if ($('#btnGenerate')) $('#btnGenerate').disabled = busy;
}

async function generate(task, own, mode, folder = null) {
  if (state.job || state.busy) return toast('Még dolgozom az előző kérésen.');
  state.mode = mode; ls.set(LS.mode, mode);
  state.job = { kind: 'generate', folder, task, lines: [], start: Date.now() };
  setBusy(true);
  if (folder) openFigure(folder); else render();
  try {
    const r = await call('generate', { task, solution: own || '', mode, background: state.bg, colors: state.colors, folder }, jobProgress);
    state.job = null; setBusy(false);
    if (!folder) { state.task = ''; state.own = ''; state.ownOpen = false; }
    await refreshRows();
    state.viewK = null;
    if (state.page !== 'library') openFigure(r.folder);
    toast(r.ok ? 'Kész az ábra.' : 'Nem készült ábra.');
  } catch (e) {
    state.job = null; setBusy(false);
    if (!e.cancelled) { render(); showError(e); }
  } finally {
    setTimeout(refreshCredit, 5000);                // once: the proxy records the cost when the answer has ended
  }
}

async function runEdit(folder, request) {
  if (state.job || state.busy) return toast('Még dolgozom az előző kérésen.');
  state.job = { kind: 'edit', folder, request, lines: [], start: Date.now() };
  setBusy(true);
  state.viewK = null;
  renderFigure();
  try {
    const r = await call('edit', { folder, request }, jobProgress);
    state.job = null; setBusy(false);
    state.ed = null;
    await refreshRows();
    if (state.view === folder) renderFigure();
    if (!r.ok) toast('A módosítás nem készült el; az ábra változatlan.');
  } catch (e) {
    state.job = null; setBusy(false);
    if (!e.cancelled) { showError(e); if (state.view === folder) renderFigure(); }
  } finally {
    setTimeout(refreshCredit, 5000);                // once: the proxy records the cost when the answer has ended
  }
}

/* --- the assistant: the figure's story as a chat, and the composer */
function renderChat() {
  const box = $('#messages');
  const t = state.page === 'figure' ? state.thread : null;
  const job = state.job;
  const figOpen = t && t.folder === state.view;
  let h = '';
  // a message as it was typed (formulas as TeX between $…$): the copy button copies that
  const user = (html, src) => `<div class="msg user md">${html}<button type="button" class="ghost small msg-copy" data-copy="${esc(src)}" title="Szöveg másolása (képletek $…$ között)">${icon('copy')}</button></div>`;
  const act = (text, kind = '') => `<div class="act ${kind}">${text}</div>`;
  if (figOpen) {
    h += user(richText(t.task), t.task);
    const genJob = job && job.kind === 'generate' && job.folder === t.folder;
    if (!genJob) {
      if (t.ok) h += act(`Kész: <span class="v">1. változat</span> · ${money4(t.cost_usd)}${t.attempts > 1 ? ` · ${t.attempts} próbálkozásból` : ''}`, 'ok');
      else h += act(esc(t.failure.kind === 'api' ? apiProblem(t.failure.text).text : t.failure.text), 'err');
    }
    for (const e of t.events || []) {
      if (e.kind === 'edit') {
        h += user(esc(e.request), e.request);
        h += e.ok ? act(`Kész: <span class="v">${e.version}. változat</span> · ${money4(e.cost_usd)}`, 'ok')
          : act(`Nem sikerült, az ábra változatlan. ${esc(e.message)} · ${money4(e.cost_usd)}`, 'err');
      } else if (e.kind === 'restore') {
        h += act(`${esc(e.request)} → <span class="v">${e.version}. változat</span>`, '');
      } else {
        h += act(`Kézi szerkesztés (ingyenes): ${esc(e.request)} → <span class="v">${e.version}. változat</span>`, 'cost');
      }
    }
  }
  if (job && (!figOpen || job.folder === t?.folder)) {
    if (!figOpen && job.kind === 'generate') h += user(richText(job.task), job.task);
    if (job.kind === 'edit') h += user(esc(job.request), job.request);
    h += job.lines.map(([text, kind]) => act(esc(text), kind)).join('');
    h += `<div class="act live"><span class="txt">${job.kind === 'edit' ? 'A módosítás készül' : 'Az ábra készül'}…</span><span class="clock">${fmtClock((Date.now() - job.start) / 1000)}</span></div>`;
  } else if (job && figOpen) {
    h += act('Egy másik ábra készül; a rail-ben „készül…” jelzi.', 'warn');
  }
  if (!h) {
    h = `<p class="chat-hint">Írd ide a feladat szövegét, és a kiválasztott kategóriában (${esc(fieldName(state.mode))}) elkészül az ábra. Egy kész ábránál ugyanitt kérhetsz módosítást: „az AB szakasz legyen kék”.</p>`;
  }
  box.innerHTML = h;
  box.querySelectorAll('[data-copy]').forEach(b => b.onclick = () => copyText(b.dataset.copy));
  box.scrollTop = box.scrollHeight;
  // composer mode
  const editing = figOpen && t.ok;
  $('#composerMode').innerHTML = editing
    ? `<p class="composer-tip">Az asszisztenssel új elemeket adhatsz az ábrához (szakaszt, egyenest, pontot, szöget…). A színeket, a vonalakat és a feliratok helyét ingyen állíthatod a <b>Kézi szerkesztőben</b>.</p>
       <span class="composer-line">${icon('edit')}<span>Módosítás kérése · ${t.versions.length}. változatból (kb. 1–3 kredit)</span></span>`
    : `${icon('sparkles')}<span>Új ábra · ${esc(fieldName(figOpen ? t.mode : state.mode))}</span>`;
  $('#input').placeholder = editing ? 'Pl.: húzd be az AC átlót; jelöld a BC oldal felezőpontját F-fel…' : 'Illeszd be a feladat szövegét…';
}
setInterval(() => {
  const c = document.querySelector('#messages .act.live .clock');
  if (c && state.job) c.textContent = fmtClock((Date.now() - state.job.start) / 1000);
}, 1000);

function autoGrow(ta) {
  ta.style.height = 'auto';
  ta.style.height = Math.min(ta.scrollHeight, window.innerHeight * 0.36) + 'px';
}

function submitChat() {
  const text = $('#input').value.trim();
  if (!text) return;
  if (state.job || state.busy) return toast('Még dolgozom az előző kérésen.');
  const t = state.page === 'figure' ? state.thread : null;
  $('#input').value = ''; autoGrow($('#input'));
  if (t && t.ok && t.folder === state.view) runEdit(t.folder, text);
  else generate(text, state.page === 'start' ? state.own : '', t ? t.mode : state.mode);
}

/* --- saving files */
async function saveFile(folder, rel, name, ext) {
  try {
    const dest = await save({ defaultPath: await join(await downloadDir(), name), filters: [{ name: ext.toUpperCase(), extensions: [ext] }] });
    if (!dest) return;
    await call('export', { folder, rel, dest });
    toast('Elmentve: ' + dest);
  } catch (e) { showError(e); }
}

async function saveZip(cmd, args, name) {
  try {
    const dest = await save({ defaultPath: await join(await downloadDir(), name), filters: [{ name: 'ZIP', extensions: ['zip'] }] });
    if (!dest) return;
    await call(cmd, { ...args, dest });
    toast('Elmentve: ' + dest);
  } catch (e) { showError(e); }
}

let fsZoom = 1;                                  // full screen: 1 = fits the window; up to 8x

function fsSetZoom(z) {
  const img = $('#fsImg'), paper = $('#fsPaper');
  if (fsZoom === 1 && z !== 1) fsSetZoom.base = img.clientWidth;      // the fitted width, measured once
  fsZoom = Math.min(8, Math.max(0.2, Math.round(z * 100) / 100));    // 20% … 800% of the fitted size
  if (Math.abs(fsZoom - 1) < 0.01) fsZoom = 1;
  paper.classList.toggle('zoomed', fsZoom !== 1);
  img.style.width = fsZoom !== 1 ? `${fsSetZoom.base * fsZoom}px` : '';
  $('#fsFit').textContent = `${Math.round(fsZoom * 100)}%`;
}

function fullScreen(folder, v, stem) {
  fsSetZoom(1);
  $('#fullscreen').classList.toggle('checker', state.thread?.background === 'transparent');
  $('#fsImg').removeAttribute('src');
  call('image', { folder, rel: v.png }).then(b64 => { if (b64) $('#fsImg').src = 'data:image/png;base64,' + b64; }).catch(showError);
  $('#fullscreen').showModal();
}

/* --- Könyvtár: every figure on this computer */
function renderLibrary() {
  const items = state.rows.filter(r => r.ok);
  setHead('Könyvtár', `${items.length} ábra`);
  const shown = items.slice(0, state.libShown);
  const el = $('#starter');
  el.innerHTML = `<div class="library"><div class="pagehead"><div><h2 class="serif">Minden elkészült ábra</h2>
      <p class="caption">Az ábrák helye: <code>${esc(state.info.figures)}</code></p></div>
      <div class="row">${btn('btnLibDir', 'Mappa megnyitása', 'folder', 'ghost small')}${btn('btnBack', 'Új ábra', 'plus', 'small')}</div></div>
    ${items.length ? `<div class="grid">${shown.map(r => `<div class="starter-card figcard" data-lib="${esc(r.folder)}">
        <div class="paper"><img data-folder="${esc(r.folder)}" alt="" /></div>
        <span class="p-meta caption"><span class="p-ar">${esc(fieldName(r.mode))}</span> ${esc(r.when)}${r.versions > 1 ? ` · ${r.versions} változat` : ''}</span>
        <div class="t">${esc(r.title)}</div></div>`).join('')}</div>
      ${items.length > shown.length ? `<div class="row">${btn('btnLibMore', `Továbbiak betöltése (${items.length - shown.length} még)`, 'plus', 'ghost')}</div>` : ''}`
      : note('info', 'Még nincs elkészült ábra.')}</div>`;
  $('#btnBack').onclick = () => newFigure();
  $('#btnLibDir').onclick = () => revealItemInDir(state.info.figures).catch(showError);
  $$('[data-lib]').forEach(b => b.onclick = () => openFigure(b.dataset.lib));
  if ($('#btnLibMore')) $('#btnLibMore').onclick = () => { state.libShown += 24; renderLibrary(); };
  el.querySelectorAll('img[data-folder]').forEach(img => call('image', { folder: img.dataset.folder, rel: 'abra.png' })
    .then(b64 => { if (b64) img.src = 'data:image/png;base64,' + b64; }).catch(() => {}));
}

/* ------------------------------------------------------------------ settings */
async function openSettings() {
  $('#figDir').textContent = state.info?.figures || '';
  $('#envDir').textContent = state.env?.env_dir || '';
  const status = $('#settingsStatus');
  status.classList.remove('err'); status.textContent = '';
  // „Belépés a csoportkóddal”: for whoever is not on the shared account (own key, no key) or whose code stopped working
  const signin = on => { $('#settingsSigninRow').hidden = !(on && PROXY_URL); };
  signin(false);
  invoke('key_kind').then(async kind => {
    if (kind === 'own') status.textContent = 'Saját Anthropic API-kulcsot használsz.';
    if (kind !== 'invite') return signin(true);
    status.textContent = 'Meghívókóddal használod a közös fiókot.';
    const code = await invoke('get_invite_code').catch(() => null);
    const { info, problem, dead } = await inviteInfo(code || '');
    if (info) status.textContent = `Meghívókóddal használod a közös fiókot (${info.name}). ${budgetText(info)}`;
    if (problem) { status.classList.add('err'); status.textContent = problem; }
    signin(!!dead);                                    // revoked / unknown code (not: offline)
  }).catch(() => signin(true));
  $('#settings').showModal();
}

async function repairEnv() {
  if (!await askConfirm('Újratelepíted a Python-környezetet?', 'Ez néhány percig tart. Az ábráid megmaradnak.', 'Újratelepítés')) return;
  $('#settings').close();
  await invoke('agent_stop');
  rejectAll('Újratelepítés.');
  showSetup();
  $$('.steps li').forEach(li => li.classList.remove('done', 'running', 'error'));
  runInstall(true);
}

/* ------------------------------------------------------------------ resizable panels (Manim AI) */
const panelDefaults = () => (window.innerWidth < 1180 ? { rail: 200, chat: 320, preview: 58 } : { rail: 236, chat: 380, preview: 58 });
let panels = (() => { try { return { ...panelDefaults(), ...JSON.parse(ls.get(LS.panels, '{}')) }; } catch { return panelDefaults(); } })();
function applyPanels(save = false) {
  const W = window.innerWidth, MID = 480;
  const rail = Math.round(Math.min(Math.max(panels.rail, 175), 420, W - MID - 280));
  const chat = Math.round(Math.min(Math.max(panels.chat, 280), 700, W - MID - rail));
  $('#app').style.setProperty('--rail-w', Math.max(175, rail) + 'px');
  $('#app').style.setProperty('--chat-w', Math.max(280, chat) + 'px');
  $('#workspace').style.setProperty('--preview-h', Math.min(Math.max(panels.preview, 25), 75) + '%');
  if (save) ls.set(LS.panels, JSON.stringify(panels));
}
for (const [id, side] of [['#splitLeft', 'rail'], ['#splitRight', 'chat']]) {
  const el = $(id);
  el.onpointerdown = e => {
    e.preventDefault();
    el.setPointerCapture(e.pointerId);
    el.classList.add('drag'); document.body.classList.add('resizing');
    const move = ev => { panels[side] = side === 'rail' ? ev.clientX : window.innerWidth - ev.clientX; applyPanels(); };
    const up = () => {
      el.classList.remove('drag'); document.body.classList.remove('resizing');
      el.removeEventListener('pointermove', move); el.removeEventListener('pointerup', up);
      applyPanels(true);
    };
    el.addEventListener('pointermove', move); el.addEventListener('pointerup', up);
  };
  el.ondblclick = () => { panels[side] = panelDefaults()[side]; applyPanels(true); };
}
{
  const el = $('#splitStage');
  el.onpointerdown = e => {
    e.preventDefault();
    el.setPointerCapture(e.pointerId);
    el.classList.add('drag'); document.body.classList.add('h-resizing');
    const ws = $('#workspace').getBoundingClientRect();
    const move = ev => { panels.preview = 100 * (ev.clientY - ws.top) / ws.height; applyPanels(); };
    const up = () => {
      el.classList.remove('drag'); document.body.classList.remove('h-resizing');
      el.removeEventListener('pointermove', move); el.removeEventListener('pointerup', up);
      applyPanels(true);
    };
    el.addEventListener('pointermove', move); el.addEventListener('pointerup', up);
  };
  el.ondblclick = () => { panels.preview = panelDefaults().preview; applyPanels(true); };
}
window.addEventListener('resize', () => {
  applyPanels();
  if (state.page === 'figure' && state.thread) paintTaskbar(state.thread.task);
});
// a formula drawn in the task: the task may have become taller than two lines
window.addEventListener('math-drawn', () => { if (state.page === 'figure' && state.thread) paintTaskbar(state.thread.task); });

/* ------------------------------------------------------------------ wiring */
document.addEventListener('click', e => {
  const a = e.target.closest('[data-link]'); if (a) { e.preventDefault(); openLink(a.dataset.link); }
  const c = e.target.closest('[data-close]'); if (c) c.closest('dialog').close();
  if (!e.target.closest('.popover-wrap')) $('#creditPop').hidden = true;
  if (!e.target.closest('#moreMenu')) toggleMore(false);
});
wireEyeToggle('#btnKeyToggle1', '#keyInput');
wireEyeToggle('#btnKeyToggle2', '#keyInput2');
$('#btnCreditHelp').onclick = () => { $('#creditPop').hidden = !$('#creditPop').hidden; };
$('#btnInstall').onclick = () => runInstall(false);
$('#btnSaveKey').onclick = async () => { if (await saveKey($('#keyInput'), $('#keyStatus'))) afterEnv(); };
$('#keyInput').onkeydown = e => { if (e.key === 'Enter') $('#btnSaveKey').click(); };
$('#btnSignup').onclick = signup;
$('#signupName').onkeydown = e => { if (e.key === 'Enter') $('#signupGroup').focus(); };
$('#signupGroup').onkeydown = e => { if (e.key === 'Enter') signup(); };
$('#linkHaveKey').onclick = e => { e.preventDefault(); showKeyForm(true); };
$('#linkSignup').onclick = e => { e.preventDefault(); showKeyForm(false); };
$('#linkSigninBack').onclick = e => { e.preventDefault(); afterEnv(); };
$('#btnSettingsSignin').onclick = openSignin;
$('#btnNew').onclick = () => newFigure();
$('#btnLibrary').onclick = () => { state.page = 'library'; state.view = null; state.thread = null; state.libShown = 24; render(); };
$('#search').oninput = renderRail;
$$('.dock-tab[data-dock]').forEach(b => b.onclick = () => setDock(b.dataset.dock));
$('#btnFs').onclick = fullScreenNow;
$('#btnMore').onclick = e => { e.stopPropagation(); toggleMore(); };
$('#fsIn').onclick = () => fsSetZoom(fsZoom * 1.5);
$('#fsOut').onclick = () => fsSetZoom(fsZoom / 1.5);
$('#fsFit').onclick = () => fsSetZoom(1);
$('#fsPaper').addEventListener('wheel', e => {          // Ctrl + wheel zooms too
  if (!e.ctrlKey) return;
  e.preventDefault();
  fsSetZoom(fsZoom * (e.deltaY < 0 ? 1.25 : 0.8));
}, { passive: false });
$('#fullscreen').addEventListener('keydown', e => {
  if (e.key === '+' || e.key === '=') fsSetZoom(fsZoom * 1.5);
  else if (e.key === '-') fsSetZoom(fsZoom / 1.5);
  else if (e.key === '0') fsSetZoom(1);
});
$$('[data-more]').forEach(b => b.onclick = () => { toggleMore(false); setDock(b.dataset.more); });
window.addEventListener('blur', () => toggleMore(false));
$('#btnRevert').onclick = restoreVersion;
$('#edApply').onclick = applyManual;
$('#edDiscard').onclick = () => {
  const ed = state.ed;
  if (ed) {
    remember(ed); ed.edits = {}; ed.moves = {}; ed.order = null; ed.texts = structuredClone(ed.data.texts || []);
    ed.bg = ed.data.background; edChanged(ed); wys?.select(null);
  }
  renderDock();
};
$('#btnTaskMore').onclick = () => { state.taskOpen = !state.taskOpen; paintTaskbar(state.thread?.task || ''); };
$('#btnTaskCopy').onclick = () => copyText(state.thread?.task || '');
$('#composer').onsubmit = e => { e.preventDefault(); submitChat(); };
$('#input').onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submitChat(); } };
$('#input').oninput = () => autoGrow($('#input'));
$('#btnStop').onclick = stopJob;
$('#btnSettings').onclick = openSettings;
$('#btnOpenDir').onclick = () => state.info && revealItemInDir(state.info.figures).catch(showError);
$('#btnSettingsSave').onclick = async e => {
  e.preventDefault();
  if ($('#keyInput2').value.trim()) {
    if (!(await saveKey($('#keyInput2'), $('#settingsStatus')))) return;
    if (state.job) await stopJob(); else await startEngine();
    refreshCredit();
  }
  $('#settings').close();
};
$('#btnRepair').onclick = repairEnv;

boot();
