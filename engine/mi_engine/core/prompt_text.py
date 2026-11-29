"""The system prompts, built from the text files and the approved examples. Standard library only, so
the shared-key proxy's list of approved prompts can be generated without the drawing libraries
(python -m mi_engine.prompts). Every prompt is fixed for a given release: no dates, no user data."""
import json
import os

import fields as _fields

HERE = os.path.dirname(os.path.abspath(__file__))

# the tabs: each has its own instructions, rules, examples and format check, and so its own cache
MODES = {
    "2d": {"instructions": "prompt_instructions.md", "schema_doc": "SCHEMA.md", "examples": "examples",
           "schema": "spec_schema.json"},
    "3d": {"instructions": "prompt3d_instructions.md", "schema_doc": "SCHEMA3D.md", "examples": "examples_3d",
           "schema": "spec3d_schema.json"},
}
for _f in _fields.ALL_2D:
    MODES[_f] = {"instructions": "prompt_instructions.md", "schema_doc": "SCHEMA.md", "examples": f"examples_{_f}",
                 "schema": "spec_schema.json"}


def _read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


def build_system_prompt(config, mode="2d"):
    """Instructions + format reference + approved examples. Identical for every task, so it is
    cached by the API after the first request (cache reads cost 10% of normal input)."""
    m = MODES[mode]
    doc = _read(m["schema_doc"])
    if mode in _fields.ALL_2D:
        doc = _fields.schema_for(mode, doc)
    header = _fields.tab_header(mode) if mode in _fields.FIELDS else ""
    parts = [header, _read(m["instructions"]), "\n\n# Reference: spec format and rules\n\n", doc,
             "\n\n# Approved examples\n"]
    for i, path in enumerate(config.get(m["examples"], []), 1):
        with open(os.path.join(HERE, path), encoding="utf-8") as f:
            spec = json.load(f)
        teacher = spec.pop("teacher_solution", None)
        given = f"\n\nTeacher's solution: {teacher}" if teacher else ""
        parts.append(f"\n## Example {i}\n\nTask: {spec['task']}{given}\n\nSpec:\n{json.dumps(spec, ensure_ascii=False)}\n")
    return "".join(parts)


def build_edit_prompt(field="2d"):
    doc = _read("SCHEMA3D.md") if field == "3d" else _read("SCHEMA.md")
    if field in _fields.ALL_2D:
        doc = _fields.schema_for(field, doc)
    return _read("prompt_edit.md") + "\n\n# Reference: spec format and rules\n\n" + doc


def all_prompts(config):
    """Every system prompt the app can send: {name: text}. The desktop app's tabs and their
    modifications, plus the all-in-one 2D prompt of the command line."""
    out = {}
    for mode in list(_fields.FIELDS) + ["2d"]:
        out[f"figure-{mode}"] = build_system_prompt(config, mode)
        out[f"edit-{mode}"] = build_edit_prompt(mode)
    return out
