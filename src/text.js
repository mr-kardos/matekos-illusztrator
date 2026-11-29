// Tasks and solutions as the earlier web version showed them: formulas ($…$, $$…$$, \(…\), \[…\])
// typeset with KaTeX, **bold** and *italic*, line breaks kept. Everything else is plain text (escaped).
import katex from 'katex';
import 'katex/dist/katex.min.css';

export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

function inline(text) {
  return esc(text)
    .replace(/\*\*([^*\n]+)\*\*/g, '<b>$1</b>')
    .replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, '$1<i>$2</i>')
    .replace(/\n/g, '<br>');
}

function tex(src, display) {
  try {
    return katex.renderToString(src, { displayMode: display, throwOnError: false, strict: 'ignore', output: 'html' });
  } catch (e) {
    return esc(display ? `$$${src}$$` : `$${src}$`);
  }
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
  return out;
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
