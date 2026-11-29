"""Generate spec3d_schema.json, the format check for 3D specs.   python tools/make_schema3d.py"""
import glob
import json
import os

import jsonschema

DEV = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.join(os.path.dirname(DEV), "engine", "mi_engine", "core")   # the figure engine
roles = ["given", "internal", "auxiliary", "highlight", "highlight_green", "highlight_blue", "hint"]
num = {"type": ["number", "string"]}
ref = {"type": "string"}
names = {"type": "array", "items": ref}
pair = {"type": "array", "items": ref, "minItems": 2, "maxItems": 2}
triple = {"type": "array", "items": ref, "minItems": 3, "maxItems": 3}
xy = {"type": "array", "items": {"type": "array", "items": num, "minItems": 2, "maxItems": 2}, "minItems": 3}
vec3 = {"type": "array", "items": num, "minItems": 3, "maxItems": 3}
label = {"type": ["string", "null"]}
role = {"enum": roles}
solid = {"id": ref, "vertices": names, "origin": vec3, "role": role,
         "edge_labels": {"type": "object", "additionalProperties": {"type": "string"}},
         "edge_roles": {"type": "object", "additionalProperties": {"enum": roles}}, "dots": names,
         "edge_ticks": {"type": "object", "additionalProperties": {"type": "integer", "minimum": 1, "maximum": 3}},
         "edge_style": {"type": "object", "additionalProperties": {"type": "object"}},
         "vertex_style": {"type": "object", "additionalProperties": {"type": "object"}},
         "vertex_names": {"type": "object", "additionalProperties": {"type": ["string", "null"]}},
         "vertex_labels": {"type": "boolean"}}
rnd = {"vertex_names": {"type": "object", "additionalProperties": {"type": ["string", "null"]}},
       "vertex_roles": {"type": "object"}, "id": ref, "r": num, "origin": vec3, "center": {"type": "array", "items": num, "minItems": 2, "maxItems": 3},
       "role": role}
pt = {"id": ref, "label": label, "role": role, "marker": {"type": "boolean"}, "label_dir_deg": {"type": "number"},
      "label_color": {"enum": ["black", "red", "green", "blue"]}, "show": {"type": "boolean"}}


def obj(t, req, props):
    return {"type": "object", "required": ["type"] + req, "properties": {"type": {"const": t}} | props,
            "additionalProperties": False}


OBJECTS = [
    obj("cube", ["id", "a"], solid | {"a": num}),
    obj("cuboid", ["id", "a", "b", "c"], solid | {"a": num, "b": num, "c": num}),
    obj("regular_prism", ["id", "n", "a", "height"], solid | {"n": {"type": "integer", "minimum": 3}, "a": num,
                                                              "height": num, "rotation_deg": {"type": "number"}}),
    obj("prism", ["id", "base", "height"], solid | {"base": xy, "height": num}),
    obj("regular_pyramid", ["id", "n", "a", "height"], solid | {"n": {"type": "integer", "minimum": 3}, "a": num,
                                                                "height": num, "rotation_deg": {"type": "number"}}),
    obj("pyramid", ["id", "base"], solid | {"base": xy, "height": num, "apex": vec3}),
    obj("frustum", ["id", "base", "top_scale", "height"], solid | {"base": xy, "top_scale": num, "height": num}),
    obj("cylinder", ["id", "r", "height"], rnd | {"height": num, "base_center": ref, "top_center": ref}),
    obj("cone", ["id", "r", "height"], rnd | {"height": num, "base_center": ref, "apex": ref}),
    obj("frustum_cone", ["id", "r", "r_top", "height"], rnd | {"r_top": num, "height": num, "base_center": ref,
                                                                "top_center": ref}),
    obj("sphere", ["id", "r"], rnd | {"center_name": ref, "equator": {"type": "boolean"}, "fill": {"type": "boolean"},
                                      "fill_color": {"enum": ["red", "green", "blue", "gray"]},
                                      "label": label, "label_role": role}),
    obj("plane3d", ["id", "x", "y"], {"id": ref, "z": num, "x": {"type": "array", "items": num, "minItems": 2, "maxItems": 2},
                                       "y": {"type": "array", "items": num, "minItems": 2, "maxItems": 2},
                                       "label": label, "role": role}),
    obj("circle3d", ["id", "center"], {"id": ref, "center": ref, "radius": num, "through": ref, "on": ref,
                                       "role": role, "dashed": {"type": "boolean"}}),
    obj("foot_on_line3d", ["id", "of", "line"], pt | {"of": ref, "line": pair}),
    obj("point3d", ["id", "at"], pt | {"at": vec3}),
    obj("midpoint3d", ["id", "of"], pt | {"of": pair}),
    obj("point_on_segment3d", ["id", "of", "t"], pt | {"of": pair, "t": num}),
    obj("centroid3d", ["id", "of"], pt | {"of": names}),
    obj("foot3d", ["id", "of", "plane"], pt | {"of": ref, "plane": {"oneOf": [triple, ref]}}),
    obj("point_on_circle3d", ["id", "solid"], pt | {"solid": ref, "circle": {"enum": ["base", "top", "equator"]},
                                                     "angle_deg": {"oneOf": [{"type": "number"},
                                                                             {"enum": ["left", "right", "front", "back"]}]}}),
    obj("segment3d", ["id", "from", "to"], {"id": ref, "from": ref, "to": ref, "role": role, "label": label,
                                            "dashed": {"type": "boolean"}, "label_side": {"enum": ["left", "right"]}, "label_flip": {"type": "boolean"},
                                            "label_color": {"enum": ["black", "red", "green", "blue"]}, "thin": {"type": "boolean"},
                                            "show": {"type": "boolean"},
                                            "ticks": {"type": "integer", "minimum": 0,
                                                                                     "maximum": 3},
                                            "show": {"type": "boolean"}}),
    obj("polygon3d", ["id", "vertices"], {"id": ref, "vertices": {"type": "array", "items": ref, "minItems": 3},
                                          "fill": {"type": "boolean"}, "outline": {"type": "boolean"}, "label": label,
                                          "fill_color": {"enum": ["red", "green", "blue", "gray"]},
                                          "label_role": role, "role": role}),
    obj("section3d", ["id", "solid", "plane"], {"id": ref, "solid": ref, "plane": triple, "fill": {"type": "boolean"},
                                                "fill_color": {"enum": ["red", "green", "blue", "gray"]},
                                                "label": label, "label_role": role, "role": role}),
    obj("angle3d", ["vertex", "from", "to"], {"id": ref, "vertex": ref, "from": ref, "to": ref, "label": label,
                                              "role": role, "mark": {"enum": ["auto", "arc", "right"]}}),
]
CONS = {"length": ["of", "value"], "angle": ["vertex", "from", "to", "deg"], "perpendicular": ["lines"],
        "line_plane_angle": ["line", "plane", "deg"], "plane_plane_angle": ["planes", "deg"],
        "distance_point_plane": ["point", "plane", "value"], "volume": ["solid", "value"],
        "surface": ["solid", "value"], "area": ["of", "value"], "perimeter": ["of", "value"]}
CON_PROPS = {"type": {"enum": list(CONS)}, "of": {"type": "array"}, "value": {"type": "number"}, "vertex": ref,
             "from": ref, "to": ref, "deg": {"type": "number"}, "lines": {"type": "array", "items": pair,
                                                                         "minItems": 2, "maxItems": 2},
             "line": pair, "plane": {"oneOf": [triple, ref]},
             "planes": {"type": "array", "items": {"oneOf": [triple, ref]}, "minItems": 2, "maxItems": 2},
             "point": ref, "solid": ref, "rel_tol": {"type": "number", "exclusiveMinimum": 0}}


def build():
    con = {"type": "object", "required": ["type"], "properties": CON_PROPS, "additionalProperties": False,
           "allOf": [{"if": {"properties": {"type": {"const": t}}, "required": ["type"]}, "then": {"required": r}}
                     for t, r in CONS.items()]}
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": "Math illustrator 3D spec",
            "type": "object", "additionalProperties": False,
            "required": ["dimension", "task", "solution", "color_plan", "objects", "constraints", "checks"],
            "properties": {"dimension": {"const": 3}, "task": {"type": "string"},
                           "solution": {"type": "string", "minLength": 20}, "color_plan": {"type": "string"},
                           "variables": {"type": "object", "additionalProperties": {"type": "number"}},
                           "objects": {"type": "array", "items": {"oneOf": OBJECTS}, "minItems": 1},
                           "constraints": {"type": "array", "items": con},
                           "checks": {"type": "array", "items": con, "minItems": 1},
                           "remarks": {"type": "string"}, "teacher_solution": {"type": "string"}}}


if __name__ == "__main__":
    schema = build()
    with open(os.path.join(ROOT, "spec3d_schema.json"), "w", encoding="utf-8") as f:
        json.dump(schema, f, indent=1)
    v = jsonschema.Draft202012Validator(schema)
    for path in sorted(glob.glob(os.path.join(ROOT, "examples3d", "*.json"))):
        with open(path, encoding="utf-8") as f:
            errs = [e.message for e in v.iter_errors(json.load(f))]
        print(("OK   " if not errs else "FAIL ") + os.path.basename(path), *errs[:2])
