"""Manual editing of a figure, without the model: the spec's elements as table rows, and the edited
rows applied back to the spec. Only display properties change (label text and side, line type,
colour, fill, visibility); positions never move, so the figure's mathematical checks stay valid.
"""
import copy

# kinds of elements, by spec type (2D and 3D)
KIND = {
    "segment": "szakasz", "segment3d": "szakasz", "line": "egyenes", "ray": "félegyenes", "vector": "vektor",
    "tangent": "érintő", "circle": "kör", "incircle": "kör", "circumcircle": "kör", "circle3d": "kör", "arc": "ív",
    "polygon": "sokszög", "polygon3d": "sokszög", "section3d": "metszet", "region": "tartomány",
    "graph": "grafikon", "angle": "szög", "angle3d": "szög", "plane3d": "sík",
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
FILLS = ["nincs", "piros", "zöld", "kék"]
FILL_NAME = {"piros": "red", "zöld": "green", "kék": "blue"}
FILL_OF = {v: k for k, v in FILL_NAME.items()}
LINES = ["normál", "szaggatott", "vékony"]
SIDES = ["auto", "bal", "jobb"]
SIDE_OF = {"left": "bal", "right": "jobb"}
COLUMNS = ["Elem", "Típus", "Felirat", "Felirat oldala", "Vonal", "Szín", "Kitöltés", "Látható"]


GREEK = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "varepsilon": "ε", "epsilon": "ε", "zeta": "ζ",
         "eta": "η", "vartheta": "ϑ", "theta": "θ", "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν",
         "xi": "ξ", "pi": "π", "varrho": "ϱ", "rho": "ρ", "sigma": "σ", "tau": "τ", "upsilon": "υ", "varphi": "φ",
         "phi": "ϕ", "chi": "χ", "psi": "ψ", "omega": "ω", "Delta": "Δ", "Gamma": "Γ", "Omega": "Ω"}
VALUE = "(érték)"            # an angle labelled with its measured value


def to_display(label):
    """A label as a teacher reads and types it: Greek letters as letters, the measured value in words."""
    if label is None:
        return ""
    s = str(label)
    if s == "value":
        return VALUE
    for name in sorted(GREEK, key=len, reverse=True):
        s = s.replace("\\" + name, GREEK[name])
    return s


def from_display(text):
    s = text.strip()
    if s == VALUE:
        return "value"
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


def rows(spec):
    """The table: one row per element (index = the element's position in spec["objects"]).
    Cells that do not apply to an element are None and are ignored when applying."""
    out = []
    for i, o in enumerate(spec.get("objects", [])):
        t = o.get("type")
        if t in SKIP or not _shown_or_labelled(o):
            continue
        point = _is_point(o)
        if "label" in o:
            label = to_display(o["label"])
        else:
            label = str(o["id"]) if point else ""      # a point without a label shows its name
        role = o.get("role", "given")
        row = {"_i": i, "Elem": _name(o), "Típus": "pont" if point else KIND.get(t, t),
               "Felirat": label,
               "Felirat oldala": SIDE_OF.get(o.get("label_side"), "auto") if t in SIDED else None,
               "Vonal": (("szaggatott" if o.get("dashed") or role == "auxiliary" else
                          "vékony" if o.get("thin") else "normál") if t in LINE_LIKE else None),
               "Szín": COLOUR_OF.get(role, "fekete") if t not in ("region", "plane3d") else None,
               "Kitöltés": None,
               "Látható": o.get("show", True) is not False}
        if t in FILLABLE:
            filled = o.get("fill", t in ("polygon", "polygon3d", "section3d", "region"))
            row["Kitöltés"] = FILL_OF.get(o.get("fill_color", "red"), "piros") if filled else "nincs"
        out.append(row)
    return out


def apply(spec, before, after):
    """The spec with the edited rows applied, and a short description of every change (Hungarian)."""
    new = copy.deepcopy(spec)
    changes = []
    old_by_i = {r["_i"]: r for r in before}
    for r in after:
        i = r.get("_i")
        if i not in old_by_i:
            continue
        old, o = old_by_i[i], new["objects"][i]
        name = old["Elem"]
        if (r.get("Felirat") or "") != (old.get("Felirat") or ""):
            text = (r.get("Felirat") or "").strip()
            o["label"] = from_display(text) if text else None
            changes.append(f"{name}: felirat {'„' + text + '”' if text else 'nélkül'}")
        if old["Felirat oldala"] is not None and r.get("Felirat oldala") and r["Felirat oldala"] != old["Felirat oldala"]:
            side = r["Felirat oldala"]
            if side == "auto":
                o.pop("label_side", None)
            else:
                o["label_side"] = "left" if side == "bal" else "right"
            changes.append(f"{name}: felirat {side} oldalon" if side != "auto" else f"{name}: felirat helye automatikus")
        if old["Vonal"] is not None and r.get("Vonal") and r["Vonal"] != old["Vonal"]:
            line = r["Vonal"]
            o.pop("dashed", None)
            o.pop("thin", None)
            if o.get("role") == "auxiliary":      # the auxiliary role is dashed by itself
                o["role"] = "given"
            if line == "szaggatott":
                o["dashed"] = True
            elif line == "vékony":
                o["thin"] = True
            changes.append(f"{name}: {line} vonal")
        if old["Szín"] is not None and r.get("Szín") and r["Szín"] != old["Szín"]:
            colour = r["Szín"]
            if colour == "fekete":
                if str(o.get("role", "")).startswith("highlight"):
                    o["role"] = "given"
            else:
                o["role"] = ROLE_OF[colour]
            changes.append(f"{name}: {colour}")
        if old["Kitöltés"] is not None and r.get("Kitöltés") and r["Kitöltés"] != old["Kitöltés"]:
            fill = r["Kitöltés"]
            if fill == "nincs":
                if o.get("type") == "region":
                    o["show"] = False
                else:
                    o["fill"] = False
            else:
                o["fill"] = True
                if o.get("type") == "region":
                    o.pop("show", None)
                if fill == "piros":
                    o.pop("fill_color", None)
                else:
                    o["fill_color"] = FILL_NAME[fill]
            changes.append(f"{name}: kitöltés {fill}")
        if bool(r.get("Látható")) != bool(old["Látható"]):
            if r.get("Látható"):
                o.pop("show", None)
            else:
                o["show"] = False
            changes.append(f"{name}: {'látható' if r.get('Látható') else 'rejtett'}")
    return new, changes
