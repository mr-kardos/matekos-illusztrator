"""Constructive geometry engine for 2D scenes: points, lines, circles, polygons, vectors,
transformations and function graphs.

A spec lists objects in dependency order. Every object is computed exactly
from the objects defined before it (like a GeoGebra construction), so the
scene is mathematically consistent by construction. Numeric fields may name a
variable instead of holding a number; the solver adjusts those variables until
the spec's constraints hold.
"""
import math

import numpy as np
from scipy.optimize import brentq, minimize_scalar

from expr import ExprError, compile_expr

EPS = 1e-9

POINT_TYPES = {"point", "point_on_circle", "antipode", "midpoint", "foot", "point_on_line",
               "tangent_point", "intersection", "reflect", "centroid", "incenter", "circumcenter",
               "orthocenter", "center", "rotate", "translate", "dilate", "reflect_point", "point_on_graph"}
LINE_TYPES = {"segment", "line", "ray", "tangent_line", "perpendicular", "parallel", "angle_bisector",
              "vector", "tangent_to_graph"}
CIRCLE_TYPES = {"circle", "incircle", "circumcircle"}
SHAPE_TYPES = {"polygon", "region"}
DECOR_TYPES = {"angle", "arc"}


class GeometryError(Exception):
    """A construction is impossible or the spec is malformed."""


def unit(v):
    n = float(np.hypot(v[0], v[1]))
    if n < EPS:
        raise GeometryError("zero-length direction (two points coincide)")
    return v / n


def rot90(v):
    return np.array([-v[1], v[0]])


def cross(a, b):
    return float(a[0] * b[1] - a[1] * b[0])


def angle_of(v):
    return math.degrees(math.atan2(v[1], v[0]))


class Scene:
    def __init__(self, spec):
        self.spec = spec
        self.points = {}   # id -> np.array([x, y])
        self.circles = {}  # id -> (center, radius)
        self.lines = {}    # id -> {"kind", "p", "q", ...}
        self.polygons = {} # id -> [vertex arrays]
        self.decor = []    # angle / arc spec dicts
        self.objects = {}  # id -> spec dict
        self.axes = None   # coordinate axes spec, if any
        self.intervals = []   # intervals over the x axis (number line)
        self.graphs = {}   # id -> {"f": callable, "domain": (a, b) or None, "expr": str}
        self.regions = {}  # id -> polygon (list of points) approximating a region under/between graphs
        self.venns = {}    # id -> venn spec (set theory)
        # the coordinate axes are always available as construction lines (never drawn by themselves)
        for lid, q in (("xaxis", (1.0, 0.0)), ("yaxis", (0.0, 1.0))):
            self.lines[lid] = {"kind": "line", "p": np.array([0.0, 0.0]), "q": np.array(q)}
            self.objects[lid] = {"id": lid, "type": "line", "show": False, "builtin": True}

    def point(self, pid):
        if pid not in self.points:
            raise GeometryError(f"unknown point '{pid}'")
        return self.points[pid]

    def circle(self, cid):
        if cid not in self.circles:
            raise GeometryError(f"unknown circle '{cid}'")
        return self.circles[cid]

    def line(self, lid):
        if lid not in self.lines:
            raise GeometryError(f"unknown line '{lid}'")
        return self.lines[lid]

    def direction(self, ref):
        """Unit direction of a line id, or of a [pointA, pointB] pair."""
        if isinstance(ref, str):
            L = self.line(ref)
            return unit(L["q"] - L["p"])
        a, b = ref
        return unit(self.point(b) - self.point(a))

    def graph(self, gid):
        if gid not in self.graphs:
            raise GeometryError(f"unknown graph '{gid}'")
        return self.graphs[gid]

    def x_window(self):
        """x range for graph sampling and root finding: the axes window, else (-50, 50)."""
        if self.axes is not None and "window" in self.axes:
            return float(self.axes["window"][0]), float(self.axes["window"][1])
        return -50.0, 50.0

    def visible(self, oid):
        return self.objects.get(oid, {}).get("show", True)


def interval_end(v):
    """An interval's end: a number, or -inf / inf (also written −∞, ∞)."""
    if isinstance(v, str):
        s = v.strip().replace("−", "-").replace("∞", "inf").replace("+", "")
        if s in ("inf", "-inf"):
            return float(s)
    try:
        return float(v)
    except (TypeError, ValueError):
        raise GeometryError(f"interval end {v!r}: a number, -inf or inf") from None


# ---------------------------------------------------------------- primitives

def line_line(p1, d1, p2, d2):
    den = cross(d1, d2)
    if abs(den) < EPS:
        raise GeometryError("lines are parallel, no intersection")
    t = cross(p2 - p1, d2) / den
    return [p1 + t * d1]


def line_circle(p, d, c, r):
    """Intersections sorted along direction d."""
    f = p - c
    b = float(np.dot(f, d))
    disc = b * b - (float(np.dot(f, f)) - r * r)
    if disc < -1e-9:
        raise GeometryError("line does not meet the circle")
    s = math.sqrt(max(disc, 0.0))
    return [p + (-b - s) * d, p + (-b + s) * d]


def circle_circle(c1, r1, c2, r2):
    """Intersections; the one left of c1->c2 comes first."""
    v = c2 - c1
    d = float(np.hypot(*v))
    if d < EPS or d > r1 + r2 + 1e-9 or d < abs(r1 - r2) - 1e-9:
        raise GeometryError("circles do not intersect")
    a = (r1 * r1 - r2 * r2 + d * d) / (2 * d)
    h = math.sqrt(max(r1 * r1 - a * a, 0.0))
    u = v / d
    m = c1 + a * u
    return [m + h * rot90(u), m - h * rot90(u)]


def tangent_point(c, r, P, side):
    """Touching point of a tangent from external point P.
    side: 'left' / 'right' as seen from P looking at the centre."""
    v = P - c
    d = float(np.hypot(*v))
    if d <= r * (1 + 1e-9):
        raise GeometryError("tangent_point: the external point is not outside the circle")
    phi, alpha = math.atan2(v[1], v[0]), math.acos(r / d)
    cands = [c + r * np.array([math.cos(phi + s * alpha), math.sin(phi + s * alpha)])
             for s in (1, -1)]
    left = [T for T in cands if cross(c - P, T - P) > 0][0]
    right = [T for T in cands if cross(c - P, T - P) <= 0][0]
    if side not in ("left", "right"):
        raise GeometryError("tangent_point: side must be 'left' or 'right'")
    return left if side == "left" else right


def _curve(sc, ref):
    if ref in sc.circles:
        return "circle", sc.circles[ref]
    if ref in sc.lines:
        L = sc.lines[ref]
        return "line", (L["p"], unit(L["q"] - L["p"]))
    raise GeometryError(f"'{ref}' is neither a line nor a circle")


def intersection(sc, obj):
    a, b = obj["of"]
    if a in sc.graphs or b in sc.graphs:
        gid, other = (a, b) if a in sc.graphs else (b, a)
        pts = graph_intersections(sc, gid, other, obj)
        return _pick(sc, obj, pts)
    ka, A = _curve(sc, a)
    kb, B = _curve(sc, b)
    if ka == "circle" and kb == "line":
        (ka, A), (kb, B) = (kb, B), (ka, A)
    if ka == "line" and kb == "line":
        pts = line_line(A[0], A[1], B[0], B[1])
    elif ka == "line":
        pts = line_circle(A[0], A[1], B[0], B[1])
    else:
        pts = circle_circle(A[0], A[1], B[0], B[1])
    return _pick(sc, obj, pts)


def _pick(sc, obj, pts):
    if "not" in obj:
        X = sc.point(obj["not"])
        pts = [p for p in pts if np.hypot(*(p - X)) > 1e-6]
        if not pts:
            raise GeometryError(f"intersection '{obj['id']}': no point other than '{obj['not']}'")
    which = obj.get("which", 0)
    if which >= len(pts):
        raise GeometryError(f"intersection '{obj['id']}': only {len(pts)} point(s) exist")
    return pts[which]


# ---------------------------------------------------------------- triangles
def _tri(sc, ids):
    if len(ids) != 3:
        raise GeometryError("a triangle needs exactly 3 points")
    return [sc.point(i) for i in ids]


def circumcenter(A, B, C):
    d = 2 * (A[0] * (B[1] - C[1]) + B[0] * (C[1] - A[1]) + C[0] * (A[1] - B[1]))
    if abs(d) < EPS:
        raise GeometryError("the three points are collinear")
    sa, sb, sc_ = A @ A, B @ B, C @ C
    return np.array([(sa * (B[1] - C[1]) + sb * (C[1] - A[1]) + sc_ * (A[1] - B[1])) / d,
                     (sa * (C[0] - B[0]) + sb * (A[0] - C[0]) + sc_ * (B[0] - A[0])) / d])


def incenter(A, B, C):
    a, b, c = np.hypot(*(B - C)), np.hypot(*(C - A)), np.hypot(*(A - B))
    return (a * A + b * B + c * C) / (a + b + c)


def inradius(A, B, C):
    a, b, c = np.hypot(*(B - C)), np.hypot(*(C - A)), np.hypot(*(A - B))
    return abs(cross(B - A, C - A)) / (a + b + c)


# ---------------------------------------------------------------- graphs
def graph_range(sc, gid, obj=None):
    lo, hi = sc.x_window()
    dom = sc.graph(gid)["domain"]
    if dom:
        lo, hi = max(lo, dom[0]), min(hi, dom[1])
    if obj and "x_range" in obj:
        lo, hi = max(lo, float(obj["x_range"][0])), min(hi, float(obj["x_range"][1]))
    if hi <= lo:
        raise GeometryError(f"empty x range for graph '{gid}'")
    return lo, hi


def roots(h, lo, hi, n=4000):
    """All roots of a scalar function on [lo, hi]: sign changes refined with brentq, plus touching
    roots (local minima of |h| that reach zero). Poles that merely flip sign are rejected."""
    xs = np.linspace(lo, hi, n)
    ys = np.array([h(x) for x in xs])
    scale = max(1.0, float(np.nanmax(np.abs(ys[np.isfinite(ys)]))) if np.isfinite(ys).any() else 1.0)
    found = []
    for i in range(n - 1):
        y0, y1 = ys[i], ys[i + 1]
        if not (np.isfinite(y0) and np.isfinite(y1)):
            continue
        if y0 == 0:
            found.append(xs[i])
        elif y0 * y1 < 0:
            r = brentq(h, xs[i], xs[i + 1], xtol=1e-14, maxiter=200)
            if abs(h(r)) < 1e-7 * scale:
                found.append(r)
    for i in range(1, n - 1):
        a = np.abs(ys[i - 1:i + 2])
        if np.isfinite(a).all() and a[1] <= a[0] and a[1] <= a[2] and a[1] < 1e-3 * scale and ys[i - 1] * ys[i + 1] > 0:
            m = minimize_scalar(lambda x: abs(h(x)), bounds=(xs[i - 1], xs[i + 1]), method="bounded",
                                options={"xatol": 1e-13})
            if abs(h(m.x)) < 1e-8 * scale:
                found.append(m.x)
    found.sort()
    out = []
    for r in found:
        if not out or abs(r - out[-1]) > 1e-7 * (1 + abs(r)):
            out.append(float(r))
    return out


def graph_intersections(sc, gid, other, obj):
    f = sc.graph(gid)["f"]
    lo, hi = graph_range(sc, gid, obj)
    if other in sc.graphs:
        g = sc.graph(other)["f"]
        lo2, hi2 = graph_range(sc, other, obj)
        lo, hi = max(lo, lo2), min(hi, hi2)
        h = lambda x: f(x) - g(x)                                          # noqa: E731
    elif other in sc.lines:
        L = sc.lines[other]
        d = unit(L["q"] - L["p"])
        h = lambda x: cross(d, np.array([x, f(x)]) - L["p"])              # noqa: E731
    elif other in sc.circles:
        c, r = sc.circles[other]
        h = lambda x: math.hypot(x - c[0], f(x) - c[1]) - r               # noqa: E731
    else:
        raise GeometryError(f"'{other}' is not a graph, line or circle")
    return [np.array([x, f(x)]) for x in roots(h, lo, hi)]


def derivative(f, x):
    h = 1e-4 * (1 + abs(x))
    return (-f(x + 2 * h) + 8 * f(x + h) - 8 * f(x - h) + f(x - 2 * h)) / (12 * h)


def curve_y(sc, ref, xs):
    """y values of a graph or a non-vertical line at xs (for regions)."""
    if ref in sc.graphs:
        return np.asarray(sc.graphs[ref]["f"](xs), dtype=float)
    if ref in sc.lines:
        L = sc.lines[ref]
        d = L["q"] - L["p"]
        if abs(d[0]) < EPS:
            raise GeometryError(f"line '{ref}' is vertical and cannot bound a region from below/above")
        return L["p"][1] + (xs - L["p"][0]) * d[1] / d[0]
    raise GeometryError(f"'{ref}' is neither a graph nor a line")


def boundary_polygon(sc, obj):
    """Closed region from a path of straight pieces and circular arcs:
    {"start": "E", "path": [{"line_to": "B"}, {"line_to": "P"}, {"arc_to": "E", "circle": "k", "direction": "cw"}]}"""
    b = obj["boundary"]
    cur = sc.point(b["start"])
    pts = [cur]
    for piece in b["path"]:
        if "line_to" in piece:
            cur = sc.point(piece["line_to"])
            pts.append(cur)
        elif "arc_to" in piece:
            c, r = sc.circle(piece["circle"])
            target = sc.point(piece["arc_to"])
            for P in (cur, target):
                if abs(np.hypot(*(P - c)) - r) > 1e-6 * max(1.0, r):
                    raise GeometryError(f"region '{obj['id']}': arc end point is not on circle '{piece['circle']}'")
            a0, a1 = math.atan2(*(cur - c)[::-1]), math.atan2(*(target - c)[::-1])
            sweep = (a1 - a0) % (2 * math.pi)
            if piece.get("direction", "ccw") == "cw":
                sweep -= 2 * math.pi
            for s in np.linspace(0, 1, 121)[1:]:
                a = a0 + s * sweep
                pts.append(c + r * np.array([math.cos(a), math.sin(a)]))
            cur = target
        else:
            raise GeometryError(f"region '{obj['id']}': path pieces are line_to or arc_to")
    if np.hypot(*(pts[-1] - pts[0])) < 1e-9:
        pts = pts[:-1]
    if len(pts) < 3:
        raise GeometryError(f"region '{obj['id']}' needs at least three corners")
    return pts


# ---------------------------------------------------------------- builder

def build_scene(spec, values=None):
    variables = dict(spec.get("variables", {}))
    variables.update(values or {})

    def num(x):
        if isinstance(x, str):
            if x in variables:
                return float(variables[x])
            try:                                   # a formula of numbers and the variables: "2*pi", "pi/2"
                from expr import compile_expr
                v = float(compile_expr(x, {k: float(v) for k, v in variables.items()})(0.0))
            except Exception:                      # noqa: BLE001
                raise GeometryError(f"unknown variable '{x}'") from None
            if v != v:
                raise GeometryError(f"unknown variable '{x}'")
            return v
        return float(x)

    sc = Scene(spec)
    for obj in spec["objects"]:
        t = obj.get("type")
        if t in DECOR_TYPES:
            sc.decor.append(obj)
            continue
        if t == "axes":
            sc.axes = obj
            continue
        if t == "interval":                   # an interval over the x axis, drawn slightly above it
            ends = obj.get("ends") or [None, None]
            a, b = interval_end(ends[0]), interval_end(ends[1])
            if not a < b:
                raise GeometryError(f"interval {obj.get('id')}: 'from' must be less than 'to'")
            sc.intervals.append(obj)
            if obj.get("id"):
                sc.objects[obj["id"]] = obj
            continue
        if t == "number_points":              # single numbers on a number line row (dots only)
            try:
                [float(v) for v in obj["values"]]
            except (KeyError, TypeError, ValueError):
                raise GeometryError(f"number_points {obj.get('id')}: 'values' must be a list of numbers") from None
            sc.intervals.append(obj)
            if obj.get("id"):
                sc.objects[obj["id"]] = obj
            continue
        if t == "venn":
            import venn as _venn
            try:
                _venn.layout(obj)
                if obj.get("shade"):
                    _venn.regions_of(obj["shade"], obj)
                for key in (obj.get("regions") or {}):
                    _venn.normalise_code(key, obj["sets"])
            except _venn.SetExprError as e:
                raise GeometryError(str(e)) from None
            vid = obj.get("id")
            if vid is None:
                raise GeometryError("a venn object needs an id")
            sc.objects[vid] = obj
            sc.venns[vid] = obj
            continue
        oid = obj.get("id")
        if oid is None:
            raise GeometryError(f"object of type '{t}' needs an id")
        if oid in sc.objects:
            raise GeometryError(f"duplicate id '{oid}'")
        sc.objects[oid] = obj

        if t == "point":
            x, y = obj["at"]
            sc.points[oid] = np.array([num(x), num(y)])
        elif t == "point_on_circle":
            c, r = sc.circle(obj["circle"])
            a = math.radians(num(obj["angle_deg"]))
            sc.points[oid] = c + r * np.array([math.cos(a), math.sin(a)])
        elif t == "antipode":
            c, _ = sc.circle(obj["circle"])
            sc.points[oid] = 2 * c - sc.point(obj["of"])
        elif t == "midpoint":
            a, b = obj["of"]
            sc.points[oid] = (sc.point(a) + sc.point(b)) / 2
        elif t == "foot":
            L = sc.line(obj["line"])
            d = unit(L["q"] - L["p"])
            P = sc.point(obj["of"])
            sc.points[oid] = L["p"] + float(np.dot(P - L["p"], d)) * d
        elif t == "point_on_line":
            L = sc.line(obj["line"])
            sc.points[oid] = L["p"] + num(obj["t"]) * unit(L["q"] - L["p"])
        elif t == "tangent_point":
            c, r = sc.circle(obj["circle"])
            sc.points[oid] = tangent_point(c, r, sc.point(obj["from"]), obj.get("side", "left"))
        elif t == "intersection":
            sc.points[oid] = intersection(sc, obj)
        elif t == "reflect":   # mirror image of a point across a line (symmetry axis)
            L = sc.line(obj["across"])
            d = unit(L["q"] - L["p"])
            P = sc.point(obj["of"])
            F = L["p"] + float(np.dot(P - L["p"], d)) * d
            sc.points[oid] = 2 * F - P
        elif t == "centroid":
            sc.points[oid] = sum(_tri(sc, obj["of"])) / 3
        elif t == "circumcenter":
            sc.points[oid] = circumcenter(*_tri(sc, obj["of"]))
        elif t == "incenter":
            sc.points[oid] = incenter(*_tri(sc, obj["of"]))
        elif t == "orthocenter":
            A, B, C = _tri(sc, obj["of"])
            sc.points[oid] = A + B + C - 2 * circumcenter(A, B, C)
        elif t == "center":
            sc.points[oid] = sc.circle(obj["of"])[0].copy()
        elif t == "rotate":
            P, Q = sc.point(obj["of"]), sc.point(obj["center"])
            a = math.radians(num(obj["angle_deg"]))
            v = P - Q
            sc.points[oid] = Q + np.array([v[0] * math.cos(a) - v[1] * math.sin(a), v[0] * math.sin(a) + v[1] * math.cos(a)])
        elif t == "translate":
            by = obj["by"]
            if isinstance(by, str):
                L = sc.line(by)
                shift = L["q"] - L["p"]
            elif all(isinstance(b, str) for b in by) and all(b in sc.points for b in by):
                shift = sc.point(by[1]) - sc.point(by[0])
            else:
                shift = np.array([num(by[0]), num(by[1])])
            sc.points[oid] = sc.point(obj["of"]) + shift
        elif t == "dilate":
            P, Q = sc.point(obj["of"]), sc.point(obj["center"])
            sc.points[oid] = Q + num(obj["factor"]) * (P - Q)
        elif t == "reflect_point":
            sc.points[oid] = 2 * sc.point(obj["center"]) - sc.point(obj["of"])
        elif t == "graph":
            dom = obj.get("domain")
            try:
                f = compile_expr(obj["expr"], variables)
            except ExprError as e:
                raise GeometryError(str(e)) from None
            sc.graphs[oid] = {"f": f, "expr": obj["expr"], "domain": (num(dom[0]), num(dom[1])) if dom else None}
        elif t == "point_on_graph":
            gr = sc.graph(obj["graph"])
            x = num(obj["x"])
            y = gr["f"](x)
            if not math.isfinite(y):
                raise GeometryError(f"point '{oid}': the graph '{obj['graph']}' is undefined at x = {x}")
            sc.points[oid] = np.array([x, y])
        elif t == "tangent_to_graph":
            gr = sc.graph(obj["graph"])
            x = num(obj["x"])
            y, m = gr["f"](x), derivative(gr["f"], x)
            if not (math.isfinite(y) and math.isfinite(m)):
                raise GeometryError(f"tangent '{oid}': graph '{obj['graph']}' is not differentiable at x = {x}")
            sc.lines[oid] = {"kind": "line", "p": np.array([x, y]), "q": np.array([x + 1, y + m])}
        elif t == "angle_bisector":
            V = sc.point(obj["vertex"])
            d = unit(sc.point(obj["from"]) - V) + unit(sc.point(obj["to"]) - V)
            sc.lines[oid] = {"kind": "line", "p": V, "q": V + unit(d)}
        elif t == "vector":
            sc.lines[oid] = {"kind": "vector", "p": sc.point(obj["from"]), "q": sc.point(obj["to"])}
        elif t == "region" and "boundary" in obj:
            sc.regions[oid] = boundary_polygon(sc, obj)
        elif t == "region":
            lo, hi = num(obj["from_x"]), num(obj["to_x"])
            xs = np.linspace(lo, hi, 400)
            y1, y2 = curve_y(sc, obj["between"][0], xs), curve_y(sc, obj["between"][1], xs)
            if not (np.isfinite(y1).all() and np.isfinite(y2).all()):
                raise GeometryError(f"region '{oid}': a boundary is undefined somewhere on [{lo}, {hi}]")
            sc.regions[oid] = [np.array(p) for p in zip(xs, y1)] + [np.array(p) for p in zip(xs[::-1], y2[::-1])]
        elif t in ("incircle", "circumcircle"):
            A, B, C = _tri(sc, obj["of"])
            sc.circles[oid] = (incenter(A, B, C), inradius(A, B, C)) if t == "incircle" else \
                (circumcenter(A, B, C), float(np.hypot(*(A - circumcenter(A, B, C)))))
        elif t == "circle":
            c = sc.point(obj["center"])
            if "radius" in obj:
                r = num(obj["radius"])
            elif "through" in obj:
                r = float(np.hypot(*(sc.point(obj["through"]) - c)))
            else:
                raise GeometryError(f"circle '{oid}' needs 'radius' or 'through'")
            if r <= EPS:
                raise GeometryError(f"circle '{oid}' has non-positive radius")
            sc.circles[oid] = (c, r)
        elif t == "segment":
            sc.lines[oid] = {"kind": "segment", "p": sc.point(obj["from"]), "q": sc.point(obj["to"])}
        elif t == "line":
            a, b = obj["through"]
            sc.lines[oid] = {"kind": "line", "p": sc.point(a), "q": sc.point(b)}
        elif t == "ray":
            sc.lines[oid] = {"kind": "ray", "p": sc.point(obj["from"]), "q": sc.point(obj["through"])}
        elif t == "polygon":
            if len(obj["vertices"]) < 3:
                raise GeometryError(f"polygon '{oid}' needs at least 3 vertices")
            sc.polygons[oid] = [sc.point(v) for v in obj["vertices"]]
        elif t in ("perpendicular", "parallel"):   # line through a point, perpendicular/parallel to a line
            P = sc.point(obj["through"])
            d = sc.direction(obj["to"])
            sc.lines[oid] = {"kind": "line", "p": P, "q": P + (rot90(d) if t == "perpendicular" else d)}
        elif t == "tangent_line":
            c, r = sc.circle(obj["circle"])
            A = sc.point(obj["at"])
            if abs(float(np.hypot(*(A - c))) - r) > 1e-6 * max(1.0, r):
                raise GeometryError(f"tangent_line '{oid}': '{obj['at']}' is not on the circle")
            sc.lines[oid] = {"kind": "tangent_line", "p": A, "q": A + rot90(unit(A - c)),
                             "circle": obj["circle"]}
        else:
            raise GeometryError(f"unknown object type '{t}'")

    for d in sc.decor:  # fail early on bad references
        if d["type"] == "angle":
            for key in ("vertex", "from", "to"):
                sc.point(d[key])
        else:
            sc.circle(d["circle"]); sc.point(d["from"]); sc.point(d["to"])
    return sc
