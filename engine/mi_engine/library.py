"""The figures on this computer, and everything the window does with them.

Every figure is a folder under <home>/abrak/<folder>/ (home: Documents/Matekos Illusztrátor, set by the
app as APP_ENGINE_HOME):

    task.txt, solution.txt (optional), mode.txt, background.txt, colors.txt
    abra.png / .svg / .spec.json / .report.json / .run.json      the current version
    edits.json, edit<k>.run.json                                  modifications and manual edits
    versions/v<k>/abra.*                                          earlier versions
    attempts/                                                     every response of the model
    demo.txt                                                      made with the stand-in model (no cost)

The functions here return plain data for the bridge (bridge.py); nothing in this module knows about
the window. Interface texts are Hungarian; code and logs English.
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import json
import os
import re
import shutil
import tempfile
import uuid
import zipfile
from types import SimpleNamespace

from . import CORE

import editor                                                   # noqa: E402  (core modules, on sys.path)
import render as _render                                        # noqa: E402
from engine import load_style, process_spec                     # noqa: E402
from fields import FIELD_HELP, FIELDS                           # noqa: E402
from pipeline_core import edit_figure, illustrate_task, load_config, with_ids   # noqa: E402

NAME = "abra"
FIELD_ORDER = ["geometry", "3d", "functions", "numberline", "graphs", "sets"]
BACKGROUNDS = {"white": "Fehér háttér", "transparent": "Átlátszó háttér"}


class UserError(Exception):
    """A problem the window shows as it is (Hungarian text)."""


# ---------------------------------------------------------------- where things are
def home() -> str:
    h = os.environ.get("APP_ENGINE_HOME") or os.path.join(os.path.expanduser("~"), "Documents", "Matekos Illusztrátor")
    return h


def results() -> str:
    path = os.path.join(home(), "abrak")
    os.makedirs(path, exist_ok=True)
    return path


def _folder_path(folder: str) -> str:
    if not folder or not re.fullmatch(r"[A-Za-z0-9._-]+", folder) or folder.startswith("."):
        raise UserError("Ismeretlen ábra.")
    return os.path.join(results(), folder)


def _rel_path(folder: str, rel: str) -> str:
    root = os.path.normpath(_folder_path(folder))        # either slash in the home folder's path
    path = os.path.normpath(os.path.join(root, rel))
    if not path.startswith(root + os.sep):
        raise UserError("Ismeretlen fájl.")
    return path


def read(folder, fname, as_json=False):
    path = os.path.join(_folder_path(folder), fname)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f) if as_json else f.read()


def write(folder, fname, content):
    with open(os.path.join(_folder_path(folder), fname), "w", encoding="utf-8") as f:
        if isinstance(content, str):
            f.write(content)
        else:
            json.dump(content, f, ensure_ascii=False, indent=2)


def config():
    cfg = load_config()
    model = os.environ.get("APP_ENGINE_MODEL")
    if model and model in (cfg.get("prices_by_model") or {}):
        cfg["model"] = model
    return cfg


def style_for(background="white", colors="color"):
    """The house style, with a white or a transparent background, in colour or in grayscale."""
    s = load_style()
    s["canvas"]["transparent"] = background == "transparent"
    s["canvas"]["grayscale"] = colors == "gray"
    return s


def make_client():
    """None (the real Claude client, made by the pipeline); or, for tests and demos, a stand-in that
    replays stored replies (MATH_ILLUSTRATOR_FAKE_SPEC, MATH_ILLUSTRATOR_FAKE_EDIT): no cost."""
    fake = os.environ.get("MATH_ILLUSTRATOR_FAKE_SPEC")
    if not fake:
        return None
    with open(fake, encoding="utf-8") as f:
        text = f.read()

    class Fake:
        def __init__(self):
            self.messages = self

        def create(self, **kw):
            reply = text
            if "You modify an existing" in kw["system"][0]["text"]:
                edit = os.environ.get("MATH_ILLUSTRATOR_FAKE_EDIT")
                reply = open(edit, encoding="utf-8").read() if edit else '{"edits": []}'
            usage = SimpleNamespace(input_tokens=300, output_tokens=400 if reply is not text else 4000,
                                    cache_creation_input_tokens=0, cache_read_input_tokens=6000)
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=reply)], usage=usage,
                                   stop_reason="end_turn")
    return Fake()


# ---------------------------------------------------------------- small helpers
def plain_math(text):
    """A task's formulas as plain text, for short titles: $12\\text{ cm}$ -> 12 cm, 35^\\circ -> 35°."""
    s = re.sub(r"\^\s*\{?\\circ\}?", "°", text)
    s = re.sub(r"\\(?:text|mathrm|mathit|textrm|operatorname)\s*\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\(?:cdot|times)", "·", s)
    s = re.sub(r"\\(?:,|;|:|!|quad|qquad)", " ", s)
    s = re.sub(r"\\([A-Za-z]+)", r"\1", s)
    s = s.replace("$", "").replace("{", "").replace("}", "")
    return " ".join(s.split())


def title_of(folder, n=60):
    task = plain_math(re.sub(r"\s+", " ", (read(folder, "task.txt") or "").strip()))
    return (task[:n] + "…") if len(task) > n else (task or folder)


def when_of(folder):
    try:
        return datetime.datetime.strptime(folder[:15], "%Y%m%d-%H%M%S").strftime("%Y.%m.%d. %H:%M")
    except ValueError:
        path = _folder_path(folder)
        return datetime.datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y.%m.%d. %H:%M")


def field_of(folder):
    f = (read(folder, "mode.txt") or "geometry").strip()
    return "geometry" if f == "2d" else f


def folder_cost(folder):
    """The figure's cost and every modification's, also failed ones."""
    run = read(folder, f"{NAME}.run.json", as_json=True) or {}
    cost = float(run.get("cost_usd", 0) or 0)
    root = _folder_path(folder)
    for fn in os.listdir(root):
        if fn.startswith("edit") and fn.endswith(".run.json"):
            try:
                with open(os.path.join(root, fn), encoding="utf-8") as f:
                    cost += float(json.load(f).get("cost_usd", 0) or 0)
            except (OSError, ValueError):
                pass
    return cost


def image_b64(folder, rel):
    path = _rel_path(folder, rel)
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")


def new_folder():
    # time plus a short random code: two figures in the same second get separate folders
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]


# ---------------------------------------------------------------- the list (rail, library)
def row(folder):
    run = read(folder, f"{NAME}.run.json", as_json=True)
    edits = read(folder, "edits.json", as_json=True) or []
    root = _folder_path(folder)
    return {
        "folder": folder,
        "title": title_of(folder, 90),
        "mode": field_of(folder),
        "when": when_of(folder),
        "ok": os.path.exists(os.path.join(root, f"{NAME}.png")),
        "done": run is not None,
        "cost_usd": round(folder_cost(folder), 5),
        "versions": len(edits) + 1,
        "demo": os.path.exists(os.path.join(root, "demo.txt")),
        "mtime": os.path.getmtime(root),
    }


def list_rows():
    """Every figure, newest first."""
    out = []
    for folder in os.listdir(results()):
        if os.path.isdir(os.path.join(results(), folder)) and os.path.exists(os.path.join(results(), folder, "task.txt")):
            try:
                out.append(row(folder))
            except (OSError, ValueError, UserError):
                continue
    out.sort(key=lambda r: (r["folder"][:15] if r["folder"][:8].isdigit() else "", r["mtime"]), reverse=True)
    return out


def spent():
    """What the figures on this computer cost: today, this month, in total (demo runs excluded)."""
    today = datetime.date.today()
    day = month = total = 0.0
    for r in list_rows():
        if r["demo"]:
            continue
        when = datetime.date.fromtimestamp(r["mtime"])
        total += r["cost_usd"]
        if when.year == today.year and when.month == today.month:
            month += r["cost_usd"]
            if when == today:
                day += r["cost_usd"]
    return {"today": round(day, 4), "month": round(month, 4), "total": round(total, 4)}


# ---------------------------------------------------------------- making a figure
def make_figure(task, own, mode, bg, colors, log, folder=None, extra=None):
    """One figure into its folder (task, settings, run). folder=None starts a new entry in the history;
    an existing folder (a task run again in the right category) is made afresh. extra: more files to
    write first, e.g. the benchmark tag. Returns (folder, result)."""
    if mode not in FIELDS:
        raise UserError("Ismeretlen kategória.")
    if not (task or "").strip():
        raise UserError("Írd be vagy illeszd be a feladat szövegét.")
    folder = folder or new_folder()
    out = _folder_path(folder)
    if os.path.isdir(out):                                    # run again: the earlier attempt's files go
        for fn in os.listdir(out):
            p = os.path.join(out, fn)
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    os.makedirs(out, exist_ok=True)
    files = {"task.txt": task.strip(), "mode.txt": mode, "background.txt": bg if bg in BACKGROUNDS else "white",
             "colors.txt": "gray" if colors == "gray" else "color"}
    if own and own.strip():
        files["solution.txt"] = own.strip()
    if os.environ.get("MATH_ILLUSTRATOR_FAKE_SPEC"):
        files["demo.txt"] = "demo run, not counted in the costs"
    for fname, content in files.items():
        write(folder, fname, content + "\n")
    for fname, data in (extra or {}).items():
        write(folder, fname, data)
    res = illustrate_task(task, out, name=NAME, config=config(), client=make_client(), log=log,
                          style=style_for(files["background.txt"], files["colors.txt"]), solution_text=own or "",
                          mode=mode)
    if res.wrong_field:                       # remembered for the "run it in the right category" button
        run = read(folder, f"{NAME}.run.json", as_json=True)
        run["wrong_field"] = res.wrong_field
        write(folder, f"{NAME}.run.json", run)
    return folder, res


def _keep_current(folder, version):
    """The current figure, kept as version <version - 1> before a change."""
    out = _folder_path(folder)
    keep = os.path.join(out, "versions", f"v{version - 1}")
    os.makedirs(keep, exist_ok=True)
    for ext in (".png", ".svg", ".spec.json", ".report.json"):
        src = os.path.join(out, NAME + ext)
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(keep, NAME + ext))
    return keep


def run_edit(folder, request, log):
    """A modification: cheap (the model edits the finished figure), every success a new version.
    Returns {ok, message, cost_usd}."""
    if not (request or "").strip():
        raise UserError("Írd le, mit változtassak az ábrán.")
    out = _folder_path(folder)
    spec = read(folder, f"{NAME}.spec.json", as_json=True)
    if not spec:
        raise UserError("Ehhez a beszélgetéshez nincs módosítható ábra.")
    log_ = read(folder, "edits.json", as_json=True) or []
    version = len(log_) + 2                                  # the original figure is version 1
    keep = _keep_current(folder, version)
    field = field_of(folder)
    res = edit_figure(spec, request, out, name=NAME, config=config(), client=make_client(),
                      style=style_for((read(folder, "background.txt") or "white").strip(),
                                      (read(folder, "colors.txt") or "color").strip()),
                      log=log, field=field if field in FIELDS else "2d")
    write(folder, f"edit{version}.run.json", {"cost_usd": res.cost_usd, "request": request, "ok": res.ok,
                                              "attempts": res.attempts, "message": res.message})
    texts = (spec.get("layout") or {}).get("texts")
    if res.ok and texts:          # the teacher's own texts stay; the model never saw them
        kept = dict(res.spec, layout={"texts": texts})
        report = process_spec(kept, style_for((read(folder, "background.txt") or "white").strip(),
                                              (read(folder, "colors.txt") or "color").strip()),
                              os.path.join(out, NAME), human=True)
        if report.get("rendered"):
            write(folder, f"{NAME}.spec.json", kept)
    if res.ok:
        log_.append({"version": version, "request": request.strip(), "cost_usd": res.cost_usd,
                     "time": datetime.datetime.now().isoformat(timespec="seconds")})
        write(folder, "edits.json", log_)
        return {"ok": True, "message": "", "cost_usd": res.cost_usd}
    shutil.rmtree(keep, ignore_errors=True)
    msg = res.message[len("no change: "):] if res.message.startswith("no change: ") else res.message
    return {"ok": False, "message": "A módosítás nem készült el, az ábra változatlan. " + msg, "cost_usd": res.cost_usd}


# ---------------------------------------------------------------- one figure's thread
def failure(run):
    """Why no figure was made, as the window shows it: (kind, text)."""
    msg = run.get("message", "")
    other = run.get("wrong_field")
    if other in FIELDS:
        return "wrong_field", (f"Ez a feladat inkább a(z) {FIELDS[other]} kategóriába tartozik, "
                               "ezért itt nem készült ábra.")
    if not run:
        return "error", "A futás megszakadt, nem készült ábra."
    if msg.startswith("no figure: ") and "unavailable" not in msg and "API error" not in msg:
        return "warning", "Ehhez a szöveghez nem készült ábra. Indoklás: " + msg[len("no figure: "):]
    if "unavailable" in msg:
        return "warning", "A szolgáltatás most túlterhelt volt, nem készült ábra. Próbáld újra néhány perc múlva."
    if msg.startswith("program error"):
        return "error", ("Programhiba miatt nem készült ábra: ez nem a feladat vagy a modell hibája. Mentsd el a "
                         "hibajelentést (lent), és küldd tovább; a feladat a hiba javítása után működni fog.")
    if "API error" in msg:
        return "api", msg
    return "error", "Három próbálkozás után sem készült ellenőrzött ábra; a feladat emberi átnézést igényel."


def _events(folder, log_):
    """What happened to the figure after it was made, in order, for the assistant panel: modification
    requests (also the failed ones), manual edits and returns to an earlier version."""
    root = _folder_path(folder)
    out = []
    for fn in os.listdir(root):
        m = re.fullmatch(r"edit(\d+)\.run\.json", fn)
        if not m:
            continue
        try:
            with open(os.path.join(root, fn), encoding="utf-8") as f:
                r = json.load(f)
        except (OSError, ValueError):
            continue
        v = int(m.group(1))
        msg = str(r.get("message", ""))
        msg = msg[len("no change: "):] if msg.startswith("no change: ") else msg
        out.append({"kind": "edit", "request": r.get("request", ""), "ok": bool(r.get("ok")),
                    "message": "" if r.get("ok") else msg, "cost_usd": float(r.get("cost_usd", 0) or 0),
                    "version": v if r.get("ok") else None, "_key": (v, 1 if r.get("ok") else 0)})
    for e in log_:
        if e.get("kind") in ("manual", "restore", "restyle"):
            out.append({"kind": e["kind"], "request": e.get("request", ""), "ok": True, "message": "",
                        "cost_usd": 0.0, "version": e.get("version"), "_key": (e.get("version", 0), 1)})
    out.sort(key=lambda e: e.pop("_key"))
    return out


def restore_version(folder, k):
    """An earlier version becomes the current one again, as a new version (nothing is lost)."""
    out = _folder_path(folder)
    log_ = read(folder, "edits.json", as_json=True) or []
    n = len(log_) + 1
    k = int(k)
    if not 1 <= k < n:
        raise UserError("Ez a változat már az aktuális.")
    src = os.path.join(out, "versions", f"v{k}")
    if not os.path.exists(os.path.join(src, f"{NAME}.png")):
        raise UserError("Ez a változat nem található.")
    version = n + 1
    _keep_current(folder, version)
    for ext in (".png", ".svg", ".spec.json", ".report.json"):
        if os.path.exists(os.path.join(src, NAME + ext)):
            shutil.copyfile(os.path.join(src, NAME + ext), os.path.join(out, NAME + ext))
    log_.append({"version": version, "kind": "restore", "cost_usd": 0.0,
                 "request": f"Visszatérés a(z) {k}. változathoz",
                 "time": datetime.datetime.now().isoformat(timespec="seconds")})
    write(folder, "edits.json", log_)
    return {"ok": True, "version": version}


def ideas():
    """A few approved example tasks per category, for the start screen (clicking one fills the task card)."""
    cfg = config()
    out = {}
    for field in FIELD_ORDER:
        items = []
        for path in cfg.get("examples_3d" if field == "3d" else f"examples_{field}", [])[:8]:
            try:
                with open(os.path.join(CORE, path), encoding="utf-8") as f:
                    spec = json.load(f)
            except (OSError, ValueError):
                continue
            task = str(spec.get("task", "")).strip()
            if task:
                title = plain_math(task)
                items.append({"title": title[:90] + ("…" if len(title) > 90 else ""), "task": task})
        out[field] = items
    return out


INTERRUPTED = "interrupted.txt"      # why a run stopped half way (written by the app through note_interrupted)


def note_interrupted(folder, how, details=""):
    """A figure run that did not finish: how = "stopped" (the Leállítás button) or "crashed" (the engine stopped;
    details: its last error lines). Shown on the figure's page and kept for a bug report. Only for a run that
    left no log of its own (a finished run's log says everything)."""
    if how not in ("stopped", "crashed") or not os.path.isdir(_folder_path(folder)):
        return {"ok": False}
    if read(folder, f"{NAME}.run.json"):
        return {"ok": False}
    write(folder, INTERRUPTED, how + "\n" + str(details or "")[-6000:])
    return {"ok": True}


def thread(folder):
    out = _folder_path(folder)
    if not os.path.isdir(out):
        raise UserError("Ez az ábra már nincs meg.")
    run = read(folder, f"{NAME}.run.json", as_json=True) or {}
    spec = read(folder, f"{NAME}.spec.json", as_json=True) or {}
    log_ = read(folder, "edits.json", as_json=True) or []
    report = read(folder, f"{NAME}.report.json", as_json=True) or {}
    data = {
        "folder": folder, "task": (read(folder, "task.txt") or "").strip(), "mode": field_of(folder),
        "solution_given": (read(folder, "solution.txt") or "").strip(),
        "background": (read(folder, "background.txt") or "white").strip(),
        "colors": (read(folder, "colors.txt") or "color").strip(),
        "remarks": spec.get("remarks") or "", "solution": spec.get("solution") or "",
        "ok": os.path.exists(os.path.join(out, f"{NAME}.png")), "done": bool(run),
        "when": when_of(folder),
        "path": out,
    }
    attempts = run.get("attempts", [])
    # every attempt of the first figure, for the Napló tab
    data["log"] = [{"attempt": a.get("attempt", "?"), "model": a.get("model", ""), "effort": a.get("effort", ""),
                    "problems": [p[:300] for p in (a.get("problems", []) + a.get("layout_warnings", []))]}
                   for a in attempts]
    data["message"] = run.get("message", "")
    data["cost_usd"] = round(float(run.get("cost_usd", 0) or 0), 5)
    data["events"] = _events(folder, log_)
    if not data["ok"]:
        kind, text = failure(run)
        message = run.get("message", "") or "Nincs részletes napló."
        if not run:                                  # a run that did not finish: why, if the app noted it
            how, _, details = (read(folder, INTERRUPTED) or "").partition("\n")
            if how.strip() == "stopped":
                text, message = "A futást leállítottad, nem készült ábra.", "Leállítva (Leállítás gomb)."
            elif how.strip() == "crashed":
                text = "A rajzolómotor futás közben leállt, nem készült ábra."
                message = details.strip() or "A motor nem hagyott hibaüzenetet."
        data["failure"] = {
            "kind": kind, "text": text, "wrong_field": run.get("wrong_field"),
            "message": message,
            "attempts": data["log"],
        }
        return data
    versions, total = [], 0.0
    n = len(log_) + 1
    for k in range(1, n + 1):
        kind = log_[k - 2].get("kind") if k > 1 else None
        base = f"versions/v{k}/" if k < n else ""
        cost = float(run.get("cost_usd", 0)) if k == 1 else float(log_[k - 2].get("cost_usd", 0))
        total += cost
        versions.append({"k": k, "kind": kind or ("original" if k == 1 else "edit"),
                         "request": log_[k - 2]["request"] if k > 1 else "",
                         "png": base + f"{NAME}.png", "svg": base + f"{NAME}.svg",
                         "cost_usd": round(cost, 5), "total_usd": round(total, 5)})
    data["versions"] = versions
    data["checks"] = []
    for c in report.get("checks", []):
        chk = c["check"]
        what = chk.get("of", chk.get("point", chk.get("vertex", chk.get("graph", chk.get("solid", "")))))
        data["checks"].append({"ok": bool(c["ok"]), "text": f"{chk['type']} {what}: várt {c['expected']}, "
                                                            f"az ábrán {c['actual']}"})
    data["attempts"] = len(attempts)
    data["models"] = sorted({a.get("model", "") for a in attempts if a.get("model")})
    data["seconds"] = run.get("seconds", 0)
    return data


# ---------------------------------------------------------------- manual editing (no model, no cost)
def _gray_fills(folder, spec):
    """Which shapes the figure's black-and-white drawing actually fills (a lone shape that is simply the
    figure is not filled there): drawn once in grey to a scratch file."""
    with tempfile.TemporaryDirectory() as tmp:
        process_spec(spec, style_for((read(folder, "background.txt") or "white").strip(), "gray"),
                     os.path.join(tmp, "g"), human=True)
        return set(_render.LAST_FILLED)


TABLE_HELP = {
    "pont": "Pöttyel vagy pötty nélkül. A pont teljes elrejtéséhez: pötty nélkül, és töröld a feliratát.",
    "vonal": "Normál, szaggatott vagy vékony vonal; rejtett: nem látszik. Takarás szerint: a test takarásban "
             "lévő élei szaggatottak.",
    "terület": "Kitöltéssel vagy anélkül. A terület teljes elrejtéséhez: kitöltés nélkül, töröld a nevét, és "
               "rejtsd el az oldalait a Vonalak között.",
    "határ": "Az értelmezési tartomány végén álló szaggatott függőleges vonal.",
    "szög": "A szög íve: normál, szaggatott vagy vékony; rejtett: nem látszik.",
    "tengely": "A kiemelt szám jelölése a tengelyen (a rövid vonás); a Felirat a szám a tengely mellett, "
               "üresen hagyva nem látszik.",
    "halmaz": "A halmazok neve, az alaphalmaz neve és az ismeretlenek jele; üresen hagyva nem látszik. "
              "A Szín a kiemelt (satírozott) halmaz kitöltésének színe.",
}


def _spec_sig(spec):
    return hashlib.sha1(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def _texts_changed(before, after):
    """The free texts' changes in words, for the version history."""
    old = {t["id"]: t for t in before}
    new = {t["id"]: t for t in after}
    out = [f"új szöveg „{t['text']}”" for i, t in new.items() if i not in old]
    out += [f"szöveg törölve: „{t['text']}”" for i, t in old.items() if i not in new]
    out += [f"szöveg „{t['text']}”" for i, t in new.items() if i in old and t != old[i]]
    return out


def _hit_key(spec):
    """The editor's click map names elements by object id; the tables by row (_k: the object's index,
    with ":side:AB" or ":disc" for a polygon's side or a circle's disc)."""
    index = {o.get("id"): i for i, o in enumerate(spec.get("objects", [])) if o.get("id") is not None}

    def k(key):
        base, _, rest = str(key).partition(":")
        i = index.get(base)
        return None if i is None else str(i) + (":" + rest if rest else "")
    return k


def _canvas(spec, bg, layout=None):
    """The editor's picture: spec drawn as SVG into a scratch folder, with every label at its place in
    layout (None: placed automatically, slow; the places found then are returned as the layout to
    keep). Returns {svg, hits, layout} or {error}."""
    spec = dict(spec)
    if layout is not None:
        spec["layout"] = layout
    else:
        spec.pop("layout", None)
    with tempfile.TemporaryDirectory() as tmp:
        base = os.path.join(tmp, NAME)
        report = process_spec(spec, style_for(bg, "color"), base, human=True, formats=("svg",))
        if not report.get("rendered"):
            return {"error": _draw_error(report)}
        with open(base + ".svg", encoding="utf-8") as f:
            svg = f.read()
        with open(base + ".hits.json", encoding="utf-8") as f:
            hits = json.load(f)
    if layout is None:
        layout = {"scale": report.get("scale", 1.0),
                  "labels": {h["key"]: h["at"] + [h["hw"], h["hh"]] for h in hits["labels"]}}
    k = _hit_key(spec)
    custom = set(layout.get("custom") or [])
    for h in hits["items"] + hits["labels"]:
        h["_k"] = k(h["key"])
    for h in hits["labels"]:                     # placed by hand (egyéni), or where the program put it (auto)
        h["custom"] = h["key"] in custom or h["key"].startswith("text:")
    hits["layers"] = {key: k(key) for key in hits.get("order", [])}
    svg = svg[svg.find("<svg"):]                       # inline in the window: no XML prolog or doctype
    return {"svg": svg, "hits": hits, "layout": layout}


def _draw_error(report):
    err = str(report.get("error") or "")
    if "drawing failed" in err and re.search(r"Parse|Unknown symbol|Expected", err):
        sym = re.search(r"Unknown symbol: (\\\\?[A-Za-z]+)", err)
        if sym:
            return f"Ismeretlen parancs a feliratban: {sym.group(1)}"
        return "Hibás képlet a feliratban: nézd meg a { } zárójeleket és a $ jeleket (párban kell lenniük)."
    if "drawing failed" in err:
        return "A felirat nem rajzolható ki: " + err.split("drawing failed:", 1)[1].strip()[:200]
    return "Az újrarajzolás nem sikerült. " + err[:300]


def _moved(layout, moves, order=None, texts=None):
    """The kept label places with the editor's moves: {key: [x, y]} a new place, {key: None} automatic;
    order: the elements' layer order (keys, bottom first), None: unchanged; texts: the free texts
    ([{id, text, at, color}]), None: unchanged. A moved free text ("text:<id>") keeps its place in its own entry."""
    if order is not None:
        layout = dict(layout or {}, order=[str(k) for k in order])
    if texts is not None:
        layout = dict(layout or {}, texts=[{"id": str(t["id"]), "text": str(t.get("text", "")),
                                            "at": [float(t["at"][0]), float(t["at"][1])],
                                            "color": t.get("color") or "black"}
                                           for t in texts if t.get("at")])
    moves = dict(moves or {})
    by_id = {f"text:{t['id']}": t for t in (layout or {}).get("texts") or []}
    for key in [k for k in moves if k in by_id]:
        at = moves.pop(key)
        if at is not None:
            by_id[key]["at"] = [float(at[0]), float(at[1])]
    labels = dict((layout or {}).get("labels") or {})
    custom = set((layout or {}).get("custom") or [])          # the labels the teacher placed (egyéni hely)
    for key, at in moves.items():
        if at is None:
            custom.discard(key)
        else:
            custom.add(key)
        if at is None:
            labels.pop(key, None)
        else:
            size = (labels.get(key) or [0, 0, 0, 0])[2:4]
            labels[key] = [float(at[0]), float(at[1])] + list(size)
    return dict(layout or {}, labels=labels, custom=sorted(custom))


def editor_tables(folder):
    """Kézi szerkesztés: the figure's elements in tables (points, lines, areas, and for functions and
    sets their own), each with only its own options, and the figure itself to click on (canvas: SVG, its
    click map, every label kept where it is now; see _canvas). The rows and the kept label places are
    saved in a scratch file next to the figure, so the edits apply to exactly what was shown."""
    spec = with_ids(read(folder, f"{NAME}.spec.json", as_json=True) or {"objects": []})
    gray = (read(folder, "colors.txt") or "color").strip() == "gray"
    has_axes = any(o.get("type") in ("axes", "graph") for o in spec.get("objects", []))
    rows = editor.rows(spec, gray_filled=_gray_fills(folder, spec) if gray else None,
                       dots=editor.dots_of(spec, style_for("white", "color")),
                       right=editor.right_angles_of(spec, style_for("white", "color")),
                       axes=editor.axis_info(spec, style_for("white", "color")) if has_axes else None)
    bg = (read(folder, "background.txt") or "white").strip()
    canvas = {"error": "Üres ábra."}
    if spec.get("objects"):
        # a black-and-white figure is shown as it is (black, grey), drawn from what its rows say: the very spec
        # every edit starts from (_edited, explicit), so a colour set in the editor is drawn as set
        shown = editor.apply(spec, rows, rows, explicit=True)[0] if gray else spec
        canvas = _canvas(shown, bg, spec.get("layout"))
        if spec.get("layout") and "error" in canvas:     # an outdated layout: start again from automatic places
            canvas = _canvas(shown, bg, None)
    sig = _spec_sig(read(folder, f"{NAME}.spec.json", as_json=True) or {"objects": []})
    write(folder, "editor_rows.json", {"sig": sig, "rows": rows, "layout": canvas.get("layout")})
    has_edges = any(":edge:" in r["_k"] for r in rows)
    tables = []
    parts = editor.split(rows)
    for kind, title, looks, colours, with_side in editor.TABLES:
        part = parts[kind]
        if not part:
            continue
        looks = [x for x in (looks or []) if x != editor.BY_VISIBILITY or has_edges]
        if kind == "halmaz":
            cols = [("Elem", "Elem", None), ("Felirat", "Felirat", "text"), ("Szín", "Szín", colours)]
        elif kind == "határ":
            cols = [("Elem", "Elem", None), ("Megjelenés", "Megjelenés", looks), ("Szín", "Szín", colours)]
        else:
            cols = [("Elem", "Elem", None),
                    ("Megjelenés", "Jelölés" if kind == "tengely" else "Megjelenés", looks),
                    ("Szín", "Jelölés színe" if kind == "tengely" else "Szín", colours),
                    ("Felirat", "Felirat", "text"),
                    ("Felirat színe", "Felirat színe", editor.LABEL_COLOURS)]
            if with_side:
                cols.append(("Felirat helye", "Felirat helye", editor.SIDES))
            if kind == "szög":            # its arcs (not for a right angle's sign) and its size, set by hand
                three = any(r.get("Ív") == editor.ARCS[2] for r in part)
                cols += [("Ív", "Ív", editor.ARCS if three else editor.ARCS[:2]), ("Méret", "Méret", "size")]
            if kind == "vonal" and any(r.get("Jelölés") for r in part):     # equal-length marks on a side
                cols.append(("Jelölés", "Egyenlőség jele", editor.TICKS))
        tables.append({
            "kind": kind, "title": title, "help": TABLE_HELP.get(kind, ""),
            "columns": [{"key": k, "title": t, "options": (None if o in (None, "text", "size") else
                                                          [{"value": v, "label": editor.shown(v)} for v in o]),
                         "text": o == "text", "size": o == "size"} for k, t, o in cols],
            "rows": [{"_k": r["_k"], **{k: r.get(k) for k, _, _ in cols}} for r in part],
        })
    canvas.pop("layout", None)
    return {"tables": tables, "background": bg, "empty": not rows, "canvas": canvas,
            "rows": {r["_k"]: r for r in rows}, "texts": (spec.get("layout") or {}).get("texts") or []}


def _edited(folder, edited):
    """The spec with the editor's row edits applied, and the rows' change descriptions."""
    spec = read(folder, f"{NAME}.spec.json", as_json=True)
    saved = read(folder, "editor_rows.json", as_json=True) or {}
    if not spec or saved.get("sig") != _spec_sig(spec):
        raise UserError("Az ábra időközben megváltozott; nyisd meg újra a Kézi szerkesztést.")
    rows = saved["rows"]
    gray = (read(folder, "colors.txt") or "color").strip() == "gray"
    after = editor.merge(rows, {k: {c: (None if v == "" and c != "Felirat" else v) for c, v in cells.items()}
                                for k, cells in (edited or {}).items()})
    # a black-and-white figure becomes an ordinary one with what the table shows (black, grey)
    new_spec, changes = editor.apply(with_ids(spec), rows, after, explicit=gray)
    return new_spec, changes, saved


def draft(folder, bg, edited, moves, order=None, texts=None):
    """The editor's live picture: the edits and label moves drawn as SVG, nothing saved (a fraction of a
    second, since every label keeps its place). {svg, hits} or {error} (e.g. a label that is no formula)."""
    if bg not in BACKGROUNDS:
        bg = "white"
    new_spec, _, saved = _edited(folder, edited)
    try:
        out = _canvas(new_spec, bg, _moved(saved.get("layout"), moves, order, texts))
    except Exception as e:          # noqa: BLE001 - shown next to the label being typed, never a crash
        return {"error": f"{type(e).__name__}: {e}"[:300]}
    out.pop("layout", None)
    return out


def apply_manual(folder, bg, edited, moves=None, order=None, texts=None):
    """A teacher's free edit: background, the elements' display properties and the labels' places. The
    saved spec is drawn again (no model call, no credits); the result is a new version of the figure.
    edited: {_k: {column: value}} from the tables and the figure's pop-ups; moves: {label key: [x, y] or
    None (automatic)} from dragging labels; order: the layer order (element keys, bottom first) or None;
    texts: the free texts ([{id, text, at: [x, y], color}]) or None.
    Every label keeps its place from now on (spec["layout"])."""
    if bg not in BACKGROUNDS:
        bg = "white"
    out = _folder_path(folder)
    new_spec, changes, saved = _edited(folder, edited)
    if saved.get("layout"):
        before = (saved["layout"].get("texts") or [])
        new_spec["layout"] = _moved(saved["layout"], moves, order, texts)
        moves = {k: v for k, v in (moves or {}).items() if not str(k).startswith("text:")}
        placed = sum(1 for v in (moves or {}).values() if v is not None)
        freed = len(moves or {}) - placed
        changes = list(changes) + ([f"{placed} felirat áthelyezve"] if placed else []) \
            + ([f"{freed} felirat automatikus helyen"] if freed else []) \
            + (["rétegsorrend"] if order is not None else []) \
            + _texts_changed(before, new_spec["layout"].get("texts") or [])
    old_bg = (read(folder, "background.txt") or "white").strip()
    log_ = read(folder, "edits.json", as_json=True) or []
    version = len(log_) + 2
    keep = _keep_current(folder, version)
    report = process_spec(new_spec, style_for(bg, "color"), os.path.join(out, NAME), human=True)
    if not report.get("rendered"):
        for ext in (".png", ".svg", ".spec.json", ".report.json"):   # the previous version stays the current one
            src = os.path.join(keep, NAME + ext)
            if os.path.exists(src):
                shutil.copyfile(src, os.path.join(out, NAME + ext))
        shutil.rmtree(keep, ignore_errors=True)
        raise UserError("Az újrarajzolás nem sikerült, az ábra változatlan. " + (report.get("error") or ""))
    write(folder, f"{NAME}.spec.json", new_spec)
    write(folder, "background.txt", bg + "\n")
    write(folder, "colors.txt", "color\n")
    parts = [BACKGROUNDS[bg]] if bg != old_bg else []
    parts += list(changes)
    summary = "; ".join(parts) or "újrarajzolás"
    log_.append({"version": version, "kind": "manual", "cost_usd": 0.0,
                 "request": summary if len(summary) < 400 else summary[:397] + "…",
                 "time": datetime.datetime.now().isoformat(timespec="seconds")})
    write(folder, "edits.json", log_)
    try:
        os.remove(os.path.join(out, "editor_rows.json"))
    except OSError:
        pass
    return {"ok": True}


# ---------------------------------------------------------------- files out
def export_file(folder, rel, dest):
    shutil.copyfile(_rel_path(folder, rel), dest)
    return {"path": dest}


def bug_report(folder, dest):
    """The run's folder as a zip: everything needed to find out what went wrong."""
    root = _folder_path(folder)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for base, _, files in os.walk(root):
            for fn in files:
                path = os.path.join(base, fn)
                z.write(path, os.path.join(folder, os.path.relpath(path, root)))
    return {"path": dest}


def delete_figure(folder):
    """The folder and everything in it (every version, attempt, edit and export file). A synced Documents
    folder (OneDrive) may hold a file or a just-emptied folder for a moment, and may mark files read-only, so
    read-only flags are cleared and removing is retried briefly. Files that still cannot be removed (open in
    another program) are reported, never silently left behind."""
    import stat
    import time
    path = _folder_path(folder)

    def writable_again(func, p, *_):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass
    for wait in (0, 0.3, 1.0, 2.0):
        time.sleep(wait)
        if os.path.exists(path):
            shutil.rmtree(path, onexc=writable_again)
        if not os.path.exists(path):
            break
    left = [os.path.relpath(os.path.join(b, f), path) for b, _, fs in os.walk(path) for f in fs] \
        if os.path.exists(path) else []
    if left:
        raise UserError(f"Nem sikerült mindent törölni: {len(left)} fájl maradt (pl. {left[0]}), valószínűleg "
                        "egy másik program használja. Zárd be, és töröld újra.")
    return {"ok": True}


def info():
    cfg = config()
    return {"home": home(), "figures": results(), "model": cfg["model"],
            "figure_cost_usd": float(cfg.get("figure_cost_usd", 0.06)),
            "fields": [{"key": f, "name": FIELDS[f], "help": FIELD_HELP[f]} for f in FIELD_ORDER],
            "demo": bool(os.environ.get("MATH_ILLUSTRATOR_FAKE_SPEC"))}
