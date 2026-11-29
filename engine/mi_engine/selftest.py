"""Run by the installer: proves the environment works. Prints one JSON result line.

Imports every library the engine needs and draws one approved example, so a broken install (a missing
font, a drawing library that does not load) is caught during setup instead of at the first figure.
"""
import json
import os
import sys
import tempfile


def main() -> None:
    real_stdout = sys.stdout
    sys.stdout = sys.stderr                       # only the result line goes to stdout
    try:
        import anthropic  # noqa: F401

        from . import CORE
        from . import library  # noqa: F401  (imports the whole core)
        from engine import load_style, process_spec
        with open(os.path.join(CORE, "examples", "04_thales.json"), encoding="utf-8") as f:
            spec = json.load(f)
        with tempfile.TemporaryDirectory() as tmp:
            report = process_spec(spec, load_style(), os.path.join(tmp, "test"))
            if not report.get("rendered"):
                raise RuntimeError("the test figure could not be drawn: " + str(report.get("error", "")))
        result = {"type": "result", "ok": True, "python": sys.version.split()[0]}
    except Exception as e:  # noqa: BLE001
        result = {"type": "result", "ok": False, "error": f"{type(e).__name__}: {e}"}
    real_stdout.write(json.dumps(result) + "\n")
    real_stdout.flush()
    sys.exit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
