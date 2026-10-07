"""Math illustrator, LLM pipeline core: task text -> Claude -> spec -> validation (-> retry) -> figure.

Use `illustrate_task()` from any front end (command line, web app). Nothing here depends on
fixed paths or on how the result is shown.
"""
import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field

import jsonschema

from engine import blocking_problems, layout_problems, load_style, process_spec
from llm_providers import make_client, start_session

HERE = os.path.dirname(os.path.abspath(__file__))


def load_config(path=None):
    with open(path or os.path.join(HERE, "config.json"), encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- system prompt
import fields as _fields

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


def build_system_prompt(config, mode="2d"):
    """Instructions + format reference + approved examples. Identical for every task, so it is
    cached by the API after the first request (cache reads cost 10% of normal input)."""
    m = MODES[mode]

    def read(name):
        with open(os.path.join(HERE, name), encoding="utf-8") as f:
            return f.read()

    doc = read(m["schema_doc"])
    if mode in _fields.ALL_2D:
        doc = _fields.schema_for(mode, doc)
    header = _fields.tab_header(mode) if mode in _fields.FIELDS else ""
    parts = [header, read(m["instructions"]), "\n\n# Reference: spec format and rules\n\n", doc,
             "\n\n# Approved examples\n"]
    for i, path in enumerate(config.get(m["examples"], []), 1):
        with open(os.path.join(HERE, path), encoding="utf-8") as f:
            spec = json.load(f)
        teacher = spec.pop("teacher_solution", None)
        given = f"\n\nTeacher's solution: {teacher}" if teacher else ""
        parts.append(f"\n## Example {i}\n\nTask: {spec['task']}{given}\n\nSpec:\n{json.dumps(spec, ensure_ascii=False)}\n")
    return "".join(parts)


# ---------------------------------------------------------------- parsing and checking
_validators = {}


def schema_validator(mode="2d"):
    if mode not in _validators:
        with open(os.path.join(HERE, MODES[mode]["schema"]), encoding="utf-8") as f:
            _validators[mode] = jsonschema.Draft202012Validator(json.load(f))
    return _validators[mode]


def extract_json(text):
    """The model is asked for a bare JSON object; tolerate a code fence or stray text around it."""
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object found in the response")
    obj, _ = json.JSONDecoder().raw_decode(text[start:])
    return obj


def field_problems(spec, mode):
    """Rules that belong to a tab, checked by the program (not left to the model)."""
    if mode != "numberline" or not isinstance(spec, dict) or "wrong_field" in spec:
        return []
    objs = spec.get("objects") or []
    out = []
    if not any(o.get("type") == "axes" and o.get("numberline") for o in objs):
        out.append('Számegyenes tab: draw a number line, an axes object with "numberline": true')
    if not any(o.get("type") == "interval" for o in objs):
        out.append("Számegyenes tab: show the solution set as intervals (at least one interval object)")
    if any(o.get("type") in ("graph", "point_on_graph", "tangent_to_graph") for o in objs):
        out.append("Számegyenes tab: no function graphs here, only the number line and its intervals")
    rows = {}
    for o in objs:
        if o.get("type") in ("interval", "number_points"):
            rows.setdefault(int(o.get("level", 1)), []).append(o)
    for level, items in sorted(rows.items()):
        if not any(str(o.get("label") or "").strip() for o in items):
            out.append(f"Számegyenes tab: row {level} needs a label saying what it is (the condition, e.g. "
                       "\"x>0\", or what it represents); give it to one interval or number_points of the row")
    if rows:
        top = max(rows)
        if not any(str(o.get("label") or "").strip() == "M" for o in rows[top]):
            out.append(f"Számegyenes tab: the final solution (row {top}, the top row) is labelled \"M\"")
    return out


def schema_problems(spec, mode=None):
    field_out = field_problems(spec, mode)
    mode = mode or ("3d" if isinstance(spec, dict) and spec.get("dimension") == 3 else "2d")
    mode = "3d" if mode == "3d" else "2d"            # all 2D tabs share one format
    out = []
    for e in sorted(schema_validator(mode).iter_errors(spec), key=lambda e: list(e.absolute_path)):
        where = "/".join(str(p) for p in e.absolute_path) or "(top level)"
        out.append(f"format error at {where}: {e.message}")
    return (field_out + out)[:15]


def feedback_message(problems, layout):
    lines = ["The program checked your spec and found problems."]
    if problems:
        lines += ["", "Errors (the figure would be wrong; fix these first):"] + [f"- {p}" for p in problems]
    if layout:
        lines += ["", "Layout problems (the figure is correct but hard to read; adjust the layout):"] + \
                 [f"- {w}" for w in layout]
    lines += ["", "Return the complete corrected JSON object, nothing else."]
    return "\n".join(lines)


# ---------------------------------------------------------------- result
@dataclass
class IllustrationResult:
    ok: bool                      # a correct figure was produced
    name: str
    spec: dict = None
    report: dict = None
    images: list = field(default_factory=list)
    attempts: list = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    cost_usd: float = 0.0
    seconds: float = 0.0
    message: str = ""
    wrong_field: str = None       # the tab the model says the task belongs to

    def summary(self):
        return {k: v for k, v in self.__dict__.items() if k not in ("spec", "report")}


def cost_of(usage, prices):
    return (usage.get("input_tokens", 0) * prices["input"] + usage.get("output_tokens", 0) * prices["output"]
            + usage.get("cache_creation_input_tokens", 0) * prices["cache_write_5m"]
            + usage.get("cache_read_input_tokens", 0) * prices["cache_read"]) / 1e6


INSTRUCTION_MARKERS = ("utasítás:", "utasitas:", "instrukció:", "instrukcio:", "megjegyzés az ábrához:")


def split_instructions(task_text):
    """Lines starting with "Utasítás:" (or a similar marker) are instructions for the illustrator,
    not part of the task. Returns (task, [instructions])."""
    task_lines, instr = [], []
    for line in task_text.splitlines():
        low = line.strip().lower()
        marker = next((m for m in INSTRUCTION_MARKERS if low.startswith(m)), None)
        if marker:
            text = line.strip()[len(marker):].strip()
            if text:
                instr.append(text)
        else:
            task_lines.append(line)
    return "\n".join(task_lines).strip(), instr


def user_message(task_text, solution_text=None):
    """The task, the teacher's instructions for the figure, and the teacher's own solution if given."""
    task, instructions = split_instructions(task_text)
    msg = f"<task>\n{task}\n</task>"
    if instructions:
        msg += "\n\n<instructions>\n" + "\n".join(f"- {i}" for i in instructions) + "\n</instructions>"
    if solution_text and solution_text.strip():
        msg += (f"\n\n<teacher_solution>\n{solution_text.strip()}\n</teacher_solution>\n"
                "Follow this solution's notation and method (see \"When the teacher gives a solution\").")
    return msg


# ---------------------------------------------------------------- temporary API errors
RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}


def _status(e):
    for attr in ("code", "status_code"):
        v = getattr(e, attr, None)
        if isinstance(v, int):
            return v
    resp = getattr(e, "response", None)
    return getattr(resp, "status_code", None)


def is_temporary(e):
    """Overload, rate limit, server or network trouble: worth waiting for. A wrong key, a wrong
    model name or a malformed request is not."""
    st = _status(e)
    if st is not None:
        return st in RETRYABLE_STATUS
    name = type(e).__name__.lower()
    return any(w in name for w in ("timeout", "connection", "overloaded", "unavailable", "servererror"))


class APIUnavailable(Exception):
    pass


def ask_with_patience(session, effort, config, log, name):
    """session.ask along the model chain: each model gets a few quick retries on temporary
    errors, then the next one is tried. A task stays on the model that answered it (retries of
    the same task go there first). If the whole chain is busy, pause and go round again."""
    waits = config.get("api_retry_waits_s", [5, 15])
    chain = [config["model"]] + list(config.get("fallback_models", []))
    rounds = config.get("chain_rounds", 2)
    start = getattr(session, "chain_index", 0)
    order = chain[start:] + chain[:start]
    last = None
    for rnd in range(rounds):
        for model in order:
            for i in range(len(waits) + 1):
                try:
                    out = session.ask(effort, model=model)
                    session.chain_index = chain.index(model)     # sticky for this task's retries
                    return out + (model,)
                except Exception as e:      # noqa: BLE001 - classified below
                    if not is_temporary(e):
                        raise
                    last = e
                    if i < len(waits):
                        log(f"[{name}]   {model} temporarily unavailable ({_status(e) or type(e).__name__}); "
                            f"retrying in {waits[i]} s ...")
                        time.sleep(waits[i])
            if len(order) > 1:
                log(f"[{name}]   {model} unavailable, trying the next model")
        if rnd < rounds - 1:
            pause = config.get("chain_pause_s", 60)
            log(f"[{name}]   all models busy, pausing {pause} s before another round")
            time.sleep(pause)
    raise APIUnavailable(f"the model service stayed unavailable: {str(last)[:200]}")


def attempt_cost(usage, model, config):
    prices = dict(config.get("prices_by_model", {}).get(model) or config["prices_usd_per_mtok"])
    if config.get("cache_ttl") == "1h" and "cache_write_1h" in prices:      # 1-hour cache writes cost 2x input
        prices["cache_write_5m"] = prices["cache_write_1h"]
    return cost_of(usage, prices)


# ---------------------------------------------------------------- modifications of a finished figure
def build_edit_prompt(field="2d"):
    def read(name):
        with open(os.path.join(HERE, name), encoding="utf-8") as f:
            return f.read()
    doc = read("SCHEMA3D.md") if field == "3d" else read("SCHEMA.md")
    if field in _fields.ALL_2D:
        doc = _fields.schema_for(field, doc)
    return read("prompt_edit.md") + "\n\n# Reference: spec format and rules\n\n" + doc


def with_ids(spec):
    """Every object gets an id, so edits can address angle marks, arcs and the axes too."""
    spec = json.loads(json.dumps(spec))
    used = {o["id"] for o in spec["objects"] if "id" in o}
    for o in spec["objects"]:
        if "id" not in o:
            base = {"angle": f"angle_{o.get('vertex', '')}", "angle3d": f"angle_{o.get('vertex', '')}",
                    "arc": f"arc_{o.get('from', '')}{o.get('to', '')}", "axes": "axes"}.get(o["type"], o["type"])
            new, k = base, 2
            while new in used:
                new, k = f"{base}_{k}", k + 1
            o["id"] = new
            used.add(new)
    return spec


class EditError(ValueError):
    pass


def apply_edits(spec, reply):
    """The model's reply ({"edits": [...]} or {"spec": {...}}) applied to the spec."""
    if "spec" in reply:
        return reply["spec"]
    out = json.loads(json.dumps(spec))
    objs = out["objects"]

    def find(target):
        for i, o in enumerate(objs):
            if o.get("id") == target:
                return i
        raise EditError(f"no object with id '{target}'")
    for e in reply.get("edits", []):
        op = e.get("op")
        if op == "set":
            o = objs[find(e["target"])]
            if e.get("value") is None:
                o.pop(e["field"], None)
            else:
                o[e["field"]] = e["value"]
        elif op == "remove":
            objs.pop(find(e["target"]))
        elif op == "add":
            obj = e["object"]
            if "after" in e:
                objs.insert(find(e["after"]) + 1, obj)
            else:
                objs.append(obj)
        elif op == "set_top":
            if e["field"] not in ("color_plan", "solution", "variables", "constraints", "checks", "remarks"):
                raise EditError(f"top-level field '{e['field']}' cannot be edited")
            if e.get("value") is None:
                out.pop(e["field"], None)
            else:
                out[e["field"]] = e["value"]
        else:
            raise EditError(f"unknown edit operation '{op}'")
    return out


def edit_figure(spec, request, out_dir, name="task", client=None, config=None, style=None, log=print, field="2d"):
    """Apply a teacher's modification request to a finished spec, cheaply: small cached prompt
    (rules only, no examples), the answer as a list of edits, low thinking effort. The edited
    spec is validated and rendered like any other. Writes <name>.* (the new version)."""
    t0 = time.time()
    config = config or load_config()
    style = style or load_style()
    config.setdefault("provider", "anthropic")
    if client is None:
        client = make_client(config)
    os.makedirs(os.path.join(out_dir, "attempts"), exist_ok=True)
    edit_cfg = dict(config, model=config.get("edit_model") or config["model"],
                    max_tokens=config.get("edit_max_tokens", 8000), fallback_models=config.get("fallback_models", []))
    base = with_ids(spec)
    session = start_session(client, edit_cfg, build_edit_prompt(field),
                            f"<current_spec>\n{json.dumps(base, ensure_ascii=False)}\n</current_spec>\n\n"
                            f"<request>\n{request.strip()}\n</request>")
    res = IllustrationResult(ok=False, name=name)
    totals, cost_total, best = {}, 0.0, None
    for attempt in range(1, config.get("edit_max_attempts", 2) + 1):
        effort = config.get("edit_effort", "low") if attempt == 1 else "medium"
        log(f"[{name}] edit attempt {attempt}: asking {edit_cfg['model']} (effort {effort}) ...")
        try:
            text, usage, stop, used_model = ask_with_patience(session, effort, edit_cfg, log, name)
        except APIUnavailable as e:
            res.message = f"no change: {e}; try again later"
            break
        except Exception as e:          # noqa: BLE001
            res.message = f"no change: API error ({_status(e) or type(e).__name__}): {str(e)[:300]}"
            break
        for k, v in usage.items():
            totals[k] = totals.get(k, 0) + v
        cost_total += attempt_cost(usage, used_model, edit_cfg)
        tag = os.path.join(out_dir, "attempts", f"{name}.edit{attempt}")
        with open(f"{tag}.response.txt", "w", encoding="utf-8") as f:
            f.write(text)
        record = {"attempt": attempt, "effort": effort, "model": used_model, "usage": usage, "stop_reason": stop}
        problems, layout, new = [], [], None
        try:
            reply = extract_json(text)
            if "unsupported" in reply:
                res.message = f"no change: {reply['unsupported']}"
                record.update(problems=[], unsupported=reply["unsupported"])
                res.attempts.append(record)
                break
            new = apply_edits(base, reply)
        except (ValueError, json.JSONDecodeError, KeyError, TypeError, IndexError) as e:
            problems = [f"the edits could not be applied: {e}"]
        report = None
        if new is not None:
            problems = schema_problems(new)
            if not problems:
                report = process_spec(new, style, tag)
                problems, layout = blocking_problems(report), layout_problems(report)
                if report["ok"]:
                    best = (new, report, tag)
        record.update(problems=problems, layout_warnings=layout)
        res.attempts.append(record)
        log(f"[{name}]   {'OK' if not problems else 'FAILED'}" + (f", {len(problems)} error(s)" if problems else ""))
        if new is not None and report is not None and report.get("internal_error"):
            res.message = f"no change: program error ({report['error']}); this is a bug in the illustrator"
            break
        if best is not None and not layout:
            break
        if attempt < config.get("edit_max_attempts", 2) and (problems or layout):
            session.add_user(feedback_message(problems, layout).replace(
                "Return the complete corrected JSON object, nothing else.",
                "Return corrected edits relative to the original spec of this request, as a JSON object."))
    res.usage, res.cost_usd = totals, round(cost_total, 5)
    if best is not None:
        new, report, tag = best
        final = os.path.join(out_dir, name)
        for ext in (".png", ".svg", ".report.json"):
            shutil.copyfile(tag + ext, final + ext)
        with open(final + ".spec.json", "w", encoding="utf-8") as f:
            json.dump(new, f, indent=2, ensure_ascii=False)
        res.ok, res.spec, res.report = True, new, report
        res.images = [final + ".png", final + ".svg"]
        res.message = "modified figure"
    elif not res.message:
        res.message = "no change: the modification could not be made correctly; the previous figure is kept"
    res.seconds = round(time.time() - t0, 1)
    log(f"[{name}] {res.message}; tokens {totals}; cost ${res.cost_usd:.4f}; {res.seconds}s")
    return res


# ---------------------------------------------------------------- main entry point
def illustrate_task(task_text, out_dir, name="task", client=None, config=None, style=None, log=print,
                    solution_text=None, mode="2d"):
    """Produce a verified illustration for one task.

    Writes into out_dir: <name>.png/.svg (final figure), <name>.spec.json, <name>.report.json,
    <name>.run.json (attempts, tokens, cost) and attempts/ with every intermediate response.
    """
    t0 = time.time()
    config = config or load_config()
    style = style or load_style()
    config.setdefault("provider", "anthropic")
    if client is None:
        client = make_client(config)
    os.makedirs(os.path.join(out_dir, "attempts"), exist_ok=True)

    session = start_session(client, config, build_system_prompt(config, mode),
                            user_message(task_text, solution_text))
    res = IllustrationResult(ok=False, name=name)
    totals = {}
    cost_total = 0.0
    best = None      # (score, attempt_no, spec, report, base)

    for attempt in range(1, config["max_attempts"] + 1):
        effort = config["effort_first_attempt"] if attempt == 1 else config["effort_retries"]
        log(f"[{name}] attempt {attempt}: asking {config['provider']}/{config['model']} (effort {effort}) ...")
        try:
            text, usage, stop, used_model = ask_with_patience(session, effort, config, log, name)
        except APIUnavailable as e:
            res.message = f"no figure: {e}; try again later"
            log(f"[{name}]   {res.message}")
            break
        except Exception as e:              # noqa: BLE001 - permanent API errors: wrong key, model name, ...
            res.message = f"no figure: API error ({_status(e) or type(e).__name__}): {str(e)[:300]}"
            log(f"[{name}]   {res.message}")
            break
        for k, v in usage.items():
            totals[k] = totals.get(k, 0) + v
        cost_total += attempt_cost(usage, used_model, config)
        base = os.path.join(out_dir, "attempts", f"{name}.attempt{attempt}")
        with open(f"{base}.response.txt", "w", encoding="utf-8") as f:
            f.write(text)
        record = {"attempt": attempt, "effort": effort, "model": used_model, "usage": usage, "stop_reason": stop}

        problems, layout, spec, report = [], [], None, None
        if stop == "max_tokens":
            problems = ["the response was cut off (token limit): keep the solution concise"]
        else:
            try:
                spec = extract_json(text)
            except (ValueError, json.JSONDecodeError) as e:
                problems = [f"the response is not a valid JSON object: {e}"]
        if spec is not None and "wrong_field" in spec and mode in _fields.FIELDS:
            other = str(spec["wrong_field"])
            record.update(problems=[], layout_warnings=[], wrong_field=other)
            res.attempts.append(record)
            res.wrong_field = other if other in _fields.FIELDS else None
            res.message = f"no figure: this task belongs to another tab ({_fields.FIELDS.get(other, other)})"
            log(f"[{name}]   {res.message}")
            break
        if spec is not None and "unsupported" in spec:
            reason = str(spec["unsupported"])
            record.update(problems=[], layout_warnings=[], unsupported=reason)
            res.attempts.append(record)
            res.message = f"no figure: {reason}"
            log(f"[{name}]   {res.message}")
            break
        report = None
        if spec is not None:
            problems = schema_problems(spec, mode)
            if not problems:
                with open(f"{base}.spec.json", "w", encoding="utf-8") as f:
                    json.dump(spec, f, indent=2, ensure_ascii=False)
                report = process_spec(spec, style, base)
                problems, layout = blocking_problems(report), layout_problems(report)
                if report["ok"]:
                    score = -len(layout)
                    if best is None or score > best[0]:
                        best = (score, attempt, spec, report, base)
        record.update(problems=problems, layout_warnings=layout)
        res.attempts.append(record)
        log(f"[{name}]   {'OK' if not problems else 'FAILED'}"
            + (f", {len(problems)} error(s)" if problems else "") + (f", {len(layout)} layout warning(s)" if layout else ""))
        for p in problems + layout:
            log(f"[{name}]     - {p}")
        if spec is not None and report is not None and report.get("internal_error"):
            record["internal_error"] = report.get("where", "")
            res.message = (f"program error: {report['error']} ({report.get('where', '')}); this is a bug in the "
                           "illustrator, not in the task or the model's answer")
            log(f"[{name}]   {res.message}")
            break

        if not problems and not layout:
            break
        if attempt < config["max_attempts"]:
            session.add_user(feedback_message(problems, layout))

    res.usage = totals
    res.cost_usd = round(cost_total, 5)           # summed per attempt, at the price of the model that answered
    if best is not None:
        _, n, spec, report, base = best
        final = os.path.join(out_dir, name)
        for ext in (".png", ".svg", ".report.json", ".spec.json"):
            if os.path.exists(base + ext):
                shutil.copyfile(base + ext, final + ext)
        res.ok, res.spec, res.report = True, spec, report
        res.images = [final + ".png", final + ".svg"]
        res.message = f"verified figure from attempt {n}" + \
            (f" with {-best[0]} layout warning(s)" if best[0] < 0 else "")
    elif not res.message:
        res.message = f"no correct figure after {config['max_attempts']} attempts: needs a human look"
    res.seconds = round(time.time() - t0, 1)
    with open(os.path.join(out_dir, f"{name}.run.json"), "w", encoding="utf-8") as f:
        json.dump(res.summary(), f, indent=2, ensure_ascii=False)
    log(f"[{name}] {res.message}; tokens {totals}; cost ${res.cost_usd:.4f}; {res.seconds}s")
    return res
