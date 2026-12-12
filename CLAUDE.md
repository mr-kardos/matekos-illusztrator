# CLAUDE.md – Matekos Illusztrátor (desktop app)

Context for Claude Code (and Krisz). Matekos Illusztrátor turns the text of a math task into a
mathematically verified figure in the house style. It used to be a Streamlit web page; it is now a
desktop app (Windows + macOS, Tauri 2.11, vanilla JS + Vite) built on the **tauri-claude-starter**
(from Manim AI): the app installs its own private Python on first run, runs the Python engine as a child
process, and the engine calls Claude, either with the user's own key or through Krisz's Cloudflare
Worker proxy (invite codes, `mi_…`). UI language: Hungarian. Nothing of Streamlit is left.

## Quick start

1. `npm install`, then `npm run tauri dev` (Vite on port 1441). The first run installs Python and the
   engine into `%LOCALAPPDATA%\MatekosIllusztrator` (a few minutes), then asks for a key.
2. The app asks for a name and the group code (shared account through the proxy), or under „Van már
   meghívókódom…” an invite code or your own `sk-ant-…` key.
3. Proxy: its own Worker + D1 `matekos-illusztrator-proxy` (separate from Manim AI's, own Anthropic key)
   at https://matekos-illusztrator-proxy.manim-ai-krisz.workers.dev = `PROXY_URL` in src/main.js.
   Secrets: ANTHROPIC_KEY, NOTIFY_WEBHOOK (sign-up message, same bot as Manim AI). proxy/README.md.

Without spending money: set `MATH_ILLUSTRATOR_FAKE_SPEC` to an approved spec (e.g.
`engine/mi_engine/core/examples/06_hurnegyszog.json`) before `npm run tauri dev`; the engine then replays
it instead of calling Claude (`MATH_ILLUSTRATOR_FAKE_EDIT` for modifications). Such figures get a
`demo.txt` and are not counted in the costs. `ANTHROPIC_API_KEY` in the environment is a fallback key
in dev builds only (keys.rs); an installed app uses the keychain alone (many computers have that variable for
other tools, which kept a revoked user out of the sign-in window). At start-up a revoked / unknown invite code,
or an own key Anthropic refuses (engine `check_key`), opens the sign-in window; being offline does not.

## Architecture

```
src/ (vanilla JS + Vite)        the window
  main.js       APP CONFIG at the top (PROXY_URL, INVITE_PREFIX); setup wizard → sign-up / key → app:
                Manim AI's three columns: rail (figures: search, pin, duplicate, delete; Könyvtár and
                Beállítások, stacked, at the bottom) · stage (head: title or the figure's category badge,
                the red line drawing, credits (in the assistant's corner on a figure's page); the app opens on the start screen: category pills, task
                card, options, no assistant; or a figure: its task on top (two lines, expandable), the
                preview with the version chips and „Visszatérés ehhez”, the dock below: Kézi szerkesztő
                (with the pending bar „Mentés”), Export, Teljes képernyő, Továbbiak menu: Megoldás
                és ellenőrzés, Napló) · assistant (the figure's story; a message modifies it: adding things;
                colours and label places belong to the free editor, as its tip says). Sonnet only.
  style.css     Manim AI's design system (top, unchanged) + the illustrator's components (bottom)
  icons.js      Manim AI's stroke icons + the categories';  fonts/  Bonum (serif headings)
  text.js       tasks/solutions: `<span class="math" data-tex>` placeholders, drawn by mathkit/setup.js;  updates.js
  mathkit/      Matekos Doksi's math kit (its own modules, copied; additions marked „Matekos Illusztrátor”):
                math.js (MathJax 4, Bonum, upright STIX Greek, tg/ctg, decimal comma, growing brackets),
                symbols.js + textFonts.js (TeX Gyre Bonum text, signs from the math font), spaces.js (TeX widths
                of spaces next to signs), mathEditor.js (MathLive formula editor, opened from a label's or free
                text's pop-up: ∑ Képlet or Ctrl+M, wysiwyg.openFormula), setup.js (the wiring). MathJax is served
                from public/mathjax, copied by scripts/copy-mathjax.mjs on `npm run dev` / `build` (not committed).
                The figure's labels follow the same look in render.py (kit_tex, STIX Two Text for Greek).
  wysiwyg.js    Kézi szerkesztő on the figure: the engine's SVG + a click layer (hits), a pop-up with the
                engine's table definitions as options (the tables themselves are not shown), layer buttons,
                label place auto / egyéni, label dragging / arrow nudging; main.js keeps edits, moves, layer
                order, free texts, undo, `draft`; the editor tab holds Háttér, Új felirat, Rejtett elemek
design/         Manim AI's full style.css and index.html, as a component library (not loaded)
src-tauri/src/  (from the starter, renamed)
  setup.rs  first run: uv → Python 3.12 venv → `pip install engine/` → `python -m mi_engine.selftest`
  agent.rs  spawns `python -m mi_engine.bridge`, relays JSON lines (stdin ↔ `agent-event`)
  keys.rs   own API key or invite code in the OS keychain;  paths.rs  env dir, Documents dir
engine/ (pip-installed into the private venv)
  mi_engine/bridge.py    JSON-lines protocol with request ids (documented at the top)
  mi_engine/library.py   the figures on this computer: make, modify, manual edit, restore a version, export
  mi_engine/prompts.py   writes every system prompt for the proxy's approval list
  mi_engine/selftest.py  run by the installer: imports everything and draws one example
  mi_engine/core/        THE FIGURE ENGINE, unchanged from the command-line project: pipeline_core,
                         llm_providers, engine, geometry, constraints, render, solid, venn, editor, fields,
                         prompt_text, expr; config.json, style.json, SCHEMA*.md, prompt*.md, *_schema.json,
                         examples/, examples3d/, fonts/
                         Modules import each other by bare name; mi_engine/__init__ puts core/ on sys.path.
dev/            not shipped: tests/, tools/, tasks/, tasks3d/, example_output/, benchmark/tasks.json
proxy/          Cloudflare Worker + D1 (from the starter), APP CONFIG at the top of src/index.js
```

Figures live in `Documents/Matekos Illusztrátor/abrak/<folder>/` (task.txt, mode.txt, abra.png/svg/
spec/report/run.json, edits.json, edit<k>.run.json, versions/v<k>/, attempts/). The window only
sees them through the engine (images come as base64).

Kézi szerkesztő on the figure: render.py writes `<name>.hits.json` next to every SVG (what is where, by
element key: an object id, or the table row's own name for a part, e.g. `<poly>:side:AB`, `<circle>:disc`,
`axes:mark:x:2`, `<graph>:dline:3`, `<venn>:set:A`, `<solid>:vertex:A`, `<solid>:edge:AB` (solid.py tags its
projected parts with `_key`); labels with their SVG ids `lbl<n>_<part>`). Opening the editor freezes every label where it is
(`spec["layout"]`: canvas scale + label centres, editor-only, stripped before the model sees a spec), so
the live `draft` renders skip the label search (≈0.3 s instead of ≈5 s). A label with `$…$` is text with
formulas (render.tex). Layers: render.py notes which artists each element drew (`_own`); the layout's
`order` (element keys, bottom first) re-spaces their z values between 0.3 and 6.6, labels stay on top at 8.
No dock tab is open when a figure opens; a second click closes a tab. Labels the teacher moved are
`custom` in the layout (egyéni), the rest auto. Angle marks are their own row kind, szög. Új felirat (button in
the editor tab, or T): free texts in the layout's `texts` ([{id, text, at, color}], key `text:<id>`), plain text
with optional `$…$` formulas (render._text_part uses `	ext{}`). Angle marks: Ív (egyszeres / kétszeres; none
for a right angle's sign) and Méret (`radius_pt`, editor-only, in the schema): a red slider, or drag the selected arc
(the click map's `angles`: vertex, radius, arms). Segments and solid edges with equal-length ticks get Jelölés (nincs …
három vonás). A label selected alone shows its element's settings. Labels and free texts accept signs only between
`$…$` (wysiwyg.needsMath = editor.needs_math); a label that is a bare formula (F_1) is shown as `$F_1$` and stored
back without the dollars. Copying text with formulas (task, messages) gives their TeX between `$…$` (text.installTexCopy). A model modification drops the layout
(labels placed automatically again, default order) but keeps the free texts (library.run_edit redraws).

### Proxy contract (differences from the starter)

- The engine sends `thinking: {"type": "adaptive"}` with `output_config.effort` → index.js allows
  `thinking` (adaptive/disabled only).
- There is not one system prompt but 14: a figure prompt and a modification prompt per category, plus
  the all-in-one 2D pair of the command line. All are fixed per release. **After any change to
  prompt*.md, SCHEMA*.md, examples/, examples3d/, fields.py or config.json's example lists:**
  `cd proxy && node admin.mjs allow-prompts` (runs `python -m mi_engine.prompts`, needs any Python 3,
  stdlib only) **before** peers update. Keep the old hashes. Test 28 of the offline tests checks that the
  list covers every prompt the pipeline sends.
- max_tokens 32000 (config.json), models and prices = config.json `prices_by_model` = PRICES in index.js.

## Commands

- Offline tests (no API key): `python dev/tests/test_pipeline_offline.py` → `ALL PASSED`
  (needs the engine's packages in the Python you run it with: `pip install -e engine`).
- Render the approved examples: `python engine/mi_engine/core/illustrate.py engine/mi_engine/core/examples/*.json --out out`
- Command-line pipeline: `python engine/mi_engine/core/pipeline.py dev/tasks/06_hurnegyszog.txt --mode geometry`
- Visual regression after renderer changes: `python dev/tools/visual_regression.py` (`--update` accepts)
- Regenerate format schemas: `python dev/tools/make_schema.py`, `python dev/tools/make_schema3d.py`

## Release process

1. Bump the version in `package.json`, `src-tauri/Cargo.toml`, `src-tauri/tauri.conf.json`, the
   `matekos-illusztrator` entry in `src-tauri/Cargo.lock`, `engine/pyproject.toml` and `update.json`.
2. `npm run build` regenerates `engine/mi_engine/_version.py`.
3. Prompts changed? `cd proxy && node admin.mjs allow-prompts` first.
4. Push, then `gh workflow run "Build installers"` (Windows NSIS + macOS universal dmg, prerelease
   `v<version>`). The repository (mr-kardos/matekos-illusztrator) is public; the update notice reads update.json
   from its `main` branch.

## Hard-won lessons (from the starter, still true)

- **Windows stdin freeze:** every subprocess the engine starts gets `stdin=subprocess.DEVNULL`;
  Rust children get `Stdio::null()` except the engine's own stdin pipe.
- **Env dir ASCII without spaces** (`%LOCALAPPDATA%\MatekosIllusztrator`). The Documents folder may have
  accents; the engine handles Unicode paths.
- **Engine updates:** setup.rs installs with `--reinstall-package mi-engine`; a changed app version
  re-runs `packages` + `test` on next start.
- **Copy the engine out of the bundle before `pip install`** (setup.rs does).
- **Cargo:** keep the committed Cargo.lock and the `~` pins.
- **anthropic SDK 2.x sends the key as `Authorization: Bearer`**; the proxy accepts both.
- **Dev run on Rust 1.100:** tauri-build copies `uv.exe` and `engine/` into `src-tauri/target/debug/build/`
  instead of `target/debug/`. Copy both up one level (and again after engine changes), or the first-run
  install fails with „nem található a uv” / „A motor másolása nem sikerült”. Installers are fine.
- An installed build and a dev build share one WebView2 profile: close the installed app first, or give
  the dev run its own profile with `WEBVIEW2_USER_DATA_FOLDER=<some folder>` (then the debug port works too).
- They also share the Python env and the keychain. A dev run whose version differs from env.json's reinstalls
  the engine under a running installed app, whose engine then keeps stopping („többször leállt”). Close the
  installed app first, or set env.json's `app_version` to the dev version for the run (no reinstall).
- Proxy without spending money: `cd proxy`, `npm run db:init:local`, `node admin.mjs allow-prompts --local`,
  `node admin.mjs add "Teszt Elek" --local`, `.dev.vars` with `ANTHROPIC_KEY=sk-ant-fake…` and
  `UPSTREAM=http://127.0.0.1:9000` (a stand-in server streaming Anthropic SSE), `npx wrangler dev`, then
  run the engine with `ANTHROPIC_API_KEY=<the mi_ code>` and `ANTHROPIC_BASE_URL=http://127.0.0.1:8787`.
- With `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS="--remote-debugging-port=9222 --remote-allow-origins=*"`
  the dev window can be inspected over CDP.
- stdout of the bridge carries only the protocol: bridge.py moves `sys.stdout` to stderr, so stray
  prints of the drawing code cannot break it.
- To make a dev app reinstall the engine, change `app_version` in `%LOCALAPPDATA%\MatekosIllusztrator\env.json`.

## Product decisions

- The look of Manim AI (one family of apps): dark studio theme, coral accent `#ff7a6e`, Bonum serif
  headings; the layout is Manim AI's: rail · stage (start screen, or preview + dock) · assistant. The
  stage keeps the earlier web page's elements in that look: credits in the head, category pill bar, task
  card with an accent left border and the line drawing, background / colour pills, Generál!, figures on
  white paper. Hungarian texts, decimal comma.
- The way of working is the web page's: category → task (+ own solution, `Utasítás:` lines) → Generál! →
  the figure; modifications (in the assistant) cost little, Kézi szerkesztés is free; every change is a
  new version (chips under the preview); an earlier version can be made current again (as a new one).
- The header (in the assistant's corner on a figure's page) shows the remaining daily budget (invite code,
  from the proxy's /v1/me) or this month's cost on this computer (own key). Every cost is shown in
  credits: 100 kredit = $1 at list price (CREDITS_PER_USD in main.js; the proxy's quota messages too).
- App icon: src-tauri/icons/app-icon.png is the source; `npx tauri icon src-tauri/icons/app-icon.png -o
  src-tauri/icons` regenerates the sizes (delete the android/ and ios/ folders it adds).
- No scoring and no Benchmark page in the app (they were for developing the illustrator, with the shared
  online store). The benchmark tasks are kept in dev/benchmark/tasks.json for a future dev tool.
- A stopped job (Leállítás) restarts the engine; the half-made figure stays in the history as
  „nem készült ábra” and can be deleted.
