"""Task text in, verified illustration out.

    python pipeline.py tasks/feladat1.txt                 one task from a file
    python pipeline.py tasks/*.txt --out results          several tasks, one after another
    python pipeline.py --text "Az ABCD húrnégyszögben ..."  task typed on the command line
    python pipeline.py feladat.txt --solution megoldas.txt  with your own solution (notation and method kept)

Needs the environment variable ANTHROPIC_API_KEY (see SETUP.md).
"""
import argparse
import glob
import os
import sys

from pipeline_core import illustrate_task, load_config


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*", help="text files, one task each")
    ap.add_argument("--text", help="task text given directly")
    ap.add_argument("--mode", choices=["2d", "geometry", "functions", "sets", "graphs", "3d"], default="2d",
                    help="the tab: geometry, functions, sets, graphs, 3d (solids); 2d = all 2D rules at once")
    ap.add_argument("--solution", help="file with your own solution (its notation and method are followed); "
                                       "for task files, a NAME.solution.txt next to NAME.txt is used automatically")
    ap.add_argument("--out", default="results")
    ap.add_argument("--model", help="override the model from config.json")
    args = ap.parse_args()
    args.files = [p for pat in args.files for p in (sorted(glob.glob(pat)) or [pat])]

    if not args.files and not args.text:
        ap.error("give task files or --text")
    config = load_config()
    from llm_providers import API_KEY_VARS
    names = API_KEY_VARS[config.get("provider", "anthropic")]
    if not any(os.environ.get(n) for n in names):
        sys.exit(f"{names[0]} is not set (see SETUP.md)")
    if args.model:
        config["model"] = args.model

    def read(path):
        with open(path, encoding="utf-8") as f:
            return f.read()
    given = read(args.solution) if args.solution else None
    jobs = [("task", args.text, given)] if args.text else []
    for path in args.files:
        if path.endswith(".solution.txt"):
            continue
        own = os.path.splitext(path)[0] + ".solution.txt"
        sol = given if given is not None else (read(own) if os.path.exists(own) else None)
        jobs.append((os.path.splitext(os.path.basename(path))[0], read(path), sol))

    results = [illustrate_task(text, args.out, name=name, config=config, solution_text=sol, mode=args.mode)
               for name, text, sol in jobs]
    print("\nSummary")
    for r in results:
        print(f"  {'OK  ' if r.ok else 'FAIL'} {r.name:30s} attempts {len(r.attempts)}  ${r.cost_usd:.4f}  {r.message}")
    print(f"  total cost ${sum(r.cost_usd for r in results):.4f}")
    sys.exit(0 if all(r.ok for r in results) else 1)


if __name__ == "__main__":
    main()
