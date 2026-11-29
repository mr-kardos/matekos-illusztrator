"""Visual regression for the renderer: which figures did a change affect?

    python tools/visual_regression.py            compare every example figure with its reference
    python tools/visual_regression.py --update   accept the current figures as the new references

Every approved example (examples/, examples3d/) is rendered and compared pixel by pixel with its
reference image in tests/reference/. Changed figures are listed, and for each a side-by-side
image (reference | new | differences in red) is written to out_regression/, so every side effect
of a renderer change can be looked at. References depend on the fonts and libraries of the
computer they were made on: make and compare them on the same machine.
"""
import argparse
import glob
import json
import os
import shutil
import sys
import tempfile

import numpy as np
from PIL import Image

DEV = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.join(os.path.dirname(DEV), "engine", "mi_engine", "core")   # the figure engine
sys.path.insert(0, ROOT)
from engine import load_style, process_spec  # noqa: E402

REF = os.path.join(DEV, "tests", "reference")
OUT = os.path.join(os.path.dirname(DEV), "out_regression")


def render_all(target):
    style = load_style()
    names = []
    for path in sorted(glob.glob(os.path.join(ROOT, "examples", "*.json"))) + \
            sorted(glob.glob(os.path.join(ROOT, "examples3d", "*.json"))):
        prefix = "3d_" if "examples3d" in path else ""
        name = prefix + os.path.basename(path)[:-5]
        with open(path, encoding="utf-8") as f:
            spec = json.load(f)
        report = process_spec(spec, style, os.path.join(target, name))
        if report.get("rendered"):
            names.append(name)
        else:
            print(f"  not rendered: {name}: {report.get('error')}")
    return names


def difference(a_path, b_path, threshold=40):
    """Share of pixels that differ clearly (anti-aliasing noise ignored), and a red mask."""
    a = np.asarray(Image.open(a_path).convert("RGB"), dtype=int)
    b = np.asarray(Image.open(b_path).convert("RGB"), dtype=int)
    if a.shape != b.shape:
        return 1.0, None
    mask = np.abs(a - b).max(axis=2) > threshold
    return float(mask.mean()), mask


def side_by_side(ref_path, new_path, mask, out_path):
    ref, new = Image.open(ref_path).convert("RGB"), Image.open(new_path).convert("RGB")
    h = max(ref.height, new.height)
    diff = new.copy()
    if mask is not None:
        arr = np.asarray(diff).copy()
        arr[mask] = [218, 41, 28]
        diff = Image.fromarray(arr)
    sheet = Image.new("RGB", (ref.width + new.width + diff.width + 40, h), (235, 235, 235))
    x = 0
    for im in (ref, new, diff):
        sheet.paste(im, (x, 0))
        x += im.width + 20
    sheet.save(out_path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--update", action="store_true", help="accept the current figures as references")
    ap.add_argument("--tolerance", type=float, default=0.0005, help="share of differing pixels still counted as same")
    args = ap.parse_args()
    tmp = tempfile.mkdtemp()
    names = render_all(tmp)
    if args.update:
        os.makedirs(REF, exist_ok=True)
        for n in names:
            shutil.copyfile(os.path.join(tmp, n + ".png"), os.path.join(REF, n + ".png"))
        print(f"{len(names)} reference images updated in tests/reference/")
        return 0
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    changed, new_ones = [], []
    for n in names:
        ref = os.path.join(REF, n + ".png")
        if not os.path.exists(ref):
            new_ones.append(n)
            continue
        share, mask = difference(ref, os.path.join(tmp, n + ".png"))
        if share > args.tolerance:
            changed.append((n, share))
            side_by_side(ref, os.path.join(tmp, n + ".png"), mask, os.path.join(OUT, n + ".png"))
    print(f"{len(names)} figures compared: {len(names) - len(changed) - len(new_ones)} unchanged, "
          f"{len(changed)} changed, {len(new_ones)} without a reference")
    for n, share in sorted(changed, key=lambda x: -x[1]):
        print(f"  changed  {n:45s} {100 * share:5.2f}% of the pixels  -> out_regression/{n}.png")
    for n in new_ones:
        print(f"  new      {n} (no reference yet: --update accepts it)")
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
