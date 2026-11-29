"""Set theory: Venn diagrams with one to three sets.

A region is named by the sets it lies in: with sets A, B, C, "AB" is the part inside A and B
but outside C, "ABC" the middle, "" the part of the universe outside every set.
Set expressions use ∪ ∩ \\ and ' (complement), with parentheses, e.g. "A∩(B∪C)", "(A∪B)'".
The universe's name (e.g. "H") stands for the whole universe.
"""
import itertools
import re

from shapely.geometry import Point, box
from shapely.ops import polylabel, unary_union

# standard layouts in a 10 x 7 universe: circle centres and radius
LAYOUTS = {
    1: ([(5.0, 3.5)], 2.4),
    2: ([(3.8, 3.5), (6.2, 3.5)], 2.3),
    3: ([(3.9, 4.25), (6.1, 4.25), (5.0, 2.4)], 2.05),
}
UNIVERSE = (0.0, 0.0, 10.0, 7.0)


class SetExprError(ValueError):
    pass


def layout(obj):
    sets = obj["sets"]
    if not 1 <= len(sets) <= 3:
        raise SetExprError("a Venn diagram has 1, 2 or 3 sets")
    centres, r = LAYOUTS[len(sets)]
    return dict(zip(sets, centres)), r


def region_codes(sets):
    """All atomic regions as strings of set names, in a stable order ("" = outside all)."""
    out = []
    for k in range(len(sets), -1, -1):
        for combo in itertools.combinations(sets, k):
            out.append("".join(combo))
    return out


def normalise_code(code, sets):
    code = code.replace("∩", "").replace(" ", "")
    if any(ch not in sets for ch in code):
        raise SetExprError(f"region '{code}' uses a set that is not in {sets}")
    return "".join(s for s in sets if s in code)


# ---------------------------------------------------------------- set expressions
def parse(expr, sets, universe):
    """Turn a set expression into a predicate on region codes."""
    s = (expr.replace("∪", "|").replace("∩", "&").replace("\\", "-").replace("’", "'").replace("′", "'")
         .replace(" ", ""))
    tokens = re.findall(r"[A-Za-z]|[|&\-()']", s)
    if "".join(tokens) != s:
        raise SetExprError(f"cannot read the set expression '{expr}'")
    pos = [0]

    def peek():
        return tokens[pos[0]] if pos[0] < len(tokens) else None

    def take():
        pos[0] += 1
        return tokens[pos[0] - 1]

    def atom():
        t = peek()
        if t == "(":
            take()
            f = union()
            if take() != ")":
                raise SetExprError(f"missing ')' in '{expr}'")
        elif t is not None and t.isalpha():
            take()
            if t == universe:
                f = (lambda code: True)
            elif t in sets:
                f = (lambda code, t=t: t in code)
            else:
                raise SetExprError(f"unknown set '{t}' in '{expr}'")
        else:
            raise SetExprError(f"cannot read the set expression '{expr}'")
        while peek() == "'":
            take()
            f = (lambda code, g=f: not g(code))
        return f

    def intersection():
        f = atom()
        while peek() in ("&", "-"):
            op = take()
            g = atom()
            f = (lambda code, f=f, g=g: f(code) and g(code)) if op == "&" else \
                (lambda code, f=f, g=g: f(code) and not g(code))
        return f

    def union():
        f = intersection()
        while peek() == "|":
            take()
            g = intersection()
            f = (lambda code, f=f, g=g: f(code) or g(code))
        return f

    pred = union()
    if peek() is not None:
        raise SetExprError(f"cannot read the set expression '{expr}'")
    return pred


def regions_of(expr, obj):
    sets = obj["sets"]
    pred = parse(expr, sets, obj.get("universe"))
    return [c for c in region_codes(sets) if pred(c)]


# ---------------------------------------------------------------- region contents
def region_entry(obj, code):
    """(text, value, role) of a region, or None if the region shows nothing."""
    for key, v in (obj.get("regions") or {}).items():
        if normalise_code(key, obj["sets"]) == code:
            if isinstance(v, dict):
                text = v.get("text", "")
                value = v.get("value")
                role = v.get("role")
            else:
                text, value, role = str(v), None, None
            if value is None:
                value = count_of(text, obj.get("content", "counts"))
            return text, value, role
    return None


def count_of(text, content="counts"):
    """How many elements a region stands for. With "counts" the region shows a number;
    with "elements" it lists elements ("2; 4; 6" -> 3, "8" -> 1, "∅" -> 0)."""
    t = str(text).strip()
    if not t or t in ("∅", "\\emptyset", "{}"):
        return 0.0
    if content == "elements":
        return float(len([p for p in t.split(";") if p.strip()]))
    try:
        return float(t.replace(",", "."))
    except ValueError:
        return None              # a letter such as x: needs an explicit "value"


def set_count(obj, expr):
    total = 0.0
    for code in regions_of(expr, obj):
        entry = region_entry(obj, code)
        if entry is None:
            continue
        if entry[1] is None:
            raise SetExprError(f"region '{code or 'outside'}' has no number to count; give it a 'value'")
        total += entry[1]
    return total


# ---------------------------------------------------------------- geometry
def shapes(obj, resolution=96):
    """Shapely geometry of the universe, every circle and every atomic region."""
    centres, r = layout(obj)
    universe = box(*UNIVERSE)
    circles = {s: Point(*c).buffer(r, quad_segs=resolution) for s, c in centres.items()}
    regions = {}
    for code in region_codes(obj["sets"]):
        g = universe
        for s in obj["sets"]:
            g = g.intersection(circles[s]) if s in code else g.difference(circles[s])
        regions[code] = g
    return universe, circles, regions


def shaded(obj, regions):
    expr = obj.get("shade")
    if not expr:
        return None
    parts = [regions[c] for c in regions_of(expr, obj) if not regions[c].is_empty]
    return unary_union(parts) if parts else None


def label_point(geom):
    """The point of a region farthest from its edges (largest piece if it falls apart)."""
    if geom.geom_type == "MultiPolygon":
        geom = max(geom.geoms, key=lambda g: g.area)
    p = polylabel(geom, tolerance=0.01)
    return p.x, p.y
