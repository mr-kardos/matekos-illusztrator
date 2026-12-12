"""Generate spec_schema.json, the formal format check for specs written by the model.

Run after adding object or constraint types:  python tools/make_schema.py
"""
import glob
import json
import os

import jsonschema

DEV = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.join(os.path.dirname(DEV), "engine", "mi_engine", "core")   # the figure engine

num_or_var = {"type": ["number", "string"]}
ref = {"type": "string"}
pair = {"type": "array", "items": ref, "minItems": 2, "maxItems": 2}
triple = {"type": "array", "items": ref, "minItems": 3, "maxItems": 3}
line_ref = {"oneOf": [ref, pair]}
coord = {"type": "array", "items": num_or_var, "minItems": 2, "maxItems": 2}
roles = ["given", "internal", "auxiliary", "highlight", "highlight_green", "highlight_blue", "hint"]

# object type -> (required fields, per-type property overrides)
OBJECTS = {
    "point": (["at"], {"at": coord}),
    "point_on_circle": (["circle", "angle_deg"], {}),
    "antipode": (["circle", "of"], {"of": ref}),
    "midpoint": (["of"], {"of": pair}),
    "foot": (["of", "line"], {"of": ref}),
    "point_on_line": (["line", "t"], {}),
    "tangent_point": (["circle", "from"], {}),
    "intersection": (["of"], {"of": pair}),
    "reflect": (["of", "across"], {"of": ref}),
    "reflect_point": (["of", "center"], {"of": ref}),
    "rotate": (["of", "center", "angle_deg"], {"of": ref}),
    "translate": (["of", "by"], {"of": ref}),
    "dilate": (["of", "center", "factor"], {"of": ref}),
    "centroid": (["of"], {"of": triple}),
    "incenter": (["of"], {"of": triple}),
    "circumcenter": (["of"], {"of": triple}),
    "orthocenter": (["of"], {"of": triple}),
    "center": (["of"], {"of": ref}),
    "point_on_graph": (["graph", "x"], {}),
    "circle": (["center"], {}),
    "incircle": (["of"], {"of": triple}),
    "circumcircle": (["of"], {"of": triple}),
    "polygon": (["vertices"], {}),
    "region": ([], {}),
    "segment": (["from", "to"], {}),
    "line": (["through"], {"through": pair}),
    "ray": (["from", "through"], {"through": ref}),
    "tangent_line": (["circle", "at"], {"at": ref}),
    "perpendicular": (["through", "to"], {"through": ref}),
    "parallel": (["through", "to"], {"through": ref}),
    "angle_bisector": (["vertex", "from", "to"], {}),
    "vector": (["from", "to"], {}),
    "graph": (["expr"], {}),
    "tangent_to_graph": (["graph", "x"], {}),
    "angle": (["vertex", "from", "to"], {}),
    "arc": (["circle", "from", "to"], {}),
    "axes": ([], {}),
    "interval": (["ends"], {}),
    "number_points": (["values"], {}),
    "venn": (["sets"], {}),
}
NO_ID = {"angle", "arc", "axes"}

PROPS = {
    "id": ref, "type": {"enum": list(OBJECTS)},
    "at": {"oneOf": [coord, ref]}, "circle": ref, "angle_deg": num_or_var,
    "of": {"oneOf": [ref, {"type": "array", "items": ref, "minItems": 2, "maxItems": 3}]},
    "line": ref, "t": num_or_var, "from": ref, "side": {"enum": ["left", "right"]},
    "which": {"type": "integer", "minimum": 0}, "not": ref, "across": ref, "center": ref, "radius": num_or_var,
    "through": {"oneOf": [ref, pair]}, "vertices": {"type": "array", "items": ref, "minItems": 3},
    "to": line_ref, "vertex": ref, "by": {"oneOf": [ref, coord]}, "factor": num_or_var,
    "graph": ref, "x": num_or_var, "expr": {"type": "string", "minLength": 1},
    "domain": {"type": "array", "items": num_or_var, "minItems": 2, "maxItems": 2},
    "x_range": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
    "between": pair, "from_x": num_or_var, "to_x": num_or_var,
    "boundary": {"type": "object", "required": ["start", "path"], "additionalProperties": False, "properties": {
        "start": ref, "path": {"type": "array", "minItems": 2, "items": {"oneOf": [
            {"type": "object", "required": ["line_to"], "additionalProperties": False, "properties": {"line_to": ref}},
            {"type": "object", "required": ["arc_to", "circle"], "additionalProperties": False,
             "properties": {"arc_to": ref, "circle": ref, "direction": {"enum": ["ccw", "cw"]}}}]}}}},
    "tick": {"oneOf": [{"type": "number", "exclusiveMinimum": 0},
                       {"type": "object", "properties": {"x": {"type": "number", "exclusiveMinimum": 0},
                                                         "y": {"type": "number", "exclusiveMinimum": 0}},
                        "additionalProperties": False}]},
    "y_scale": {"type": "number", "exclusiveMinimum": 0},
    "numberline": {"type": "boolean"},                                       # axes: only the x axis
    "ends": {"type": "array", "minItems": 2, "maxItems": 2,                  # interval: numbers, "-inf", "inf"
             "items": {"oneOf": [{"type": "number"}, {"enum": ["-inf", "inf"]}]}},
    "closed": {"type": "array", "items": {"type": "boolean"}, "minItems": 2, "maxItems": 2},
    "level": {"type": "integer", "minimum": 1},
    "values": {"type": "array", "minItems": 1, "items": {"type": "number"}},     # number_points: the numbers
    "pi_units": {"type": "boolean"}, "pi_tick": {"type": "number", "exclusiveMinimum": 0},   # axes: x in units of π
    "labels": {"oneOf": [{"const": "auto"}, {"type": "array", "items": {"oneOf": [{"type": "number"}, {"type": "string"}]}},
                         {"type": "object", "properties": {"x": {"type": "array", "items": {"oneOf": [{"type": "number"}, {"type": "string"}]}},
                                                           "y": {"type": "array", "items": {"oneOf": [{"type": "number"}, {"type": "string"}]}}},
                          "additionalProperties": False}]},
    "window": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4},
    "role": {"enum": roles},
    "label": {"oneOf": [{"type": ["string", "null"]},
                        {"type": "array", "minItems": 2, "items": {"type": "array", "minItems": 1, "maxItems": 2,
                                                                   "prefixItems": [{"type": "string"},
                                                                                   {"enum": roles + [None]}]}}]}, "show": {"type": "boolean"},
    "fill": {"oneOf": [{"type": "boolean"}, {"const": "auto"}]},
    "ticks": {"type": "integer", "minimum": 0, "maximum": 3}, "arcs": {"type": "integer", "minimum": 1, "maximum": 3},
    "mark": {"enum": ["auto", "arc", "right"]}, "arrow": {"type": "boolean"},
    "label_side": {"enum": ["left", "right"]}, "label_flip": {"type": "boolean"}, "marker": {"oneOf": [{"type": "boolean"}, {"const": "open"}]},
    "label_dir_deg": {"type": "number"}, "label_role": {"enum": roles},
    "dashed": {"type": "boolean"}, "thin": {"type": "boolean"},
    "fill_color": {"enum": ["red", "green", "blue", "gray"]},
    "sides": {"type": "object", "additionalProperties": {"type": "object"}},   # a polygon's sides, set in the editor
    "label_color": {"enum": ["black", "red", "green", "blue"]},             # a label's own colour, set in the editor
    "radius_pt": {"type": "number", "exclusiveMinimum": 0},                # an angle mark's size, set in the editor
    "sets": {"type": "array", "items": {"type": "string", "pattern": "^[A-Za-z]$"}, "minItems": 1, "maxItems": 3},
    "universe": {"type": ["string", "null"], "pattern": "^[A-Za-z]$"},
    "regions": {"type": "object", "additionalProperties": {"oneOf": [
        {"type": ["string", "number"]},
        {"type": "object", "properties": {"text": {"type": "string"}, "value": {"type": "number"},
                                          "role": {"enum": roles}}, "additionalProperties": False}]}},
    "shade": {"type": ["string", "null"]},
    "content": {"enum": ["counts", "elements"]},
    "divisions": {"type": "integer", "minimum": 2, "maximum": 12}, "chord": {"type": "boolean"}, "chord_role": {"enum": roles},
}

CONSTRAINTS = {
    "angle": ["vertex", "from", "to", "deg"], "length": ["of", "value"], "equal_length": ["of"],
    "perpendicular": ["lines"], "parallel": ["lines"], "on_circle": ["point", "circle"],
    "tangent": ["line", "circle"], "collinear": ["points"], "area": ["of", "value"],
    "horizontal": ["points"], "vertical": ["points"], "coords": ["point", "value"],
    "function_value": ["graph", "x", "value"], "slope": ["line", "value"],
    "degree": ["point", "value"], "edge_count": ["value"],
    "set_count": ["venn", "expr", "value"],
    "interval": ["interval", "ends"],
    "number_points": ["of_points", "values"],
}
CON_PROPS = {
    "of_points": ref, "values": {"type": "array", "minItems": 1, "items": {"type": "number"}},
    "interval": ref, "ends": {"type": "array", "minItems": 2, "maxItems": 2,
                              "items": {"oneOf": [{"type": "number"}, {"enum": ["-inf", "inf"]}]}},
    "type": {"enum": list(CONSTRAINTS)}, "vertex": ref, "from": ref, "to": ref, "deg": {"type": "number"},
    "of": {"type": "array"}, "value": {"oneOf": [{"type": "number"}, {"type": "array", "items": {"type": "number"},
                                                                       "minItems": 2, "maxItems": 2}]},
    "lines": {"type": "array", "items": line_ref, "minItems": 2, "maxItems": 2}, "point": ref, "circle": ref,
    "line": ref, "points": {"type": "array", "items": ref, "minItems": 2, "maxItems": 3}, "graph": ref,
    "x": {"type": "number"}, "rel_tol": {"type": "number", "exclusiveMinimum": 0},
    "role": {"enum": roles}, "include_dashed": {"type": "boolean"},
    "venn": ref, "expr": {"type": "string"},
}


def cond(t, then):
    return {"if": {"properties": {"type": {"const": t}}, "required": ["type"]}, "then": then}


def build():
    conds = []
    for t, (req, over) in OBJECTS.items():
        then = {"required": req + ([] if t in NO_ID else ["id"])}
        if over:
            then["properties"] = over
        if t == "circle":
            then["anyOf"] = [{"required": ["radius"]}, {"required": ["through"]}]
        if t == "region":
            then["anyOf"] = [{"required": ["between", "from_x", "to_x"]}, {"required": ["boundary"]}]
        conds.append(cond(t, then))
    obj = {"type": "object", "required": ["type"], "properties": PROPS, "additionalProperties": False, "allOf": conds}
    con = {"type": "object", "required": ["type"], "properties": CON_PROPS, "additionalProperties": False,
           "allOf": [cond(t, {"required": r}) for t, r in CONSTRAINTS.items()]}
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Math illustrator spec",
        "type": "object",
        "required": ["task", "solution", "color_plan", "objects", "constraints", "checks"],
        "additionalProperties": False,
        "properties": {
            "task": {"type": "string"}, "solution": {"type": "string", "minLength": 20},
            "color_plan": {"type": "string"},
            "variables": {"type": "object", "additionalProperties": {"type": "number"}},
            "objects": {"type": "array", "items": obj, "minItems": 1},
            "constraints": {"type": "array", "items": con},
            "checks": {"type": "array", "items": con, "minItems": 1},
            "remarks": {"type": "string"},
            "teacher_solution": {"type": "string"},
        },
    }


if __name__ == "__main__":
    schema = build()
    with open(os.path.join(ROOT, "spec_schema.json"), "w", encoding="utf-8") as f:
        json.dump(schema, f, indent=1)
    v = jsonschema.Draft202012Validator(schema)
    for path in sorted(glob.glob(os.path.join(ROOT, "examples", "*.json"))):
        with open(path, encoding="utf-8") as f:
            errs = [e.message for e in v.iter_errors(json.load(f))]
        print(("OK   " if not errs else "FAIL ") + os.path.basename(path), *errs[:3])
