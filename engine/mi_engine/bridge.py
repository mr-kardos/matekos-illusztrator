"""JSON-lines bridge for the desktop app.

The Tauri app spawns `python -m mi_engine.bridge` and talks over stdin/stdout, one JSON object per line
in each direction. Every command carries an "id"; its answer is a "reply" with the same id. Commands run
on worker threads, so the window stays responsive; at most one model job (figure or modification)
runs at a time.

Commands (stdin), all {"id": n, "cmd": ..., ...}:
  info                                     paths, model, categories
  list                                     every figure, newest first (history, library)
  spent                                    costs of the figures on this computer
  thread        folder                     one figure: task, versions, checks, or why none was made
  image         folder, rel                a PNG as base64 (rel: "abra.png", "versions/v1/abra.png")
  generate      task, solution, mode, background, colors, [folder]     a new figure (model job)
  edit          folder, request            a modification (model job)
  editor        folder                     the manual editor: tables, and the figure as SVG with its click map
  draft         folder, background, edited, moves, order, texts     the edits drawn live (SVG + click map)
  manual        folder, background, edited, moves, order, texts     a manual edit (no model): a new version
  restore       folder, version            an earlier version becomes the current one (as a new version)
  ideas                                    a few example tasks per category (start screen)
  export        folder, rel, dest          copy a file (PNG, SVG) to where the user chose
  bug_report    folder, dest               the folder as a zip
  delete        folder
  set_model     model
  check_key                                whether an own API key works: {"ok": true | false | null} (null: can't tell)
  note_interrupted folder, how, details    a run that did not finish: "stopped" or "crashed" (+ the engine's last lines)

Events (stdout):
  {"type": "ready", "engine_version": ...}
  {"type": "reply", "id": n, "ok": true, "data": ...}
  {"type": "reply", "id": n, "ok": false, "error": "...", "user": bool}   user: Hungarian text for the window
  {"type": "progress", "id": n, "line": "..."}                            a pipeline log line
  {"type": "progress", "id": n, "folder": "..."}                          a new figure's folder, at once
  {"type": "busy", "busy": bool}                                          a model job started / ended

The API key comes from ANTHROPIC_API_KEY (own key or invite code) and, for invite codes,
ANTHROPIC_BASE_URL points at the shared-key proxy. Both are set by the app; the SDK reads them.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor

_out_lock = threading.Lock()
_proto = sys.stdout


def emit(ev: dict) -> None:
    line = json.dumps(ev, ensure_ascii=False)
    with _out_lock:
        _proto.write(line + "\n")
        _proto.flush()


def check_key() -> dict:
    """Whether the own API key (ANTHROPIC_API_KEY) works, by listing one model (costs nothing): ok true; false with
    the reason when Anthropic refuses the key; null when it cannot be told (offline, overloaded…)."""
    try:
        import anthropic
    except Exception:
        return {"ok": None}
    try:
        anthropic.Anthropic(max_retries=0, timeout=15).models.list(limit=1)
        return {"ok": True}
    except anthropic.AuthenticationError:
        return {"ok": False, "reason": "auth"}
    except anthropic.PermissionDeniedError:
        return {"ok": False, "reason": "permission"}
    except Exception:
        return {"ok": None}


class Bridge:
    def __init__(self) -> None:
        from . import library
        self.lib = library
        self.pool = ThreadPoolExecutor(max_workers=4)
        self.job_lock = threading.Lock()

    # ------------------------------------------------------------------ model jobs
    def _job(self, fn):
        if not self.job_lock.acquire(blocking=False):
            raise self.lib.UserError("Még dolgozom az előző kérésen; várd meg, vagy állítsd le.")
        emit({"type": "busy", "busy": True})
        try:
            return fn()
        finally:
            self.job_lock.release()
            emit({"type": "busy", "busy": False})

    def handle(self, msg: dict, rid):
        L = self.lib
        cmd = msg.get("cmd")
        a = msg.get

        def log(line):
            emit({"type": "progress", "id": rid, "line": str(line)})

        if cmd == "info":
            return L.info()
        if cmd == "check_key":
            return check_key()
        if cmd == "note_interrupted":
            return L.note_interrupted(a("folder"), a("how"), a("details") or "")
        if cmd == "list":
            return L.list_rows()
        if cmd == "spent":
            return L.spent()
        if cmd == "thread":
            return L.thread(a("folder"))
        if cmd == "image":
            return L.image_b64(a("folder"), a("rel") or "abra.png")
        if cmd == "generate":
            def run():
                folder = a("folder") or L.new_folder()
                emit({"type": "progress", "id": rid, "folder": folder})
                folder, res = L.make_figure(a("task") or "", a("solution") or "", a("mode") or "geometry",
                                            a("background") or "white", a("colors") or "color", log,
                                            folder=folder)
                return {"folder": folder, "ok": res.ok, "cost_usd": res.cost_usd}
            return self._job(run)
        if cmd == "edit":
            return self._job(lambda: L.run_edit(a("folder"), a("request") or "", log))
        if cmd == "editor":
            return L.editor_tables(a("folder"))
        if cmd == "manual":
            return L.apply_manual(a("folder"), a("background") or "white", a("edited") or {}, a("moves") or {},
                                  a("order"), a("texts"))
        if cmd == "draft":
            return L.draft(a("folder"), a("background") or "white", a("edited") or {}, a("moves") or {}, a("order"),
                           a("texts"))
        if cmd == "restore":
            return L.restore_version(a("folder"), a("version"))
        if cmd == "ideas":
            return L.ideas()
        if cmd == "export":
            return L.export_file(a("folder"), a("rel"), a("dest"))
        if cmd == "bug_report":
            return L.bug_report(a("folder"), a("dest"))
        if cmd == "delete":
            return L.delete_figure(a("folder"))
        if cmd == "set_model":
            os.environ["APP_ENGINE_MODEL"] = str(a("model") or "")
            return {"model": L.config()["model"]}
        raise L.UserError(f"Ismeretlen parancs: {cmd}")

    def dispatch(self, msg: dict) -> None:
        rid = msg.get("id")

        def work():
            try:
                emit({"type": "reply", "id": rid, "ok": True, "data": self.handle(msg, rid)})
            except self.lib.UserError as e:
                emit({"type": "reply", "id": rid, "ok": False, "error": str(e), "user": True})
            except Exception as e:  # noqa: BLE001 - never crash the bridge
                traceback.print_exc(file=sys.stderr)
                emit({"type": "reply", "id": rid, "ok": False, "error": f"{type(e).__name__}: {e}", "user": False})
        self.pool.submit(work)


def main() -> None:
    global _proto
    # UTF-8 regardless of the OS console encoding; stray prints of the drawing code go to stderr,
    # stdout carries only the protocol
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    sys.stdin.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    _proto = sys.stdout
    sys.stdout = sys.stderr
    try:
        bridge = Bridge()
    except Exception as e:  # noqa: BLE001 - a broken install: say so instead of exiting silently
        emit({"type": "fatal", "message": f"{type(e).__name__}: {e}"})
        raise
    try:
        from ._version import APP_VERSION as engine_version
    except ImportError:
        engine_version = "unknown"
    emit({"type": "ready", "engine_version": engine_version})
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            bridge.dispatch(json.loads(line))
        except Exception as e:  # noqa: BLE001
            emit({"type": "reply", "id": None, "ok": False, "error": f"{type(e).__name__}: {e}", "user": False})


if __name__ == "__main__":
    main()
