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
2. With `PROXY_URL` still empty in src/main.js, paste your own `sk-ant-…` key.
3. Proxy: proxy/README.md, then put its URL into `PROXY_URL` and release.

Without spending money: set `MATH_ILLUSTRATOR_FAKE_SPEC` to an approved spec (e.g.
`engine/mi_engine/core/examples/06_hurnegyszog.json`) before `npm run tauri dev`; the engine then replays
it instead of calling Claude (`MATH_ILLUSTRATOR_FAKE_EDIT` for modifications). Such figures get a
`demo.txt` and are not counted in the costs. `ANTHROPIC_API_KEY` in the environment is a fallback key
for development (keys.rs).

## Architecture

```
src/ (vanilla JS + Vite)        the window
  main.js       APP CONFIG at the top (PROXY_URL, INVITE_PREFIX); setup wizard → sign-up / key → app:
                header band (credits), category pills, task box, figure thread (download, full screen,
                Kézi szerkesztés tables, Módosítás kérése, scoring), sidebar history, Könyvtár, Benchmark
  text.js       tasks/solutions with KaTeX formulas;  icons.js  inline icons;  updates.js  update notice
src-tauri/src/  (from the starter, renamed)
  setup.rs  first run: uv → Python 3.12 venv → `pip install engine/` → `python -m mi_engine.selftest`
  agent.rs  spawns `python -m mi_engine.bridge`, relays JSON lines (stdin ↔ `agent-event`)
  keys.rs   own API key or invite code in the OS keychain;  paths.rs  env dir, Documents dir
engine/ (pip-installed into the private venv)
  mi_engine/bridge.py    JSON-lines protocol with request ids (documented at the top)
  mi_engine/library.py   the figures on this computer: make, modify, manual edit, score, benchmark, export
  mi_engine/prompts.py   writes every system prompt for the proxy's approval list
  mi_engine/selftest.py  run by the installer: imports everything and draws one example
  mi_engine/core/        THE FIGURE ENGINE, unchanged from the command-line project: pipeline_core,
                         llm_providers, engine, geometry, constraints, render, solid, venn, editor, fields,
                         prompt_text, expr; config.json, style.json, SCHEMA*.md, prompt*.md, *_schema.json,
                         examples/, examples3d/, fonts/, benchmark/tasks.json, example_output/*.png
                         Modules import each other by bare name; mi_engine/__init__ puts core/ on sys.path.
dev/            not shipped: tests/, tools/, tasks/, tasks3d/, example_output (SVG + reports)
proxy/          Cloudflare Worker + D1 (from the starter), APP CONFIG at the top of src/index.js
```

Figures live in `Documents/Matekos Illusztrátor/abrak/<folder>/` (task.txt, mode.txt, abra.png/svg/
spec/report/run.json, edits.json, versions/v<k>/, score.json, bench.json, attempts/). The window only
sees them through the engine (images come as base64).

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
   `v<version>`). The repository must be **public** for the update notice and the downloads
   (it is private now: raw.githubusercontent.com then answers 404 and the app shows no notice).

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
- An installed build and a dev build share one WebView2 profile: close the installed app first.
- With `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS="--remote-debugging-port=9222 --remote-allow-origins=*"`
  the dev window can be inspected over CDP.
- stdout of the bridge carries only the protocol: bridge.py moves `sys.stdout` to stderr, so stray
  prints of the drawing code cannot break it.
- To make a dev app reinstall the engine, change `app_version` in `%LOCALAPPDATA%\MatekosIllusztrator\env.json`.

## Product decisions

- Light UI in the earlier web page's style: house red `#DA291C`, grey sidebar, pill selectors,
  red-bordered task cards. Hungarian texts, decimal comma.
- The way of working is the web page's: category → task (+ own solution, `Utasítás:` lines) → Generál! →
  the figure thread; modifications cost little, Kézi szerkesztés is free; every change is a new version.
- The header shows the remaining daily budget (invite code, from the proxy's /v1/me) or this month's
  cost on this computer (own key).
- The Benchmark page is hidden by default: Beállítások → „Benchmark oldal megjelenítése”.
- A stopped job (Leállítás) restarts the engine; the half-made figure stays in the history as
  „nem készült ábra” and can be deleted.
