"""Constraint solving and validation.

Constraints encode the givens of the task ("angle ACB = 35 deg", "AE = 4").
If the spec declares variables, the solver moves them until every constraint
holds; then every constraint is re-checked against a strict tolerance.
A spec that fails any check must not be rendered.
"""
import math

import numpy as np
from scipy.optimize import least_squares, minimize

from geometry import GeometryError, build_scene, cross, unit

ANGULAR = {"angle", "perpendicular", "parallel", "horizontal", "vertical"}


def angle_deg(sc, vertex, a, b):
    V = sc.point(vertex)
    u, w = unit(sc.point(a) - V), unit(sc.point(b) - V)
    return math.degrees(math.atan2(abs(cross(u, w)), float(np.dot(u, w))))


def dist(sc, a, b):
    return float(np.hypot(*(sc.point(a) - sc.point(b))))


def evaluate(sc, c):
    """Return (solver_residual, deviation, actual, target) for one constraint."""
    t = c["type"]
    if t == "angle":
        act = angle_deg(sc, c["vertex"], c["from"], c["to"])
        return math.radians(act - c["deg"]), abs(act - c["deg"]), act, c["deg"]
    if t == "length":
        act = dist(sc, *c["of"])
        return act - c["value"], abs(act - c["value"]), act, c["value"]
    if t == "equal_length":
        l1, l2 = dist(sc, *c["of"][0]), dist(sc, *c["of"][1])
        return l1 - l2, abs(l1 - l2), l1, l2
    if t in ("perpendicular", "parallel"):
        u, w = sc.direction(c["lines"][0]), sc.direction(c["lines"][1])
        theta = math.degrees(math.acos(min(1.0, abs(float(np.dot(u, w))))))
        if t == "perpendicular":
            return float(np.dot(u, w)), abs(90 - theta), theta, 90.0
        return cross(u, w), theta, theta, 0.0
    if t == "on_circle":
        ctr, r = sc.circle(c["circle"])
        act = float(np.hypot(*(sc.point(c["point"]) - ctr)))
        return act - r, abs(act - r), act, r
    if t == "tangent":
        ctr, r = sc.circle(c["circle"])
        L = sc.line(c["line"])
        act = abs(cross(unit(L["q"] - L["p"]), ctr - L["p"]))
        return act - r, abs(act - r), act, r
    if t == "set_count":                 # set theory: sum of the region counts where the expression holds
        import venn as _venn
        if c["venn"] not in sc.venns:
            raise GeometryError(f"unknown venn '{c['venn']}'")
        try:
            act = _venn.set_count(sc.venns[c["venn"]], c["expr"])
        except _venn.SetExprError as e:
            raise GeometryError(str(e)) from None
        return act - c["value"], abs(act - c["value"]), act, c["value"]
    if t == "number_points":                 # single numbers on a number line, as the solution found them
        obj = next((o for o in sc.intervals if o.get("id") == c["of_points"]), None)
        if obj is None:
            raise GeometryError(f"unknown number_points '{c['of_points']}'")
        got, want = sorted(float(v) for v in obj["values"]), sorted(float(v) for v in c["values"])
        if len(got) != len(want):
            return 1.0, 1.0, float(len(got)), float(len(want))
        for g_, w_ in zip(got, want):
            if abs(g_ - w_) >= 1e-6:
                return 1.0, 1.0, g_, w_
        return 0.0, 0.0, got[-1], want[-1]
    if t == "interval":                      # an interval's ends, as the solution found them
        from geometry import interval_end
        obj = next((o for o in sc.intervals if o.get("id") == c["interval"]), None)
        if obj is None:
            raise GeometryError(f"unknown interval '{c['interval']}'")
        got = tuple(interval_end(v) for v in obj["ends"])
        want = tuple(interval_end(v) for v in c["ends"])
        for g_, w_ in zip(got, want):                       # the first end that differs, as numbers
            if ((g_ != w_) if math.isinf(w_) or math.isinf(g_) else abs(g_ - w_) >= 1e-6):
                return 1.0, 1.0, g_, w_
        return 0.0, 0.0, got[1], want[1]
    if t == "function_value":
        act = float(sc.graph(c["graph"])["f"](c["x"]))
        return act - c["value"], abs(act - c["value"]), act, c["value"]
    if t == "slope":
        L = sc.line(c["line"])
        d = L["q"] - L["p"]
        if abs(d[0]) < 1e-12:
            raise GeometryError(f"line '{c['line']}' is vertical, it has no slope")
        act = float(d[1] / d[0])
        return act - c["value"], abs(act - c["value"]), act, c["value"]
    if t == "area":  # sum of polygon / region areas (shoelace)
        act = 0.0
        for pid in c["of"]:
            if pid not in sc.polygons and pid not in sc.regions:
                raise GeometryError(f"unknown polygon or region '{pid}'")
            P = np.array(sc.polygons.get(pid) or sc.regions[pid])
            act += 0.5 * abs(float(np.dot(P[:, 0], np.roll(P[:, 1], -1)) - np.dot(P[:, 1], np.roll(P[:, 0], -1))))
        return act - c["value"], abs(act - c["value"]), act, c["value"]
    if t in ("horizontal", "vertical"):  # guide rule 67: level bases, upright heights
        A, B = (sc.point(p) for p in c["points"])
        d = unit(B - A)
        act = math.degrees(math.asin(min(1.0, abs(d[1] if t == "horizontal" else d[0]))))
        return float(d[1] if t == "horizontal" else d[0]), act, act, 0.0
    if t == "coords":   # a point's coordinates (coordinate-geometry answers)
        P = sc.point(c["point"])
        act = float(np.hypot(*(P - np.array(c["value"], dtype=float))))
        return act, act, [round(float(v), 6) for v in P], c["value"]
    if t in ("degree", "edge_count"):    # graph theory: edges are the drawn, solid segments
        def edges():
            for lid, L in sc.lines.items():
                o = sc.objects.get(lid, {})
                if L["kind"] == "segment" and o.get("show", True) and \
                        (c.get("include_dashed") or not o.get("dashed")) and \
                        ("role" not in c or o.get("role", "given") == c["role"]):
                    yield o
        if t == "degree":
            act = float(sum(c["point"] in (o["from"], o["to"]) for o in edges()))
        else:
            act = float(sum(1 for _ in edges()))
        return act - c["value"], abs(act - c["value"]), act, c["value"]
    if t == "collinear":
        A, B, C = (sc.point(p) for p in c["points"])
        act = abs(cross(unit(B - A), C - A))
        return act, act, act, 0.0
    raise GeometryError(f"unknown constraint type '{t}'")


def _scene_size(sc):
    pts = [p for pid, p in sc.points.items()]
    for ctr, r in sc.circles.values():
        pts += [ctr - r, ctr + r]
    if sc.axes is not None and "window" in sc.axes:
        w = sc.axes["window"]
        pts += [np.array([w[0], w[2]], float), np.array([w[1], w[3]], float)]
    if sc.venns:
        pts += [np.array([0.0, 0.0]), np.array([10.0, 7.0])]
    if not pts:
        return 1.0
    pts = np.array(pts)
    return float(np.max(pts.max(axis=0) - pts.min(axis=0))) or 1.0


def lint(sc, checks):
    """Visual-quality warnings: the drawing may be correct but hard to read."""
    warnings = []
    size = _scene_size(sc)
    vis = [p for p in sc.points if sc.visible(p)]
    for i, a in enumerate(vis):
        for b in vis[i + 1:]:
            if 1e-9 < dist(sc, a, b) < checks["min_point_separation_frac"] * size:   # coinciding on purpose is fine
                warnings.append(f"points {a} and {b} are too close to tell apart")
    for d in sc.decor:
        if d["type"] == "angle":
            v = angle_deg(sc, d["vertex"], d["from"], d["to"])
            if v < checks["min_angle_deg"]:
                warnings.append(f"angle at {d['vertex']} is only {v:.1f} deg, too small to mark clearly")
    for oid, obj in sc.objects.items():
        if obj["type"] == "intersection":
            for ref in obj["of"]:
                L = sc.lines.get(ref)
                if L is not None and L["kind"] == "segment":
                    d = L["q"] - L["p"]
                    s = float(np.dot(sc.points[oid] - L["p"], d) / np.dot(d, d))
                    if s < -1e-9 or s > 1 + 1e-9:
                        warnings.append(f"{oid} lies outside segment {ref}")
    return warnings


# ---------------------------------------------------------------- notation rules
import re as _re

_LETTERS = "A-Za-zÁÉÍÓÖŐÚÜŰáéíóöőúüű"


def _plain(label):
    r"""Label text without TeX: \mathrm{...}/\text{...} contents dropped (min, max are fine),
    commands and braces removed."""
    if isinstance(label, list):
        label = "".join(str(p[0]) for p in label)
    s = str(label)
    s = _re.sub(r"\\(mathrm|text|operatorname)\{[^{}]*\}", "", s)
    s = _re.sub(r"\\[A-Za-z]+", "", s)
    return _re.sub(r"[{}\\]", "", s)


def _coords_in(label):
    m = _re.search(r"\(\s*(-?[\d.,]+)\s*;\s*(-?[\d.,]+)\s*\)", str(label))
    if not m:
        return None
    try:
        return tuple(float(v.replace(",", ".")) for v in m.groups())
    except ValueError:
        return None


def notation_errors(spec, sc):
    """Rules the model must follow and that can be checked mechanically."""
    errs = []
    objs = spec["objects"]
    axes = next((o for o in objs if o.get("type") == "axes"), None)

    for o in objs:
        lab = o.get("label")
        if lab is None or lab == "value" or o.get("show", True) is False:   # "value" prints the measured angle
            continue
        who = o.get("id") or f"{o['type']} at {o.get('vertex', '')}"
        word = _re.search(f"[{_LETTERS}]{{3,}}", _plain(lab))
        if word:
            errs.append(f"label of {who} contains the word '{word.group(0)}': labels are mathematical "
                        "notation only (letters, numbers, short formulas) or no label at all")
        if o.get("type") in ("point", "point_on_circle", "point_on_line", "point_on_graph", "intersection",
                             "foot", "midpoint", "reflect", "reflect_point", "rotate", "translate", "dilate",
                             "antipode", "tangent_point", "centroid", "incenter", "circumcenter", "orthocenter",
                             "center") and not isinstance(lab, list):
            name = _plain(str(lab).split("(")[0])
            name = _re.sub(r"_.*$", "", name).replace("'", "").strip()
            if len(_re.findall(f"[{_LETTERS}]", name)) > 1:
                errs.append(f"point name '{name}' of {who}: use a single letter (with an index or a prime "
                            "if needed), e.g. S for a sziget, not Sz")

    if axes is not None:
        labels = axes.get("labels", [])
        xs = labels.get("x", []) if isinstance(labels, dict) else (labels if isinstance(labels, list) else [])
        ys = labels.get("y", []) if isinstance(labels, dict) else (labels if isinstance(labels, list) else [])
        for o in objs:
            xy = _coords_in(o.get("label", "")) if isinstance(o.get("label"), str) else None
            if xy is None or o.get("show", True) is False:
                continue
            twice = [v for v, axis_vals in ((xy[0], xs), (xy[1], ys)) if v != 0 and any(abs(v - a) < 1e-9 for a in axis_vals)]
            if twice:
                errs.append(f"the coordinates of {o.get('id')} appear both in its label and on the axes ({twice}): "
                            "show them in one place only")
        for o in objs:                        # "x_1=1" on a point of the x axis also shows a coordinate
            lab = o.get("label")
            if not isinstance(lab, str) or o.get("show", True) is False or "=" not in lab or o.get("id") not in sc.points:
                continue
            m = _re.search(r"=\s*([-−]?\d+(?:[.,]\d+)?)\s*$", lab)
            if not m:
                continue
            val = float(m.group(1).replace("−", "-").replace(",", "."))
            P = sc.points[o["id"]]
            on_x = abs(P[1]) < 1e-9 and abs(P[0] - val) < 1e-6 and any(abs(val - a) < 1e-9 for a in xs)
            on_y = abs(P[0]) < 1e-9 and abs(P[1] - val) < 1e-6 and any(abs(val - a) < 1e-9 for a in ys)
            if on_x or on_y:
                errs.append(f"the value {m.group(1)} of {o.get('id')} appears both in its label ({lab}) and on the "
                            "axis: show it in one place only (drop it from the axis labels)")
        tol = 1e-9
        for o in objs:
            if o.get("type") != "segment" or o.get("label") is None or o.get("show", True) is False:
                continue
            p, q = sc.point(o["from"]), sc.point(o["to"])
            if (abs(p[1]) < tol and abs(q[1]) < tol) or (abs(p[0]) < tol and abs(q[0]) < tol):
                errs.append(f"segment {o.get('id')} lies on an axis: do not write its length on it (it reads like "
                            "an axis number); mark its endpoints on the axis or in their labels instead")
    return errs


def solve(spec, checks):
    variables = spec.get("variables", {})
    names = list(variables)
    cons = spec.get("constraints", [])
    values = {n: float(v) for n, v in variables.items()}

    if names and cons:
        def fun(x):
            try:
                sc = build_scene(spec, dict(zip(names, x)))
                return np.array([evaluate(sc, c)[0] for c in cons])
            except GeometryError:
                return np.full(len(cons), 1e3)

        x0 = np.array([values[n] for n in names])
        start = x0
        if len(names) > len(cons):
            # Under-determined: among all exact solutions, prefer the one closest to the
            # author's initial layout, so the solver corrects the sketch instead of
            # wandering off to an arbitrary (often ugly) configuration.
            pre = minimize(lambda x: float(np.sum((x - x0) ** 2)), x0, method="SLSQP",
                           constraints=[{"type": "eq", "fun": fun}],
                           options={"maxiter": 500, "ftol": 1e-12})
            start = pre.x
        res = least_squares(fun, start,
                            xtol=1e-15, ftol=1e-15, gtol=1e-15, max_nfev=10000)
        values = dict(zip(names, (float(v) for v in res.x)))

    sc = build_scene(spec, values)
    report = []
    for c in cons:
        _, dev, act, target = evaluate(sc, c)
        scale = max(1.0, float(np.max(np.abs(target)))) if isinstance(target, list) else max(1.0, abs(target))
        tol = checks["tolerance_deg"] if c["type"] in ANGULAR else checks["tolerance_len"] * scale
        report.append({"constraint": c, "ok": dev <= tol,
                       "actual": act if isinstance(act, list) else round(act, 9),
                       "target": target if isinstance(target, list) else round(target, 9)})
    # checks: the expected answers from the written solution, measured in the geometry.
    # Not enforced by the solver, so they independently confirm solution and drawing agree.
    check_report = []
    for chk in spec.get("checks", []):
        _, dev, act, target = evaluate(sc, chk)
        rel = chk.get("rel_tol", checks["answer_rel_tol"])
        scale = max(1.0, float(np.max(np.abs(target)))) if isinstance(target, list) else max(1.0, abs(target))
        check_report.append({"check": chk, "ok": dev <= rel * scale,
                             "actual": act if isinstance(act, list) else round(act, 6), "expected": target})
    style_errors = notation_errors(spec, sc)
    style_errors += [f"label '?' on {o.get('id') or o['type'] + ' at ' + str(o.get('vertex', ''))}: "
                    "never use '?'; leave objects named in the task unlabelled, otherwise use a "
                    "conventional name (see SCHEMA.md)"
                    for o in spec["objects"] if str(o.get("label", "")).strip() == "?"]
    if not spec.get("checks"):
        style_errors.append("spec has no 'checks': add the expected answers from the solution")
    return {
        "ok": all(r["ok"] for r in report) and all(r["ok"] for r in check_report) and not style_errors,
        "checks": check_report,
        "style_errors": style_errors,
        "variables": {n: round(v, 9) for n, v in values.items()},
        "constraints": report,
        "warnings": lint(sc, checks),
    }, sc
