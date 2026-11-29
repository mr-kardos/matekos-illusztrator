"""JSON-lines bridge for the desktop app.

The Tauri app spawns `python -m mi_engine.bridge` and talks over stdin/stdout, one JSON object per line
in each direction. Every command carries an "id"; its answer is a "reply" with the same id. Commands run
on worker threads, so the window stays responsive; at most one model job (figure, modification,
benchmark) runs at a time.

Commands (stdin), all {"id": n, "cmd": ..., ...}:
  info                                     paths, model, categories, scoring criteria
  list                                     every figure, newest first (history, library)
  spent                                    costs of the figures on this computer
  thread        folder                     one figure: task, versions, checks, or why none was made
  image         folder, rel                a PNG as base64 (rel: "abra.png", "versions/v1/abra.png")
  generate      task, solution, mode, background, colors, [folder]     a new figure (model job)
  edit          folder, request            a modification (model job)
  editor        folder                     the manual editor's tables
  manual        folder, background, edited a manual edit (no model)
  score         folder, criteria, comment
  export        folder, rel, dest          copy a file (PNG, SVG) to where the user chose
  bug_report    folder, dest               the folder as a zip
  delete        folder
  bench_info / bench_image folder / bench_reference task / bench_run name (model job)
  bench_export  run, dest / bench_delete runs
  set_model     model

Events (stdout):
  {"type": "ready", "engine_version": ...}
  {"type": "reply", "id": n, "ok": true, "data": ...}
  {"type": "reply", "id": n, "ok": false, "error": "...", "user": bool}   user: Hungarian text for the window
  {"type": "progress", "id": n, "line": "..."}                            a pipeline log line
  {"type": "progress", "id": n, "frac": 0.4, "text": "..."}               benchmark progress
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
                folder, res = L.make_figure(a("task") or "", a("solution") or "", a("mode") or "geometry",
                                            a("background") or "white", a("colors") or "color", log,
                                            folder=a("folder"))
                return {"folder": folder, "ok": res.ok, "cost_usd": res.cost_usd}
            return self._job(run)
        if cmd == "edit":
            return self._job(lambda: L.run_edit(a("folder"), a("request") or "", log))
        if cmd == "editor":
            return L.editor_tables(a("folder"))
        if cmd == "manual":
            return L.apply_manual(a("folder"), a("background") or "white", a("edited") or {})
        if cmd == "score":
            return L.save_score(a("folder"), a("criteria") or {}, a("comment") or "")
        if cmd == "export":
            return L.export_file(a("folder"), a("rel"), a("dest"))
        if cmd == "bug_report":
            return L.bug_report(a("folder"), a("dest"))
        if cmd == "delete":
            return L.delete_figure(a("folder"))
        if cmd == "bench_info":
            return L.bench_info()
        if cmd == "bench_image":
            return L.bench_image(a("folder"))
        if cmd == "bench_reference":
            return L.bench_reference_b64(a("task"))
        if cmd == "bench_run":
            return self._job(lambda: L.bench_run(a("name"), lambda frac, text: emit(
                {"type": "progress", "id": rid, "frac": frac, "text": text})))
        if cmd == "bench_export":
            return L.bench_export(a("run"), a("dest"))
        if cmd == "bench_delete":
            return L.bench_delete(a("runs") or [])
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
