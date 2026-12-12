"""Manual editing of a figure, without the model: the spec's elements as table rows, and the edited
rows applied back to the spec. Only display properties change (label text and side, line type,
colour, fill, visibility); positions never move, so the figure's mathematical checks stay valid.
"""
import copy
import os

# kinds of elements, by spec type (2D and 3D)
KIND = {
    "segment": "szakasz", "segment3d": "szakasz", "line": "egyenes", "ray": "félegyenes", "vector": "vektor",
    "tangent": "érintő", "circle": "kör", "incircle": "kör", "circumcircle": "kör", "circle3d": "kör", "arc": "ív",
    "polygon": "sokszög", "polygon3d": "sokszög", "section3d": "metszet", "region": "tartomány",
    "graph": "grafikon", "angle": "szög", "angle3d": "szög", "plane3d": "sík", "interval": "intervallum", "number_points": "pontok",
}
SKIP = {"axes", "venn", "cube", "cuboid", "prism", "regular_prism", "pyramid", "regular_pyramid", "frustum",
        "cylinder", "cone", "frustum_cone", "sphere"}
LINE_LIKE = {"segment", "segment3d", "line", "ray", "vector", "tangent", "circle", "incircle", "circumcircle",
             "circle3d", "arc", "graph"}
SIDED = {"segment", "segment3d", "line", "ray", "vector"}
FILLABLE = {"polygon", "polygon3d", "section3d", "region", "circle", "incircle", "circumcircle"}

COLOURS = ["fekete", "piros", "zöld", "kék"]
ROLE_OF = {"piros": "highlight", "zöld": "highlight_green", "kék": "highlight_blue"}
COLOUR_OF = {v: k for k, v in ROLE_OF.items()}
FILLS = ["nincs", "piros", "zöld", "kék", "szürke"]
FILL_NAME = {"piros": "red", "zöld": "green", "kék": "blue", "szürke": "gray"}
FILL_OF = {v: k for k, v in FILL_NAME.items()}
LINES = ["normál", "szaggatott", "vékony"]
SIDES = ["auto", "másik oldal"]       # the other side of where the label would go
COLUMNS = ["Elem", "Típus", "Felirat", "Felirat oldala", "Vonal", "Szín", "Kitöltés", "Látható"]


GREEK = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "varepsilon": "ε", "epsilon": "ε", "zeta": "ζ",
         "eta": "η", "vartheta": "ϑ", "theta": "θ", "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν",
         "xi": "ξ", "pi": "π", "varrho": "ϱ", "rho": "ρ", "sigma": "σ", "tau": "τ", "upsilon": "υ", "varphi": "φ",
         "phi": "ϕ", "chi": "χ", "psi": "ψ", "omega": "ω", "Delta": "Δ", "Gamma": "Γ", "Omega": "Ω"}
VALUE = "(érték)"            # an angle labelled with its measured value


PLAIN_MARKS = set(".,:;!?()'\"-–")         # what a label may hold outside $…$ besides letters, digits and spaces


def needs_math(s):
    """True if the text (outside its $…$ formulas) has a sign that only a formula can hold (^ _ \\ = + …)."""
    outside = "".join(str(s).split("$")[0::2])
    return any(not (ch.isalnum() or ch.isspace() or ch in PLAIN_MARKS) for ch in outside)


def to_display(label):
    """A label as a teacher reads and types it: Greek letters as letters, the measured value in words, and a
    label that is a formula (F_1, x^2) between $…$, as the editor asks every sign to be typed."""
    if label is None:
        return ""
    s = str(label)
    if s == "value":
        return VALUE
    for name in sorted(GREEK, key=len, reverse=True):
        s = s.replace("\\" + name, GREEK[name])
    if "$" not in s and needs_math(s):
        s = f"${s}$"
    return s


def from_display(text):
    s = text.strip()
    if s == VALUE:
        return "value"
    if len(s) > 2 and s[0] == "$" and s[-1] == "$" and s.count("$") == 2:
        s = s[1:-1]                    # one formula, the whole label: stored as the model writes it (F_1)
    for name, ch in GREEK.items():
        if ch in s and name not in ("epsilon", "phi"):    # one spelling per letter
            s = s.replace(ch, "{\\" + name + "}")
    return s


def _name(o):
    t = o.get("type")
    if t in ("angle", "angle3d"):
        return f"∠{o.get('from', '')}{o.get('vertex', '')}{o.get('to', '')}"
    if t in ("segment", "segment3d", "vector") and "from" in o:
        return f"{o['from']}{o['to']}"
    if t in ("polygon", "polygon3d") and o.get("vertices"):
        return "".join(o["vertices"])
    return str(o.get("id", t))


def _is_point(o):
    return o.get("type") not in KIND and o.get("type") not in SKIP and "id" in o


def _shown_or_labelled(o):
    """Hidden helpers without a label (construction points and lines) are not part of the picture."""
    return not (o.get("show", True) is False and o.get("label") is None)


SOLID_TYPES = {"cube", "cuboid", "prism", "regular_prism", "pyramid", "regular_pyramid", "frustum"}
ROUND_TYPES = {"cylinder", "cone", "frustum_cone", "sphere"}
SOLID_NAMES = {"cube": "kocka", "cuboid": "téglatest", "prism": "hasáb", "regular_prism": "hasáb", "pyramid": "gúla",
               "regular_pyramid": "gúla", "frustum": "csonkagúla", "cylinder": "henger", "cone": "kúp",
               "frustum_cone": "csonkakúp", "sphere": "gömb"}

COLUMNS = ["Elem", "Típus", "Megjelenés", "Szín", "Felirat", "Felirat színe", "Felirat helye", "Ív", "Méret", "Jelölés"]
ARCS = ["egyszeres", "kétszeres", "háromszoros"]      # an angle mark's arcs (Ív)
ARC_N = {v: i + 1 for i, v in enumerate(ARCS)}
TICKS = ["nincs", "egy vonás", "két vonás", "három vonás"]   # a side's equal-length marks (Jelölés)
TICK_N = {v: i for i, v in enumerate(TICKS)}
APPEAR_POINT = ["pöttyel", "pötty nélkül"]          # hiding a point: no dot and no label
BY_VISIBILITY = "takarás szerint"          # a solid's edge: dashed when hidden behind the solid
APPEAR_LINE = ["normál", "szaggatott", "vékony", "rejtett", BY_VISIBILITY]
APPEAR_AREA = ["kitöltéssel", "kitöltés nélkül"]     # hiding an area: no fill, no name, sides hidden
APPEARANCES = APPEAR_POINT + APPEAR_LINE + APPEAR_AREA
COLOURS = ["fekete", "piros", "zöld", "kék", "szürke"]                  # szürke: fills only
LABEL_COLOURS = ["fekete", "piros", "zöld", "kék"]
SIDES = ["auto", "másik oldal"]
LABEL_COLOR_OF = {"fekete": "black", "piros": "red", "zöld": "green", "kék": "blue"}
HU_LABEL_COLOR = {v: k for k, v in LABEL_COLOR_OF.items()}
LINE_TYPES = {"segment", "segment3d", "line", "ray", "vector", "tangent", "circle", "incircle", "circumcircle",
              "circle3d", "arc", "graph", "angle", "angle3d", "plane3d", "interval", "number_points"}
STRAIGHT = {"segment", "segment3d", "line", "ray", "vector", "tangent"}
ANGLES = {"angle", "angle3d"}                   # angle marks: their own kind (szög), drawn like lines
APPEAR_ANGLE = ["normál", "szaggatott", "vékony", "rejtett"]
AREA_TYPES = {"polygon", "polygon3d", "section3d", "region"}
CIRCLES = {"circle", "incircle", "circumcircle"}


def _size_text(v):
    """An angle mark's own radius as the editor shows it ("" = the program's size)."""
    if not isinstance(v, (int, float)) or v <= 0:
        return ""
    return str(int(round(v))) if abs(v - round(v)) < 1e-6 else f"{v:.1f}"


def _size_value(v):
    """The radius typed or dragged in the editor (points, 4 to 120), or None: the program's size."""
    try:
        x = float(str(v).replace(",", ".")) if v not in (None, "") else None
    except ValueError:
        return None
    return None if x is None or x <= 0 else round(min(120.0, max(4.0, x)), 1)


def _colour(role):
    return COLOUR_OF.get(role, "fekete")


def _label_colour(o, default_colour):
    return HU_LABEL_COLOR.get(o.get("label_color"), default_colour if default_colour in LABEL_COLOURS else "fekete")


def _line_look(d, auto=False):
    if d.get("show", True) is False:
        return "rejtett"
    if auto and "dashed" not in d and not d.get("thin"):
        return BY_VISIBILITY
    return "szaggatott" if d.get("dashed") or d.get("role") == "auxiliary" else "vékony" if d.get("thin") else "normál"


def _solid_parts(spec):
    """Vertices and edges of the spec's polyhedra, named points of its round solids (built in 3D)."""
    try:
        import solid as _solid
        sc = _solid.build_scene3d(spec)
    except Exception:            # noqa: BLE001 - the table then shows the objects only
        return {}
    parts = {}
    for i, o in enumerate(spec.get("objects", [])):
        s = sc.solids.get(o.get("id"))
        if s is None:
            continue
        if o.get("type") in SOLID_TYPES:
            parts[i] = (list(s.names), [(a, b) for a, b, _ in s.edges()])
        else:
            names = [o[k] for k in ("base_center", "top_center", "apex", "center_name") if isinstance(o.get(k), str)]
            parts[i] = (names, [])
    return parts


def rows(spec, gray_filled=None, dots=None, axes=None, right=None):
    """The table: everything the figure consists of, hidden parts too (they can be shown again), each
    as a point (pont), a line (vonal: segments, lines, sides, edges, circles, graphs), an angle mark (szög) or an
    area (terület: shapes to fill, circles' discs). "_k" says which part a row edits. Cells that do not
    apply are None and are ignored. gray_filled: for a black-and-white figure, the shapes that drawing
    filled (the table then shows what is seen); dots: the points that are drawn with a dot; right: the
    angles of 90 degrees (their sign has no arcs to choose)."""
    dots, right_angles = dots or set(), right or set()
    out = []
    objs = spec.get("objects", [])
    own_segments = {frozenset((o["from"], o["to"])) for o in objs if o.get("type") == "segment" and "from" in o}
    parts = _solid_parts(spec) if spec.get("dimension") == 3 else {}

    def add(k, name, kind, look, colour, label, label_colour, side, **more):
        out.append({"_k": k, "Elem": name, "Típus": kind, "Megjelenés": look, "Szín": colour, "Felirat": label,
                    "Felirat színe": label_colour, "Felirat helye": side, "Ív": None, "Méret": None, "Jelölés": None,
                    **more})

    for i, o in enumerate(objs):
        t = o.get("type")
        if t == "venn":                                         # a set figure: names, unknowns, the shading
            labels = o.get("set_labels") or {}
            for s in o.get("sets", []):
                add(f"{i}:set:{s}", f"{s} halmaz", "halmaz", None, None, to_display(labels.get(s, s)), None, None)
            if o.get("universe"):
                add(f"{i}:universe", "alaphalmaz", "halmaz", None, None,
                    to_display(o.get("universe_label", o["universe"])), None, None)
            for code, entry in (o.get("regions") or {}).items():
                text = entry.get("text") if isinstance(entry, dict) else entry
                if text is None or not any(ch.isalpha() for ch in str(text)):
                    continue                                    # numbers and elements are the given data
                where = "∩".join(code) if code else "a halmazokon kívül"
                add(f"{i}:region:{code}", f"{text} ({where})", "halmaz", None, None, to_display(text), None, None)
            add(f"{i}:shade", "kitöltés", "halmaz", None, FILL_OF.get(o.get("fill_color", "red"), "piros"),
                None, None, None)
            continue
        hidden = o.get("show", True) is False
        if t not in SKIP:
            if "label" in o:
                label = to_display(o["label"])
            else:
                label = str(o["id"]) if _is_point(o) else ""     # a point without a label shows its name
            colour = _colour(o.get("role", "given"))
            if _is_point(o):                                        # hidden: no dot, no label (as it is seen)
                add(str(i), _name(o), "pont", "pöttyel" if not hidden and o.get("id") in dots else "pötty nélkül",
                    colour, "" if hidden else label, _label_colour(o, colour), None)
            elif t in AREA_TYPES:
                filled = o.get("fill", True)
                fill_colour = FILL_OF.get(o.get("fill_color", "red"), "piros")
                if gray_filled is not None:
                    filled, fill_colour = o.get("id") in gray_filled, "szürke"
                add(str(i), _name(o), "terület", "kitöltéssel" if filled and not hidden else "kitöltés nélkül",
                    fill_colour, "" if hidden else label, _label_colour(o, fill_colour), None)
            elif t in LINE_TYPES:
                more = {}
                if t == "angle":                     # a plane angle's mark: its arcs and its size (radius, points)
                    right = o.get("mark") == "right" or (o.get("mark", "auto") == "auto" and o.get("id") in right_angles)
                    more["Ív"] = None if right else ARCS[min(3, max(1, int(o.get("arcs", 1) or 1))) - 1]
                    more["Méret"] = _size_text(o.get("radius_pt"))
                if t in ("segment", "segment3d") and o.get("ticks"):      # equal-length marks: can be taken off
                    more["Jelölés"] = TICKS[min(3, int(o["ticks"]))]
                add(str(i), _name(o) + (" (kör)" if t in CIRCLES or t == "circle3d" else ""),
                    "szög" if t in ANGLES else "vonal", _line_look(o),
                    colour, label, _label_colour(o, colour),
                    ("másik oldal" if o.get("label_flip") else "auto") if t in STRAIGHT else None, **more)
                if t in CIRCLES:                                    # its disc, as an area
                    filled = bool(o.get("fill"))
                    fill_colour = FILL_OF.get(o.get("fill_color", "red"), "piros")
                    if gray_filled is not None:
                        filled, fill_colour = o.get("id") in gray_filled, "szürke"
                    add(f"{i}:disc", f"{_name(o)} (körlap)", "terület", "kitöltéssel" if filled else "kitöltés nélkül",
                        fill_colour, None, None, None)
            if t == "polygon":                                      # its sides, as lines
                sides = o.get("sides") or {}
                for a, b in zip(o.get("vertices", []), o.get("vertices", [])[1:] + o.get("vertices", [])[:1]):
                    if frozenset((a, b)) in own_segments:
                        continue                                    # the segment's own row covers it
                    so = next((sides[k] for k in (a + b, b + a) if k in sides), {})
                    scol = _colour(so.get("role", o.get("role", "given")))
                    add(f"{i}:side:{a}{b}", f"{a}{b} (oldal)", "vonal",
                        _line_look({"dashed": so.get("dashed"), "thin": so.get("thin"),
                                    "show": so.get("show", True) and not hidden,     # a hidden shape's sides
                                    "role": so.get("role", o.get("role"))}),
                        scol, to_display(so.get("label")), _label_colour(so, scol),
                        "másik oldal" if so.get("label_flip") else "auto")
        if i in parts:                                              # a solid's vertices and edges
            names, edges = parts[i]
            vn, vr, vs = o.get("vertex_names") or {}, o.get("vertex_roles") or {}, o.get("vertex_style") or {}
            for n in names:
                shown = o.get("vertex_labels") is not False and vn.get(n, n) is not None
                vcol = _colour(vr.get(n, "given"))
                add(f"{i}:vertex:{n}", n, "pont", "pöttyel" if n in (o.get("dots") or []) else "pötty nélkül", vcol,
                    to_display(vn.get(n, n)) if shown else "", _label_colour(vs.get(n) or {}, vcol), None)
            el, er, es = o.get("edge_labels") or {}, o.get("edge_roles") or {}, o.get("edge_style") or {}
            et = o.get("edge_ticks") or {}
            for a, b in edges:
                tk = next((et[k] for k in (a + b, b + a) if k in et), 0)
                lk = next((k for k in (a + b, b + a) if k in el), None)
                rk = next((k for k in (a + b, b + a) if k in er), None)
                sk = next((es[k] for k in (a + b, b + a) if k in es), {})
                ecol = _colour(er[rk] if rk else o.get("role", "given"))
                add(f"{i}:edge:{a}{b}", f"{a}{b} (él)", "vonal", _line_look(sk, auto=True), ecol,
                    to_display(el[lk]) if lk else "", _label_colour(sk, ecol),
                    "másik oldal" if sk.get("label_flip") else "auto",
                    **({"Jelölés": TICKS[min(3, int(tk))]} if tk else {}))
    if axes:                                       # function figures: domain ends and axis marks
        ids = {o.get("id"): i for i, o in enumerate(objs)}
        seen = set()
        for gid, x in axes.get("domain_ends", []):
            i = ids.get(gid)
            if i is None or (gid, mark_key(x)) in seen:
                continue
            seen.add((gid, mark_key(x)))
            ds = (objs[i].get("domain_lines") or {}).get(mark_key(x)) or {}
            add(f"{i}:dline:{mark_key(x)}", f"x = {mark_key(x).replace('.', ',')} ({gid} határa)", "határ",
                "rejtett" if ds.get("show") is False else "látható", _colour(ds.get("role", "given")), None, None, None)
        ai = next((i for i, o in enumerate(objs) if o.get("type") == "axes"), None)
        if ai is not None:
            marks = objs[ai].get("marks") or {}
            for axis, val, default_colour in axes.get("marks", []):
                key = f"{axis}:{mark_key(val)}"
                m = marks.get(key) or {}
                shown_val = mark_key(val).replace(".", ",")
                add(f"{ai}:mark:{key}", f"{axis} = {shown_val}", "tengely",
                    "rejtett" if m.get("tick") is False else "látható",
                    HU_LABEL_COLOR.get(m.get("tick_color"), "fekete"),
                    to_display(m.get("text", shown_val)), HU_LABEL_COLOR.get(m.get("label_color"), default_colour), None)
    if gray_filled is not None:                    # a black-and-white figure: black lines and labels, as seen
        for r in out:
            if r["Típus"] != "terület" and r["Szín"] is not None:
                r["Szín"] = "fekete"
            if r["Felirat színe"] is not None:
                r["Felirat színe"] = "fekete"
    return out


def _polygon_side_shown(spec, a, b, shown):
    """The sides of the spec's polygons that run from a to b: hidden (shown False) or drawn again."""
    for p in spec.get("objects", []):
        vs = p.get("vertices") or []
        if p.get("type") != "polygon" or a not in vs or b not in vs:
            continue
        for x, y in zip(vs, vs[1:] + vs[:1]):
            if {x, y} != {a, b}:
                continue
            sides = p.setdefault("sides", {})
            key = next((k for k in (x + y, y + x) if k in sides), x + y)
            side = sides.setdefault(key, {})
            if shown:
                side.pop("show", None)
            else:
                side["show"] = False
            if not side:
                del sides[key]
            if not sides:
                del p["sides"]


def _settle_label_colour(target, final, element_colour):
    """What the table shows is what you get: the label gets its own colour only if it differs from the
    one it takes by default (its element's colour); otherwise it keeps following its element."""
    if final not in LABEL_COLOURS:
        return
    default = element_colour if element_colour in LABEL_COLOURS else "fekete"
    if final != default:
        target["label_color"] = LABEL_COLOR_OF[final]
    else:
        target.pop("label_color", None)


APPEAR_SHOWN = ["látható", "rejtett"]
TABLES = [("halmaz", "Halmazábra", None, ["piros", "zöld", "kék", "szürke"], False),
          ("pont", "Pontok", APPEAR_POINT, ["fekete", "piros", "zöld", "kék"], False),
          ("vonal", "Vonalak", APPEAR_LINE, ["fekete", "piros", "zöld", "kék"], True),
          ("szög", "Szögek", APPEAR_ANGLE, ["fekete", "piros", "zöld", "kék"], False),
          ("terület", "Területek", APPEAR_AREA, ["piros", "zöld", "kék", "szürke"], False),
          ("határ", "Határvonalak", APPEAR_SHOWN, ["fekete", "piros", "zöld", "kék"], False),
          ("tengely", "Tengelypontok", APPEAR_SHOWN, ["fekete", "piros", "zöld", "kék"], False)]
TABLE_COLUMNS = ["Elem", "Megjelenés", "Szín", "Felirat", "Felirat színe"]


# what the options look like in the tables (display only: the stored values stay the plain words)
DISPLAY = {"pöttyel": "● pöttyel", "pötty nélkül": "○ pötty nélkül",
           "normál": "━ normál", "szaggatott": "┅ szaggatott", "vékony": "─ vékony",
           BY_VISIBILITY: "⋯ " + BY_VISIBILITY,
           "kitöltéssel": "■ kitöltéssel", "kitöltés nélkül": "□ kitöltés nélkül",
           "rejtett": "⊘ rejtett", "látható": "◉ látható",
           "fekete": "⬛ fekete", "piros": "🟥 piros", "zöld": "🟩 zöld", "kék": "🟦 kék", "szürke": "⬜️ szürke"}


def shown(value):
    return DISPLAY.get(value, value)


def split(rows_):
    """The rows by type, for the three tables (points, lines, areas)."""
    return {kind: [r for r in rows_ if r["Típus"] == kind] for kind, *_ in TABLES}


def merge(rows_, edited):
    """Put the three tables' edited cells back into whole rows (columns a table does not show keep
    their values)."""
    by_k = {r["_k"]: dict(r) for r in rows_}
    for k, cells in edited.items():
        if k in by_k:
            # an empty cell comes back from the table as NaN (a float): it means "nothing"
            by_k[k].update({c: (None if isinstance(v, float) and v != v else v)
                            for c, v in cells.items() if c in COLUMNS})
    return [by_k[r["_k"]] for r in rows_]


def _role_of(colour):
    return "given" if colour in ("fekete", "szürke") else ROLE_OF[colour]


def apply(spec, before, after, explicit=False):
    """The spec with the edited rows applied, and a short description of every change (Hungarian).
    explicit: write every row's colours, changed or not (a black-and-white figure becomes an ordinary
    figure with black lines and grey fills, so one element can be recoloured). A choice that does not
    fit a row's type (a dashed point, say) is ignored."""
    new = copy.deepcopy(spec)
    changes = []
    old_by_k = {r["_k"]: r for r in before}
    unhidden = set()                                  # hidden polygons shown again in this edit
    for r in after:
        k = str(r.get("_k"))
        if k not in old_by_k:
            continue
        old = old_by_k[k]
        name, kind = old["Elem"], old["Típus"]

        def changed(col):
            return old.get(col) is not None and r.get(col) is not None and r[col] != old[col]
        if kind in ("határ", "tengely"):
            parts = k.split(":")
            o = new["objects"][int(parts[0])]
            if kind == "határ":                                 # a domain-end line: shown or hidden, colour
                d = o.setdefault("domain_lines", {}).setdefault(parts[2], {})
                if changed("Megjelenés") and r["Megjelenés"] in APPEAR_SHOWN:
                    d["show"] = r["Megjelenés"] == "látható"
                    changes.append(f"{name}: {r['Megjelenés']}")
                if changed("Szín") and r["Szín"] in LABEL_COLOURS:
                    d["role"] = _role_of(r["Szín"]) if r["Szín"] != "fekete" else "auxiliary"
                    changes.append(f"{name}: {r['Szín']}")
                if d.get("role") == "auxiliary":
                    d.pop("role")
                if d.get("show") is True:
                    d.pop("show")
                if not d:
                    o["domain_lines"].pop(parts[2])
                if not o["domain_lines"]:
                    o.pop("domain_lines")
            else:                                               # an axis mark: its tick and its label
                key = ":".join(parts[2:])
                m = o.setdefault("marks", {}).setdefault(key, {})
                if changed("Megjelenés") and r["Megjelenés"] in APPEAR_SHOWN:
                    m["tick"] = r["Megjelenés"] == "látható"
                    changes.append(f"{name}: jelölés {r['Megjelenés']}")
                if changed("Szín") and r["Szín"] in LABEL_COLOURS:
                    m["tick_color"] = LABEL_COLOR_OF[r["Szín"]]
                    changes.append(f"{name}: jelölés {r['Szín']}")
                text = (r.get("Felirat") or "").strip()
                if text != (old.get("Felirat") or "").strip():
                    m["text"] = from_display(text)
                    changes.append(f"{name}: felirat {'„' + text + '”' if text else 'nélkül'}")
                if changed("Felirat színe") and r["Felirat színe"] in LABEL_COLOURS:
                    m["label_color"] = LABEL_COLOR_OF[r["Felirat színe"]]
                    changes.append(f"{name}: felirat {r['Felirat színe']}")
                if m.get("tick") is True:
                    m.pop("tick")
                if not m:
                    o["marks"].pop(key)
                if not o["marks"]:
                    o.pop("marks")
            continue
        if kind == "halmaz":                                    # a set figure's names, unknowns, shading
            parts = k.split(":")
            o = new["objects"][int(parts[0])]
            text = (r.get("Felirat") or "").strip()
            if old["Felirat"] is not None and text != (old["Felirat"] or "").strip():
                value = from_display(text)
                if parts[1] == "set":
                    o.setdefault("set_labels", {})[parts[2]] = value
                elif parts[1] == "universe":
                    o["universe_label"] = value
                elif parts[1] == "region":
                    code = parts[2] if len(parts) > 2 else ""
                    entry = o["regions"][code]
                    if isinstance(entry, dict):
                        entry["text"] = value
                    else:
                        o["regions"][code] = value
                changes.append(f"{name}: felirat {'„' + text + '”' if text else 'nélkül'}")
            if parts[1] == "shade" and changed("Szín") and r["Szín"] in FILL_NAME:
                if r["Szín"] == "piros":
                    o.pop("fill_color", None)
                else:
                    o["fill_color"] = FILL_NAME[r["Szín"]]
                changes.append(f"kitöltés: {r['Szín']}")
            continue
        look = r.get("Megjelenés")
        valid = {"pont": APPEAR_POINT, "vonal": APPEAR_LINE, "szög": APPEAR_ANGLE, "terület": APPEAR_AREA}[kind]
        look_changed = changed("Megjelenés") and look in valid
        colour_now = r.get("Szín") if r.get("Szín") in COLOURS else old["Szín"]
        colour_set = old["Szín"] is not None and colour_now != old["Szín"] or (explicit and old["Szín"] is not None)
        text = (r.get("Felirat") or "").strip()
        label_changed = old["Felirat"] is not None and text != (old["Felirat"] or "").strip()
        lcol_changed = changed("Felirat színe") and r["Felirat színe"] in LABEL_COLOURS
        parts = k.split(":")
        o = new["objects"][int(parts[0])]
        part = parts[1] if len(parts) > 1 else None
        arcs_changed = changed("Ív") and r["Ív"] in ARC_N
        size_now = _size_value(r.get("Méret"))
        size_changed = old.get("Méret") is not None and size_now != _size_value(old["Méret"])
        ticks_changed = changed("Jelölés") and r["Jelölés"] in TICK_N

        if part is None:                                          # an object of its own
            was_hidden = o.get("show", True) is False
            if kind in ("pont", "terület") and was_hidden and (look_changed or (label_changed and text)):
                o.pop("show", None)                               # shown again: a dot or fill chosen, or a label typed
                if kind == "pont":
                    o["marker"] = look == "pöttyel"
                else:
                    o["fill"] = look == "kitöltéssel"
                    if o.get("type") == "polygon":
                        unhidden.add(parts[0])
            if look_changed:
                o.pop("show", None)
                if o.get("type") == "segment" and "from" in o:
                    # a polygon draws a side itself when the segment on it is hidden: hide or show that side too
                    _polygon_side_shown(new, o["from"], o["to"], look != "rejtett")
                if look == "rejtett":
                    o["show"] = False
                elif kind == "pont":
                    o["marker"] = look == "pöttyel"
                elif kind in ("vonal", "szög"):                   # (takarás szerint: only edges; plain here)
                    o.pop("dashed", None)
                    o.pop("thin", None)
                    if o.get("role") == "auxiliary":
                        o["role"] = "given"
                    if look == "szaggatott":
                        o["dashed"] = True
                    elif look == "vékony":
                        o["thin"] = True
                else:
                    o["fill"] = look == "kitöltéssel"
                    if o.get("type") == "region" and look == "kitöltés nélkül":
                        o["show"] = False                     # a region is nothing but its fill
            if colour_set:
                if kind == "terület":
                    if colour_now == "piros":
                        o.pop("fill_color", None)
                    else:
                        o["fill_color"] = FILL_NAME.get(colour_now, "red") if colour_now != "fekete" else "gray"
                elif colour_now in ROLE_OF or colour_now in ("fekete", "szürke"):
                    if colour_now in ("fekete", "szürke"):
                        if str(o.get("role", "")).startswith("highlight"):
                            o["role"] = "given"
                    else:
                        o["role"] = ROLE_OF[colour_now]
            if label_changed:
                o["label"] = from_display(text) if text else None
            if old["Felirat színe"] is not None and (lcol_changed or colour_set):
                _settle_label_colour(o, r.get("Felirat színe"), colour_now)
            if changed("Felirat helye"):
                if r["Felirat helye"] == "másik oldal":
                    o["label_flip"] = True
                else:
                    o.pop("label_flip", None)
            if arcs_changed:                                      # an angle mark: one, two or three arcs
                if ARC_N[r["Ív"]] == 1:
                    o.pop("arcs", None)
                else:
                    o["arcs"] = ARC_N[r["Ív"]]
            if size_changed:                                      # its radius in points; none: the program's size
                if size_now is None:
                    o.pop("radius_pt", None)
                else:
                    o["radius_pt"] = size_now
            if ticks_changed:                                     # a segment's equal-length marks
                if TICK_N[r["Jelölés"]]:
                    o["ticks"] = TICK_N[r["Jelölés"]]
                else:
                    o.pop("ticks", None)
        elif part == "disc":                                      # a circle's disc
            if look_changed and look != "rejtett":
                o["fill"] = look == "kitöltéssel"
            if colour_set and o.get("fill"):
                if colour_now == "piros":
                    o.pop("fill_color", None)
                else:
                    o["fill_color"] = FILL_NAME.get(colour_now, "red") if colour_now != "fekete" else "gray"
        elif part == "side":                                      # a polygon's side
            ab = parts[2]
            sides = o.setdefault("sides", {})
            so = sides.setdefault(ab, {})
            if look_changed:
                so.pop("dashed", None)
                so.pop("thin", None)
                so["show"] = look != "rejtett"
                if look == "szaggatott":
                    so["dashed"] = True
                elif look == "vékony":
                    so["thin"] = True
            if colour_set:
                so["role"] = _role_of(colour_now)
            if label_changed:
                so["label"] = from_display(text) if text else None
            if old["Felirat színe"] is not None and (lcol_changed or colour_set):
                _settle_label_colour(so, r.get("Felirat színe"), colour_now)
            if changed("Felirat helye"):
                so["label_flip"] = r["Felirat helye"] == "másik oldal"
            if not so:
                sides.pop(ab)
            if not sides:
                o.pop("sides")
        elif part == "edge":                                      # a solid's edge
            ab = parts[2]
            es = o.setdefault("edge_style", {})
            sk = es.setdefault(ab, {})
            if look_changed:
                sk.pop("dashed", None)
                sk.pop("thin", None)
                sk["show"] = look != "rejtett"
                if look == "normál":
                    sk["dashed"] = False
                elif look == "szaggatott":
                    sk["dashed"] = True
                elif look == "vékony":
                    sk["thin"] = True                                 # takarás szerint: as the visibility says
            if colour_set:
                er = o.setdefault("edge_roles", {})
                for kk in (ab, ab[::-1]):
                    er.pop(kk, None)
                er[ab] = _role_of(colour_now)
            if label_changed:
                el = o.setdefault("edge_labels", {})
                for kk in (ab, ab[::-1]):
                    el.pop(kk, None)
                if text:
                    el[ab] = from_display(text)
            if old["Felirat színe"] is not None and (lcol_changed or colour_set):
                _settle_label_colour(sk, r.get("Felirat színe"), colour_now)
            if changed("Felirat helye"):
                sk["label_flip"] = r["Felirat helye"] == "másik oldal"
            if ticks_changed:                                     # the edge's equal-length marks
                et = o.setdefault("edge_ticks", {})
                for kk in (ab, ab[::-1]):
                    et.pop(kk, None)
                if TICK_N[r["Jelölés"]]:
                    et[ab] = TICK_N[r["Jelölés"]]
                if not et:
                    o.pop("edge_ticks")
            if sk == {"show": True}:
                sk.clear()
            if not sk:
                es.pop(ab)
            if not es:
                o.pop("edge_style")
        elif part == "vertex":                                    # a solid's vertex
            n = parts[2]
            vn = o.setdefault("vertex_names", {})
            if label_changed and o.get("vertex_labels") is False:
                o.pop("vertex_labels")                            # names were off for the whole solid
                for other in [p.split(":")[2] for p in old_by_k if p.startswith(parts[0] + ":vertex:")]:
                    vn.setdefault(other, None)
            if label_changed:
                vn[n] = from_display(text) if text else None
            if look_changed:
                dots = [d for d in (o.get("dots") or []) if d != n]
                if look == "pöttyel":
                    dots.append(n)
                o["dots"] = dots
            if colour_set:
                o.setdefault("vertex_roles", {})[n] = _role_of(colour_now)
            if old["Felirat színe"] is not None and (lcol_changed or colour_set):
                vst = o.setdefault("vertex_style", {}).setdefault(n, {})
                _settle_label_colour(vst, r.get("Felirat színe"), colour_now)
                if not vst:
                    o["vertex_style"].pop(n)
                if not o["vertex_style"]:
                    o.pop("vertex_style")
            if not vn:
                o.pop("vertex_names")

        if look_changed:
            changes.append(f"{name}: {look}")
        if old["Szín"] is not None and colour_now != old["Szín"]:
            changes.append(f"{name}: {colour_now}")
        if label_changed:
            changes.append(f"{name}: felirat {'„' + text + '”' if text else 'nélkül'}")
        if lcol_changed:
            changes.append(f"{name}: felirat {r['Felirat színe']}")
        if changed("Felirat helye"):
            changes.append(f"{name}: felirat {'a másik oldalon' if r['Felirat helye'] == 'másik oldal' else 'helye automatikus'}")
        if arcs_changed:
            changes.append(f"{name}: {r['Ív']} ív")
        if size_changed:
            changes.append(f"{name}: " + ("ív mérete automatikus" if size_now is None else f"ív mérete {_size_text(size_now)}"))
        if ticks_changed:
            changes.append(f"{name}: jelölés {r['Jelölés']}")
    finals = {str(r.get("_k")): r for r in after}
    for i in unhidden:
        o = new["objects"][int(i)]
        for k, r in finals.items():
            if k.startswith(f"{i}:side:") and r.get("Megjelenés") == "rejtett":
                o.setdefault("sides", {}).setdefault(k.split(":")[2], {})["show"] = False
    return new, changes


def mark_key(v):
    v = float(v)
    return str(int(round(v))) if abs(v - round(v)) < 1e-9 else f"{v:g}"


def axis_info(spec, style):
    """What a function figure puts on its axes, as the renderer draws it: the numbered marks (with their
    default label colour) and the domain-end lines. Drawn once to a scratch file."""
    import tempfile
    try:
        import render as _render
        from engine import process_spec
        with tempfile.TemporaryDirectory() as tmp:
            process_spec(spec, style, os.path.join(tmp, "a"), human=True)
        drawn = dict(_render.LAST_DRAWN)
    except Exception:            # noqa: BLE001 - then no axis tables
        return {"marks": [], "domain_ends": []}
    roles = style["roles"]
    by_hex = {roles[r]["color"].lower(): name for r, name in (("highlight", "piros"), ("highlight_green", "zöld"),
                                                               ("highlight_blue", "kék"))}
    marks = [(axis, val, by_hex.get(str(col).lower(), "fekete") if col else "fekete") for axis, val, col in drawn["marks"]]
    return {"marks": marks, "domain_ends": drawn["domain_ends"]}


def right_angles_of(spec, style):
    """The plane angle marks of 90 degrees (drawn as the right-angle sign: arc and dot)."""
    if spec.get("dimension") == 3 or not any(o.get("type") == "angle" for o in spec.get("objects", [])):
        return set()
    try:
        import engine as _engine
        import numpy as np
        _, sc = _engine.solve(spec, style["checks"])
        out = set()
        for o in spec.get("objects", []):
            if o.get("type") != "angle" or "id" not in o:
                continue
            V = sc.point(o["vertex"])
            u, w = sc.point(o["from"]) - V, sc.point(o["to"]) - V
            if abs(float(np.dot(u, w))) < 1e-3 * float(np.hypot(*u)) * float(np.hypot(*w)):
                out.add(o["id"])
        return out
    except Exception:            # noqa: BLE001 - then every angle shows its arcs
        return set()


def dots_of(spec, style):
    """Which points the figure draws with a dot (the renderer's own rules), for the Megjelenés column."""
    try:
        import render as _render
        if spec.get("dimension") == 3:
            import solid as _solid
            _, sc = _solid.solve3d(spec, style["checks"])
        else:
            import engine as _engine
            _, sc = _engine.solve(spec, style["checks"])
        R = _render.Renderer(sc, style)
        return {pid for pid in sc.points if sc.visible(pid) and R._wants_dot(pid)}
    except Exception:            # noqa: BLE001 - then points show "pötty nélkül" until set
        return set()
