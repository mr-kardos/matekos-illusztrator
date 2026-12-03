// Text side of the look (from Matekos Doksi src/fontsets.js, made standalone):
//  - Greek letters typed in Bonum text come from STIX Two, always upright (also in italic text);
//  - in italic text of any other family, Greek comes from that family's upright faces;
//  - the mathematical signs of the formulas are added to every text family (src/symbols.js), but fonts without a
//    math version keep their own ° ′ ″ % and brackets.
// urlOf(family, style) must return the URL of a font file: style 'r' | 'b' | 'i' | 'bi'.
import { symbolsForFamily } from './symbols.js';

/** Text families that have a math version (MathJax 4 math font of the same design). Others: Lato, Roboto… */
export const MATH_FAMILIES = ['bonum', 'pagella', 'termes', 'schola', 'lmodern', 'newcm', 'stix2', 'fira', 'dejavu'];
export const isMathFamily = fam => !fam || MATH_FAMILIES.includes(fam);
export const GREEK_RANGE = 'U+0370-03FF, U+1F00-1FFF';
export const isGreek = cp => (cp >= 0x370 && cp <= 0x3ff) || (cp >= 0x1f00 && cp <= 0x1fff);
const STYLES = [['r', '400', 'normal'], ['b', '700', 'normal'], ['i', '400', 'italic'], ['bi', '700', 'italic']];

/**
 * Register a text family (its own four faces, then the Greek and sign overrides – order matters: for overlapping
 * unicode ranges the face added last wins). cssName: the CSS font-family name used in the app.
 */
export function registerTextFamily(fam, cssName, urlOf) {
  for (const [st, weight, style] of STYLES) {
    const url = urlOf(fam, st); if (!url) continue;
    try { document.fonts.add(new FontFace(cssName, `url(${url})`, { weight, style })); } catch (e) { /* skipped */ }
  }
  if (fam === 'bonum') {
    // Bonum's own α is nearly the same shape as its a: Greek from STIX Two, upright in every style
    for (const [st, weight, style] of STYLES) {
      const url = urlOf('stix2', st.replace('i', '') || 'r'); if (!url) continue;
      try { document.fonts.add(new FontFace(cssName, `url(${url})`, { weight, style, unicodeRange: GREEK_RANGE })); } catch (e) { /* skipped */ }
    }
  } else {
    // upright Greek in italic text too
    for (const [st, weight] of [['r', '400'], ['b', '700']]) {
      const url = urlOf(fam, st); if (!url) continue;
      try { document.fonts.add(new FontFace(cssName, `url(${url})`, { weight, style: 'italic', unicodeRange: GREEK_RANGE })); } catch (e) { /* skipped */ }
    }
  }
  symbolsForFamily(cssName, isMathFamily(fam));
}
