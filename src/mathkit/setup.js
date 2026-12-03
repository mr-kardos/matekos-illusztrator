// The look of Matekos Doksi's mathematical text in this app (from its math kit, example/setup.js): MathJax 4 with
// the Bonum math font (Greek from STIX Two, upright), TeX Gyre Bonum text with STIX Two Greek, and the signs of the
// text (= + − < ≤ ° ′ brackets…) drawn with the formulas' own glyphs. The kit's modules (math.js, symbols.js,
// textFonts.js, mathEditor.js) are copies of Matekos Doksi's own; only the wiring here is the illustrator's.
import './math.css';
import './formula-editor.css';
import { startMathJax, mathReady, renderInto, mathGlyphs } from './math.js';
import { setSymbolGlyphs, SYM_FORCE } from './symbols.js';
import { registerTextFamily } from './textFonts.js';
import { mathSpaces } from './spaces.js';

const FONT_URLS = import.meta.glob('./fonts/*/*.ttf', { query: '?url', import: 'default', eager: true });
const urlOf = (fam, st) => FONT_URLS[`./fonts/${fam}/${st}.ttf`] || null;
export const TEXT_FAMILY = 'TeX Gyre Bonum';

let started = null;
/** Fonts, MathJax and the symbol font; formulas already on the page are drawn as soon as MathJax is ready. */
export function setupMathLook() {
  if (started) return started;
  registerTextFamily('bonum', TEXT_FAMILY, urlOf);
  startMathJax('bonum');
  started = (async () => {
    await mathReady;
    try {
      await document.fonts.load(`16px "${TEXT_FAMILY}"`);
      const probe = document.createElement('span');
      probe.style.cssText = `position:absolute;left:-9999px;visibility:hidden;display:inline-block;height:1px;width:2ex;font:100px "${TEXT_FAMILY}"`;
      document.body.appendChild(probe); const k = probe.getBoundingClientRect().width / 100 || 1; probe.remove();
      setSymbolGlyphs('bonum', await mathGlyphs(null, SYM_FORCE), k);
    } catch (e) { console.warn('symbol font', e); }
  })();
  watch();
  return started;
}

/* ---- text with formulas: text.js writes <span class="math" data-tex="…"> placeholders; they are drawn here,
   whenever they appear on the page (the app sets innerHTML in many places) ---- */
function draw(el) {
  if (el.dataset.drawn === el.dataset.tex) return;
  el.dataset.drawn = el.dataset.tex;
  const disp = el.classList.contains('disp');
  renderInto(el, el.dataset.tex, disp, () => window.dispatchEvent(new Event('math-drawn')), false, !disp, null);
}
function drawIn(root) {
  if (root.nodeType !== 1) return;
  if (root.matches('.math[data-tex]')) draw(root);
  root.querySelectorAll('.math[data-tex]').forEach(draw);
}
function watch() {
  drawIn(document.body);
  new MutationObserver(list => {
    for (const m of list) for (const n of m.addedNodes) drawIn(n);
  }).observe(document.body, { childList: true, subtree: true });
}

/** HTML of a plain text (escaped by esc) whose spaces next to mathematical signs get TeX's widths (msp-* spans). */
export function spaced(text, esc) {
  let out = '', last = 0;
  for (const s of mathSpaces(text)) { out += esc(text.slice(last, s.at)) + `<span class="msp-${s.kind}"> </span>`; last = s.at + 1; }
  return out + esc(text.slice(last));
}
