// Tasks and solutions: formulas ($…$, $$…$$, \(…\), \[…\]) drawn the way Matekos Doksi draws them (its math kit,
// src/mathkit: MathJax 4, Bonum, upright STIX Two Greek, Hungarian function names, decimal comma, brackets that
// grow), in TeX Gyre Bonum text; **bold** and *italic*, line breaks kept. Everything else is plain text (escaped).
import { spaced } from './mathkit/setup.js';

export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

function inline(text) {
  return spaced(text, esc)
    .replace(/\*\*([^*\n]+)\*\*/g, '<b>$1</b>')
    .replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, '$1<i>$2</i>')
    .replace(/\n/g, '<br>');
}

/** A formula's place: mathkit/setup.js draws it as soon as it is on the page. */
function tex(src, display) {
  return `<span class="math${display ? ' disp' : ' wrap'}" data-tex="${esc(src)}"><span class="mpending">${esc(src)}</span></span>`;
}

/** HTML for a task or a solution. */
export function richText(text) {
  const s = String(text ?? '').trim();
  const re = /\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)|\$([^$\n]+?)\$/g;
  let out = '', last = 0, m;
  while ((m = re.exec(s))) {
    out += inline(s.slice(last, m.index));
    const display = m[1] != null || m[2] != null;
    out += tex(m[1] ?? m[2] ?? m[3] ?? m[4], display);
    last = re.lastIndex;
  }
  out += inline(s.slice(last));
  return `<span class="mtext">${out}</span>`;
}

/** A task's formulas as plain text, for short titles. */
export function plainMath(text) {
  return String(text ?? '')
    .replace(/\^\s*\{?\\circ\}?/g, '°')
    .replace(/\\(?:text|mathrm|mathit|textrm|operatorname)\s*\{([^{}]*)\}/g, '$1')
    .replace(/\\(?:cdot|times)/g, '·')
    .replace(/\\(?:,|;|:|!|quad|qquad)/g, ' ')
    .replace(/\\([A-Za-z]+)/g, '$1')
    .replace(/[${}]/g, '')
    .replace(/\s+/g, ' ').trim();
}

/**
 * The text of a part of the page as it was typed: every drawn formula back as its TeX between $…$ ($$…$$ for a
 * display formula), line breaks as new lines. For copying a task, a solution or a message.
 */
export function texOf(node) {
  const root = node.cloneNode(true);
  root.querySelectorAll('.math[data-tex]').forEach(m => {
    const d = m.classList.contains('disp') ? '$$' : '$';
    m.replaceWith(document.createTextNode(d + m.dataset.tex + d));
  });
  root.querySelectorAll('br').forEach(b => b.replaceWith(document.createTextNode('\n')));
  root.querySelectorAll('button, .msg-copy').forEach(b => b.remove());
  return (root.textContent || '').replace(/ /g, ' ');
}

/** Ctrl+C on selected text with formulas: the formulas as TeX ($…$), not as the glyphs MathJax drew. */
export function installTexCopy() {
  // formulas are drawn as SVG, which the browser does not paint as selected: inside a selection they get the
  // selection's own colours (class msel, style.css)
  let marked = [];
  document.addEventListener('selectionchange', () => {
    const sel = window.getSelection();
    const now = !sel || sel.isCollapsed ? [] : [...document.querySelectorAll('.math[data-tex]')].filter(m => sel.containsNode(m, true));
    marked.forEach(m => { if (!now.includes(m)) m.classList.remove('msel'); });
    now.forEach(m => m.classList.add('msel'));
    marked = now;
  });
  document.addEventListener('copy', e => {
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount) return;
    const t = e.target?.nodeType === 1 ? e.target : e.target?.parentElement;
    if (t?.closest?.('input, textarea, [contenteditable]')) return;
    const box = document.createElement('div');
    let math = false;
    for (let i = 0; i < sel.rangeCount; i++) {
      const r = sel.getRangeAt(i);
      // a selection that starts or ends inside a formula takes the whole formula
      const m1 = (r.startContainer.nodeType === 1 ? r.startContainer : r.startContainer.parentElement)?.closest('.math[data-tex]');
      const m2 = (r.endContainer.nodeType === 1 ? r.endContainer : r.endContainer.parentElement)?.closest('.math[data-tex]');
      const rr = r.cloneRange();
      if (m1) rr.setStartBefore(m1);
      if (m2) rr.setEndAfter(m2);
      const frag = rr.cloneContents();
      if (m1 || m2 || frag.querySelector?.('.math[data-tex]')) math = true;
      box.appendChild(frag);
    }
    if (!math) return;                             // plain text: the browser copies it as it is
    e.clipboardData.setData('text/plain', texOf(box));
    e.preventDefault();
  });
}
