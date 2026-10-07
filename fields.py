"""The fields (tabs) of the illustrator. Each 2D field gets the shared rules plus only its own
sections of SCHEMA.md and its own examples, so its prompt is smaller and cheaper; 3D has its own
files. "2d" is everything 2D at once (command line, older runs)."""
import re

FIELDS = {
    "geometry": "Síkgeometria",
    "functions": "Függvények",
    "numberline": "Számegyenes",
    "sets": "Halmazok",
    "graphs": "Gráfok",
    "3d": "Térgeometria",
}
FIELD_HELP = {
    "geometry": "síkgeometria, koordinátageometria, vektorok, transzformációk",
    "functions": "függvénygrafikonok, zérushelyek, szélsőértékek, területek, paraméteres függvények",
    "numberline": "számegyenes, intervallumok, egyenlőtlenségek megoldáshalmaza",
    "sets": "halmazok, Venn-diagramok",
    "graphs": "gráfelmélet",
    "3d": "testek frontális axonometriában",
}
ALL_2D = ("geometry", "functions", "numberline", "sets", "graphs")

# sections of SCHEMA.md that only some fields need (all others go to every field)
SECTION_FIELDS = {
    "Coordinate geometry": ("geometry", "functions"),
    "Triangles, polygons and transformations": ("geometry",),
    "Vectors": ("geometry",),
    "Function graphs": ("functions",),
    "Parameter families": ("functions",),
    "Number line and intervals": ("functions", "numberline"),
    "Functions of one variable only": ("functions",),
    "Trigonometric functions and axis numbers": ("functions",),
    "Number line tab": ("numberline",),
    "Graph theory": ("graphs",),
    "Set theory": ("sets",),
    "Solving rules": ("geometry", "functions"),
    "Solution hints": ("geometry",),
}
# rows of the object and check tables that only some fields need, by the type they describe
GEO = ("geometry",)
GEO_FN = ("geometry", "functions")
TYPE_FIELDS = {
    "antipode": GEO, "midpoint": GEO, "foot": GEO, "point_on_line": GEO, "tangent_point": GEO,
    "intersection": GEO_FN, "reflect": GEO, "reflect_point": GEO, "rotate": GEO, "translate": GEO, "dilate": GEO,
    "centroid": GEO, "incenter": GEO, "circumcenter": GEO, "orthocenter": GEO, "center": GEO,
    "incircle": GEO, "circumcircle": GEO, "angle_bisector": GEO, "vector": GEO, "polygon": GEO,
    "line": GEO_FN, "ray": GEO, "tangent_line": GEO, "perpendicular": GEO, "parallel": GEO, "arc": GEO,
    "angle": GEO, "region": GEO_FN, "axes": ("geometry", "functions", "numberline"),
    "point_on_circle": ("geometry", "graphs"), "circle": ("geometry", "graphs"),
    "graph": ("functions",), "point_on_graph": ("functions",), "tangent_to_graph": ("functions",),
    "function_value": ("functions",), "slope": ("functions",), "interval": ("functions", "numberline"),
    "number_points": ("functions", "numberline"),
    "venn": ("sets",), "set_count": ("sets",),
    "degree": ("graphs",), "edge_count": ("graphs",),
    "length": GEO_FN, "equal_length": GEO, "on_circle": GEO, "tangent": GEO, "collinear": GEO,
    "area": GEO_FN, "horizontal": GEO_FN, "vertical": GEO_FN, "coords": GEO_FN,
}


def schema_for(field, text):
    """SCHEMA.md reduced to what one field needs."""
    if field not in ALL_2D:
        return text
    parts = re.split(r"(?m)^(## .*)$", text)
    out = [parts[0]]
    for head, body in zip(parts[1::2], parts[2::2]):
        title = head[3:].strip()
        if field in SECTION_FIELDS.get(title, ALL_2D):
            out += [head, _filter_rows(field, body)]
    return "".join(out)


def _filter_rows(field, body):
    lines = []
    for line in body.splitlines(keepends=True):
        if line.startswith("| `"):
            first = line.split("|")[1]
            types = re.findall(r"`([a-z_0-9]+)`", first)
            known = [t for t in types if t in TYPE_FIELDS]
            if known and not any(field in TYPE_FIELDS[t] for t in known):
                continue
        lines.append(line)
    return "".join(lines)


def tab_header(field):
    """Tells the model which tab the request comes from, and how to point to another one."""
    others = ", ".join(f"'{k}' ({v})" for k, v in FIELDS.items() if k != field)
    return (f"# This request comes from the '{FIELDS[field]}' tab ({FIELD_HELP[field]})\n\n"
            "The reference below covers only this field. If the task clearly belongs to another field, "
            'do not draw it here; return only {"wrong_field": "<field>"} with one of: ' + others + ". "
            "A task that mixes fields stays here if this reference covers what its figure needs.\n\n")
