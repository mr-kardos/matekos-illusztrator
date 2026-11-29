# Setup and use

## Installing the app

Download the installer from the repository's **Releases** page:

- **Windows:** `..._x64-setup.exe`, double-click it. If "Windows protected your PC" appears:
  *More info* → *Run anyway* (the installer is not signed).
- **macOS:** open `..._universal.dmg` and drag the app into Applications. On first launch:
  *System Settings* → *Privacy & Security* → *Open Anyway*.

On first start the app downloads its own Python and the figure engine (a few minutes, once; nothing
else on the computer is changed). Then it asks either for your **name and the group code** (you get
your access to the shared account automatically) or, under „Van már meghívókódom vagy saját
API-kulcsom”, for an invite code or your **own Anthropic API key** (`sk-ant-…`, made on
console.anthropic.com → API keys; add some credit and set a monthly limit under Billing / Limits there).
The key or code is kept in the computer's password store (Windows Credential Manager, macOS Keychain).

After an update the app refreshes its engine by itself on the next start (a minute or two).
Beállítások → „Környezet újratelepítése” repairs a broken installation; your figures are kept.

## Using it

Choose the category at the top, paste the task text (and, if you like, your own solution under
„Adj hozzá saját megoldásmenetet itt!”: the figure then uses your notation and follows your method),
choose the background and colour mode, and click **Generál!**. After about half a minute to two
minutes the figure appears with its actions, the worked solution, and (folded) the checks.
Every figure is kept on the computer under `Documents/Matekos Illusztrátor/abrak/` and listed in the
sidebar under „Korábbi ábráim”; **Könyvtár** shows them all as a gallery.

**Categories:** **Síkgeometria** (plane and coordinate geometry, vectors, transformations),
**Térgeometria** (solids in the textbook's frontális axonometria, hidden edges dashed: prisms, pyramids,
frustums, cylinders, cones, spheres and plane sections), **Függvények** (graphs, zeros, extrema, areas,
parameter families), **Számegyenes**, **Gráfok** (graph theory) and **Halmazok** (Venn diagrams). Each
category sends the model only its own rules and examples, so its requests are smaller and cheaper. If
a task is in the wrong category, the app says which one it belongs to and offers to run it there with
one click.

**Számegyenes:** every figure in this category is a number line with the intervals and single points of
the solution, whatever the task's wording; the program rejects a function graph here. Each row (an
interval, several intervals of one result, or single points) sits on its own level above the axis, the
final solution on top in red (earlier steps green, then blue); a filled dot where the end belongs, a
hollow circle where it does not, no dot at an infinite end. Every row has a label in line with it saying
what it is (a condition such as x > 0), the final solution's row is labelled M; the program enforces both.

**Függvények:** tasks are drawn as graphs (graph and intervals together when asked for). With sin, cos,
tan or cot the x axis is in units of π automatically (π/2, π, 3π/2...). The axes' numbers and ticks are
always black. Vertical and horizontal helper lines (asymptotes, boundaries) are thin and dashed.
Functions of two variables (surfaces) are never drawn.

**Instructions for the figure** go into the task box on lines starting with `Utasítás:`, e.g.
`Utasítás: ne használj kitöltést`, `Utasítás: ne mutasd a megoldást` (only the given data, no hints or
answers), `Utasítás: koordináta-geometriával oldd meg`, `Utasítás: a keresett szakasz legyen kék`. They
override the usual conventions, but the mathematics is still checked.

**Under each figure:** **Letöltés** saves the PNG, **Teljes képernyő** shows the whole figure and saves
the SVG (lossless, for print). **Módosítás kérése**: e.g. "az AB szakasz legyen kék", "a C-nél lévő szög
neve legyen γ", "ne legyen kitöltés". The model only edits the existing figure (small prompt, short
answer, low effort), so a modification costs about 1–3 cents instead of a new figure's 5–10. The result
is checked like any figure; if the change cannot be made correctly, the previous figure stays. Every
change is a new version; earlier versions stay in the thread.

**Kézi szerkesztés (free):** everything the figure consists of, hidden parts included, in tables, each
offering only its own options:
- **Pontok** (points, a solid's vertices): Megjelenés pöttyel / pötty nélkül. To hide a point
  completely: no dot, and clear its label.
- **Vonalak** (segments, lines, polygon sides, solid edges, circles, graphs, angle marks): Megjelenés
  normál / szaggatott / vékony / rejtett, for a solid's edges also takarás szerint (dashed when hidden
  behind the solid); Felirat helye (straight lines): auto or másik oldal.
- **Területek** (shapes to fill, circles' discs): Megjelenés kitöltéssel / kitöltés nélkül.
- Function figures also get **Határvonalak** and **Tengelypontok**, set figures get **Halmazábra**.

Every table also has Szín, Felirat (Greek letters typed directly, words with spaces shown as upright
text) and Felirat színe. Below the tables: the background and **Csere (free)**, which redraws the figure
from its saved description: no model call, no credits; the result is a new version. Positions never
move. Larger changes: Módosítás kérése.

**When no figure is made**, the app says why (the task is not a figure task, its data contradict each
other, the service was busy, …). „Mi volt a hiba?” lists what each attempt got wrong, and
„Hibajelentés mentése” saves the whole run as a zip to send on. A wrong figure is never delivered as a
correct one.

**Credits (top right):** with a group code / invite code, what is left of your daily budget on the shared
account; with your own key, what the figures made on this computer cost this month (list prices; the
exact balance is on the Console's Billing page).

**Scoring and the benchmark:** under the first version of every figure there is a short scoring panel:
five criteria (all needed elements present, nothing superfluous, colouring, label placement, angle arcs
and marks), each Rossz / Elfogadható / Jó (0–2 points), plus a comment. Beállítások → „Benchmark oldal
megjelenítése” adds the **Benchmark** page to the sidebar:
- **Futtatás**: makes a figure for every task in `benchmark/tasks.json` (with the estimated cost);
  started again with the same name it skips the tasks already done.
- **Értékelés**: a run's figures with their scoring panels, the approved reference figure where one
  exists, and optionally a second run's figure for the same task, side by side; „Futtatás exportálása”
  saves a zip with every figure, spec, run log and score, plus scores.csv.
- **Összesítés**: per run, the average of every criterion and the total percentage. A change to the
  rules, examples or renderer helps if the next run's total is higher.

**Figure size (style.json → canvas):** drawn for a 6 cm wide print (at most 5.5 cm tall) at 600 dpi,
with 5% padding; all line widths, text sizes, dots and arrows are relative to that width. Where labels
do not fit, the canvas is enlarged up to 1.5x (`scale_steps`).

## Settings (engine/mi_engine/core/config.json)

- `model`: `claude-sonnet-5-5` by default; Beállítások → Modell switches to Opus for hard tasks
  (`prices_by_model` holds the prices of both). Modifications use the same model unless `edit_model` is set.
- `effort_first_attempt` / `effort_retries`: how hard the model thinks. Retries use more effort.
- `max_attempts`: 3 by default.
- `cache_ttl`: `5m` (default) or `1h`, how long each category's fixed prompt stays cached.
- `examples_geometry`, `examples_functions`, `examples_numberline`, `examples_sets`, `examples_graphs`,
  `examples_3d`: the approved examples each category shows the model.
- `api_retry_waits_s`: on a temporary API problem the pipeline waits 10, 30, 60 and 120 seconds and
  retries; `fallback_models` optionally lists models to try next.
- `figure_cost_usd`: the typical cost per figure stated in the credit popover.

A change to the prompts, the examples or their lists changes the system prompts: with the shared-key
proxy, approve them again (`cd proxy && node admin.mjs allow-prompts`) before peers get the update.

## Developing

Needs Node.js 22, Rust (stable) and, for the tests and tools, Python 3.12 with the engine's packages:

```powershell
npm install
```

```powershell
pip install -e engine
```

Run the app from the source (Vite on port 1441; the first run installs the private Python):

```powershell
npm run tauri dev
```

To try it without using the API (no cost), set a stored spec as a stand-in model first:

```powershell
$env:MATH_ILLUSTRATOR_FAKE_SPEC = "$PWD\engine\mi_engine\core\examples\31_routh_haromszog.json"; npm run tauri dev
```

Tests and tools (no API key needed):

```powershell
python dev/tests/test_pipeline_offline.py
```

```powershell
python dev/tools/visual_regression.py
```

The command-line pipeline still works (needs `ANTHROPIC_API_KEY` in the environment):

```powershell
python engine/mi_engine/core/pipeline.py dev/tasks/06_hurnegyszog.txt --mode geometry --out results
```

Installers are built on GitHub: `gh workflow run "Build installers"` (see CLAUDE.md, Release process).
