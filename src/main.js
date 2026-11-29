// The window: first-run setup → sign-up / key → the illustrator (the layout and way of working of the
// earlier web version: header band with the credits, category pills, the task box, the figure thread with
// its actions, the history in the sidebar, the library and the benchmark).
// Talks to Rust via `invoke` (setup, keychain, engine process) and to the Python engine through
// `agent_send` / `agent-event`. Protocol: engine/mi_engine/bridge.py.
import './style.css';
import { invoke } from '@tauri-apps/api/core';
import { listen } from '@tauri-apps/api/event';
import { downloadDir, join } from '@tauri-apps/api/path';
import { save } from '@tauri-apps/plugin-dialog';
import { revealItemInDir } from '@tauri-apps/plugin-opener';
import { checkForUpdate, openLink, APP_VERSION } from './updates.js';
import { icon, decorate, DECO_SVG } from './icons.js';
import { esc, richText } from './text.js';

const $ = s => document.querySelector(s);
const $$ = s => document.querySelectorAll(s);

// ================================================================== APP CONFIG (change per app)
// The shared-key proxy (proxy/README.md): the URL `npm run deploy` printed, without a trailing slash.
// Empty = no proxy: only own API keys work and the sign-up window is hidden.
const PROXY_URL = '';
// Must match CODE_PREFIX in proxy/src/index.js + admin.mjs and INVITE_PREFIX in src-tauri/src/keys.rs.
const INVITE_PREFIX = 'mi_';
const LS = { model: 'mi.model', bg: 'mi.bg', colors: 'mi.colors', bench: 'mi.bench', mode: 'mi.mode' };
// Setup steps from src-tauri/src/setup.rs: [weight in the overall %, typical seconds]
const SETUP_STEPS = { python: [25, 40], packages: [60, 120], test: [15, 15] };
// ================================================================== end of APP CONFIG

const ls = {
  get(k, d) { try { return localStorage.getItem(k) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
};

const state = {
  pid: null, ready: null, model: ls.get(LS.model, 'claude-sonnet-5-5'), env: null, info: null, rows: [],
  page: 'main', view: null, mode: ls.get(LS.mode, 'geometry'), task: '', own: '', ownOpen: false,
  bg: ls.get(LS.bg, 'white'), colors: ls.get(LS.colors, 'color'), busy: false,
  job: null,                     // the model job running now: {kind, folder, lines, frac, text}
  panel: {},                     // per figure: which panel is open under it ('restyle' | 'mod')
  notes: {},                     // per figure: a notice to show once (a failed modification)
  scoreClosed: {}, libShown: 12,
  bench: { tab: 'run', run: null, other: '—', idx: 0, data: null, name: '' },
  showBench: ls.get(LS.bench, '0') === '1',
};

/* ------------------------------------------------------------------ helpers */
let toastTimer;
function toast(msg, ms = 4000) {
  const t = $('#toast'); t.textContent = msg; t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, ms);
}
const money = v => '$' + Number(v || 0).toFixed(2).replace('.', ',').replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
const money4 = v => '$' + Number(v || 0).toFixed(4).replace('.', ',');
const fmtLimit = x => x == null ? 'korlátlan' : money(x);
const fieldName = k => (state.info?.fields.find(f => f.key === k) || {}).name || '';
const note = (kind, html) => `<div class="note ${kind}">${html}</div>`;
const btn = (id, label, ic, cls = '', extra = '') =>
  `<button class="btn ${cls}" ${id ? `id="${id}"` : ''} ${extra}>${ic ? icon(ic) : ''}${label}</button>`;
function expander(title, body, { open = false, ic = '', id = '' } = {}) {
  return `<details class="exp" ${open ? 'open' : ''} ${id ? `id="${id}"` : ''}><summary>${ic ? icon(ic) : ''}${title}</summary><div class="body">${body}</div></details>`;
}

/* ------------------------------------------------------------------ boot */
async function boot() {
  $('#ver').textContent = 'v' + APP_VERSION;
  $('#deco').innerHTML = DECO_SVG;
  decorate();
  if (!window.__TAURI_INTERNALS__) {
    document.body.innerHTML = '<p style="padding:24px">Ez az oldal az asztali alkalmazásban fut.</p>';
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
  $('#setupPct').textContent = pct + '%';
}

async function runInstall(full) {
  $('#setupProgress').hidden = false;
  setupRun.pct = {}; setupRun.since = {}; clearInterval(setupRun.timer);
  setupRun.timer = setInterval(paintSetup, 500);
  $('#btnInstall').disabled = true;
  $('#btnInstall').textContent = 'Telepítés folyamatban…';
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
    $('#btnInstall').textContent = 'Újrapróbálás';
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
  if (!(await invoke('has_api_key'))) {
    showSetup();
    $('#setupInstall').hidden = true; $('#setupKey').hidden = false;
    showKeyForm(!PROXY_URL);   // sign-up needs the shared server; without it only the key form makes sense
    return;
  }
  $('#setup').hidden = true; $('#app').hidden = false;
  $('#btnBench').hidden = !state.showBench;
  await startEngine();
  try {
    state.info = await call('info');
  } catch (e) {
    $('#page').innerHTML = note('error', 'A rajzolómotor nem indult el: ' + esc(e.message) +
      '<br>Beállítások → Környezet újratelepítése.');
    return;
  }
  if (!state.info.fields.some(f => f.key === state.mode)) state.mode = 'geometry';
  await refreshRows();
  render();
  refreshCredit();
  checkForUpdate().then(u => {
    if (!u) return;
    const box = $('#update');
    box.innerHTML = `<span>${esc(u.message || 'Új verzió érhető el')} (v${esc(u.version)})</span>`;
    const b = document.createElement('button'); b.className = 'btn small'; b.textContent = 'Letöltés'; b.onclick = () => openLink(u.url);
    box.append(b); box.hidden = false;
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

/** After a revoked / unknown invite code: forget it and show the sign-up window again. */
async function reRegister() {
  await invoke('agent_stop').catch(() => {});
  await invoke('delete_api_key').catch(() => {});
  afterEnv();
}

/** The invite code's owner and remaining budget from the proxy: {info} or {problem}. */
async function inviteInfo(code) {
  if (!PROXY_URL) return { problem: 'Ebben a verzióban nincs beállítva a közös szerver, ezért a meghívókód nem használható.' };
  const r = await fetch(PROXY_URL + '/v1/me', { headers: { 'x-api-key': code } }).catch(() => null);
  if (!r) return { problem: 'Nem érem el a közös szervert. Van internetkapcsolat?' };
  if (r.status === 401) return { problem: 'Ez a meghívókód nem érvényes. Másold be újra pontosan.' };
  if (r.status === 403) return { problem: 'Ezt a meghívókódot letiltották.' };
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

async function startEngine() {
  state.ready = new Promise(res => { readyResolve = res; });
  try {
    state.pid = await invoke('agent_start', { model: state.model, proxyUrl: PROXY_URL || null });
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
        toast(`A motor verziója (${ev.engine_version}) nem egyezik az appéval (${APP_VERSION}). Beállítások → Környezet újratelepítése.`, 10000);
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
    case 'busy': state.busy = ev.busy; break;
    case 'stderr': console.warn('[engine]', ev.line); break;
    case 'log': console.log('[engine]', ev.line); break;
    case 'exited':
      if (ev.pid === state.pid) {
        state.pid = null;
        rejectAll('A rajzolómotor leállt.');
        readyResolve?.(false);
        crashes = crashes.filter(t => Date.now() - t < 30000).concat(Date.now());
        if (crashes.length <= 2) startEngine();           // restart quietly, but not in a loop
        else toast('A rajzolómotor többször leállt. Beállítások → Környezet újratelepítése.', 10000);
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
  await invoke('agent_stop').catch(() => {});
  rejectAll('Leállítva.');
  state.job = null; state.busy = false;
  await startEngine();
  await refreshRows();
  render();
  toast('Leállítva.');
}

/* ------------------------------------------------------------------ the credits in the header */
async function refreshCredit() {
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
    num.textContent = left == null ? 'korlátlan' : money(left);
    lbl.textContent = info.daily_usd != null ? 'mai keretből elérhető' : 'havi keretből elérhető';
    pop.innerHTML = `<p><b>Ez a te kereted a közös fiókban (${esc(info.name)}).</b></p>
      <p>Ma: ${fmtLimit(info.today_usd)} / ${fmtLimit(info.daily_usd)} · e hónapban: ${fmtLimit(info.month_usd)} / ${fmtLimit(info.monthly_usd)}.</p>
      <p>Egy ábra elkészítése átlagosan kb. <b>${perFigure}</b>; egy módosítás ennél jóval kevesebb, a kézi szerkesztés ingyenes.</p>`;
  } else {
    const s = await call('spent').catch(() => null);
    num.textContent = s ? money(s.month) : '–';
    lbl.textContent = 'e havi költség';
    pop.innerHTML = `<p><b>Saját Anthropic API-kulcsot használsz.</b></p>
      <p>Az ezen a gépen készült ábrák költsége listaáron: ma ${money(s?.today)}, e hónapban ${money(s?.month)}, összesen ${money(s?.total)}.</p>
      <p>Egy ábra elkészítése átlagosan kb. <b>${perFigure}</b>; egy módosítás ennél jóval kevesebb, a kézi szerkesztés ingyenes.</p>
      <p>A pontos egyenleg a <a href="#" data-link="https://console.anthropic.com/settings/billing">Claude Console Billing</a> oldalán látható.</p>`;
  }
}

/* ------------------------------------------------------------------ sidebar */
async function refreshRows() {
  try { state.rows = await call('list'); } catch (e) { state.rows = []; }
  renderHistory();
}

function renderHistory() {
  const mine = state.rows.filter(r => !r.bench_run).slice(0, 60);
  const box = $('#history');
  if (!mine.length) { box.innerHTML = '<div class="caption">Még nincs elkészült ábra.</div>'; return; }
  box.innerHTML = mine.map(r => {
    const t = r.title.length > 48 ? r.title.slice(0, 48) + '…' : r.title;
    return `<button class="btn item ${state.page === 'main' && state.view === r.folder ? 'active' : ''}" data-open="${esc(r.folder)}"
      title="${esc(fieldName(r.mode) + ' · ' + r.when)}">${esc(t)}${r.ok ? '' : ' <span class="nofig">(nem készült ábra)</span>'}</button>`;
  }).join('');
}

function openFigure(folder) {
  const row = state.rows.find(r => r.folder === folder);
  state.page = 'main'; state.view = folder;
  if (row && row.mode) state.mode = row.mode;
  render();
}

/* ------------------------------------------------------------------ pages */
function render() {
  renderHistory();
  $('#btnBench').hidden = !state.showBench;
  const page = $('#page');
  if (state.page === 'library') return renderLibrary(page);
  if (state.page === 'bench') return renderBench(page);
  page.innerHTML = categoryBar() + '<div id="content"></div>';
  wireCategoryBar();
  if (state.view) renderThread($('#content'), state.view);
  else renderForm($('#content'));
  $('#main').scrollTop = state.keepScroll ? $('#main').scrollTop : 0;
}

function categoryBar() {
  const fields = state.info.fields;
  const cur = fields.find(f => f.key === state.mode) || fields[0];
  return `<div class="catbar">${fields.map(f => `<button class="btn ${f.key === state.mode ? 'on' : ''}" data-cat="${f.key}">${icon(f.key)}${esc(f.name)}</button>`).join('')}</div>
    <div class="subfields">${esc(cur.help.charAt(0).toUpperCase() + cur.help.slice(1))}</div>`;
}

function wireCategoryBar() {
  $$('[data-cat]').forEach(b => b.onclick = () => {
    state.mode = b.dataset.cat; ls.set(LS.mode, state.mode);
    state.view = null;                       // choosing a category while a figure is open starts a new one
    render();
  });
}

/* --- a new figure: the task box */
const PILLS = {
  bg: { white: ['Fehér háttér', 'crop_square'], transparent: ['Átlátszó háttér', 'texture'] },
  colors: { color: ['Színes', 'palette'], gray: ['Fekete-fehér', 'contrast'] },
};
const pill = (name, current, prefix) => `<div class="pillbar">${Object.entries(PILLS[name]).map(([k, [label, ic]]) =>
  `<button class="btn ${k === current ? 'on' : ''}" data-${prefix}="${k}">${icon(ic)}${label}</button>`).join('')}</div>`;

function renderForm(el) {
  const job = state.job && state.job.kind === 'generate' ? state.job : null;
  el.innerHTML = `
    <label class="field"><span>Feladat szövege</span>
      <textarea id="task" rows="8" placeholder="Illeszd be a feladat szövegét. Az ábrára vonatkozó kéréseidet „Utasítás:” kezdetű sorba írhatod, pl. „Utasítás: ne mutasd a megoldást”.">${esc(state.task)}</textarea></label>
    ${expander('Adj hozzá saját megoldásmenetet itt!', '<textarea id="own" rows="6" placeholder="Ha megadod, az ábra a te jelöléseidet és megoldási menetedet követi.">' + esc(state.own) + '</textarea>', { open: state.ownOpen, ic: 'add', id: 'ownExp' })}
    <div class="formrow">
      <div class="grow">${pill('bg', state.bg, 'bg')}${pill('colors', state.colors, 'col')}</div>
      ${btn('btnGenerate', 'Generál!', '', 'primary big', job || state.busy ? 'disabled' : '')}
    </div>
    <div id="formMsg"></div>
    <div id="jobBox"></div>`;
  $('#task').oninput = e => { state.task = e.target.value; };
  $('#own').oninput = e => { state.own = e.target.value; };
  $('#ownExp').ontoggle = e => { state.ownOpen = e.target.open; };
  $$('[data-bg]').forEach(b => b.onclick = () => { state.bg = b.dataset.bg; ls.set(LS.bg, state.bg); renderForm(el); });
  $$('[data-col]').forEach(b => b.onclick = () => { state.colors = b.dataset.col; ls.set(LS.colors, state.colors); renderForm(el); });
  $('#btnGenerate').onclick = () => {
    if (!state.task.trim()) { $('#formMsg').innerHTML = note('info', 'Írd be vagy illeszd be a feladat szövegét, majd kattints a Generál! gombra.'); return; }
    generate(state.task, state.own, state.mode);
  };
  if (job) paintJob($('#jobBox'));
}

/** Pipeline log lines in the teacher's words (others are not shown). */
function friendly(line) {
  let m = line.match(/attempt (\d+): asking/);
  if (m && !/edit attempt/.test(line)) return `${m[1]}. próbálkozás: a modell megoldja a feladatot és megtervezi az ábrát…`;
  m = line.match(/edit attempt (\d+): asking/);
  if (m) return `${m[1]}. próbálkozás: a modell módosítja az ábrát…`;
  if (/temporarily unavailable/.test(line)) return 'A szolgáltatás most túlterhelt, rövid várakozás után újrapróbálom…';
  if (/\]\s+OK/.test(line)) return 'Ellenőrzés: a megoldás és az ábra egyezik.';
  if (/FAILED/.test(line)) return 'Az ellenőrzés hibát talált, a modell javítja…';
  if (/layout warning/.test(line)) return 'Az ábra helyes, de zsúfolt; a modell rendezi…';
  return null;
}

function paintJob(box) {
  const j = state.job;
  if (!box || !j) return;
  const title = j.kind === 'edit' ? 'A módosítás készül…' : 'Az ábra készül… (általában fél–két perc)';
  box.innerHTML = `<div class="statusbox"><div class="head"><span class="spinner"></span>${title}<span class="spacer"></span>
      ${btn('btnStop', 'Leállítás', 'stop', 'small')}</div>
      ${j.lines.length ? `<ul>${j.lines.map(l => `<li>${esc(l)}</li>`).join('')}</ul>` : ''}</div>`;
  $('#btnStop').onclick = stopJob;
}

async function generate(task, own, mode, folder = null) {
  if (state.job || state.busy) return toast('Még dolgozom az előző kérésen.');
  state.job = { kind: 'generate', lines: [], folder };
  state.view = null; state.page = 'main'; state.mode = mode;
  render();
  const onProgress = ev => {
    const t = ev.line && friendly(ev.line);
    if (t && state.job) { state.job.lines.push(t); paintJob($('#jobBox')); }
  };
  try {
    const r = await call('generate', { task, solution: own || '', mode, background: state.bg, colors: state.colors, folder }, onProgress);
    state.job = null;
    if (!folder) { state.task = ''; state.own = ''; state.ownOpen = false; }
    await refreshRows();
    openFigure(r.folder);
    toast(r.ok ? 'Kész az ábra.' : 'Nem készült ábra.');
  } catch (e) {
    state.job = null;
    if (!e.cancelled) { render(); showError(e); }
  } finally {
    refreshCredit();
  }
}

/* --- one figure: the thread */
async function loadImages(root) {
  for (const img of root.querySelectorAll('img[data-rel]')) {
    if (img.dataset.loaded) continue;
    img.dataset.loaded = '1';
    call('image', { folder: img.dataset.folder, rel: img.dataset.rel })
      .then(b64 => { if (b64) { img.src = 'data:image/png;base64,' + b64; img.classList.remove('loading'); } })
      .catch(() => {});
  }
}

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
    if (!dest) return null;
    await call(cmd, { ...args, dest });
    toast('Elmentve: ' + dest);
    return dest;
  } catch (e) { showError(e); return null; }
}

async function renderThread(el, folder) {
  let t;
  try {
    t = await call('thread', { folder });
  } catch (e) {
    el.innerHTML = note('warning', esc(e.message));
    return;
  }
  if (state.view !== folder || state.page !== 'main') return;          // the user moved on meanwhile
  const job = state.job && state.job.folder === folder ? state.job : null;
  let h = `<div class="taskcard md">${richText(t.task)}</div>`;
  if (t.solution_given) h += expander('Megadott megoldás (az ábra ennek jelöléseit és menetét követi)', `<div class="md">${richText(t.solution_given)}</div>`);
  if (t.remarks) h += note('warning', 'Eltérés a megadott megoldástól: ' + richText(t.remarks));

  if (!t.ok) {
    if (job) { el.innerHTML = h + '<div id="jobBox"></div>'; paintJob($('#jobBox')); return; }
    const f = t.failure;
    if (f.kind === 'wrong_field') {
      h += note('info', esc(f.text) + `<br>${btn('btnRerun', `Futtatás a(z) ${esc(fieldName(f.wrong_field))} kategóriában`, '', 'primary')}`);
    } else if (f.kind === 'api') {
      const p = apiProblem(f.text);
      h += note('error', esc(p.text) + (p.label ? `<br>${btn('btnApiAction', esc(p.label), '', 'primary')}` : ''));
    } else {
      h += note(f.kind, esc(f.text));
    }
    if (f.kind !== 'wrong_field') {
      const att = f.attempts.length ? f.attempts.map(a => `<p><b>${a.attempt}. próbálkozás</b> (${esc(a.model)}, ${a.problems.length ? a.problems.length + ' probléma' : 'kész'})</p>
          ${a.problems.length ? '<ul>' + a.problems.slice(0, 8).map(p => `<li><code>${esc(p)}</code></li>`).join('') + '</ul>' : ''}
          ${a.problems.length > 8 ? `<p class="caption">… és még ${a.problems.length - 8}</p>` : ''}`).join('')
        : `<p>${esc(f.message)}</p>`;
      h += expander('Mi volt a hiba?', att + btn('btnBug', 'Hibajelentés mentése', 'bug') +
        '<p class="caption">A zip a futás teljes naplóját tartalmazza (feladat, a modell válaszai, az ellenőrzés eredménye); ezt érdemes továbbítani, ha egy feladatnál nem készül ábra.</p>');
    }
    h += btn('btnDelete', 'Törlés', 'delete', 'small');
    el.innerHTML = h;
    if (f.kind === 'wrong_field') $('#btnRerun').onclick = () => generate(t.task, t.solution_given, f.wrong_field, folder);
    const p = f.kind === 'api' ? apiProblem(f.text) : null;
    if (p?.action) $('#btnApiAction').onclick = p.action;
    if ($('#btnBug')) $('#btnBug').onclick = () => saveZip('bug_report', { folder }, `hibajelentes_${folder}.zip`);
    $('#btnDelete').onclick = () => deleteFigure(folder);
    return;
  }

  const n = t.versions.length;
  for (const v of t.versions) {
    const manual = v.kind === 'manual' || v.kind === 'restyle';
    if (v.k > 1) {
      const what = { restyle: 'Színmód/háttér csere', manual: 'Kézi szerkesztés' }[v.kind] || 'Módosítás';
      h += `<div class="request"><b>${what}:</b> ${esc(v.request)}</div>`;
    }
    const cost = v.k === 1 ? `Felhasznált kredit: <b>${money4(v.cost_usd)}</b>`
      : manual ? `Szerkesztés: ingyenes · összesen: <b>${money4(v.total_usd)}</b>`
        : `Ez a módosítás: ${money4(v.cost_usd)} · összesen: <b>${money4(v.total_usd)}</b>`;
    const last = v.k === n;
    h += `<div class="figure"><img class="loading" alt="ábra" data-folder="${esc(folder)}" data-rel="${esc(v.png)}" /></div>
      <div class="actions">
        ${btn('', 'Letöltés', 'download', 'primary', `data-dl="${v.k}"`)}
        ${btn('', 'Teljes képernyő', 'fullscreen', 'primary', `data-fs="${v.k}"`)}
        ${last ? btn('btnRestyle', 'Kézi szerkesztés', 'tune', 'primary', job ? 'disabled' : '') : '<span></span>'}
        ${last ? btn('btnMod', 'Módosítás kérése', 'edit', 'primary', job ? 'disabled' : '') : '<span></span>'}
        <div class="cost">${cost}</div>
      </div>`;
    if (v.k === 1) h += '<div id="scorePanel"></div>';
  }
  const panel = state.panel[folder];
  if (state.notes[folder]) { h += note('warning', esc(state.notes[folder])); delete state.notes[folder]; }
  if (job) h += '<div id="jobBox"></div>';
  else if (panel === 'restyle') h += '<div id="restyle" class="panel"></div>';
  else if (panel === 'mod') {
    h += `<div class="panel"><p class="caption">Írd le, mit változtassak az ábrán (pl. színek, feliratok, segédvonalak). Egy módosítás jóval kevesebb kreditbe kerül, mint egy új ábra.</p>
      <label class="field"><span>Módosítás kérése</span><textarea id="modReq" rows="3" placeholder="Pl.: az AB szakasz legyen kék; ne legyen kitöltés; a C-nél lévő szög neve legyen γ"></textarea></label>
      <div class="row end">${btn('btnModGo', 'Generál!', '', 'primary big')}</div></div>`;
  }
  if (t.solution) h += expander(t.solution_given ? 'Megoldás (a megadott megoldás szerint)' : 'Megoldás', `<div class="md">${richText(t.solution)}</div>`);
  h += expander('Ellenőrzés', (t.checks.length ? t.checks.map(c => `<div>${c.ok ? '✅' : '❌'} ${esc(c.text)}</div>`).join('') : '<div class="caption">Ehhez az ábrához nem tartozik számszerű ellenőrzés.</div>') +
    `<p class="caption">Próbálkozások: ${t.attempts} · modell: ${esc(t.models.join(', ') || '–')} · idő: ${t.seconds} s</p>
     <div class="row">${btn('btnReveal', 'Megnyitás a mappában', 'folder', 'small')}${btn('btnDelete', 'Törlés', 'delete', 'small')}</div>`);
  el.innerHTML = h;
  loadImages(el);

  const ver = k => t.versions.find(v => v.k === Number(k));
  $$('[data-dl]').forEach(b => b.onclick = () => saveFile(folder, ver(b.dataset.dl).png, `abra_${folder}_v${b.dataset.dl}.png`, 'png'));
  $$('[data-fs]').forEach(b => b.onclick = () => fullScreen(folder, ver(b.dataset.fs), `abra_${folder}_v${b.dataset.fs}`));
  if ($('#btnRestyle')) $('#btnRestyle').onclick = () => { state.panel[folder] = state.panel[folder] === 'restyle' ? null : 'restyle'; rerenderThread(); };
  if ($('#btnMod')) $('#btnMod').onclick = () => { state.panel[folder] = state.panel[folder] === 'mod' ? null : 'mod'; rerenderThread(() => $('#modReq')?.focus()); };
  if ($('#btnModGo')) $('#btnModGo').onclick = () => { const r = $('#modReq').value; if (r.trim()) runEdit(folder, r); };
  $('#btnReveal').onclick = () => revealItemInDir(t.path + (t.path.includes('\\') ? '\\' : '/') + 'abra.png').catch(showError);
  $('#btnDelete').onclick = () => deleteFigure(folder);
  scorePanel($('#scorePanel'), folder, t.score);
  if (job) paintJob($('#jobBox'));
  if (panel === 'restyle' && !job) restylePanel($('#restyle'), folder);
}

function rerenderThread(after) {
  state.keepScroll = true;
  const top = $('#main').scrollTop;
  renderThread($('#content'), state.view).then(() => { $('#main').scrollTop = top; state.keepScroll = false; after?.(); });
}

async function deleteFigure(folder) {
  if (!confirm('Törlöd ezt az ábrát az összes változatával együtt? Ez nem vonható vissza.')) return;
  try {
    await call('delete', { folder });
    state.view = null;
    await refreshRows();
    render();
    toast('Az ábra törölve.');
  } catch (e) { showError(e); }
}

async function runEdit(folder, request) {
  if (state.job || state.busy) return toast('Még dolgozom az előző kérésen.');
  state.job = { kind: 'edit', folder, lines: [] };
  state.panel[folder] = null;
  rerenderThread();
  const onProgress = ev => {
    const t = ev.line && friendly(ev.line);
    if (t && state.job) { state.job.lines.push(t); paintJob($('#jobBox')); }
  };
  try {
    const r = await call('edit', { folder, request }, onProgress);
    state.job = null;
    if (!r.ok) { state.notes[folder] = r.message; state.panel[folder] = 'mod'; }
    await refreshRows();
    if (state.view === folder) rerenderThread();
  } catch (e) {
    state.job = null;
    if (!e.cancelled) { showError(e); if (state.view === folder) rerenderThread(); }
  } finally {
    refreshCredit();
  }
}

function fullScreen(folder, v, stem) {
  const d = $('#fullscreen');
  $('#fsImg').src = '';
  call('image', { folder, rel: v.png }).then(b64 => { if (b64) $('#fsImg').src = 'data:image/png;base64,' + b64; }).catch(showError);
  $('#fsSvg').onclick = () => saveFile(folder, v.svg, stem + '.svg', 'svg');
  d.showModal();
}

/* --- Kézi szerkesztés: the elements in tables, free */
async function restylePanel(box, folder) {
  box.innerHTML = '<p class="caption">Kézi szerkesztés: háttér és az ábra elemei. Ingyenes, nem használ kreditet; a nagyobb változtatásokhoz ott a Módosítás gomb.</p><div class="statusbox"><div class="head"><span class="spinner"></span>A táblázatok készülnek…</div></div>';
  let d;
  try { d = await call('editor', { folder }); } catch (e) { box.innerHTML = note('error', esc(e.message)); return; }
  if (!box.isConnected) return;
  const edited = {};
  let bg = d.background;
  let h = '<p class="caption">Kézi szerkesztés: háttér és az ábra elemei. Ingyenes, nem használ kreditet; a nagyobb változtatásokhoz ott a Módosítás gomb.</p>';
  if (d.empty) h += note('info', 'Ezen az ábrán nincs külön szerkeszthető elem; a háttér itt is cserélhető.');
  for (const tb of d.tables) {
    h += `<div class="tabletitle">${esc(tb.title)}${tb.help ? `<span class="help" title="${esc(tb.help)}">?</span>` : ''}</div>
      <table class="edtable"><thead><tr>${tb.columns.map(c => `<th>${esc(c.title)}</th>`).join('')}</tr></thead><tbody>`;
    for (const r of tb.rows) {
      h += `<tr data-k="${esc(r._k)}">`;
      for (const c of tb.columns) {
        const v = r[c.key];
        if (c.key === 'Elem') { h += `<td class="elem">${esc(v)}</td>`; continue; }
        if (v === null || v === undefined) { h += '<td class="na"></td>'; continue; }
        if (c.text) { h += `<td><input data-col="${esc(c.key)}" value="${esc(v)}" spellcheck="false" /></td>`; continue; }
        const opts = c.options.some(o => o.value === v) ? c.options : [{ value: v, label: v }, ...c.options];
        h += `<td><select data-col="${esc(c.key)}">${opts.map(o => `<option value="${esc(o.value)}" ${o.value === v ? 'selected' : ''}>${esc(o.label)}</option>`).join('')}</select></td>`;
      }
      h += '</tr>';
    }
    h += '</tbody></table>';
  }
  h += `<p class="caption">Az üres cellák az adott elemre nem vonatkoznak.</p>
    <div class="formrow"><div class="grow">${pill('bg', bg, 'rsbg')}</div>${btn('btnSwap', 'Csere (free)', 'refresh', 'primary big')}</div>`;
  box.innerHTML = h;
  box.querySelectorAll('select[data-col], input[data-col]').forEach(inp => {
    const handler = () => {
      const k = inp.closest('tr').dataset.k;
      (edited[k] ||= {})[inp.dataset.col] = inp.value;
      inp.closest('tr').classList.add('changed');
    };
    inp.onchange = handler; inp.oninput = handler;
  });
  box.querySelectorAll('[data-rsbg]').forEach(b => b.onclick = () => {
    bg = b.dataset.rsbg;
    box.querySelectorAll('[data-rsbg]').forEach(x => x.classList.toggle('on', x.dataset.rsbg === bg));
  });
  $('#btnSwap').onclick = async () => {
    $('#btnSwap').disabled = true;
    try {
      await call('manual', { folder, background: bg, edited });
      state.panel[folder] = null;
      await refreshRows();
      rerenderThread();
    } catch (e) {
      $('#btnSwap').disabled = false;
      showError(e);
    }
  };
}

/* --- scoring: five criteria, each Rossz / Elfogadható / Jó (0-2 points), and a comment */
const LEVELS = [[0, 'Rossz'], [1, 'Elfogadható'], [2, 'Jó']];
function scorePanel(box, folder, saved) {
  if (!box) return;
  const crit = { ...(saved?.criteria || {}) };
  const head = 'Értékelés' + (saved?.total != null ? ` · ${saved.total}/${saved.max} pont` : '');
  let body = state.info.criteria.map(c => `<div class="score-row"><div class="lbl">${esc(c.label)}</div>
      <div class="seg" data-crit="${c.key}">${LEVELS.map(([v, l]) => `<button data-v="${v}" class="${crit[c.key] === v ? 'on' : ''}">${l}</button>`).join('')}</div></div>`).join('');
  body += `<label class="field"><span>Megjegyzés (nem kötelező)</span><input id="scComment_${esc(folder)}" value="${esc(saved?.comment || '')}" /></label>
    <div class="row">${btn('', 'Értékelés mentése', 'check', 'primary', 'data-scsave')}</div><div class="scmsg"></div>`;
  box.innerHTML = expander(head, body, { open: !state.scoreClosed[folder], ic: 'grading', id: '' });
  const det = box.querySelector('details');
  det.ontoggle = () => { state.scoreClosed[folder] = !det.open; };
  box.querySelectorAll('.seg').forEach(seg => seg.querySelectorAll('button').forEach(b => b.onclick = () => {
    crit[seg.dataset.crit] = Number(b.dataset.v);
    seg.querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b));
  }));
  box.querySelector('[data-scsave]').onclick = async () => {
    const msg = box.querySelector('.scmsg');
    if (state.info.criteria.some(c => crit[c.key] == null)) { msg.innerHTML = note('warning', 'Értékeld mind az öt szempontot.'); return; }
    try {
      const data = await call('score', { folder, criteria: crit, comment: box.querySelector('input').value });
      await refreshRows();
      scorePanel(box, folder, data);
      box.querySelector('.scmsg').innerHTML = note('success', `Elmentve: ${data.total}/${data.max} pont.`);
    } catch (e) { showError(e); }
  };
}

/* --- Könyvtár: every figure on this computer */
function renderLibrary(page) {
  const items = state.rows.filter(r => r.ok);
  const shown = items.slice(0, state.libShown);
  page.innerHTML = `<div class="pagehead"><h2>Könyvtár: minden elkészült ábra</h2>${btn('btnBack', 'Vissza', 'arrow_back')}</div>
    <div class="row" style="margin:-.4rem 0 1rem"><span class="caption">Az ábrák helye: <code>${esc(state.info.figures)}</code></span>${btn('btnLibDir', 'Mappa megnyitása', 'folder', 'small')}</div>
    ${items.length ? `<div class="grid">${shown.map(r => `<div class="cardbox">
        <img data-folder="${esc(r.folder)}" data-rel="abra.png" alt="" />
        <div class="caption">${esc(fieldName(r.mode))} · ${esc(r.when)}${r.bench_run ? ' · benchmark' : ''}</div>
        <div class="t">${esc(r.title)}</div>
        ${btn('', 'Megnyitás', 'open', 'small', `data-lib="${esc(r.folder)}"`)}</div>`).join('')}</div>
      ${items.length > shown.length ? `<div class="row">${btn('btnMore', `Továbbiak betöltése (${items.length - shown.length} még)`, 'expand')}</div>` : ''}`
      : note('info', 'Még nincs elkészült ábra.')}`;
  $('#btnBack').onclick = () => { state.page = 'main'; render(); };
  $('#btnLibDir').onclick = () => revealItemInDir(state.info.figures).catch(showError);
  $$('[data-lib]').forEach(b => b.onclick = () => openFigure(b.dataset.lib));
  if ($('#btnMore')) $('#btnMore').onclick = () => { state.libShown += 12; renderLibrary(page); };
  loadImages(page);
}

/* --- Benchmark: running, scoring and comparing the quality of the figures */
async function renderBench(page) {
  const B = state.bench;
  page.innerHTML = `<div class="pagehead"><h2>Benchmark: az ábrák minőségének mérése</h2>${btn('btnBack', 'Vissza', 'arrow_back')}</div>
    <div class="tabs">${[['run', 'Futtatás'], ['review', 'Értékelés'], ['sum', 'Összesítés']].map(([k, l]) => `<button data-tab="${k}" class="${B.tab === k ? 'on' : ''}">${l}</button>`).join('')}</div>
    <div id="benchBody"><div class="statusbox"><div class="head"><span class="spinner"></span>Betöltés…</div></div></div>`;
  $('#btnBack').onclick = () => { state.page = 'main'; render(); };
  $$('[data-tab]').forEach(b => b.onclick = () => { B.tab = b.dataset.tab; renderBench(page); });
  try { B.data = await call('bench_info'); } catch (e) { $('#benchBody').innerHTML = note('error', esc(e.message)); return; }
  if (state.page !== 'bench') return;
  const body = $('#benchBody');
  if (B.tab === 'run') benchRunTab(body);
  else if (B.tab === 'review') benchReviewTab(body);
  else benchSumTab(body);
}

function benchRunTab(body) {
  const B = state.bench, d = B.data;
  const now = new Date();
  const pad = x => String(x).padStart(2, '0');
  B.name ||= `futtatás ${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}`;
  const job = state.job && state.job.kind === 'bench' ? state.job : null;
  body.innerHTML = `<p>A feladatsor <b>${d.tasks.length}</b> feladatból áll (<code>benchmark/tasks.json</code>). Egy futtatás minden feladathoz elkészíti az ábrát a jelenlegi beállításokkal; utána az Értékelés fülön pontozhatod.</p>
    <label class="field"><span>A futtatás neve</span><input id="benchName" value="${esc(B.name)}" /></label>
    <p class="caption">Becsült költség: kb. ${money(d.average_cost * d.tasks.length)} · egy ábra átlagosan ${money(d.average_cost)}. Ha a futtatás megszakad, ugyanezzel a névvel újraindítva a már elkészült feladatokat kihagyja.</p>
    <div class="row">${btn('btnBenchGo', 'Benchmark indítása', 'play', 'primary', job || state.busy ? 'disabled' : '')}${job ? btn('btnStop', 'Leállítás', 'stop') : ''}</div>
    <div id="benchProgress">${job ? benchProgressHtml(job) : ''}</div>`;
  $('#benchName').oninput = e => { B.name = e.target.value; };
  if ($('#btnStop')) $('#btnStop').onclick = stopJob;
  $('#btnBenchGo').onclick = async () => {
    if (state.job || state.busy) return toast('Még dolgozom az előző kérésen.');
    state.job = { kind: 'bench', lines: [], frac: 0, text: 'Indul…' };
    benchRunTab(body);
    try {
      const r = await call('bench_run', { name: B.name }, ev => {
        if (!state.job) return;
        state.job.frac = ev.frac ?? state.job.frac; state.job.text = ev.text ?? state.job.text;
        const p = $('#benchProgress'); if (p) p.innerHTML = benchProgressHtml(state.job);
      });
      state.job = null;
      await refreshRows();
      if (state.page === 'bench' && B.tab === 'run') {
        benchRunTab(body);
        $('#benchProgress').innerHTML = note('success', `A futtatás elkészült (${r.done} új ábra). Az Értékelés fülön pontozhatod az ábrákat.`);
      }
    } catch (e) {
      state.job = null;
      if (!e.cancelled) { showError(e); if (state.page === 'bench' && B.tab === 'run') benchRunTab(body); }
    } finally { refreshCredit(); }
  };
}

const benchProgressHtml = j => `<div class="progress"><div class="pbar"><i style="width:${Math.round(100 * (j.frac || 0))}%"></i></div><span>${Math.round(100 * (j.frac || 0))}%</span></div><p class="caption">${esc(j.text || '')}</p>`;

function benchReviewTab(body) {
  const B = state.bench, d = B.data;
  if (!d.runs.length) { body.innerHTML = note('info', 'Még nincs benchmark-futtatás.'); return; }
  if (!d.runs.includes(B.run)) { B.run = d.runs[0]; B.idx = 0; }
  if (B.other === B.run || (B.other !== '—' && !d.runs.includes(B.other))) B.other = '—';
  const items = d.items[B.run] || [];
  const idx = Math.min(B.idx, Math.max(0, items.length - 1));
  const scoredN = items.filter(i => i.row.score).length;
  let h = `<div class="cols" style="grid-template-columns:1fr 1fr">
      <label class="field"><span>Futtatás</span><select id="bRun">${d.runs.map(r => `<option ${r === B.run ? 'selected' : ''}>${esc(r)}</option>`).join('')}</select></label>
      <label class="field"><span>Összehasonlítás ezzel (nem kötelező)</span><select id="bOther"><option>—</option>${d.runs.filter(r => r !== B.run).map(r => `<option ${r === B.other ? 'selected' : ''}>${esc(r)}</option>`).join('')}</select></label></div>
    <div class="row">${btn('btnExport', 'Futtatás exportálása', 'zip')}<span class="caption">A zip minden feladat ábráját, leírását (spec), futási naplóját, pontszámát és megjegyzését tartalmazza, és egy scores.csv táblázatot.</span></div>`;
  if (!items.length) {
    h += note('info', 'Ebben a futtatásban nincs ábra a jelenlegi feladatsorból.');
  } else {
    const it = items[idx];
    const t = it.task, row = it.row;
    const other = B.other !== '—' ? (d.items[B.other] || []).find(x => x.task.id === t.id) : null;
    h += `<div class="navrow" style="margin-top:1rem">
        ${btn('bPrev', 'Előző', 'chevron_left', '', idx === 0 ? 'disabled' : '')}
        <label class="field" style="margin:0"><span>Feladat (${scoredN}/${items.length} értékelve)</span><select id="bPick">${items.map((x, i) => `<option value="${i}" ${i === idx ? 'selected' : ''}>${x.row.score ? '✓' : '·'} ${i + 1}. ${esc(x.task.id)}</option>`).join('')}</select></label>
        ${btn('bNext', 'Következő', 'chevron_right', '', idx >= items.length - 1 ? 'disabled' : '')}</div>
      <div class="panel"><b>${esc(t.id)}</b> · ${esc(fieldName(t.mode || 'geometry'))}
        ${expander('A feladat szövege', `<div class="md">${richText(t.task)}</div>`)}
        ${t.note ? `<p class="caption">Az ideális ábra: ${esc(t.note)}</p>` : ''}
        <div class="cols" style="grid-template-columns:repeat(${other !== null && B.other !== '—' ? 3 : 2},1fr)">
          <div><p class="caption">Ez a futtatás (${esc(B.run)})${row.versions > 1 ? ' · az eredeti ábra; később módosították' : ''}</p>
            ${row.ok ? `<img data-bench="${esc(row.folder)}" alt="" />` : note('warning', 'Nem készült ábra.')}</div>
          ${B.other !== '—' ? `<div><p class="caption">Összehasonlítás (${esc(B.other)})${other?.row.score ? ` · ${other.row.score.total}/10` : ''}</p>
            ${other && other.row.ok ? `<img data-bench="${esc(other.row.folder)}" alt="" />` : '<p class="caption">Nincs ábra.</p>'}</div>` : ''}
          <div><p class="caption">Jóváhagyott minta</p>${d.refs[t.id] ? `<img data-ref="${esc(t.id)}" alt="" />` : '<p class="caption">Nincs jóváhagyott minta.</p>'}</div>
        </div>
        <div id="benchScore"></div>
        ${btn('', 'Megnyitás', 'open', 'small', `data-lib="${esc(row.folder)}"`)}
      </div>`;
    body.innerHTML = h;
    body.querySelectorAll('img[data-bench]').forEach(img => call('bench_image', { folder: img.dataset.bench }).then(b => { if (b) img.src = 'data:image/png;base64,' + b; }).catch(() => {}));
    body.querySelectorAll('img[data-ref]').forEach(img => call('bench_reference', { task: img.dataset.ref }).then(b => { if (b) img.src = 'data:image/png;base64,' + b; }).catch(() => {}));
    if (row.ok) scorePanel($('#benchScore'), row.folder, row.score);
    $('#bPrev').onclick = () => { B.idx = idx - 1; benchReviewTab(body); };
    $('#bNext').onclick = () => { B.idx = idx + 1; benchReviewTab(body); };
    $('#bPick').onchange = e => { B.idx = Number(e.target.value); benchReviewTab(body); };
    $$('[data-lib]').forEach(b => b.onclick = () => openFigure(b.dataset.lib));
  }
  if (!items.length) body.innerHTML = h;
  $('#bRun').onchange = e => { B.run = e.target.value; B.idx = 0; benchReviewTab(body); };
  $('#bOther').onchange = e => { B.other = e.target.value; benchReviewTab(body); };
  $('#btnExport').onclick = () => saveZip('bench_export', { run: B.run }, `benchmark-${B.run.replace(/[^A-Za-z0-9]+/g, '-').replace(/^-|-$/g, '').toLowerCase()}.zip`);
}

function benchSumTab(body) {
  const d = state.bench.data;
  if (!d.runs.length) { body.innerHTML = note('info', 'Még nincs benchmark-futtatás.'); return; }
  const crit = d.criteria;
  const num = v => v == null ? '' : String(v).replace('.', ',');
  body.innerHTML = `<div style="overflow-x:auto"><table class="data"><thead><tr><th>Futtatás</th><th>Feladat</th><th>Ábra készült</th><th>Értékelt</th>
      ${crit.map(c => `<th>${esc(c.label.split(':')[0])}</th>`).join('')}<th>Összesen %</th><th>Költség</th></tr></thead><tbody>
      ${d.summary.map(s => `<tr><td>${esc(s.run)}</td><td>${s.tasks}</td><td>${s.made}</td><td>${s.scored}</td>
        ${crit.map(c => `<td>${num(s.criteria[c.key])}</td>`).join('')}<td>${num(s.percent)}</td><td>${money(s.cost_usd)}</td></tr>`).join('')}
    </tbody></table></div>
    <p class="caption">A szempontok átlaga 0 (rossz) és 2 (jó) között; az összesen az elérhető pontok százaléka. Egy változtatás akkor javít, ha a következő futtatás összesítése magasabb.</p>
    ${expander('Régi futtatások törlése', d.summary.map(s => `<label class="check"><input type="checkbox" data-delrun="${esc(s.run)}" /> ${esc(s.run)} · ${s.tasks} ábra · ${esc(s.first)}</label>`).join('') +
      `<label class="check"><input type="checkbox" id="delSure" /> Igen, a kijelölt futtatások összes ábráját és pontszámát véglegesen törlöm.</label>
       ${btn('btnDelRuns', 'Kijelöltek törlése', 'delete', '', 'disabled')}`, { ic: 'delete' })}`;
  const upd = () => { $('#btnDelRuns').disabled = !($('#delSure').checked && body.querySelector('[data-delrun]:checked')); };
  body.querySelectorAll('[data-delrun], #delSure').forEach(c => c.onchange = upd);
  $('#btnDelRuns').onclick = async () => {
    const runs = [...body.querySelectorAll('[data-delrun]:checked')].map(c => c.dataset.delrun);
    try {
      const r = await call('bench_delete', { runs });
      await refreshRows();
      toast(`${runs.length} futtatás törölve (${r.deleted} ábra).`);
      renderBench($('#page'));
    } catch (e) { showError(e); }
  };
}

/* ------------------------------------------------------------------ settings */
async function openSettings() {
  $('#modelSelect').value = state.model;
  $('#benchToggle').checked = state.showBench;
  $('#figDir').textContent = state.info?.figures || '';
  const status = $('#settingsStatus');
  status.classList.remove('err'); status.textContent = '';
  invoke('key_kind').then(async kind => {
    if (kind === 'own') status.textContent = 'Saját Anthropic API-kulcsot használsz.';
    if (kind !== 'invite') return;
    status.textContent = 'Meghívókóddal használod a közös fiókot.';
    const code = await invoke('get_invite_code').catch(() => null);
    const { info } = code ? await inviteInfo(code) : {};
    if (info) status.textContent = `Meghívókóddal használod a közös fiókot (${info.name}). ${budgetText(info)}`;
  });
  $('#settings').showModal();
}

/* ------------------------------------------------------------------ wiring */
document.addEventListener('click', e => {
  const a = e.target.closest('[data-link]'); if (a) { e.preventDefault(); openLink(a.dataset.link); }
  const o = e.target.closest('[data-open]'); if (o) openFigure(o.dataset.open);
  const c = e.target.closest('[data-close]'); if (c) c.closest('dialog').close();
  if (!e.target.closest('.popover-wrap')) $('#creditPop').hidden = true;
});
$('#btnCreditHelp').onclick = () => { $('#creditPop').hidden = !$('#creditPop').hidden; };
$('#btnInstall').onclick = () => runInstall(false);
$('#btnSaveKey').onclick = async () => { if (await saveKey($('#keyInput'), $('#keyStatus'))) afterEnv(); };
$('#keyInput').onkeydown = e => { if (e.key === 'Enter') $('#btnSaveKey').click(); };
$('#btnSignup').onclick = signup;
$('#signupName').onkeydown = e => { if (e.key === 'Enter') $('#signupGroup').focus(); };
$('#signupGroup').onkeydown = e => { if (e.key === 'Enter') signup(); };
$('#linkHaveKey').onclick = e => { e.preventDefault(); showKeyForm(true); };
$('#linkSignup').onclick = e => { e.preventDefault(); showKeyForm(false); };
$('#btnNewFigure').onclick = () => { state.page = 'main'; state.view = null; state.task = ''; state.own = ''; state.ownOpen = false; render(); };
$('#btnLibrary').onclick = () => { state.page = 'library'; state.libShown = 12; render(); };
$('#btnBench').onclick = () => { state.page = 'bench'; render(); };
$('#btnSettings').onclick = openSettings;
$('#btnOpenDir').onclick = () => state.info && revealItemInDir(state.info.figures).catch(showError);
$('#btnSettingsSave').onclick = async () => {
  if ($('#keyInput2').value.trim()) {
    if (!(await saveKey($('#keyInput2'), $('#settingsStatus')))) return;
    if (state.job) await stopJob(); else await startEngine();
    refreshCredit();
  }
  const model = $('#modelSelect').value;
  if (model !== state.model) {
    state.model = model; ls.set(LS.model, model);
    call('set_model', { model }).catch(showError);
  }
  state.showBench = $('#benchToggle').checked; ls.set(LS.bench, state.showBench ? '1' : '0');
  if (!state.showBench && state.page === 'bench') state.page = 'main';
  $('#settings').close();
  render();
};
$('#btnRepair').onclick = async () => {
  if (!confirm('Újratelepíted a Python-környezetet? Ez néhány percig tart. Az ábráid megmaradnak.')) return;
  $('#settings').close();
  await invoke('agent_stop');
  rejectAll('Újratelepítés.');
  showSetup();
  $$('.steps li').forEach(li => li.classList.remove('done', 'running', 'error'));
  runInstall(true);
};

boot();
