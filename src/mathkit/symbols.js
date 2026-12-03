// Mathematical signs typed as plain text (=, +, <, °, parentheses…) look exactly as in the formulas: a small font is
// made from the document's math font (the glyphs MathJax draws the formulas with) and added to every text family for
// just these characters (unicode-range), so the browser takes them from it – the same on every computer. The PDF
// export draws them from the same font. Letters, digits and everything else stay in the text font.
import { Font, Glyph, Path } from 'opentype.js';

/** The signs, in groups: relations, operations, brackets, units, sets and logic, arrows, analysis. */
export const SYM_TEXT = '=<>≤≥≠≈≡∼≅∝' + '+−±∓×÷⋅·∘' + '()[]{}|' + '°′″‴%' + '∞√∠⊥∥∈∉⊂⊃⊆⊇∪∩∖∅∀∃' + '→←↔⇒⇐⇔' + '∂∇∑∏∫';
const CPS = [...SYM_TEXT].map(c => c.codePointAt(0));
const SET = new Set(CPS);
/** Is this character drawn from the symbol font? */
/** Signs that a text font draws in its own style when it has no math version (Lato, Roboto…): degree, primes, percent,
 *  brackets. Fonts with a math version (the font sets) take these from the formulas too. */
const TEXTISH = new Set([...'°′″‴%()[]{}|'].map(c => c.codePointAt(0)));
/** Is this character drawn from the symbol font? mathFamily: the text font has a math version (Bonum, Pagella…). */
export const isSymbol = (cp, mathFamily = true) => SET.has(cp) && !!fonts && (mathFamily || !TEXTISH.has(cp));
/** TeX using every sign above, so the math font's parts holding them are loaded before the font is made. */
export const SYM_FORCE = '=<>\\le\\ge\\ne\\approx\\equiv\\sim\\cong\\propto+-\\pm\\mp\\times\\div\\cdot\\circ()[]\\{\\}|'
  + '\\text{°·′″‴%}\\infty\\surd\\angle\\perp\\parallel\\in\\notin\\subset\\supset\\subseteq\\supseteq\\cup\\cap\\setminus\\emptyset\\forall\\exists'
  + '\\to\\leftarrow\\leftrightarrow\\Rightarrow\\Leftarrow\\Leftrightarrow\\partial\\nabla\\sum\\prod\\int';
const NAME = 'Doksi Symbols';
const rangeOf = list => list.map(c => 'U+' + c.toString(16).toUpperCase()).join(', ');
const RANGE = rangeOf(CPS), RANGE_CORE = rangeOf(CPS.filter(c => !TEXTISH.has(c)));

/** MathJax glyph path ("x y L x y C …", in font units, y up) -> opentype path, scaled (and raised by dy). */
function glyphPath(p, k, dy = 0, dx = 0) {
  const path = new Path(), tok = ('M' + p).match(/[MLC]|-?\d*\.?\d+(?:e-?\d+)?/g) || [];
  let cmd = 'M', nums = [], open = false;
  const flush = () => {
    const n = nums.map((v, i) => v * k + (i % 2 ? dy : dx));
    if (cmd === 'M' && n.length >= 2) { if (open) path.close(); path.moveTo(n[0], n[1]); open = true; }
    else if (cmd === 'L' && n.length >= 2) path.lineTo(n[0], n[1]);
    else if (cmd === 'C' && n.length >= 6) path.curveTo(n[0], n[1], n[2], n[3], n[4], n[5]);
    nums = [];
  };
  for (const t of tok) {
    if (/[MLC]/.test(t)) { if (nums.length) flush(); cmd = t; continue; }
    nums.push(+t);
    if ((cmd === 'C' && nums.length === 6) || (cmd !== 'C' && nums.length === 2)) { flush(); if (cmd === 'M') cmd = 'L'; }
  }
  if (open) path.close();
  return path;
}
/** chars: MathJax variant chars {cp: [h, d, w, {p}]} -> an opentype font of the signs (null: none found).
 *  sup: how high a superscript stands (em) – the degree sign is drawn as the formulas write it, ^{\circ}: a small ring
 *  (the ∘ at superscript size) at the height of an exponent, with a little room after it. */
function makeFont(chars, fallback, k, sup = 0.36, shapes = {}) {
  const glyphs = [new Glyph({ name: '.notdef', unicode: 0, advanceWidth: 500, path: new Path() })];
  for (const cp of CPS) {
    // degree and primes as the formulas write them (x^{\circ}, x', x''): the glyph at superscript size, at the height
    // of an exponent, with the little room TeX leaves after a superscript
    const sh = shapes[cp];
    if (sh && sh.p) {                // exactly as the formulas draw it after a digit (read from MathJax's own drawing)
      glyphs.push(new Glyph({ name: 'sup' + cp.toString(16), unicode: cp, advanceWidth: Math.round(sh.adv * k), path: glyphPath(sh.p, sh.s * k, sh.dy * k, sh.dx * k) }));
      continue;
    }
    const SUP = { 0xB0: 0x2218, 0x2032: 0x2032, 0x2033: 0x2033, 0x2034: 0x2034 };
    if (SUP[cp]) {
      const src = SUP[cp], c = (chars[src] && chars[src][3] && chars[src][3].p) ? chars[src] : fallback[src];
      if (c && c[3] && c[3].p) {
        const s = 0.707 * k;
        glyphs.push(new Glyph({ name: 'sup' + cp.toString(16), unicode: cp, advanceWidth: Math.round((c[2] * 0.707 + 0.05) * 1000 * k), path: glyphPath(c[3].p, s, sup * 1000 * k) }));
        continue;
      }
    }
    const d = (chars[cp] && chars[cp][3] && chars[cp][3].p) ? chars[cp] : fallback[cp];
    if (!d || !d[3] || !d[3].p) continue;
    glyphs.push(new Glyph({ name: 'u' + cp.toString(16), unicode: cp, advanceWidth: Math.round(d[2] * 1000 * k), path: glyphPath(d[3].p, k) }));
  }
  if (glyphs.length < 2) return null;
  // small line metrics: the signs never make a line taller than the text font does
  const f = new Font({ familyName: NAME, styleName: 'Regular', unitsPerEm: 1000, ascender: 700, descender: -200, glyphs });
  f._byCp = new Map(glyphs.slice(1).map(g => [g.unicode, g]));     // (charToGlyph of a font made in memory is not reliable)
  return f;
}

/* Spaces typed next to a sign get the width TeX gives it in a formula (the text font's own space is 0.24–0.33 em,
   depending on the font): 5/18 em beside a relation (=, <, ≤…), 4/18 em beside an operation (+, −, ×…), 3/18 em
   after a function name (log x, sin x). Each width is a font with a single space glyph of exactly that width. */
export const SPACE_KINDS = { rel: 5 / 18, bin: 4 / 18, op: 3 / 18 };
const spaceFaces = [];
function makeSpaceFonts(k) {
  for (const ff of spaceFaces) document.fonts.delete(ff);
  spaceFaces.length = 0;
  for (const [kind, em] of Object.entries(SPACE_KINDS)) {
    const w = Math.round(em * 1000 * k);
    const f = new Font({ familyName: 'Doksi Space ' + kind, styleName: 'Regular', unitsPerEm: 1000, ascender: 700, descender: -200,
      glyphs: [new Glyph({ name: '.notdef', unicode: 0, advanceWidth: w, path: new Path() }), new Glyph({ name: 'space', unicode: 32, advanceWidth: w, path: new Path() }), new Glyph({ name: 'nbsp', unicode: 0xa0, advanceWidth: w, path: new Path() })] });
    try { const ff = new FontFace('Doksi Space ' + kind, f.toArrayBuffer()); document.fonts.add(ff); ff.load().catch(() => null); spaceFaces.push(ff); } catch (e) { /* the text font's space stays */ }
  }
}

let fonts = null;              // {normal, bold}: opentype fonts (also used by the PDF export)
let faces = [];                // FontFace objects in document.fonts
let families = new Map();      // CSS family names the signs are added to -> has a math version
let madeFor = '';
/** The opentype glyph of a sign for a text style ('normal', 'bold', 'italic', 'bolditalic'), or null. */
export const symbolGlyph = (st, cp) => { const f = fonts ? (/bold/.test(st) ? fonts.bold : fonts.normal) : null; return f ? f._byCp.get(cp) || fonts.normal._byCp.get(cp) || null : null; };

function addFaces(fam) {
  if (!fonts) return;
  const range = families.get(fam) === false ? RANGE_CORE : RANGE;
  const bufN = fonts.normal._buf, bufB = fonts.bold._buf;
  for (const [buf, weight] of [[bufN, '400'], [bufB, '700']]) for (const style of ['normal', 'italic']) {
    try { const ff = new FontFace(fam, buf, { weight, style, unicodeRange: range }); document.fonts.add(ff); faces.push(ff); } catch (e) { /* this family keeps its own signs */ }
  }
}
/** The signs are added to this text family too (call after the family's own faces were added). */
export function symbolsForFamily(fam, mathFamily = true) {
  if (families.has(fam)) return;
  families.set(fam, mathFamily);
  addFaces(fam);
}
/**
 * Make the signs from a math font. glyphs: {normal, bold} MathJax chars; k: the size of the formulas' glyphs to the text
 * (formulas are drawn to the text's x-height: e.g. 0.97 of the font size for Bonum). Every family named so far gets them.
 */
export function setSymbolGlyphs(key, glyphs, k = 1) {
  const sig = key + '|' + k.toFixed(3);
  if (sig === madeFor && fonts) return false;
  const n = makeFont(glyphs.normal, glyphs.normal, k, glyphs.sup, glyphs.shapes || {}), b = makeFont(glyphs.bold, glyphs.normal, k, glyphs.sup, glyphs.shapes || {});
  if (!n) return false;
  n._buf = n.toArrayBuffer(); const bb = b || n; if (b) bb._buf = b.toArrayBuffer();
  for (const ff of faces) document.fonts.delete(ff);
  faces = [];
  fonts = { normal: n, bold: bb };
  madeFor = sig;
  makeSpaceFonts(k);
  for (const fam of families.keys()) addFaces(fam);
  return true;
}
