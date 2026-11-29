# Matekos Illusztrátor (math illustrator)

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

It is a desktop app for Windows and macOS (Tauri). On first start it installs its own private Python
and the figure engine (no Python needed on the computer); figures are kept in
`Documents/Matekos Illusztrátor/abrak/`. The model is reached either with your own Anthropic API key or,
with a name and a group code, through the shared-key proxy (`proxy/`), so peers never see the key.

Using the app and developing it: see **SETUP.md**. Architecture and release steps: **CLAUDE.md**.

## Files

- `src/`: the window (vanilla JS): first-run setup, sign-up / key, the illustrator's pages.
- `src-tauri/`: Rust: first-run install (uv + Python), the engine process, the keychain.
- `engine/`: the Python engine, installed into the app's private Python:
  - `mi_engine/bridge.py`: the JSON-lines protocol between the window and the engine.
  - `mi_engine/library.py`: the figures on this computer: making, modifying, manual editing, scoring,
    benchmark runs, exports.
  - `mi_engine/prompts.py`: writes every system prompt for the proxy's approval list.
  - `mi_engine/core/`: the figure engine itself:
    - `pipeline_core.py`: the reusable core (`illustrate_task()`, `edit_figure()`); `pipeline.py`: command line.
    - `prompt_text.py`: the system prompts; `prompt_instructions.md`, `prompt3d_instructions.md`,
      `prompt_edit.md`: the instructions Claude receives, together with `SCHEMA.md` / `SCHEMA3D.md`
      and the approved examples (`config.json` lists which).
    - `spec_schema.json`, `spec3d_schema.json`: formal format check of Claude's output.
    - `config.json`: model, effort, attempts, examples, prices.
    - `style.json`: every visual rule (the Matekos graphics guide plus your changes).
    - `engine.py`, `geometry.py`, `constraints.py`, `render.py`: build, verify, draw.
    - `solid.py`: 3D: polyhedra, round solids, plane sections; frontális axonometria (round solids alone: the
      textbook view with upright ellipses); hidden edges; checks in space; drawn by the 2D renderer.
    - `venn.py`: set theory: Venn diagram layout, exact regions, set expressions, counts.
    - `expr.py`: safe evaluation of function formulas (no code can be smuggled in).
    - `editor.py`: the free manual editor (the elements table and applying its edits to the spec).
    - `fields.py`: the categories; which parts of SCHEMA.md and which examples each one's prompt contains.
    - `llm_providers.py`: the model connection (Claude), with waiting and retrying on temporary API errors.
    - `illustrate.py`: renders hand-written specs, without Claude.
    - `examples/`, `examples3d/`: the approved specs (also the regression set); `example_output/`: their figures.
    - `benchmark/tasks.json`: the benchmark tasks (scored on the Benchmark page).
    - `fonts/`: TeX Gyre Bonum, the free Bookman clone.
- `proxy/`: the Cloudflare Worker that holds the shared Anthropic key, with its admin tool and guide.
- `dev/` (not shipped): `tests/test_pipeline_offline.py` tests the whole loop without an API key;
  `tools/visual_regression.py` and `tests/reference/` show which figures a renderer change affected;
  `tools/make_schema*.py` regenerate the format schemas; `tasks/`, `tasks3d/`: task texts for testing.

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
