# Math illustrator

Turns the text of a 2D math task (plane geometry, triangles and polygons, circles,
transformations, coordinate geometry, vectors, function graphs, graph theory, set theory) into an illustration
that is mathematically verified and styled identically every time.

```
task text ─► Claude: solution + spec ─► geometry + solver ─► validator ─► renderer ─► PNG + SVG
                    ▲                                            │
                    └──────────── report (errors, warnings) ◄────┘   up to 3 attempts
```

Claude solves the task first (or follows the teacher's own solution, if one is given:
its notation and its method), then describes the figure as a spec. The program builds the
geometry exactly, checks every given value and every answer of the solution against the
built figure, and renders it with the house style. A figure that fails the checks is never
delivered.

Setup and usage: see **SETUP.md** (command line and web interface).

## Files

- `app.py`: web interface: paste a task (with optional instructions and your own solution), get the
  figure, ask for modifications, downloads and history. Start it with
  `start_app.bat` (Windows, double-click) or `python start_app.py`.
- `pipeline.py`: command line, task text in, verified figure out.
- `pipeline_core.py`: the reusable core (`illustrate_task()`), also for a future web app.
- `benchmark/tasks.json`: the benchmark tasks (scored on the Benchmark page).
- `tools/upload_local.py`: uploads figures made on this computer to the shared Supabase store.
- `tools/visual_regression.py`, `tests/reference/`: which example figures a renderer change affected.
- `editor.py`: the free manual editor (the elements table and applying its edits to the spec).
- `store.py`: where figures are kept: local files, or Supabase (index table + private bucket) online.
- `DEPLOY.md`, `supabase_setup.sql`, `.streamlit/secrets.toml.example`: putting the app online.
- `billing.py`: estimated remaining credit for the web page (starting credit minus costs).
- `llm_providers.py`: the model connection (Claude), with waiting and retrying on temporary API errors.
- `prompt_edit.md`: the short instructions for modifying a finished figure (cheap edit step).
- `prompt_instructions.md`: the instructions Claude receives, together with `SCHEMA.md`
  and 15 approved examples (`config.json` lists which; all 30 stay as the regression set).
- `SCHEMA.md`: the spec format and all notation, colour and hint rules.
- `spec_schema.json`: formal format check of Claude's output.
- `config.json`: model, effort, attempts, examples, prices.
- `style.json`: every visual rule (the Matekos graphics guide plus your changes).
- `engine.py`, `geometry.py`, `constraints.py`, `render.py`: build, verify, draw.
- `illustrate.py`: renders hand-written specs, without Claude.
- `solid.py`: 3D: polyhedra, round solids, plane sections; frontális axonometria (round solids alone: the
  textbook view with upright ellipses); hidden edges; checks in space; drawn by the 2D renderer.
- `tools/make_schema3d.py`: regenerates `spec3d_schema.json`.
- `SCHEMA3D.md`, `prompt3d_instructions.md`, `spec3d_schema.json`, `examples3d/`, `tasks3d/`: the 3D side.
- `fields.py`: the tabs; which parts of SCHEMA.md and which examples each tab's prompt contains.
- `venn.py`: set theory: Venn diagram layout, exact regions, set expressions, counts.
- `expr.py`: safe evaluation of function formulas (no code can be smuggled in).
- `examples/`: 35 approved specs; `tasks/`: 37 task texts (the examples, one extra figure task and one deliberately mixed-up text), for testing the pipeline.
- `tools/make_schema.py`: regenerates `spec_schema.json` after adding new object types.
- `tests/test_pipeline_offline.py`: tests the whole loop without an API key.
- `fonts/`: TeX Gyre Bonum, the free Bookman clone.

## Graphics guide coverage

Implemented: canvas and padding (rules 1-7); line weights, caps, joins and dashes
(8-16; dashes always black and longer than the guide's 5/3 px); highlights (17-22;
endpoints and labels take the highlight colour); fills incl. the circle rule, extended
to overlapping shapes, and filled regions under graphs (23-29); typography with decimal
comma and underlined vector names (30-39); label placement and no-overlap check (41-45);
right-angle arc with dot and arc weights (46-48); point, intersection and vector-start
dots (49-52); filled vector and rotation arrowheads (53-55); arc radius (57; uniform
from 80°, growing up to 1.8x for narrow angles); axes (58-63) only when relevant, with
arrowheads, x/y names and subtle 3 pt ticks, numbered only on request (function graphs);
symmetry axes as lines (64).

The canvas grows in steps up to 1.75x when labels would otherwise collide or sit
closer to another line than to their own.

## Fonts

The guide asks for Bookman Old Style. The renderer uses the bundled TeX Gyre
Bonum, a free Bookman clone, so figures are identical on every computer and on a
server (see fonts/README.txt). Brackets in labels come from DejaVu Serif (shipped
with matplotlib), and a name is separated from its coordinates by a 2/9-em space:
P (−2;0). Both are settings under "labels" in style.json.
