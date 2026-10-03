"""Render hand-written spec files into validated, consistently styled illustrations.

    python illustrate.py examples/*.json --out out
"""
import argparse
import glob
import json
import os
import sys

from engine import blocking_problems, load_style, process_spec

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("specs", nargs="+", help="spec JSON files")
    ap.add_argument("--style", default=os.path.join(HERE, "style.json"))
    ap.add_argument("--out", default="out")
    ap.add_argument("--force", action="store_true", help="render even if checks fail")
    args = ap.parse_args()
    args.specs = [p for pat in args.specs for p in (sorted(glob.glob(pat)) or [pat])]

    style = load_style(args.style)
    os.makedirs(args.out, exist_ok=True)
    failed = 0
    for path in args.specs:
        name = os.path.splitext(os.path.basename(path))[0]
        with open(path, encoding="utf-8") as f:
            spec = json.load(f)
        result = process_spec(spec, style, os.path.join(args.out, name), force=args.force)
        print(f"[{'OK  ' if result['ok'] else 'FAIL'}] {name}")
        for p in blocking_problems(result):
            print(f"       {p}")
        for w in result.get("warnings", []):
            if "font" not in w:
                print(f"       warning: {w}")
        if not result["ok"]:
            failed += 1
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
