"""Spec -> validated, rendered illustration. Shared by the command-line tools and the LLM pipeline."""
import copy
import json
import os
import threading

from constraints import solve
from geometry import GeometryError
from render import render

HERE = os.path.dirname(os.path.abspath(__file__))


def load_style(path=None):
    with open(path or os.path.join(HERE, "style.json"), encoding="utf-8") as f:
        return json.load(f)


# The drawing library keeps its settings in one shared place, so two figures drawn at the same
# moment (two users of the web page) could disturb each other. Drawing takes a second or two,
# so figures are simply drawn one after the other; the model requests still run in parallel.
_DRAW_LOCK = threading.Lock()


def process_spec(spec, style, out_base, force=False, human=False, formats=("svg", "png")):
    """human: a teacher's manual edit. The mathematical checks still decide, but the notation rules
    (which correct the model: no words in labels, single-letter names...) are only reported.
    spec["layout"] (written by the editor, never by the model): {"scale": the canvas scale step to keep,
    "labels": {key: [x, y, half width pt, half height pt]}, the labels placed by hand}."""
    with _DRAW_LOCK:
        return _process_spec(spec, style, out_base, force, human, formats)


def _process_spec(spec, style, out_base, force=False, human=False, formats=("svg", "png")):
    """Solve and verify a spec; render it if it passes (or if force).

    Returns the report dict, extended with "rendered" (bool), "images" (paths) and the
    label warnings of the final render. Writes <out_base>.report.json.
    """
    try:
        if spec.get("dimension") == 3:       # solids: built and checked in 3D, then projected
            from solid import solve3d
            result, scene = solve3d(spec, style["checks"])
        else:
            result, scene = solve(spec, style["checks"])
    except GeometryError as e:                # the spec describes something impossible: the model can fix it
        result, scene = {"ok": False, "error": f"{type(e).__name__}: {e}"}, None
    except Exception as e:                    # noqa: BLE001 - a bug in the program, not the model's mistake
        import traceback
        frames = traceback.extract_tb(e.__traceback__)[-4:]
        where = " <- ".join(f"{os.path.basename(f.filename)}:{f.lineno} {f.name}" for f in reversed(frames))
        result, scene = {"ok": False, "error": f"{type(e).__name__}: {e}", "internal_error": True,
                         "where": where}, None
    result["rendered"], result["images"] = False, []
    if human and result.get("style_errors"):
        result["style_notes"], result["style_errors"] = result["style_errors"], []
        result["ok"] = (all(c.get("ok", True) for c in result.get("constraints", []))
                        and all(c.get("ok", True) for c in result.get("checks", [])))

    layout = spec.get("layout") or {}
    if scene is not None:
        scene.layout = layout
    if scene is not None and (result["ok"] or force):
        steps = [float(layout["scale"])] if layout.get("scale") else style["canvas"]["scale_steps"]
        # enlarge the canvas step by step while labels collide or are ambiguous (nearer to another
        # line than to their own); fonts keep their size, so a larger canvas gives them room
        tries = []
        try:
            for scale in steps:
                ws = render(copy.deepcopy(scene), style, out_base, formats=formats, scale=scale)
                over = sum("overlaps" in w and "axis label" not in w for w in ws)   # a bigger canvas cannot move ticks
                amb = sum("closer to another line" in w for w in ws)
                tries.append((scale, over, amb, ws))
                if over == 0 and amb == 0:
                    break
        except Exception as ex:      # a drawing problem is reported like any other error, never a crash
            result.update(ok=False, error=f"drawing failed: {type(ex).__name__}: {str(ex).strip()[:300]}")
            with open(f"{out_base}.report.json", "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2, ensure_ascii=False)
            return result
        clean = [t for t in tries if t[1] == 0 and t[2] == 0] or [t for t in tries if t[1] == 0] or tries[-1:]
        scale, _, _, label_warnings = clean[0]
        if scale != tries[-1][0]:
            render(copy.deepcopy(scene), style, out_base, formats=formats, scale=scale)
        if scale != 1.0:
            label_warnings = label_warnings + [f"canvas enlarged to {scale:g}x to fit the labels"]
        result.setdefault("warnings", []).extend(label_warnings)
        result["rendered"] = True
        result["scale"] = scale
        result["images"] = [f"{out_base}.{fmt}" for fmt in formats]

    with open(f"{out_base}.report.json", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    return result


def blocking_problems(result):
    """Problems that make the illustration wrong: it must not be used."""
    out = []
    if "error" in result:
        out.append(f"construction error: {result['error']}")
    for r in result.get("constraints", []):
        if not r["ok"]:
            out.append(f"constraint not satisfied: {json.dumps(r['constraint'], ensure_ascii=False)} "
                       f"(geometry gives {r['actual']}, required {r['target']})")
    for r in result.get("checks", []):
        if not r["ok"]:
            out.append(f"check failed: {json.dumps(r['check'], ensure_ascii=False)} - your solution expects "
                       f"{r['expected']}, the constructed figure gives {r['actual']}")
    out += [f"rule violation: {e}" for e in result.get("style_errors", [])]
    return out


LAYOUT_MARKERS = ("overlaps", "too close", "too small", "lies outside", "closer to another line", "passes through")


def layout_problems(result):
    """Problems that make the illustration hard to read but not wrong."""
    # axis names and scale numbers sit at fixed places; a slight touch there is not worth a retry
    return [w for w in result.get("warnings", [])
            if any(m in w for m in LAYOUT_MARKERS) and "axis label" not in w]
