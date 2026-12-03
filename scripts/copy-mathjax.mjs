// Copies the parts of MathJax 4 and the math fonts the app needs into public/mathjax, so formulas are drawn
// offline (from the Matekos Doksi math kit; only Bonum and STIX Two: the Greek of the formulas comes from STIX Two).
import { cpSync, mkdirSync, rmSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('..', import.meta.url));
const nm = join(root, 'node_modules');
const out = join(root, 'public', 'mathjax');
if (existsSync(out)) rmSync(out, { recursive: true });
mkdirSync(out, { recursive: true });
for (const f of ['startup.js', 'core.js', 'loader.js', 'input', 'output', 'adaptors', 'LICENSE']) {
  cpSync(join(nm, 'mathjax', f), join(out, f), { recursive: true });
}
for (const name of ['bonum', 'stix2']) {
  const src = join(nm, '@mathjax', `mathjax-${name}-font`), dst = join(out, 'fonts', `mathjax-${name}-font`);
  mkdirSync(dst, { recursive: true });
  cpSync(join(src, 'svg.js'), join(dst, 'svg.js'));
  if (existsSync(join(src, 'svg'))) cpSync(join(src, 'svg'), join(dst, 'svg'), { recursive: true });
}
console.log('MathJax + Bonum and STIX Two math fonts copied to public/mathjax');
