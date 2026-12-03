// The pure part of Matekos Doksi's src/symbolSpacing.js (its TipTap extension is not needed here): the spaces of a
// text next to a mathematical sign ("x = 2", "a + b", "log x") that get TeX's widths (classes msp-rel / msp-bin / msp-op).
const REL = '=<>≤≥≠≈≡∼≅∝∈∉⊂⊃⊆⊇→←↔⇒⇐⇔';
const BIN = '+−±∓×÷⋅·∘∪∩∖';
const FN = /(?<![\p{L}\d])(?:log|lg|ln|sin|cos|tg|ctg|tan|cot|exp|lim|max|min|arcsin|arccos|arctg|sgn)$/u;
const isSp = c => c === ' ' || c === ' ';
const kindOf = c => REL.includes(c) ? 'rel' : BIN.includes(c) ? 'bin' : null;
/** The spaces of a text that get a TeX width: [{at, kind}] (at: index in the text). */
export function mathSpaces(text) {
  const out = [];
  for (let i = 0; i < text.length; i++) {
    if (!isSp(text[i])) continue;
    const a = kindOf(text[i - 1] || ''), b = kindOf(text[i + 1] || '');
    if (a === 'rel' || b === 'rel') out.push({ at: i, kind: 'rel' });
    else if (a || b) out.push({ at: i, kind: 'bin' });
    else if (FN.test(text.slice(Math.max(0, i - 8), i)) && /[\p{L}\d(]/u.test(text[i + 1] || '')) out.push({ at: i, kind: 'op' });
  }
  return out;
}
