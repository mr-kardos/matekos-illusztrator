# Setup

About 15 minutes, once per computer. Works on Windows and macOS.

## 1. Install Python

Download Python 3.11 or newer from https://www.python.org/downloads/ and install it.
**Windows:** on the first installer screen tick **"Add python.exe to PATH"**.

## 2. Install the packages

Unzip `math_illustrator.zip`, then open a terminal *in that folder*:

- **Windows:** open the folder in File Explorer, click the address bar, type `cmd`, press Enter.
- **macOS:** right-click the folder in Finder → *New Terminal at Folder*.

Then run:

    pip install -r requirements.txt

This installs exact, tested versions where it matters (matplotlib), so figures look the same
on every computer. Run it again whenever you receive an updated `requirements.txt`.

(On macOS use `pip3` and `python3` in place of `pip` and `python` in all commands.)

## 3. Check that everything works (no API key needed)

    python tests/test_pipeline_offline.py
    python illustrate.py examples/*.json --out out

The first should end with `ALL PASSED`, the second should list 35 lines starting with
`[OK  ]`, and the `out` folder should contain the 35 approved figures.

## 4. Create an API key

1. Go to https://platform.claude.com, sign in or create an account.
2. *Billing*: add a few dollars of credit ($5 is enough for about a hundred tasks).
3. *Limits*: set a monthly spending limit, so nothing unexpected can happen.
4. *API keys* → *Create key*. Copy it (it starts with `sk-ant-`); it is shown only once.

Store it as an environment variable, never inside the code:

- **Windows** (in `cmd`): `setx ANTHROPIC_API_KEY "sk-ant-..."` then close and reopen the terminal.
- **macOS:** `echo 'export ANTHROPIC_API_KEY="sk-ant-..."' >> ~/.zshrc` then close and reopen the terminal.

## 5. First real run

One task from the test set:

    python pipeline.py tasks/06_hurnegyszog.txt

A task of your own: save its text in a `.txt` file (UTF-8, as Notepad saves by default), then

    python pipeline.py my_task.txt

With your own solution, so that the figure uses your notation and your method:

    python pipeline.py my_task.txt --solution my_solution.txt

(For task files, a `my_task.solution.txt` next to `my_task.txt` is picked up automatically.)

or type it directly:

    python pipeline.py --text "Az ABCD húrnégyszögben AB = 20, BC = 18, ..."

All 37 test tasks in one go (compare the results with the `out` folder from step 3):

    python pipeline.py tasks/*.txt --out results

## What you get

In the `results` folder, for each task:

| File | Content |
|---|---|
| `name.png`, `name.svg` | the verified figure (SVG scales without loss, good for print) |
| `name.spec.json` | the spec Claude wrote, including its worked solution |
| `name.report.json` | the verification: constraints, checks, warnings |
| `name.run.json` | attempts, token usage and cost |
| `attempts/` | every intermediate response, useful when something goes wrong |

If no attempt passes the checks, no figure is produced and the summary says the task needs
a human look. A wrong figure is never delivered as a correct one.

If the task text refers to things it never defines, its data contradict each other, or it
is not a 2D figure task at all, no figure is made either; the summary says what is missing
(test task 37 is such a case on purpose). A text that only describes something without
asking a question is still illustrated.

## Web interface

Instead of the command line, the same pipeline can be used in the browser.

**Windows:** double-click **`start_app.bat`** in the folder.
**macOS / any system:** in a terminal in this folder run `python start_app.py` (`python3` on macOS).

A window opens, starts the page and then opens it in your browser (http://localhost:8501).
**Keep that window open** while you use the page; closing it stops the page.

Paste the task text (and, if you like, your own solution in the box beside it: the figure
then uses your notation and follows your method), click **Ábra készítése**, and after about half a minute to two minutes the
figure appears with PNG and SVG download buttons, the worked solution, and (folded) the checks
and the cost. Every figure is stored under `results/web/` and listed in the sidebar, so earlier
figures can be opened and downloaded again.

If the page cannot be reached:
- look at the launcher window: it prints the exact address ("The page is running at ...");
  if 8501 was busy it uses 8502, 8503, ...;
- if the window shows an error about missing packages: `python -m pip install -r requirements.txt`;
- allow Python if the Windows firewall asks;
- use `http://`, not `https://`.

**Tabs:** the switch at the top chooses the field: **Síkgeometria** (plane and coordinate
geometry, vectors, transformations), **Függvények** (graphs, zeros, extrema, areas, parameter
families), **Halmazok** (Venn diagrams), **Gráfok** (graph theory) and **Térgeometria** (solids in
the textbook's frontális axonometria, hidden edges dashed: prisms, pyramids, frustums, cylinders,
cones, spheres and plane sections). Each tab sends
the model only its own rules and examples, so its requests are smaller and cheaper. If a task is
in the wrong tab, the page says which tab it belongs to and offers to run it there with one click.
Modifications use the tab's rules too. On the command line:
`python pipeline.py tasks/14_fuggveny_parabola.txt --mode functions`, `--mode 3d` for solids.

**Számegyenes (its own tab, right after Függvények):** every figure in this tab is a number line with
the intervals and single points of the solution, whatever the task's wording; the program rejects a
function graph here. Each row (an interval, several intervals of one result, or single points) sits on
its own level above the axis, the final solution on top in red (earlier steps green, then blue); a
filled dot where the end belongs, a hollow circle where it does not, no dot at an infinite end. Every row
has a label in line with it saying what it is (a condition such as x > 0), the final solution's row is
labelled M; the program enforces both. The ends' numbers and thin dashed lines are drawn automatically.

**Függvények:** tasks are drawn as graphs (graph and intervals together when asked for). With sin, cos,
tan or cot the x axis is in units of π automatically (π/2, π, 3π/2...). The axes' numbers and ticks are
always black. Vertical and horizontal helper lines (asymptotes, boundaries) are thin and dashed.
Functions of two variables (surfaces) are never drawn.

**Figure size (style.json → canvas):** the figures are drawn for a 6 cm wide print (at most 5.5 cm
tall) at 600 dpi, with 5% padding; all line widths, text sizes, dots and arrows in `style.json` are
relative to that width. Where labels do not fit, the canvas is enlarged up to 1.5x (`scale_steps`),
so lines and text stay large; in the densest figures a label may then touch a line.

**Kézi szerkesztés (free):** the button under the latest figure opens everything the figure consists
of, hidden parts included, in three tables, each offering only its own options:
- **Pontok** (points, a solid's vertices): Megjelenés pöttyel / pötty nélkül. To hide a point
  completely: no dot, and clear its label.
- **Vonalak** (segments, lines, polygon sides, solid edges, circles, graphs, angle marks): Megjelenés
  normál / szaggatott / vékony / rejtett, for a solid's edges also takarás szerint (dashed when hidden
  behind the solid); Felirat helye (straight lines): auto or másik oldal.
- **Területek** (shapes to fill, circles' discs): Megjelenés kitöltéssel / kitöltés nélkül. To hide
  an area completely: no fill, clear its name, and hide its sides among the Vonalak.
Hidden elements are listed as they look (no dot or fill, no label); choosing a dot or fill or typing a
label shows them again.
Function figures also get **Határvonalak** (the dashed lines at the ends of a domain: látható /
rejtett, colour) and **Tengelypontok** (the numbered marks on the axes: the tick shown or hidden and
its colour, the number's text and colour; an empty text hides the number). Set figures get one table,
**Halmazábra**: the sets' and the universe's names, the unknowns (x, y...) and the shading's colour.
Every table also has Szín (the dot's, line's or fill's colour, grey for fills), Felirat (the label:
Greek letters typed directly, words with spaces shown as upright text) and Felirat színe (the label's
own colour). What the tables show is what you get. A black-and-white figure appears as it is seen.
Below the tables: the background selector and "Csere (free)", which redraws the figure from its saved
description: no model call, no credits; the result is a new version, the previous one is kept.
Positions never move. Larger changes: Módosítás kérése.

**Scoring and the benchmark:** under the first version of every figure there is a short scoring
panel: five criteria (all needed elements present, nothing superfluous, colouring, label placement,
angle arcs and marks), each Rossz / Elfogadható / Jó (0–2 points), plus a comment. The **Benchmark**
button in the sidebar opens three tabs:
- **Futtatás**: makes a figure for every task in `benchmark/tasks.json` (with the estimated cost);
  started again with the same name it skips the tasks already done.
- **Értékelés**: a run's figures with their scoring panels, the approved reference figure where one
  exists, and optionally a second run's figure for the same task, side by side.
- **Összesítés**: per run, the average of every criterion and the total percentage. A change to the
  rules, examples or renderer helps if the next run's total is higher.

Put real tasks in `benchmark/tasks.json` (not the prompt examples, so it measures how the
illustrator handles new tasks); each task can have a `note` saying what the ideal figure must contain.

For renderer changes there is also `python tools/visual_regression.py`: it compares every example
figure with its reference image in `tests/reference/` and writes a side-by-side image of each figure
that changed to `out_regression/` (`--update` accepts the current figures).

**Instructions for the figure** go into the task box on lines starting with `Utasítás:`, e.g.
`Utasítás: ne használj kitöltést`, `Utasítás: ne mutasd a megoldást` (only the given data,
no hints or answers), `Utasítás: koordináta-geometriával oldd meg`, `Utasítás: a keresett
szakasz legyen kék`. They override the usual conventions, but the mathematics is still checked.

**Modifying a finished figure:** under each figure there is a **Módosítás kérése** box, e.g.
"az AB szakasz legyen kék", "a C-nél lévő szög neve legyen γ", "ne legyen kitöltés". The model
only edits the existing figure (small prompt, short answer, low effort), so a modification costs
about 1–3 cents instead of a new figure's 5–10. The result is checked like any figure; if the
change cannot be made correctly, the previous figure stays. Every change is a new version;
earlier versions are kept in the figure's folder under `versions/`, and the list of changes is
shown under **Módosítások**.

The top right of the page shows the **estimated remaining credit**, updated after each figure.
Anthropic offers no API for the balance itself, so it is the starting credit set under
`credit` in `config.json` minus the costs since that date. By default the costs come from the
illustrator's own run logs (only this program's usage, at list prices). If an Admin API key is
set as `ANTHROPIC_ADMIN_KEY` (Console → Settings → Admin keys; only organization admins can
create one), the page uses the organization's billed costs instead, which also include any
other usage. An Admin key can manage the organization, so keep it only on the computer or
server that runs the page. After buying credits, update `credit` (the balance shown in the
Console's Billing page, and today's date).

To try the page without using the API (no cost), start it with a stored spec as a stand-in:

    set MATH_ILLUSTRATOR_FAKE_SPEC=examples/31_routh_haromszog.json      (Windows cmd)
    python start_app.py

(macOS: `MATH_ILLUSTRATOR_FAKE_SPEC=examples/31_routh_haromszog.json python3 start_app.py`)

For hosting the page for colleagues later, `APP_PASSWORD` (environment variable or Streamlit
secret) makes the page ask for a password, and the API key can come from the host's secrets.

## Settings (config.json)

- `model`: `claude-sonnet-5-5` by default (Claude Sonnet 5.5; modifications use the same model unless `edit_model` is set).
- `effort_first_attempt` / `effort_retries`: how hard the model thinks. Retries automatically use
  more effort. Raise the first one to `high` if first attempts fail often.
- `max_attempts`: 3 by default.
- `cache_ttl`: `5m` (default) keeps each tab's fixed prompt cached for 5 minutes after its last
  use (writing costs 1.25x the input price, reading 0.1x); `1h` caches for an hour at 2x the input
  price to write, which pays off only when a tab is used at least twice within an hour.
- `examples_geometry`, `examples_functions`, `examples_sets`, `examples_graphs`, `examples_3d`:
  the approved examples each tab shows the model.
- `api_retry_waits_s`: on a temporary API problem (overload, rate limit, network), the pipeline
  waits 10, 30, 60 and 120 seconds and retries before giving up on that task; the other tasks
  of a batch still run. `fallback_models` optionally lists models to try next.
- `examples`: which approved specs are shown to the model: 15 of the 30 in `examples/`, covering
  every field and rule. Add a spec here when the model gets a kind of task wrong.

## Troubleshooting

- `ANTHROPIC_API_KEY is not set`: step 4 again, and reopen the terminal afterwards.
- `pip` or `python` not found: Python is not on the PATH; reinstall with the PATH box ticked.
- Authentication or billing errors from the API: check the key and the credit in the Console.
