// Kézi szerkesztő on the figure itself: click an element or a label to select it, change it in the pop-up
// beside it, drag a label to move it (arrow keys nudge it). The figure is the engine's own SVG (render.py),
// redrawn after every change; this module only draws the clickable layer over it (the click map,
// Renderer.hit_map) and reports what the user did. main.js keeps the edits, the undo history and the
// engine calls (`draft`), exactly as for the tables: both edit the same rows (_k) with the same values.
import { esc } from './text.js';
import { icon } from './icons.js';
import { openMathEditor, closeMathEditor } from './mathkit/mathEditor.js';

const NS = 'http://www.w3.org/2000/svg';
const SWATCH = { fekete: '#1b1b1b', piros: '#DA291C', 'zöld': '#2D8A2D', 'kék': '#2A5DB0', 'szürke': '#BFBFBF' };
const FILL_SWATCH = { piros: '#F8CECC', 'zöld': '#BFF2BF', 'kék': '#B3D0EF', 'szürke': '#E5E5E5' };
const KIND_NAME = { pont: 'pont', vonal: 'vonal', 'szög': 'szög', 'terület': 'terület', halmaz: 'halmaz', 'határ': 'határvonal', tengely: 'tengelypont' };
/** What a label may hold outside $…$ besides letters, digits and spaces (editor.py PLAIN_MARKS). */
const PLAIN = /[\p{L}\p{N}\s.,:;!?()'"\-–]/u;
/** True if the text has, outside its $…$ formulas, a sign that only a formula can hold (^ _ \\ = + …). */
export function needsMath(v) {
  const outside = String(v ?? '').split('$').filter((_, i) => i % 2 === 0).join('');
  return [...outside].some(ch => !PLAIN.test(ch));
}
const MATH_MSG = 'Jelek és képletek csak $…$ között, pl. $x^2$, $F_1$, $\\frac{a}{2}$.';
const SIZE_MIN = 6, SIZE_MAX = 80;            // an angle mark's radius in the editor (points)
/** The text just got the $ that closes a formula: drawn at once (otherwise after a short pause in typing). */
const closesFormula = v => v.endsWith('$') && (v.match(/\$/g) || []).length % 2 === 0;
/**
 * Where the formula editor works in a label's text (caret: the cursor's place in the text box): the formula ($…$)
 * the cursor is in; or, for a label without any $ that is not words ("12 cm"), the whole label (the engine draws
 * such a label as one formula); otherwise a new formula at the cursor. {from, to, tex, dollars, editing}
 */
export function formulaSpan(v, caret, wholeIsFormula) {
  const ds = [...v.matchAll(/\$/g)].map(m => m.index);
  for (let i = 0; i + 1 < ds.length; i += 2) {
    if (caret > ds[i] && caret <= ds[i + 1] + 1) return { from: ds[i], to: ds[i + 1] + 1, tex: v.slice(ds[i] + 1, ds[i + 1]), dollars: true, editing: true };
  }
  const words = /\s/.test(v.trim()) && !v.includes('\\');
  if (wholeIsFormula && !ds.length && !words) return { from: 0, to: v.length, tex: v, dollars: false, editing: !!v.trim() };
  return { from: caret, to: caret, tex: '', dollars: true, editing: false };
}
/** The text with the formula of `span` replaced by tex ('' removes it). */
export function withFormula(v, span, tex) {
  const put = !tex ? '' : (span.dollars || needsMath(tex)) ? `$${tex}$` : tex;
  return v.slice(0, span.from) + put + v.slice(span.to);
}
const FORMULA_BTN = '<div class="wp-fxrow"><button type="button" class="ghost small wp-fx" data-act="formula" title="Képletszerkesztő (Ctrl+M): a képlet, amelyben a kurzor áll, vagy egy új képlet a kurzor helyére">∑ Képlet</button>' +
  '<span class="caption">jelek, képletek: <code>$…$</code> között</span></div>';

const HIT_PX = 12;          // how far from a thin line a click still selects it (screen pixels)

/**
 * ctx: {
 *   tables                      the editor's tables (columns and options per row kind)
 *   rows                        {_k: row} every row's current values (before the edits)
 *   value(k, col)               a cell's value with the edits so far
 *   setCell(k, col, value, typing)   one cell changed (typing: keystrokes in a text box)
 *   move(key, at)               a label moved to drawing coordinates at = [x, y]; null: back to automatic
 *   moved(key)                  whether the label was moved in this edit
 *   undo(), redo()
 *   layer(key, how)             the element one layer up / down or to the front / back ('forward', 'backward',
 *                               'front', 'back')
 *   labelMode(key)              'auto' (placed by the program) or 'custom' (moved by hand)
 *   text(id)                    a free text ({id, text, color}) or null;  addText();  setText(id, patch, typing);
 *   deleteText(id)              the free texts (Új felirat), keyed "text:<id>" in the click map
 * }
 */

const LAYER_KEYS = { BracketRight: 'forward', BracketLeft: 'backward', PageUp: 'forward', PageDown: 'backward' };

/** An element's box in drawing units (all its shapes together). */
function bbox(items, key) {
  let b = null;
  for (const it of items) {
    if (it.key !== key) continue;
    const pts = it.pts || [[it.c[0] - (it.r || 3), it.c[1] - (it.r || 3)], [it.c[0] + (it.r || 3), it.c[1] + (it.r || 3)]];
    for (const [x, y] of pts) {
      b = b ? [Math.min(b[0], x), Math.min(b[1], y), Math.max(b[2], x), Math.max(b[3], y)] : [x, y, x, y];
    }
  }
  return b;
}

const meets = (a, b) => a && b && a[0] <= b[2] + 2 && b[0] <= a[2] + 2 && a[1] <= b[3] + 2 && b[1] <= a[3] + 2;

/**
 * The layer order (element keys, bottom first) with `key` moved: to the front or back, or one step, past the
 * next element it overlaps (a step past one it does not touch would change nothing to see).
 */
export function reorder(order, key, how, items) {
  const i = order.indexOf(key);
  if (i < 0) return order;
  const rest = order.filter(k => k !== key);
  if (how === 'front') return [...rest, key];
  if (how === 'back') return [key, ...rest];
  const mine = bbox(items, key);
  if (how === 'forward') {
    for (let j = i + 1; j < order.length; j++) {
      if (meets(mine, bbox(items, order[j]))) { rest.splice(rest.indexOf(order[j]) + 1, 0, key); return rest; }
    }
    return [...rest, key];
  }
  for (let j = i - 1; j >= 0; j--) {
    if (meets(mine, bbox(items, order[j]))) { rest.splice(rest.indexOf(order[j]), 0, key); return rest; }
  }
  return [key, ...rest];
}
export class Wys {
  constructor(screen, ctx) {
    this.screen = screen;
    this.ctx = ctx;
    this.sel = null;                 // {type: 'item' | 'label', key, _k}
    this.alive = true;
    screen.innerHTML = '<div class="wys"><div class="wys-fig"></div><svg class="wys-hit" xmlns="http://www.w3.org/2000/svg"></svg></div>' +
      '<div class="wys-busy" hidden><span class="spinner"></span></div>';
    this.box = screen.querySelector('.wys');
    this.fig = screen.querySelector('.wys-fig');
    this.hit = screen.querySelector('.wys-hit');
    this.pop = document.createElement('div');
    this.pop.className = 'wys-pop';
    this.pop.hidden = true;
    document.body.appendChild(this.pop);
    this.onKey = e => this.key(e);
    document.addEventListener('keydown', this.onKey);
    this.onResize = () => { if (this.canvas) { this.buildHits(); this.paintSelection(); } this.placePopover(); };
    window.addEventListener('resize', this.onResize);
    this.hit.addEventListener('pointerdown', e => { if (e.target === this.hit) this.select(null); });
  }

  destroy() {
    this.alive = false;
    closeMathEditor();
    document.removeEventListener('keydown', this.onKey);
    window.removeEventListener('resize', this.onResize);
    this.pop.remove();
  }

  busy(on) { const b = this.screen.querySelector('.wys-busy'); if (b) b.hidden = !on; }

  /** A new drawing from the engine: the figure, its click map, the selection kept if it is still there. */
  setCanvas(canvas) {
    this.canvas = canvas;
    const [W, H] = canvas.hits.size;
    this.screen.style.setProperty('--fig-ar', `${W} / ${H}`);
    this.fig.innerHTML = canvas.svg;
    const svg = this.fig.querySelector('svg');
    if (svg) { svg.setAttribute('width', '100%'); svg.setAttribute('height', '100%'); svg.setAttribute('preserveAspectRatio', 'xMidYMid meet'); }
    this.hit.setAttribute('viewBox', `0 0 ${W} ${H}`);
    this.hit.setAttribute('preserveAspectRatio', 'xMidYMid meet');
    this.buildHits();
    if (this.sel && !this.find(this.sel) && !this.isText(this.sel)) {
      // a label that went back to its automatic place has a new box; an element hidden is gone
      // (a free text being typed stays selected while it is empty, so not drawn)
      this.sel = null;
    }
    this.paintSelection();
    this.placePopover();
  }

  /** A free text that still exists (it may be empty for a moment, so not drawn). */
  isText(sel) {
    return sel?.type === 'label' && sel.key.startsWith('text:') && !!this.ctx.text(sel.key.slice(5));
  }

  find(sel) {
    const h = this.canvas.hits;
    return sel.type === 'label' ? h.labels.find(l => l.key === sel.key) : h.items.find(i => i.key === sel.key);
  }

  buildHits() {
    const hit = this.hit;
    hit.innerHTML = '';
    const u = this.unit();                       // a point is clickable within 7 screen pixels
    const mk = (tag, attrs) => {
      const el = document.createElementNS(NS, tag);
      for (const [a, v] of Object.entries(attrs)) el.setAttribute(a, v);
      return el;
    };
    const pts = p => p.map(q => q.join(',')).join(' ');
    for (const it of this.canvas.hits.items) {
      let el;
      if (it.kind === 'line') el = mk('polyline', { points: pts(it.pts), class: 'h-stroke' });
      else if (it.kind === 'ring') el = mk('circle', { cx: it.c[0], cy: it.c[1], r: it.r, class: 'h-stroke' });
      else if (it.kind === 'area' && it.pts) el = mk('polygon', { points: pts(it.pts), class: 'h-fill' });
      else if (it.kind === 'area') el = mk('circle', { cx: it.c[0], cy: it.c[1], r: it.r, class: 'h-fill' });
      else if (it.kind === 'point') el = mk('circle', { cx: it.c[0], cy: it.c[1], r: 7 * u, class: 'h-point' });
      if (!el) continue;
      el.dataset.key = it.key;
      el.dataset.type = 'item';
      el.style.setProperty('--hit', HIT_PX + 'px');
      hit.appendChild(el);
    }
    for (const l of this.canvas.hits.labels) {
      const el = mk('rect', { x: l.c[0] - l.hw, y: l.c[1] - l.hh, width: 2 * l.hw, height: 2 * l.hh, class: 'h-label', rx: 1.5 });
      el.dataset.key = l.key;
      el.dataset.type = 'label';
      hit.appendChild(el);
    }
    hit.querySelectorAll('[data-key]').forEach(el => {
      const same = () => hit.querySelectorAll(`[data-type="${el.dataset.type}"][data-key="${CSS.escape(el.dataset.key)}"]`);
      el.addEventListener('pointerenter', () => same().forEach(x => x.classList.add('hov')));
      el.addEventListener('pointerleave', () => same().forEach(x => x.classList.remove('hov')));
      el.addEventListener('pointerdown', e => this.down(e, el.dataset.type, el.dataset.key));
      el.addEventListener('dblclick', () => { if (el.dataset.type === 'label') this.focusText(); });
    });
  }

  /** Drawing units per screen pixel. */
  unit() {
    const r = this.hit.getBoundingClientRect();
    const [W, H] = this.canvas.hits.size;
    return r.width ? Math.max(W / r.width, H / r.height) : W / 400;
  }

  down(e, type, key) {
    e.preventDefault();
    e.stopPropagation();
    const sel = { type, key, _k: this.find({ type, key })?._k ?? null };
    const same = this.sel && this.sel.type === type && this.sel.key === key;
    if (!same) this.select(sel);
    if (type === 'item' && same && this.angleOf(key)) return this.dragArc(e, key);   // a selected angle mark: its size
    if (type !== 'label') return;
    // dragging a label: its SVG groups follow the pointer; the engine redraws it there on release
    const l = this.find(sel);
    const groups = [...this.fig.querySelectorAll(`[id^="${l.gid}_"]`)];
    const orig = groups.map(g => g.getAttribute('transform') || '');
    const rect = this.hit.querySelector(`[data-type="label"][data-key="${CSS.escape(key)}"]`);
    const u = this.unit();
    const x0 = e.clientX, y0 = e.clientY;
    let dx = 0, dy = 0, dragging = false;
    const target = e.target;
    target.setPointerCapture(e.pointerId);
    const moveTo = ev => {
      dx = (ev.clientX - x0) * u; dy = (ev.clientY - y0) * u;
      if (!dragging && Math.hypot(ev.clientX - x0, ev.clientY - y0) < 3) return;
      if (!dragging) { dragging = true; this.box.classList.add('dragging'); this.pop.classList.add('ghost'); }
      groups.forEach((g, i) => g.setAttribute('transform', `translate(${dx} ${dy}) ${orig[i]}`));
      rect.setAttribute('x', l.c[0] - l.hw + dx); rect.setAttribute('y', l.c[1] - l.hh + dy);
      this.paintSelection(dx, dy);
    };
    const up = () => {
      target.removeEventListener('pointermove', moveTo);
      target.removeEventListener('pointerup', up);
      target.removeEventListener('pointercancel', up);
      this.box.classList.remove('dragging');
      this.pop.classList.remove('ghost');
      if (dragging) this.shift(l, dx, dy);
      this.placePopover();
    };
    target.addEventListener('pointermove', moveTo);
    target.addEventListener('pointerup', up);
    target.addEventListener('pointercancel', up);
  }

  /** An angle mark as drawn (vertex and radius in SVG units = points, start and sweep in degrees), or null. */
  angleOf(key) { return (key && this.canvas?.hits?.angles?.[key]) || null; }

  /** The element a label belongs to (its key in the click map), for a label selected on its own. */
  elementKey() {
    if (!this.sel) return null;
    if (this.sel.type === 'item') return this.sel.key;
    const k = this.sel._k;
    return k != null ? (this.canvas.hits.items.find(i => i._k === k)?.key ?? null) : null;
  }

  /** The arcs of an angle mark at radius r (SVG units), as polylines; a right angle's dot at half of it. */
  arcPreview(a, r) {
    this.hit.querySelectorAll('.sel-size').forEach(x => x.remove());
    for (let i = 0; i < a.n; i++) {
      const R = r + i * a.step, pts = [];
      for (let j = 0; j <= 24; j++) {
        const t = (a.start + a.sweep * j / 24) * Math.PI / 180;
        pts.push(`${a.v[0] + R * Math.cos(t)},${a.v[1] - R * Math.sin(t)}`);
      }
      const el = document.createElementNS(NS, 'polyline');
      el.setAttribute('points', pts.join(' '));
      el.setAttribute('class', 'sel sel-size');
      this.hit.appendChild(el);
    }
    if (a.right) {
      const t = (a.start + a.sweep / 2) * Math.PI / 180, el = document.createElementNS(NS, 'circle');
      Object.entries({ cx: a.v[0] + r / 2 * Math.cos(t), cy: a.v[1] - r / 2 * Math.sin(t), r: 1.4, class: 'sel sel-size' })
        .forEach(([x, v]) => el.setAttribute(x, v));
      this.hit.appendChild(el);
    }
  }

  /** Dragging a selected angle mark sizes it: farther from the vertex, larger (the figure redrawn on release). */
  dragArc(e, key) {
    const a = this.angleOf(key), k = this.sel._k;
    if (!a || k == null) return;
    const at = ev => {
      const m = this.hit.getScreenCTM();
      const p = m ? new DOMPoint(ev.clientX, ev.clientY).matrixTransform(m.inverse()) : { x: 0, y: 0 };
      return Math.hypot(p.x - a.v[0], p.y - a.v[1]);
    };
    const d0 = at(e);
    let r = Math.round(a.r), moved = false;
    const svg = this.hit;
    svg.setPointerCapture(e.pointerId);
    const move = ev => {
      const nr = Math.round(Math.min(SIZE_MAX, Math.max(SIZE_MIN, a.r + at(ev) - d0)));
      if (!moved && Math.abs(at(ev) - d0) < 2) return;
      if (!moved) { moved = true; this.box.classList.add('dragging'); this.hit.querySelectorAll('.sel:not(.sel-size)').forEach(x => x.remove()); }
      if (nr === r) return;
      r = nr;
      this.arcPreview(a, r);
      this.showSize(r);
    };
    const up = () => {
      svg.removeEventListener('pointermove', move);
      svg.removeEventListener('pointerup', up);
      svg.removeEventListener('pointercancel', up);
      this.box.classList.remove('dragging');
      if (moved && r !== Math.round(a.r)) this.ctx.setCell(k, 'Méret', String(r), false);
      else this.paintSelection();
    };
    svg.addEventListener('pointermove', move);
    svg.addEventListener('pointerup', up);
    svg.addEventListener('pointercancel', up);
  }

  /** The size controls in the pop-up show r (while dragging, before the figure is redrawn). */
  showSize(r) {
    this.pop.querySelectorAll('[data-size], [data-sizenum]').forEach(x => { x.value = r; });
    this.pop.querySelector('[data-sizeauto]')?.classList.remove('on');
  }

  /** A label moved by (dx, dy) drawing units on the screen: its new place in the figure's own coordinates. */
  shift(l, dx, dy) {
    const { k, ysc } = this.canvas.hits;
    l.at = [l.at[0] + dx * k, l.at[1] - dy * k / ysc];
    l.c = [l.c[0] + dx, l.c[1] + dy];
    this.ctx.move(l.key, l.at);
  }

  key(e) {
    if (!this.alive || !this.screen.isConnected) return;
    if (e.target.closest && e.target.closest('.mathdlg')) return;      // keys typed in the formula editor
    const typing = e.target.closest && e.target.closest('input, textarea, select, [contenteditable]');
    if ((e.ctrlKey || e.metaKey) && !typing && (e.key === 'z' || e.key === 'Z' || e.key === 'y')) {
      e.preventDefault();
      if (e.key === 'y' || e.shiftKey) this.ctx.redo(); else this.ctx.undo();
      return;
    }
    if (e.key === 'Escape' && this.sel) { e.preventDefault(); this.select(null); return; }
    if (!typing && !e.ctrlKey && !e.metaKey && !e.altKey && (e.key === 't' || e.key === 'T')) {
      e.preventDefault(); this.ctx.addText(); return;
    }
    if (!typing && this.isText(this.sel) && (e.key === 'Delete' || e.key === 'Backspace')) {
      e.preventDefault(); this.ctx.deleteText(this.sel.key.slice(5)); return;
    }
    if (!typing && this.sel?.type === 'item' && (e.ctrlKey || e.metaKey) && LAYER_KEYS[e.code]) {
      e.preventDefault();         // Ctrl+] / Ctrl+PageUp: up a layer; with Shift: to the front (and [ / PageDown: down)
      const up = LAYER_KEYS[e.code] === 'forward';
      this.ctx.layer(this.sel.key, e.shiftKey ? (up ? 'front' : 'back') : (up ? 'forward' : 'backward'));
      return;
    }
    if (typing || !this.sel || this.sel.type !== 'label') return;
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (!step) return;
    e.preventDefault();
    const l = this.find(this.sel);
    const n = e.shiftKey ? 5 : 1;                 // points; a tenth of the font size, half of it with Shift
    const groups = this.fig.querySelectorAll(`[id^="${l.gid}_"]`);
    groups.forEach(g => g.setAttribute('transform', `translate(${step[0] * n} ${step[1] * n}) ${g.getAttribute('transform') || ''}`));
    this.shift(l, step[0] * n, step[1] * n);
    this.buildHits();
    this.paintSelection();
    this.placePopover();
  }

  select(sel) {
    this.sel = sel;
    this.paintSelection();
    this.buildPopover();
  }

  /** Select an element by its key. */
  selectKey(key) {
    const it = this.canvas.hits.items.find(i => i.key === key);
    if (it) this.select({ type: 'item', key, _k: it._k ?? null });
  }

  /** The selection outline (accent), drawn in the click layer; offset while a label is dragged. */
  paintSelection(dx = 0, dy = 0) {
    this.hit.querySelectorAll('.sel').forEach(x => x.remove());
    this.hit.querySelectorAll('.picked').forEach(x => x.classList.remove('picked'));
    this.hit.querySelectorAll('.sizable').forEach(x => x.classList.remove('sizable'));
    if (!this.sel) return;
    if (this.sel.type === 'label') {
      const l = this.find(this.sel);
      if (!l) return;
      const pad = 1.5;
      const r = document.createElementNS(NS, 'rect');
      Object.entries({ x: l.c[0] - l.hw - pad + dx, y: l.c[1] - l.hh - pad + dy, width: 2 * (l.hw + pad), height: 2 * (l.hh + pad), rx: 2, class: 'sel sel-label' })
        .forEach(([a, v]) => r.setAttribute(a, v));
      this.hit.appendChild(r);
      return;
    }
    const sizable = !!this.angleOf(this.sel.key);          // a selected angle mark: drag it to size it
    this.hit.querySelectorAll(`[data-type="item"][data-key="${CSS.escape(this.sel.key)}"]`).forEach(el => {
      if (sizable) { el.classList.add('sizable'); el.setAttribute('title', 'Húzd: az ív mérete'); }
      const c = el.cloneNode();
      c.setAttribute('class', 'sel ' + (el.classList.contains('h-fill') ? 'sel-fill' : el.classList.contains('h-point') ? 'sel-point' : 'sel-stroke'));
      this.hit.appendChild(c);
    });
  }

  selectionRect() {
    const els = this.hit.querySelectorAll('.sel');
    let r = null;
    els.forEach(el => {
      const b = el.getBoundingClientRect();
      r = r ? { left: Math.min(r.left, b.left), top: Math.min(r.top, b.top), right: Math.max(r.right, b.right), bottom: Math.max(r.bottom, b.bottom) }
        : { left: b.left, top: b.top, right: b.right, bottom: b.bottom };
    });
    return r;
  }

  /**
   * The pop-up's controls are the tables' own columns for this row's kind (the same options, the same values).
   * A label selected on its own shows its element's settings too.
   */
  buildPopover() {
    const pop = this.pop;
    if (!this.sel) { pop.hidden = true; return; }
    const { ctx } = this;
    const k = this.sel._k;
    const row = k != null ? ctx.rows[k] : null;
    const isLabel = this.sel.type === 'label';
    if (this.isText(this.sel)) return this.buildTextPopover();
    const elemKey = this.elementKey();
    const kind = esc(KIND_NAME[row?.Típus] || '');
    let h = `<header><b>${esc(row ? row.Elem : this.sel.key)}</b><span>${isLabel ? 'felirat' + (kind ? ' · ' + kind : '') : kind}</span>
      <button type="button" class="ghost x" data-act="close" title="Bezárás (Esc)">×</button></header>`;
    const table = row && ctx.tables.find(t => t.kind === row.Típus);
    if (!table) {
      h += `<p class="hint">${isLabel ? 'Ez a felirat csak áthelyezhető: húzd az egérrel, vagy használd a nyilakat.' : 'Ennek az elemnek itt nincs beállítása.'}</p>`;
    } else {
      for (const c of table.columns) {
        if (c.key === 'Elem' || c.key === 'Felirat helye') continue;      // the label's place: auto / egyéni below
        if (row[c.key] === null || row[c.key] === undefined) continue;
        const val = ctx.value(k, c.key);
        if (c.size) { h += this.sizeRow(val, elemKey); continue; }
        h += `<div class="wp-row"><span class="wp-label">${esc(c.title)}</span>`;
        if (c.text) {
          h += `<input type="text" data-col="${esc(c.key)}" value="${esc(val ?? '')}" spellcheck="false" autocomplete="off" />`;
          if (c.key === 'Felirat') h += FORMULA_BTN;
        } else {
          const colour = c.key === 'Szín' || c.key === 'Felirat színe' || c.key === 'Jelölés színe';
          const fills = (row.Típus === 'terület' || row.Típus === 'halmaz') && c.key === 'Szín';   // fill colours
          h += `<div class="wp-opts ${colour ? 'swatches' : ''}">` + c.options.map(o => colour
            ? `<button type="button" class="sw ${o.value === val ? 'on' : ''}" data-col="${esc(c.key)}" data-val="${esc(o.value)}" title="${esc(o.value)}" style="--sw:${(fills ? FILL_SWATCH : SWATCH)[o.value] || '#888'}"></button>`
            : `<button type="button" class="opt ${o.value === val ? 'on' : ''}" data-col="${esc(c.key)}" data-val="${esc(o.value)}">${esc(o.label)}</button>`).join('') + '</div>';
        }
        h += '</div>';
      }
    }
    if (elemKey && ctx.layer && (this.canvas.hits.order || []).includes(elemKey)) {   // axis marks: no layer
      const L = [['back', 'Leghátra', 'Ctrl+Shift+[  vagy  Ctrl+Shift+PageDown', '⤓'], ['backward', 'Hátrébb', 'Ctrl+[  vagy  Ctrl+PageDown', '↓'],
        ['forward', 'Előrébb', 'Ctrl+]  vagy  Ctrl+PageUp', '↑'], ['front', 'Legelőre', 'Ctrl+Shift+]  vagy  Ctrl+Shift+PageUp', '⤒']];
      h += `<div class="wp-row"><span class="wp-label">${icon('layers')}Réteg</span><div class="wp-opts">` +
        L.map(([how, name, keys, ch]) => `<button type="button" class="opt" data-layer="${how}" title="${name} (${keys})">${ch} ${name}</button>`).join('') + '</div></div>';
    }
    const labelKey = isLabel ? this.sel.key : this.canvas.hits.labels.find(l => l._k === k && k != null)?.key;
    if (labelKey) {
      const mode = ctx.labelMode(labelKey);
      h += `<div class="wp-row"><span class="wp-label">Felirat helye</span><div class="wp-opts">
        <button type="button" class="opt ${mode === 'auto' ? 'on' : ''}" data-place="auto" title="Ahová a program helyezi">auto</button>
        <button type="button" class="opt ${mode === 'custom' ? 'on' : ''}" data-place="custom" title="Ahová húzod (húzáskor magától bekapcsol; nyilakkal is mozgatható)">egyéni</button></div></div>`;
    }
    h += '<p class="wp-err" hidden></p>';
    pop.innerHTML = h;
    pop.hidden = false;
    pop.querySelector('[data-act="close"]').onclick = () => this.select(null);
    pop.querySelectorAll('[data-place]').forEach(b => b.onclick = () => {
      if (ctx.labelMode(labelKey) === (b.dataset.place === 'auto' ? 'auto' : 'custom')) return;
      if (b.dataset.place === 'auto') return ctx.move(labelKey, null);
      const l = this.canvas.hits.labels.find(x => x.key === labelKey);    // egyéni: stays exactly where it is now
      if (l) ctx.move(labelKey, l.at);
    });
    pop.querySelectorAll('button[data-layer]').forEach(b => b.onclick = () => ctx.layer(elemKey, b.dataset.layer));
    pop.querySelectorAll('button[data-val]').forEach(b => b.onclick = () => {
      ctx.setCell(k, b.dataset.col, b.dataset.val, false);
      pop.querySelectorAll(`button[data-col="${CSS.escape(b.dataset.col)}"]`).forEach(x => x.classList.toggle('on', x === b));
    });
    pop.querySelectorAll('input[data-col]').forEach(inp => {
      const label = inp.dataset.col === 'Felirat';
      const ok = v => { const bad = label && needsMath(v); this.showError(bad ? MATH_MSG : null); return !bad; };
      inp.oninput = () => { if (ok(inp.value)) ctx.setCell(k, inp.dataset.col, inp.value, !closesFormula(inp.value)); };
      inp.onchange = () => { if (ok(inp.value)) ctx.setCell(k, inp.dataset.col, inp.value, false); };
      inp.onkeydown = e => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'm') { e.preventDefault(); this.openFormula(); }
        else if (e.key === 'Enter') { inp.blur(); } else if (e.key === 'Escape') { inp.blur(); this.select(null); }
      };
    });
    pop.querySelector('[data-act="formula"]')?.addEventListener('click', () => this.openFormula());
    this.wireSize(k);
    this.placePopover();
  }

  /** An angle mark's size: a red slider and its value (points); auto: the program's size. */
  sizeRow(val, elemKey) {
    const a = this.angleOf(elemKey);
    if (!a && !val) return '';                                   // not drawn now (hidden): nothing to size
    const auto = !val;
    const n = Math.round(Math.min(SIZE_MAX, Math.max(SIZE_MIN, Number(String(val).replace(',', '.')) || a?.r || 17)));
    return `<div class="wp-row"><span class="wp-label">Ív mérete${a ? ' · az ívet húzva is' : ''}</span><div class="wp-size">
      <input type="range" min="${SIZE_MIN}" max="${SIZE_MAX}" step="1" value="${n}" data-size title="Az ív sugara" />
      <input type="number" min="${SIZE_MIN}" max="${SIZE_MAX}" step="1" value="${n}" data-sizenum title="Az ív sugara (pont)" />
      <button type="button" class="opt ${auto ? 'on' : ''}" data-sizeauto title="Akkora, amekkorát a program választ">auto</button></div></div>`;
  }

  wireSize(k) {
    const pop = this.pop, ctx = this.ctx;
    const range = pop.querySelector('[data-size]'), num = pop.querySelector('[data-sizenum]');
    if (!range) return;
    const clamp = v => Math.round(Math.min(SIZE_MAX, Math.max(SIZE_MIN, v)));
    const set = (v, typing) => {
      if (!Number.isFinite(v)) return;
      v = clamp(v);
      this.showSize(v);
      ctx.setCell(k, 'Méret', String(v), typing);
    };
    range.oninput = () => { num.value = range.value; set(Number(range.value), true); };
    range.onchange = () => set(Number(range.value), false);
    num.oninput = () => { const v = Number(num.value); if (num.value !== '' && v >= SIZE_MIN && v <= SIZE_MAX) { range.value = v; set(v, true); } };
    num.onchange = () => { if (num.value !== '') set(Number(num.value), false); };
    num.onkeydown = e => { if (e.key === 'Enter') num.blur(); };
    pop.querySelector('[data-sizeauto]').onclick = () => ctx.setCell(k, 'Méret', '', false);
  }

  /** A free text's pop-up: its text, its colour, delete. */
  buildTextPopover() {
    const pop = this.pop, ctx = this.ctx, id = this.sel.key.slice(5), t = ctx.text(id);
    const colours = [['black', 'fekete'], ['red', 'piros'], ['green', 'zöld'], ['blue', 'kék']];
    pop.innerHTML = `<header><b>Szöveg</b><span>saját felirat</span>
        <button type="button" class="ghost x" data-act="close" title="Bezárás (Esc)">×</button></header>
      <div class="wp-row"><span class="wp-label">Szöveg</span>
        <input type="text" data-text value="${esc(t.text)}" spellcheck="false" autocomplete="off" />${FORMULA_BTN}</div>
      <div class="wp-row"><span class="wp-label">Szín</span><div class="wp-opts swatches">${colours.map(([v, hu]) =>
        `<button type="button" class="sw ${(t.color || 'black') === v ? 'on' : ''}" data-color="${v}" title="${hu}" style="--sw:${SWATCH[hu]}"></button>`).join('')}</div></div>
      <p class="wp-err" hidden></p>
      <footer><button type="button" class="ghost small danger" data-act="delete">Szöveg törlése</button></footer>`;
    pop.hidden = false;
    pop.querySelector('[data-act="close"]').onclick = () => this.select(null);
    pop.querySelector('[data-act="delete"]').onclick = () => ctx.deleteText(id);
    const inp = pop.querySelector('input[data-text]');
    const ok = v => { const bad = needsMath(v); this.showError(bad ? MATH_MSG : null); return !bad; };
    inp.oninput = () => { if (ok(inp.value)) ctx.setText(id, { text: inp.value }, !closesFormula(inp.value)); };
    inp.onchange = () => { if (ok(inp.value)) ctx.setText(id, { text: inp.value }, false); };
    inp.onkeydown = e => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'm') { e.preventDefault(); this.openFormula(); }
      else if (e.key === 'Enter') inp.blur(); else if (e.key === 'Escape') { inp.blur(); this.select(null); }
    };
    pop.querySelector('[data-act="formula"]').onclick = () => this.openFormula();
    pop.querySelectorAll('[data-color]').forEach(b => b.onclick = () => {
      ctx.setText(id, { color: b.dataset.color }, false);
      pop.querySelectorAll('[data-color]').forEach(x => x.classList.toggle('on', x === b));
    });
    this.placePopover();
  }

  /**
   * The formula editor (Matekos Doksi's, src/mathkit) on the selected label's or free text's text: the formula the
   * cursor is in, or a new one at the cursor. The figure follows the formula while it is built; Mégse puts the
   * text back as it was.
   */
  openFormula() {
    const inp = this.pop.querySelector('input[data-text], input[data-col="Felirat"]');
    if (!inp || !this.sel) return;
    const free = inp.hasAttribute('data-text');
    const k = this.sel._k, id = free ? this.sel.key.slice(5) : null, ctx = this.ctx;
    const set = (v, typing) => free ? ctx.setText(id, { text: v }, typing) : ctx.setCell(k, 'Felirat', v, typing);
    const orig = inp.value, caret = inp.selectionStart ?? orig.length;
    const span = formulaSpan(orig, caret, !free);
    const done = (v, at) => {
      set(v, false);
      if (!this.alive) return;
      this.refreshPopover();
      const box = this.pop.querySelector('input[data-text], input[data-col="Felirat"]');
      if (box) { box.focus(); box.setSelectionRange(at, at); }
    };
    openMathEditor({          // at the bottom of the window: the figure (and the label) stays in sight above it
      tex: span.tex, editing: span.editing, top: Math.max(12, window.innerHeight - 640),
      onInput: (tex, complete) => { if (complete) set(withFormula(orig, span, tex), true); },
      onApply: tex => {
        if (tex === null) { set(orig, true); return done(orig, caret); }
        const v = withFormula(orig, span, tex);
        done(v, v.length - (orig.length - span.to));
      },
      onDelete: () => done(withFormula(orig, span, ''), span.from),
    });
    const dlg = document.getElementById('mathDlg');      // its real height known: its bottom at the window's bottom
    requestAnimationFrame(() => {                        // (unless the teacher has dragged it somewhere)
      if (dlg && dlg.style.transform !== 'none') dlg.style.top = Math.max(12, window.innerHeight - dlg.offsetHeight - 12) + 'px';
    });
  }

  /** After undo / redo: the same selection, its controls showing the restored values. */
  refreshPopover() { if (this.sel) this.buildPopover(); }

  focusText() {
    const inp = this.pop.querySelector('input[data-text], input[data-col="Felirat"]');
    if (inp) { inp.focus(); inp.select(); }
  }

  showError(msg) {
    const p = this.pop.querySelector('.wp-err');
    if (p) { p.hidden = !msg; p.textContent = msg || ''; }
    this.pop.querySelector('input[data-text], input[data-col="Felirat"]')?.classList.toggle('bad', !!msg);
  }

  /** Beside the figure, so it covers nothing of it; if there is no room there, beside the selection;
   * level with the selection, inside the window. */
  placePopover() {
    const pop = this.pop;
    if (pop.hidden || !this.sel) return;
    const r = this.selectionRect() || this.hit.getBoundingClientRect();
    const f = this.screen.getBoundingClientRect();
    const pw = pop.offsetWidth, ph = pop.offsetHeight, gap = 12, W = window.innerWidth;
    const fits = x => x >= 8 && x + pw <= W - 8;
    // no room beside the figure: on the selection's outer side (toward the nearer edge), covering the least
    const outer = (r.left + r.right) / 2 < (f.left + f.right) / 2
      ? [r.left - gap - pw, r.right + gap] : [r.right + gap, r.left - gap - pw];
    const x = [f.right + gap, f.left - gap - pw, ...outer].find(fits) ?? Math.max(8, W - pw - 8);
    let y = (r.top + r.bottom) / 2 - ph / 2;
    y = Math.max(8, Math.min(window.innerHeight - ph - 8, y));
    pop.style.left = x + 'px';
    pop.style.top = y + 'px';
  }
}
