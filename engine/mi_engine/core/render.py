"""Deterministic renderer implementing the Matekos graphics guide.

All visual decisions come from style.json. The spec only assigns semantic
roles ("given", "internal", "auxiliary", "highlight", ...). Sizes are defined
in points, so marks and labels have the same physical size in every output.

Guide rules implemented here (numbers refer to the guide):
  opaque white canvas, 10% padding (1-3); black primary and thinner internal
  lines, butt caps, miter joins (8-13); black dashed lines (15-16); red / green /
  blue highlights at primary weight, whose endpoints and labels share the
  highlight colour (17-22); opaque peach fill of polygons, or of a circle that contains no
  polygon (23-27); Bookman-style serif, italic variables, upright numbers,
  decimal comma, black labels except on highlights (30-39); labels centred on segments, horizontal,
  never overlapping (41-45); right angle = arc + dot, arcs at primary weight
  (46-48); dots at points coloured like the elements meeting there (49-52);
  coordinate axes with arrowheads, ticks and x/y names (58-63); uniform angle-arc radius from 80 deg up, larger arcs for narrower angles (57).
"""
import glob
import logging
import functools
import math
import os
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Arc, Circle, Polygon
from matplotlib.path import Path
from matplotlib.textpath import TextPath

from geometry import angle_of, cross, rot90, unit

try:
    from shapely.geometry import Point as _ShPoint
except ImportError:          # only needed for Venn diagrams
    _ShPoint = None

CM = 1 / 2.54
# font matching chatter ("findfont: ... now using 300") is not useful to the user
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
# some matplotlib versions take the enlarged root sign from the built-in math font and say so
logging.getLogger("matplotlib.mathtext").setLevel(logging.ERROR)
HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIRS = [os.path.join(HERE, "fonts"), "/usr/share/texmf/fonts/opentype/public/tex-gyre",
             "/usr/share/fonts/opentype/tex-gyre"]


def _dir(deg):
    a = math.radians(deg)
    return np.array([math.cos(a), math.sin(a)])


def _clip(p, d, box, ray=False):
    tmin, tmax = (0.0 if ray else -math.inf), math.inf
    for i, (lo, hi) in enumerate(((box[0], box[1]), (box[2], box[3]))):
        if abs(d[i]) < 1e-12:
            if not lo <= p[i] <= hi:
                return None
            continue
        t1, t2 = sorted(((lo - p[i]) / d[i], (hi - p[i]) / d[i]))
        tmin, tmax = max(tmin, t1), min(tmax, t2)
    return None if tmin >= tmax else (p + tmin * d, p + tmax * d)


def mark_key(v):
    """How an axis value is named in "marks" and "domain_lines": -5, 2.5 (no trailing zeros)."""
    v = float(v)
    return str(int(round(v))) if abs(v - round(v)) < 1e-9 else f"{v:g}"


def _unit(v):
    n = float(np.hypot(*v))
    return v / n if n > 1e-15 else v


def _closest(ob, x):
    """Closest point of an obstacle to x (data coordinates)."""
    kind = ob[0]
    if kind in ("seg", "frame"):     # "frame": an unlabelled outline (a plane's edge): kept clear of labels,
        a, b = ob[1], ob[2]           # but never mistaken for the line a label belongs to
        d = b - a
        t = min(1.0, max(0.0, float(np.dot(x - a, d) / max(np.dot(d, d), 1e-18))))
        return a + t * d
    if kind == "circle":
        c, r = ob[1], ob[2]
        v = x - c
        n = float(np.hypot(*v))
        return c + r * (v / n if n > 1e-12 else np.array([1.0, 0.0]))
    if kind == "arc":
        c, r, t1, sweep = ob[1:]
        if ((angle_of(x - c) - t1) % 360) <= sweep:
            return _closest(("circle", c, r), x)
        e1, e2 = c + r * _dir(t1), c + r * _dir(t1 + sweep)
        return e1 if np.hypot(*(x - e1)) < np.hypot(*(x - e2)) else e2
    if kind == "point":
        return _closest(("circle", ob[1], ob[2]), x)
    raise ValueError(kind)


def setup_fonts(style):
    """Register bundled / system fonts and return the first available family."""
    for d in FONT_DIRS:
        for f in glob.glob(os.path.join(d, "*.[ot]tf")):
            try:
                font_manager.fontManager.addfont(f)
            except Exception:
                pass
    _big_font()
    for fam in style["font"]["families"]:
        try:
            font_manager.findfont(FontProperties(family=fam), fallback_to_default=False)
            return fam
        except ValueError:
            continue
    return "serif"


# ---- the large signs of TeX Gyre Bonum Math: display-size integrals and sums, brackets in five larger sizes.
# They are unencoded variant glyphs (OpenType MATH table), which matplotlib cannot reach; so the engine makes, once,
# a private copy of the font ("MI Bonum Math", in the temp folder, never shipped) where they have private-use
# codes, and draws them through \mathsf. Without it (fontTools missing…) matplotlib's own \left / \int are used.
BIG_FAMILY = "MI Bonum Math"
_BIG_GLYPHS = {"(": "parenleft", ")": "parenright", "[": "bracketleft", "]": "bracketright", "{": "braceleft",
               "}": "braceright", "|": "bar", "∫": "integral", "∬": "uni222C", "∭": "uni222D", "∮": "contourintegral",
               "∑": "summation", "∏": "product"}
BIG = {}            # sign -> [(height in em, character to draw it)], smallest first (the first: the sign itself)
MATH_FONT = {"axis": 0.25, "display_op": 1.3, "cmap": set()}


def _big_font():
    if BIG or MATH_FONT.get("tried"):
        return
    MATH_FONT["tried"] = True
    src = next((p for d in FONT_DIRS for p in glob.glob(os.path.join(d, "texgyrebonum-math.otf"))), None)
    if not src:
        return
    try:
        import tempfile
        from fontTools.ttLib import TTFont
        f = TTFont(src)
        upem = f["head"].unitsPerEm
        cmap = f.getBestCmap()
        name_cp = {}
        for cp, g in cmap.items():
            name_cp.setdefault(g, cp)
        math = f["MATH"].table
        MATH_FONT["axis"] = math.MathConstants.AxisHeight.Value / upem
        MATH_FONT["display_op"] = math.MathConstants.DisplayOperatorMinHeight / upem
        MATH_FONT["cmap"] = set(cmap)
        vv = math.MathVariants
        cov = vv.VertGlyphCoverage.glyphs
        add, pua, sizes = {}, 0xE000, {}
        for sign, g in _BIG_GLYPHS.items():
            if g not in cov:
                continue
            rows = []
            for r in vv.VertGlyphConstruction[cov.index(g)].MathGlyphVariantRecord:
                if r.VariantGlyph in name_cp:
                    rows.append((r.AdvanceMeasurement / upem, chr(name_cp[r.VariantGlyph])))
                else:
                    add[pua] = r.VariantGlyph
                    rows.append((r.AdvanceMeasurement / upem, chr(pua)))
                    pua += 1
            sizes[sign] = rows
        out = os.path.join(tempfile.gettempdir(), "mi_engine_fonts",
                           f"MIBonumMath-{os.path.getsize(src)}-{int(os.path.getmtime(src))}.otf")
        if not os.path.exists(out):
            for t in f["cmap"].tables:
                if t.isUnicode() and t.format in (4, 12):
                    t.cmap.update(add)
            for rec in f["name"].names:
                if rec.nameID in (1, 4, 16):
                    rec.string = BIG_FAMILY
                elif rec.nameID == 6:
                    rec.string = BIG_FAMILY.replace(" ", "")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            tmp = out + f".{os.getpid()}.tmp"
            f.save(tmp)
            os.replace(tmp, out)
        font_manager.fontManager.addfont(out)
        BIG.update(sizes)
    except Exception as e:              # the drawing still works, with matplotlib's own large signs
        logging.getLogger(__name__).warning("large math signs unavailable: %s", e)


GREEK = ("alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota|kappa|lambda|mu|nu|"
         "xi|pi|varpi|rho|varrho|sigma|varsigma|tau|upsilon|phi|varphi|chi|psi|omega|"
         "Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Upsilon|Phi|Psi|Omega")
GREEK_CHARS = "\u0391-\u03a9\u03b1-\u03c9\u03d1\u03d5\u03d6\u03f1\u03f5"


# The look of Matekos Doksi's formulas (its math kit, src/mathkit/math.js: primesTeX, hun, autoFences), so a label
# made in the formula editor looks in the figure as in the editor's preview and in the other app.
_MACROS = [(r"\\arctan(?![A-Za-z])", r"\\arctg"), (r"\\arccot(?![A-Za-z])", r"\\arcctg"),
           (r"\\tan(?![A-Za-z])", r"\\tg"), (r"\\cot(?![A-Za-z])", r"\\ctg"),          # Hungarian function names
           (r"\\arctg(?![A-Za-z])", r"\\operatorname{arc\\,tg}"),
           (r"\\arcctg(?![A-Za-z])", r"\\operatorname{arc\\,ctg}"),
           (r"\\(tg|ctg|sh|ch|th|cth)(?![A-Za-z])", r"\\operatorname{\1}"),
           (r"\\([RNZQ])(?![A-Za-z])", r"\\mathbb{\1}"),
           (r"\\[dt]frac(?![A-Za-z])", r"\\frac")]                                     # (\frac: \dfrac at the end)
_DOUBLE = {"C": "ℂ", "H": "ℍ", "N": "ℕ", "P": "ℙ", "Q": "ℚ", "R": "ℝ", "Z": "ℤ"}       # the rest: U+1D538…
_TALL = re.compile(r"\\(?:frac|genfrac|sum|prod|int|lim|underset|overset)(?![A-Za-z])")


def kit_tex(s):
    """What the formula editor writes, made into what the figure's formula engine draws: invisible characters out,
    primes in TeX's own spelling, Hungarian function names (tg, ctg, arc tg), \\R \\N \\Z \\Q, a column vector
    (a matrix of one column and two rows) and brackets that grow with a fraction or a sum inside."""
    s = re.sub("[\u200b-\u200d\u2060\ufeff\u00ad]", "", s)
    s = re.sub("[\u00a0\u2009\u202f]", " ", s).replace("\uff3c", "\\").replace("\u29f5", "\\")
    s = s.replace("\u2034", "'''").replace("\u2033", "''").replace("\u2032", "'")
    s = re.sub(r"\\(triple|double)prime(?![A-Za-z])", lambda m: "'''" if m.group(1) == "triple" else "''", s)
    # a superscript holding only primes is the primes themselves: x^{''} -> x''
    s = re.sub(r"(?:\^\s*(?:\{\s*(?:(?:'|\\prime(?![A-Za-z]))\s*)+\}|\\prime(?![A-Za-z])))+",
               lambda m: "'" * len(re.findall(r"'|\\prime", m.group(0))), s)
    s = re.sub(r"([^{^\s\\]|\})\s*\\prime(?![A-Za-z])", r"\1'", s)
    for a, b in _MACROS:
        s = re.sub(a, b, s)
    if BIG:                                         # ℝ ℕ ℤ ℚ… from the symbol font (Bonum Math)
        s = re.sub(r"\\mathbb\s*\{\s*([A-Z])\s*\}",
                   lambda m: r"{\mathsf{" + _DOUBLE.get(m.group(1), chr(0x1D538 + ord(m.group(1)) - 65)) + "}}", s)

    def column(m):                                  # a column vector: x over y in brackets, no fraction line
        rows = [r.strip() for r in re.split(r"\\\\", m.group(2)) if r.strip()]
        if len(rows) != 2 or any("&" in r for r in rows):
            return m.group(0)
        lr = {"pmatrix": ("(", ")"), "bmatrix": ("[", "]"), "vmatrix": ("|", "|")}[m.group(1)]
        return r"\left%s\genfrac{}{}{0}{0}{%s}{%s}\right%s" % (lr[0], rows[0], rows[1], lr[1])
    s = re.sub(r"\\begin\{(pmatrix|bmatrix|vmatrix)\}(.*?)\\end\{\1\}", column, s)
    s = re.sub(r"\\[dt]?binom\s*(\{(?:[^{}]|\{[^{}]*\})*\})\s*(\{(?:[^{}]|\{[^{}]*\})*\})",
               r"\\left(\\genfrac{}{}{0}{0}\1\2\\right)", s)
    s = re.sub(r"\\pmod\s*(" + _GROUP + ")", lambda m: r"\quad(\operatorname{mod}\," +
               (m.group(1)[1:-1] if m.group(1).startswith("{") else m.group(1)) + ")", s)
    if MATH_FONT["cmap"]:
        # primes from the symbol font, as superscripts (x' = x^{′}, as TeX writes it; x'^2 = x^{′2})
        s = re.sub(r"('+)(?:\s*\^\s*(" + _GROUP + "))?", lambda m: "^{\\mathsf{" + {1: "′", 2: "″", 3: "‴"}.get(
            len(m.group(1)), "′" * len(m.group(1))) + "}" + ((m.group(2)[1:-1] if m.group(2).startswith("{")
                                                            else m.group(2)) if m.group(2) else "") + "}", s)
        s = re.sub(r"\\vec\s*(" + _GROUP + ")", r"\\overset{\\mathsf{→}}{\1}", s)   # the vector arrow too
    return _size_fences(_auto_fences(_big_ops(s)))


_OPS = {"int": "∫", "iint": "∬", "iiint": "∭", "oint": "∮", "sum": "∑", "prod": "∏"}
_GROUP = r"(?:\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}|\\[A-Za-z]+|\\.|[^\s{}])"


def _big_ops(s):
    """∫ ∬ ∭ ∮ ∑ ∏ in display size from Bonum Math, their limits above and below them (as Matekos Doksi's
    formulas, amsmath "intlimits"), a thin space after them."""
    if not BIG:
        return s

    def big(m):
        sign = _OPS[m.group(1)]
        rows = BIG.get(sign)
        if not rows:
            return m.group(0)
        ch = next((c for h, c in rows if h >= MATH_FONT["display_op"]), rows[-1][1])
        sub = sup = None
        for kind, g in re.findall(r"([_^])\s*(" + _GROUP + ")", m.group(2) or ""):
            g = g[1:-1] if g.startswith("{") else g
            if kind == "_":
                sub = g
            else:
                sup = g
        out = r"\mathsf{" + ch + "}"
        if sub is not None:
            out = r"\underset{" + sub + "}{" + out + "}"
        if sup is not None:
            out = r"\overset{" + sup + "}{" + out + "}"
        return "{" + out + r"}\,"
    return re.sub(r"\\(iiint|iint|int|oint|sum|prod)(?![A-Za-z])\s*(?:\\(?:no)?limits)?((?:\s*[_^]\s*" + _GROUP + "){0,2})",
                  big, s)


def _fence_height(content):
    """How tall a pair of brackets must be around this formula (em), as TeX sizes \\left … \\right: twice the
    content's reach from the math axis, 90 % of it (or 0.36 em less) is enough."""
    try:
        t = re.sub(r"(?<![A-Za-z])\\frac(?![A-Za-z])", r"\\dfrac", content) or "x"
        bb = TextPath((0, 0), f"${t}$", size=10, prop=FontProperties(family=plt.rcParams["mathtext.rm"])).get_extents()
        y0, y1 = bb.y0 / 10, bb.y1 / 10
    except Exception:
        y0, y1 = (-0.7, 1.2) if "frac" in content else (-0.2, 0.7)
    need = 2 * max(y1 - MATH_FONT["axis"], MATH_FONT["axis"] - y0)
    return max(need * 0.901, need - 0.36)


_DELIMS = {"(": "(", ")": ")", "[": "[", "]": "]", r"\{": "{", r"\}": "}", r"\lbrace": "{", r"\rbrace": "}",
           "|": "|", r"\vert": "|", r"\lvert": "|", r"\rvert": "|", r"\lbrack": "[", r"\rbrack": "]"}


def _size_fences(s):
    """Every \\left … \\right pair (typed, from the formula editor, or added by _auto_fences) as brackets of Bonum
    Math in the size their content needs: the plain bracket when it is enough, else the smallest larger one."""
    if not BIG:
        return s
    toks = re.findall(r"\\(?:left|right)(?![A-Za-z])\s*(?:\\[A-Za-z]+|\\.|.)|\\[A-Za-z]+|\\.|.", s, re.S)
    out, stack = [], []

    def delim(d, need):
        d = d.strip()
        if d == ".":
            return ""
        sign = _DELIMS.get(d)
        if sign is None:                 # another delimiter (\langle…): matplotlib's own
            return d
        rows = BIG.get(sign) or []
        ch = next((c for h, c in rows if h >= need), rows[-1][1] if rows else sign)
        if rows and ch == rows[0][1]:    # the plain bracket is enough
            return {"{": r"\{", "}": r"\}"}.get(sign, sign) if sign in "{}[]|" else sign
        return r"{\mathsf{" + ch + "}}"
    for t in toks:
        m = re.match(r"\\(left|right)(?![A-Za-z])\s*(.*)", t, re.S)
        if m and m.group(1) == "left":
            stack.append((len(out), m.group(2)))
            out.append(None)
        elif m and stack:
            i, d1 = stack.pop()
            need = _fence_height("".join(x for x in out[i + 1:] if x is not None))
            out[i] = delim(d1, need)
            out.append(delim(m.group(2), need))
        elif m:                          # a \right without its \left
            out.append(delim(m.group(2), 0))
        else:
            out.append(t)
    for i, d1 in stack:                  # a \left without its \right
        out[i] = delim(d1, 0)
    return "".join(out)


def _auto_fences(s):
    """Brackets typed as they are, ( ) [ ] \\{ \\}, with something tall between them (a fraction, a sum…) grow
    with it, as with \\left … \\right; pairs are found within the same { } group. Unpaired brackets (Hungarian
    intervals such as ]a; b[) and \\left, \\right, \\big… stay as they are; so do brackets around short contents
    (the plain bracket of the symbol font)."""
    toks = re.findall(r"\\(?:left|right|[bB]igg?[lrm]?)(?![A-Za-z])\s*(?:\\[A-Za-z]+|\\.|.)|\\[A-Za-z]+|\\.|.", s, re.S)
    stack, depth, pairs = [], 0, []
    for i, t in enumerate(toks):
        if t == "{":
            depth += 1
        elif t == "}":
            while stack and stack[-1][1] >= depth:
                stack.pop()
            depth -= 1
        elif t in ("(", "[", "\\{"):
            stack.append((i, depth))
        elif t in (")", "]", "\\}") and stack and stack[-1][1] == depth:
            pairs.append((stack.pop()[0], i))
    for a, b in pairs:
        if _TALL.search("".join(toks[a + 1:b])):
            toks[a] = r"\left" + toks[a]
            toks[b] = r"\right" + toks[b]
    return "".join(toks)


def tex(label, style):
    """Normalise a label to the guide's notation: decimal comma, spaced '=', full-size fractions,
    Greek letters routed to the Greek font (the Bookman clone's Greek italics are unusable).
    A label with $…$ in it is text with formulas: the words outside the dollars upright, the formulas
    inside as any other label (typed in the editor, e.g. "Terület: $T_1 = \\frac{a^2}{2}$")."""
    s = str(label)
    if "$" in s:
        parts = s.split("$")
        last_open = len(parts) % 2 == 0           # an odd number of $: the last formula is still being typed
        out = []
        for i, p in enumerate(parts):
            if not p:
                continue
            if last_open and i == len(parts) - 1:      # being typed: plain text for now (its commands are no
                out.append(_text_part(p.replace("\\", ""), style))   # formula yet, so they would not parse)
            else:
                out.append(tex(p, style) if i % 2 else _text_part(p, style))
        return "".join(out)
    # a name written as a letter followed by digits is always an index: A1 -> A_1, B12' -> B_{12}'
    s = re.sub(r"^([A-Za-z])(\d+)('*)$", r"\1_{\2}\3", s.strip())
    s = kit_tex(s)
    s = re.sub(r"\^\s*\{?\s*\\circ\s*\}?", r"\\degree", s)   # 35^\circ, 35^{\circ}: the proper degree sign
    # inequality signs in every spelling: \le, \ge, ≤, ≥, ≠ (the formula engine knows \leq, \geq, \neq)
    s = re.sub(r"\\le(?![a-zA-Z])", r"\\leq", s)
    s = re.sub(r"\\ge(?![a-zA-Z])", r"\\geq", s)
    s = re.sub(r"\\ne(?![a-zA-Z])", r"\\neq", s)
    s = s.replace("≤", r"\leq ").replace("≥", r"\geq ").replace("≠", r"\neq ")
    s = re.sub(r"(\d),(\d)", r"\1{,}\2", s)         # a decimal comma typed directly: no punctuation space
    if " " in s.strip() and "\\" not in s:
        # words typed with spaces (e.g. "12 cm" in the editor): words upright, spaces kept
        s = re.sub(r"\s*=\s*", "=", s.strip())
        s = re.sub(r"(?<![\\{_^A-Za-z])([A-Za-zÁÉÍÓÖŐÚÜŰáéíóöőúüű]{2,})", r"\\mathrm{\1}", s)
        s = re.sub(r"\s+", r"\\ ", s)
    if style["font"].get("greek_family"):
        s = re.sub(r"\\(" + GREEK + r")(?![A-Za-z])", r"\\mathcal{\\\1}", s)
        s = re.sub("([" + GREEK_CHARS + "])", r"\\mathcal{\1}", s)
    if style["font"]["decimal_separator"] == ",":
        s = re.sub(r"(\d)\.(\d)", r"\1{,}\2", s)
    gap = style["labels"].get("coordinate_gap")         # space between a name and its coordinates: P (−2;0)
    if gap:
        s = re.sub(r"([A-Za-z'}])\s*\((?=[^()]*;)", lambda m_: m_.group(1) + gap + "(", s)
    s = re.sub(r"(?<!\\)([;(])\s*-", r"\1{-}", s)  # a minus right after ( or ; is a sign, not a subtraction
    s = re.sub(r"(?<!\\);\s*", r"{;}\\!", s)       # coordinates: E(-7;5), tight (no math punctuation space)
    s = re.sub(r"\s*=\s*", r"\\;=\\;", s)          # after the semicolon rule: \; is TeX spacing
    gen = re.findall(r"\\genfrac\{.?\}\{.?\}", s)    # the brackets of a column vector are its own (kept aside)
    s = re.sub(r"\\genfrac\{.?\}\{.?\}", "\x01", s)
    if style["labels"].get("paren_family"):        # slimmer, taller brackets from a second font (via \mathsf),
        s = re.sub(r"(?<!\\left)(?<!\\right)\(", r"\\mathsf{(}", s)    # except the ones that grow: \left( \right)
        s = re.sub(r"(?<!\\left)(?<!\\right)\)", r"\\mathsf{)}", s)
    s = re.sub(r"(\\;=\\;)-", r"\1{-}", s)            # "p = -3": a sign, not a subtraction
    if style["labels"].get("paren_family"):
        s = symbols_font(s)
    for g in gen:
        s = s.replace("\x01", g, 1)
    # the limits of ∫ ∑ ∏ are in script size: no spaces around = + < … there (as TeX)
    s = re.sub(r"(\\(?:under|over)set\{)((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}",
               lambda m: m.group(1) + re.sub(r"\\[;:]", "", m.group(2)) + "}", s)
    s = s.replace(r"\frac", r"\dfrac")
    return s


def _text_part(s, style=None):
    """Words of a mixed label (outside its $…$) or of a free text: plain text (\\text keeps hyphens, colons and
    spaces as typed); a TeX command in it (a Greek letter the editor wrote as {\\alpha}) stays a symbol."""
    out = []
    for i, piece in enumerate(re.split(r"(\{?\\[A-Za-z]+\}?)", s)):
        if piece:
            if i % 2:
                out.append(tex(piece, style) if style else piece)
                continue
            greek = style and style["font"].get("greek_family")
            for j, bit in enumerate(re.split("([" + GREEK_CHARS + "])", piece) if greek else [piece]):
                if j % 2:                                  # a Greek letter: from the Greek font, upright
                    out.append(r"\mathcal{" + bit + "}")
                elif bit:
                    out.append(r"\text{" + bit.replace("{", r"\{").replace("}", r"\}") + "}")
    return "".join(out)


_AUTO = {"=", "<", ">", ":"}                        # the formula engine spaces these itself, also in another font
_SPACED = {"+": "+", "-": "−", r"\cdot": "·", r"\times": "×", r"\div": "÷", r"\pm": "±", r"\mp": "∓",
           r"\neq": "≠", r"\leq": "≤", r"\geq": "≥", r"\approx": "≈",
           r"\in": "∈", r"\notin": "∉", r"\subset": "⊂", r"\subseteq": "⊆", r"\supset": "⊃", r"\supseteq": "⊇",
           r"\equiv": "≡", r"\sim": "∼", r"\cong": "≅", r"\perp": "⊥", r"\parallel": "∥",
           r"\to": "→", r"\rightarrow": "→", r"\Rightarrow": "⇒", r"\Leftrightarrow": "⇔", r"\cup": "∪", r"\cap": "∩"}
# relations get TeX's thick space (5/18 em, as "=" does), operations the medium one (4/18 em), as in Matekos Doksi
_REL = {r"\neq", r"\leq", r"\geq", r"\approx", r"\in", r"\notin", r"\subset", r"\subseteq", r"\supset", r"\supseteq",
        r"\equiv", r"\sim", r"\cong", r"\perp", r"\parallel", r"\to", r"\rightarrow", r"\Rightarrow", r"\Leftrightarrow"}
_OPENERS = {None, "{", r"\mathsf{(}", "^", "_", "=", "<", ">", ":", r"\;", r"\:", r"\,", "{;}", r"\!"} | set(_SPACED)


def symbols_font(s):
    """Every operator, relation sign and parenthesis from the symbol font (labels.paren_family, via \\mathsf),
    evenly spaced: a medium space around operations and relations, none around a sign (a minus or plus at
    the start, after an opening bracket, a relation or an operation), none in exponents and indices."""
    # a \mathsf / \mathcal / \text… group is one token, copied as it is (a hyphen in "Thalész-kör" stays one)
    toks = re.findall(r"\\(?:mathsf|mathcal|mathrm|text|operatorname)\s*\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}"
                      r"|\\[a-zA-Z]+|\\[^a-zA-Z]|\{-\}|.", s)
    out, prev, depth, script_depths = [], None, 0, []
    pending_script = False
    for tok in toks:
        if tok == " ":
            out.append(tok)
            continue
        if tok in ("^", "_", r"\underset", r"\overset"):   # (the limits of ∫ ∑: script size, no spaces)
            pending_script = True
            out.append(tok)
            prev = tok
            continue
        if tok == "{":
            depth += 1
            if pending_script:
                script_depths.append(depth)
            pending_script = False
            out.append(tok)
            prev = tok
            continue
        pending_script = False
        if tok == "}":
            if script_depths and script_depths[-1] == depth:
                script_depths.pop()
            depth -= 1
            out.append(tok)
            prev = tok
            continue
        in_script = bool(script_depths)
        if tok == "{-}":                                   # already marked as a sign
            out.append(r"{\mathsf{−}}")
        elif tok in ("-", "+") and (prev in _OPENERS or in_script):
            out.append("{\\mathsf{" + _SPACED[tok] + "}}")  # a sign, or inside an exponent: no space
        elif tok in _SPACED:
            sym = "\\mathsf{" + _SPACED[tok] + "}"
            gap = r"\;" if tok in _REL else r"\:"
            out.append(sym if in_script else gap + sym + gap)
        elif tok in _AUTO:
            out.append("\\mathsf{" + tok + "}")
        elif tok == "/":
            out.append(r"\mathsf{/}")
        elif _math_sign(tok) and prev not in _SIZERS:     # any other sign (∞ ∠ △ ∅ ∂ ⇔ ⊥ …): from the symbol
            ch, cls = _math_sign(tok)                    # font too, spaced as TeX spaces its class
            gap = None if in_script else {"rel": r"\;", "bin": r"\:"}.get(cls)
            sym = "{\\mathsf{" + ch + "}}"
            out.append(gap + sym + gap if gap else sym)
        else:
            out.append(tok)
        prev = tok
    return "".join(out)


_SIZERS = {r"\left", r"\right", r"\middle", r"\big", r"\Big", r"\bigg", r"\Bigg", r"\bigl", r"\bigr", r"\Bigl", r"\Bigr"}
_NOT_SIGNS = {"degree", "prime", "circ"} | set(_OPS)          # drawn as they are (° ′ by the text font's rules)
_SIGNS = {}
_ORD = {"triangle", "angle", "measuredangle", "sphericalangle", "infty", "emptyset", "varnothing", "nabla", "partial",
        "forall", "exists", "nexists", "neg", "lnot", "square", "Box", "bot", "top", "ldots", "cdots", "vdots", "ddots"}


def _math_sign(tok):
    """(character, 'rel' | 'bin' | None) of a TeX sign command or a typed sign character that the symbol font
    (Bonum Math) has, or None: everything matplotlib would otherwise take from its fallback font."""
    if not MATH_FONT["cmap"]:
        return None
    if not _SIGNS:
        import unicodedata
        from matplotlib._mathtext import Parser
        from matplotlib._mathtext_data import tex2uni
        for name, cp in tex2uni.items():
            ch = chr(cp)
            if name in _NOT_SIGNS or cp not in MATH_FONT["cmap"] or name.strip("\\") in GREEK.split("|") \
                    or unicodedata.category(ch)[0] not in "SP" or ch.isascii():
                continue
            cls = "rel" if "\\" + name in Parser._relation_symbols else \
                  "bin" if "\\" + name in Parser._binary_operators else None
            if "arrow" in name.lower() or name in ("mapsto", "longmapsto", "to", "gets"):
                cls = "rel"                             # arrows are relations in TeX
            if name in _ORD:
                cls = None
            _SIGNS["\\" + name] = (ch, cls)
            _SIGNS.setdefault(ch, (ch, cls))
        _SIGNS[None] = None
    return _SIGNS.get(tok)

def is_polygon_angle(sc, o):
    """True if the angle is an interior angle of a drawn polygon (both arms are sides).
    Its 'chord' would be a diagonal, which is not added automatically."""
    for pgid, obj in sc.objects.items():
        if obj.get("type") == "polygon" and sc.visible(pgid):
            vs = obj["vertices"]
            if o["vertex"] in vs:
                i = vs.index(o["vertex"])
                if {o["from"], o["to"]} == {vs[i - 1], vs[(i + 1) % len(vs)]}:
                    return True
    return False


def add_angle_chords(sc):
    """For every inscribed or central angle, add the chord between the two points
    where its arms meet the circle, unless that chord is already drawn or the angle
    is an interior angle of a drawn polygon.
    An angle can opt out with "chord": false."""
    def on_circle(P, c, r):
        return abs(float(np.hypot(*(P - c))) - r) < 1e-6 * max(1.0, r)

    def find_point(X):
        for pid, P in sc.points.items():
            if np.hypot(*(P - X)) < 1e-6:
                return pid
        pid = f"_auto{len(sc.points)}"
        sc.points[pid] = X
        sc.objects[pid] = {"id": pid, "type": "point", "show": False}
        return pid

    def drawn(a, b):
        A, B = sc.points[a], sc.points[b]
        edges = [(L["p"], L["q"]) for lid, L in sc.lines.items()
                 if L["kind"] == "segment" and sc.visible(lid)]
        for pgid, poly in sc.polygons.items():
            if sc.visible(pgid):
                edges += list(zip(poly, poly[1:] + poly[:1]))
        return any((np.hypot(*(p - A)) < 1e-6 and np.hypot(*(q - B)) < 1e-6) or
                   (np.hypot(*(p - B)) < 1e-6 and np.hypot(*(q - A)) < 1e-6) for p, q in edges)

    for o in list(sc.decor):
        if o["type"] != "angle" or o.get("chord", True) is False:
            continue
        if is_polygon_angle(sc, o):
            continue
        V = sc.point(o["vertex"])
        for cid, (c, r) in sc.circles.items():
            if not sc.visible(cid):
                continue
            central = np.hypot(*(V - c)) < 1e-6 * max(1.0, r)
            if not (central or on_circle(V, c, r)):
                continue
            ends = []
            for key in ("from", "to"):
                d = unit(sc.point(o[key]) - V)
                t = r if central else -2 * float(np.dot(V - c, d))
                if t <= 1e-9:
                    break
                ends.append(find_point(V + t * d))
            if len(ends) == 2 and ends[0] != ends[1] and not drawn(*ends):
                lid = f"_chord_{ends[0]}_{ends[1]}"
                sc.lines[lid] = {"kind": "segment", "p": sc.points[ends[0]], "q": sc.points[ends[1]]}
                sc.objects[lid] = {"id": lid, "type": "segment", "from": ends[0], "to": ends[1],
                                   "role": o.get("chord_role", "given")}


class Renderer:
    def __init__(self, sc, style, scale=1.0):
        if style["canvas"].get("grayscale"):           # black lines and labels, gray fills
            import copy as _copy
            style = _copy.deepcopy(style)
            for rl in style["roles"].values():
                rl["color"] = "#000000"
                if "color_on_fill" in rl:
                    rl["color_on_fill"] = "#000000"
            style["font"]["color"] = "#000000"
        self.sc, self.st, self.scale = sc, style, scale
        self.gray = bool(style["canvas"].get("grayscale"))
        self.join_lines = []    # straight solid lines, for sharp corners where they meet
        self.marks_drawn = []   # (axis, value, default label colour) of the numbered axis marks
        self.domain_ends_drawn = []   # (graph id, x) of the domain-end lines
        self.fill_colors = []   # (matplotlib Path, colour) of every fill, for the labels' halo
        self.ysc = 1.0
        self.font = style["font"]["size_pt"]
        self.obstacles, self.boxes, self.queue, self.warnings = [], [], [], []
        self.fill_regions = []  # matplotlib Paths of filled shapes
        self.domain_numbers = set()   # x values of graph ends, numbered on the x axis
        # the editor: labels it placed by hand ({key: [x, y, ...]}, y before the function figures' y scale),
        # and what it can click on (shapes and labels, by key: an object's id, "<polygon>:side:AB",
        # "<circle>:disc")
        layout = getattr(sc, "layout", None) or {}
        self.pinned = dict(layout.get("labels") or {})
        # free texts placed in the editor (Új felirat): {"id", "text", "at": [x, y], "color"}, drawn as labels
        self.texts = [t for t in (layout.get("texts") or []) if str(t.get("text", "")).strip() and t.get("at")]
        for t in self.texts:
            self.pinned.setdefault(f"text:{t['id']}", list(t["at"]))
        self.hits, self.label_hits, self.reserved = [], [], {}
        self.angle_hits = {}            # the editor: each angle mark's vertex, radius (pt), arms and arc count
        self.arts, self.order, self.layer_z = {}, [], {}     # each element's drawn artists; layer order

    # ------------------------------------------------------------ style helpers
    def styled(self, obj):
        """The role's line style, adjusted by the element's own "dashed" / "thin" (e.g. set in the editor)."""
        rs = self.role(obj.get("role", "given"))
        if obj.get("thin"):
            rs["linewidth"] = self.st["lines"]["thin_pt"]
        if obj.get("dashed"):
            rs["linestyle"] = (0, tuple(self.st["roles"]["auxiliary"]["dash_pt"]))
            if self.sc.graphs:                         # function figures: dashed lines are thin
                rs["linewidth"] = self.st["lines"]["thin_pt"]
        return rs

    def role(self, name):
        r = self.st["roles"][name]
        lw = self.st["lines"][r["weight"] + "_pt"]
        if getattr(self.sc, "graphs", None) and r.get("linestyle", "solid") != "solid":
            lw = self.st["lines"]["thin_pt"]           # function figures: dashed lines are thin
        ls = "solid" if r.get("linestyle", "solid") == "solid" else (0, tuple(r["dash_pt"]))
        return {"color": r["color"], "linewidth": lw, "linestyle": ls,
                "color_on_fill": r.get("color_on_fill", r["color"])}

    def _plot(self, xs, ys, rs, z, join=True):
        cap = self.st["lines"]["cap"]
        if len(xs) > 2 and abs(xs[0] - xs[-1]) < 1e-12 and abs(ys[0] - ys[-1]) < 1e-12:
            # a closed outline: one closed shape, so the start corner is joined like the others
            self.ax.add_patch(Polygon(np.column_stack([xs[:-1], ys[:-1]]), closed=True, fill=False,
                                      edgecolor=rs["color"], linewidth=rs["linewidth"], linestyle=rs["linestyle"],
                                      joinstyle=self.st["lines"]["join"], capstyle=cap, zorder=z))
            return
        self.ax.plot(xs, ys, color=rs["color"], linewidth=rs["linewidth"], linestyle=rs["linestyle"],
                     solid_capstyle=cap, dash_capstyle=cap, solid_joinstyle=self.st["lines"]["join"],
                     zorder=z)
        if join and len(xs) == 2 and rs["linestyle"] == "solid":
            self.join_lines.append((np.array([xs[0], ys[0]]), np.array([xs[1], ys[1]]), rs["color"],
                                    rs["linewidth"], z))

    def join_corners(self):
        """Sharp corners where separately drawn straight lines meet. At each point where lines end,
        the largest open gap between them decides: if it is wider than 180 degrees, the point is an outer
        corner, and the two lines bordering the gap get a mitred tip there (lines arriving inside the
        corner, like a diagonal, get none, so no spikes). Very sharp corners get a blunt tip."""
        from collections import defaultdict
        if not self.join_lines:
            return
        allp = np.array([p for a, b, *_ in self.join_lines for p in (a, b)])
        tol = 1e-6 * (float(max(np.ptp(allp, axis=0))) or 1.0)
        ends = defaultdict(list)
        for a, b, color, lw, z in self.join_lines:
            if np.hypot(*(b - a)) < tol:
                continue
            for p, q in ((a, b), (b, a)):
                ends[(round(p[0] / tol), round(p[1] / tol))].append((p, _unit(q - p), color, lw, z))
        limit = self.st["lines"].get("miter_limit", 8.0)
        for items in ends.values():
            if len(items) < 2:
                continue
            V = items[0][0]
            uniq = {}                                       # a line drawn twice (segment over a polygon side): once
            for it in items:
                key = round(math.degrees(math.atan2(it[1][1], it[1][0])), 4)
                if key not in uniq or it[4] > uniq[key][4]:
                    uniq[key] = it
            items = list(uniq.values())
            if len(items) < 2:
                continue
            items.sort(key=lambda it: math.atan2(it[1][1], it[1][0]))
            angs = [math.degrees(math.atan2(it[1][1], it[1][0])) for it in items]
            gaps = [((angs[(i + 1) % len(angs)] - angs[i]) % 360) or 360 for i in range(len(angs))]
            gi = int(np.argmax(gaps))
            if gaps[gi] <= 180 + 1e-6 or gaps[gi] >= 360 - 1e-6:
                continue                                    # a straight join or a point inside lines
            (_, da, ca, lwa, za), (_, db, cb, lwb, zb) = items[gi], items[(gi + 1) % len(items)]
            ha, hb = lwa / 2 * self.k, lwb / 2 * self.k
            na = rot90(da)                                  # into the gap (the gap is counter-clockwise of a)
            nb = -rot90(db)
            P, Q = V + ha * na, V + hb * nb
            den = cross(da, db)
            if abs(den) < 1e-12:
                continue
            t = cross(Q - P, db) / den
            M = P + t * da
            corner = [V, P, M, Q] if np.hypot(*(M - V)) <= limit * max(ha, hb) else [V, P, Q]
            color, z = (ca, max(za, zb)) if za >= zb else (cb, max(za, zb))
            self.ax.add_patch(Polygon(corner, closed=True, facecolor=color, edgecolor="none", zorder=z))

    # ------------------------------------------------------------ fills
    FILL_OF_ROLE = {"highlight_green": "green", "highlight_blue": "blue"}
    ROLE_OF_FILL = {"red": "highlight", "green": "highlight_green", "blue": "highlight_blue", "gray": "given"}

    def fill_name(self, obj):
        """red by default; green or blue only when chosen (when one red fill is not enough, or on request).
        The area's label then takes the fill's colour."""
        name = obj.get("fill_color")
        return name if name in ("red", "green", "blue", "gray") else "red"

    def fill_hex(self, name):
        f = self.st["fill"]
        if self.gray:
            return f["gray"]["primary"] if name in ("red", "gray") else f["gray"]["secondary"]
        if name == "gray":                      # a grey fill chosen in the editor
            return f["gray"]["primary"]
        return f.get("colors", {}).get(name, f["color"])

    def keep_fill_gray(self, obj, shape, kind):
        """Grayscale: a lone shape that is simply the figure is not filled; a fill stays when the shape is
        emphasized: an area label, a fill-only shape (outline off), an area between graphs, or a shape
        lying inside another drawn shape."""
        if not self.gray or kind == "region" or obj.get("label") is not None or obj.get("outline") is False:
            return True
        pts = shape
        for oid, other in self.sc.polygons.items():
            o = self.sc.objects.get(oid, {})
            if other is shape or not o.get("show", True) or o.get("outline", True) is False:
                continue
            path = Path(np.array(list(other) + [other[0]]), closed=True)
            if all(path.contains_point(p, radius=-1e-9) or path.contains_point(p, radius=1e-9) for p in pts) \
                    and len(other) and not np.allclose(np.array(other).mean(axis=0), np.array(pts).mean(axis=0)):
                return True
        for cid, (ctr, rad) in self.sc.circles.items():
            o = self.sc.objects.get(cid, {})
            if not o.get("show", True):
                continue
            if all(np.hypot(*(np.asarray(p) - ctr)) <= rad + 1e-9 for p in pts) and kind != "circle":
                return True
        return False

    def fill_at(self, x):
        """The colour of the fill under a point (for a label's halo), or None."""
        for path, color in reversed(self.fill_colors):
            if path.contains_point(x):
                return color
        for g, colour in getattr(self, "shade_colours", []):      # Venn shading, in its own colour
            if g.contains(_ShPoint(x[0], x[1])):
                return colour
        if any(g.contains(_ShPoint(x[0], x[1])) for g in getattr(self, "fill_shapes", [])):
            return self.fill_hex("red")
        return None

    def inside_fill(self, x):
        if any(g.contains(_ShPoint(x[0], x[1])) for g in getattr(self, "fill_shapes", [])):
            return True
        return any(p.contains_point(x) for p in self.fill_regions)

    def _line(self, a, b, rs, z=3, join=True):
        """Draw a straight line; dashed lines switch colour where they cross a filled shape."""
        self.obstacles.append(("seg", a, b))
        if rs["linestyle"] == "solid" or rs["color_on_fill"] == rs["color"] or not self.fill_regions:
            self._plot([a[0], b[0]], [a[1], b[1]], rs, z, join=join)
            return
        ts = np.linspace(0, 1, 801)
        inside = [self.inside_fill(a + t * (b - a)) for t in ts]
        start = 0
        for i in range(1, len(ts) + 1):
            if i == len(ts) or inside[i] != inside[start]:
                p, q = a + ts[start] * (b - a), a + ts[i - 1] * (b - a)
                self._plot([p[0], q[0]], [p[1], q[1]],
                           dict(rs, color=rs["color_on_fill"] if inside[start] else rs["color"]), z)
                start = i

    # ------------------------------------------------------------ layout
    def _layout(self):
        sc, st = self.sc, self.st
        pts = [P for pid, P in sc.points.items() if sc.visible(pid)]
        for cid, (ctr, r) in sc.circles.items():
            if sc.visible(cid):
                pts += [ctr - r, ctr + r]
        for o in sc.decor:                       # an arc of a hidden circle takes only its own room
            if o["type"] == "arc":
                ctr, r = sc.circle(o["circle"])
                a0 = angle_of(sc.point(o["from"]) - ctr)
                sweep = (angle_of(sc.point(o["to"]) - ctr) - a0) % 360
                pts += [ctr + r * _dir(a0 + sweep * s) for s in np.linspace(0, 1, 25)]
        for poly in sc.polygons.values():
            pts += poly
        for poly in sc.regions.values():
            pts += poly[::20]
        for p in getattr(sc, "paths", []):          # 3D: outlines of round solids, sections, planes, angle arcs
            if "pts" in p:
                arr = np.asarray(p["pts"])
                pts += list(arr) if len(arr) <= 20 else list(arr[::10]) + [arr[-1]]
        if sc.venns:
            import venn as _venn
            for v in sc.venns.values():
                if v.get("universe"):
                    x0, y0, x1, y1 = _venn.UNIVERSE
                    pts += [np.array([x0, y0]), np.array([x1, y1])]
                centres, rad = _venn.layout(v)
                for c in centres.values():
                    pts += [np.array(c) - rad, np.array(c) + rad]
        for lid, L in sc.lines.items():
            if L["kind"] in ("segment", "vector") and sc.visible(lid):
                pts += [L["p"], L["q"]]
            if L["kind"] == "tangent_line":
                _, r = sc.circles[L["circle"]]
                d, ext = unit(L["q"] - L["p"]), st["tangent"]["extent_radius"] * r
                L["draw"] = (L["p"] - ext * d, L["p"] + ext * d)
                if sc.visible(lid):
                    pts += list(L["draw"])
        self.window = None
        xtick = sc.axes.get("tick", 1) if sc.axes is not None else 1
        xtick = float(xtick.get("x", 1) if isinstance(xtick, dict) else xtick)
        self.interval_step = st["interval"]["spacing"] * xtick       # the height between interval levels
        if sc.intervals and sc.axes is not None and "window" in sc.axes:
            # rows far enough apart for a label in line with each (about two text heights), estimated from
            # the drawing's scale: the window's width across the canvas
            w_ = [float(v) for v in sc.axes["window"]]
            per_pt = (w_[1] - w_[0]) * 1.2 / (st["canvas"]["width_cm"] * self.scale / 2.54 * 72)
            self.interval_step = max(self.interval_step, 1.7 * self.font * per_pt)   # a larger canvas: relatively lower rows
        levels = max((int(o.get("level", 1)) for o in sc.intervals), default=0)
        if sc.axes is not None and sc.axes.get("numberline") and "window" in sc.axes:
            w = [float(v) for v in sc.axes["window"]]
            self.window = (w[0], w[1], -0.9 * self.interval_step, (levels + 0.9) * self.interval_step)
        elif sc.axes is not None and "window" in sc.axes:
            w = [float(v) for v in sc.axes["window"]]
            w[2], w[3] = w[2] * self.ysc, w[3] * self.ysc
            self.window = (min(w[0], 0), max(w[1], 0), min(w[2], 0), max(w[3], max(0, (levels + 0.6) * self.interval_step)))
        if self.window is not None:
            pts += [np.array([self.window[0], self.window[2]]), np.array([self.window[1], self.window[3]])]
        self.graph_paths = {gid: self._sample_graph(gid) for gid in sc.graphs}
        for gid, paths in self.graph_paths.items():
            if sc.visible(gid) and self.window is None:
                for p in paths:
                    pts += list(p[::10]) + [p[-1]]
        if not pts:
            raise ValueError("nothing to draw")
        pts = np.array(pts)
        if sc.axes is not None:
            if self.window is not None:   # graphs: the axes span exactly the plotting window
                self.axes_ext = self.window
            else:                         # geometry: a bit beyond the figure, always including the origin
                lo = np.minimum(pts.min(axis=0), 0)
                hi = np.maximum(pts.max(axis=0), 0)
                pad = 0.07 * np.max(hi - lo) * np.ones(2)
                self.axes_ext = (lo[0] - pad[0], hi[0] + 1.6 * pad[0], lo[1] - pad[1], hi[1] + 1.6 * pad[1])
            pts = np.vstack([pts, [[self.axes_ext[0], self.axes_ext[2]], [self.axes_ext[1], self.axes_ext[3]]]])
        (xmin, ymin), (xmax, ymax) = pts.min(axis=0), pts.max(axis=0)
        raw_w, raw_h = max(xmax - xmin, 1e-6), max(ymax - ymin, 1e-6)

        cv = st["canvas"]
        W = cv["width_cm"] * self.scale * CM
        m = cv["padding_frac_of_width"] * W * 72          # guide rule 2: 10% of width
        k = raw_w / (72 * W - 2 * m)                       # data units per point
        H = (raw_h / k + 2 * m) / 72
        if H > cv["max_height_cm"] * self.scale * CM:      # too tall: shrink to fit height
            H = cv["max_height_cm"] * self.scale * CM
            f = cv["padding_frac_of_width"]
            # 72H = raw_h/k + 2m, with m = 72fW and k = raw_w / (72W(1 - 2f))
            W = H / ((raw_h / raw_w) * (1 - 2 * f) + 2 * f)
            m = f * W * 72
            k = raw_w / (72 * W - 2 * m)
        self.k, self.W, self.H = k, W, H
        x0, y0 = xmin - m * k, ymin - m * k
        self.box = (x0, x0 + W * 72 * k, y0, y0 + H * 72 * k)
        inset = 0.5 * m * k
        self.clipbox = (self.box[0] + inset, self.box[1] - inset,
                        self.box[2] + inset, self.box[3] - inset)
        c = np.array([P for pid, P in sc.points.items() if sc.visible(pid)] or [[0, 0]])
        self.centroid = c.mean(axis=0)

    # ------------------------------------------------------------ function graphs
    def _apply_y_scale(self):
        """Function graphs with a large y range: draw one y unit shorter than one x unit
        (axes "y_scale"). Everything drawn is scaled vertically; checks already ran on true values."""
        sc = self.sc
        self.ysc = float(sc.axes.get("y_scale", 1.0)) if sc.axes is not None else 1.0
        if self.ysc == 1.0:
            return
        if any(sc.visible(c) for c in sc.circles) or any(o["type"] == "angle" for o in sc.decor):
            raise ValueError("y_scale distorts circles and angles; use it only for function graphs")
        seen = set()

        def scale(a):
            if id(a) not in seen:
                seen.add(id(a))
                a[1] *= self.ysc
        for P in sc.points.values():
            scale(P)
        for L in sc.lines.values():
            if L.get("builtin_scaled"):
                continue
            scale(L["p"]), scale(L["q"])
        for poly in list(sc.polygons.values()) + list(sc.regions.values()):
            for v in poly:
                scale(v)
        for g in sc.graphs.values():
            g["f"] = (lambda f, s: (lambda x: s * f(x)))(g["f"], self.ysc)

    def _sample_graph(self, gid):
        """Polylines of a graph inside the window: split where it is undefined, leaves the window
        or jumps (poles), so no false vertical lines are drawn."""
        g = self.sc.graphs[gid]
        lo, hi = self.sc.x_window() if self.window is None else (self.window[0], self.window[1])
        if g["domain"]:
            lo, hi = max(lo, g["domain"][0]), min(hi, g["domain"][1])
        if hi <= lo:
            return []
        xs = np.linspace(lo, hi, 2001)
        ys = np.asarray(g["f"](xs), dtype=float)
        if self.window is not None:
            y0, y1 = self.window[2], self.window[3]
            jump = 0.25 * (y1 - y0)
        else:
            fin = ys[np.isfinite(ys)]
            y0, y1 = -np.inf, np.inf
            jump = 0.25 * (np.ptp(fin) if fin.size else 1.0)

        def inside(y):
            return np.isfinite(y) and y0 <= y <= y1

        def edge_point(xa, ya, xb, yb):
            """Where the segment from an inside sample to an outside one crosses the window edge."""
            e = y1 if yb > y1 else y0
            return (xa + (e - ya) * (xb - xa) / (yb - ya), e)

        paths, cur = [], []
        for i in range(len(xs)):
            x, y = xs[i], ys[i]
            prev_in = i > 0 and inside(ys[i - 1])
            if inside(y):
                if cur and abs(y - cur[-1][1]) > jump:          # a pole between two inside samples
                    paths.append(np.array(cur))
                    cur = []
                if not cur and i > 0 and np.isfinite(ys[i - 1]) and not prev_in \
                        and abs(ys[i - 1] - y) <= jump * 4:       # entering through the edge
                    cur.append(edge_point(x, y, xs[i - 1], ys[i - 1]))
                cur.append((x, y))
            else:
                if cur and np.isfinite(y) and abs(y - cur[-1][1]) <= jump * 4:   # leaving through the edge
                    cur.append(edge_point(cur[-1][0], cur[-1][1], x, y))
                if len(cur) > 1:
                    paths.append(np.array(cur))
                cur = []
        if len(cur) > 1:
            paths.append(np.array(cur))
        return paths

    def draw_graphs(self):
        for gid, paths in self.graph_paths.items():
            self._own(gid)
            obj = self.sc.objects[gid]
            if not obj.get("show", True):
                continue
            rs = self.styled(obj)
            for p in paths:
                self._plot(p[:, 0], p[:, 1], rs, 3)
                self._hit(gid, "path", p)
                step = max(1, len(p) // 150)
                sub = p[::step].tolist() + [p[-1].tolist()]
                self.obstacles += [("seg", np.array(a), np.array(b)) for a, b in zip(sub, sub[1:])]
            if obj.get("label") is not None and paths:
                self.queue.append((3, self._graph_label, (obj, paths, rs["color"])))
            self._domain_ends(gid)

    def _interval_end_xs(self):
        from geometry import interval_end
        out = []
        for o in self.sc.intervals:
            if not self.sc.visible(o.get("id", "")) and o.get("id"):
                continue
            values = [float(v) for v in o["values"]] if o["type"] == "number_points" else \
                [interval_end(o["ends"][0]), interval_end(o["ends"][1])]
            for v in values:
                if math.isfinite(v):
                    v = int(round(v)) if abs(v - round(v)) < 1e-9 else round(v, 6)
                    if v not in out:
                        out.append(v)
        return out

    def _fit_labels(self, fig):
        """No label is ever cut off: where one sticks out of the canvas, the canvas grows on that side, just
        enough (the scale stays, so lines and text keep their sizes)."""
        if not self.boxes:
            return
        pad = 3 * self.k
        x0, x1, y0, y1 = self.box
        nx0 = min(x0, min(b[0] - bw for b, bw, bh in self.boxes) - pad)
        nx1 = max(x1, max(b[0] + bw for b, bw, bh in self.boxes) + pad)
        ny0 = min(y0, min(b[1] - bh for b, bw, bh in self.boxes) - pad)
        ny1 = max(y1, max(b[1] + bh for b, bw, bh in self.boxes) + pad)
        if (nx0, nx1, ny0, ny1) == (x0, x1, y0, y1):
            return
        fig.set_size_inches((nx1 - nx0) / self.k / 72, (ny1 - ny0) / self.k / 72)
        self.ax.set_xlim(nx0, nx1)
        self.ax.set_ylim(ny0, ny1)
        self.box = (nx0, nx1, ny0, ny1)

    def draw_intervals(self):
        """Intervals and single points slightly above the x axis, one level each: an interval's segment in
        its colour, a filled dot at an end that belongs to it, a hollow one at an end that does not, none at
        an infinite end (the segment runs to the edge); single points as dots only; a thin dashed line from
        the axis up to each finite end. Every row's label (what it represents; M for the final solution)
        goes in line with the row: to its right, to its left, or in a gap between its pieces."""
        from geometry import interval_end
        if not self.sc.intervals:
            return
        st, k = self.st, self.k
        x0, x1 = self.axes_ext[0], self.axes_ext[1]
        L = st["axes"]["arrow_length_pt"] * k
        dash = (0, tuple(st["roles"]["auxiliary"]["dash_pt"]))
        d_pt = st["point"]["diameter_pt"] * 1.25
        shown = [o for o in self.sc.intervals if o.get("show", True) is not False]
        rows = {}                                      # level -> [(left, right, left finite, right finite, obj)]
        tops = {}                                      # the highest piece at each finite end
        for o in shown:
            y = int(o.get("level", 1)) * self.interval_step
            if o["type"] == "number_points":
                for v in o["values"]:
                    v = float(v)
                    rows.setdefault(y, []).append((v, v, True, True, o))
                    tops[round(v, 9)] = max(tops.get(round(v, 9), 0), y)
            else:
                a, b = interval_end(o["ends"][0]), interval_end(o["ends"][1])
                xa = a if math.isfinite(a) else x0 + 0.3 * L
                xb = b if math.isfinite(b) else x1 - 1.6 * L
                rows.setdefault(y, []).append((xa, xb, math.isfinite(a), math.isfinite(b), o))
                for v in (a, b):
                    if math.isfinite(v):
                        tops[round(v, 9)] = max(tops.get(round(v, 9), 0), y)
        aux = dict(self.role("auxiliary"), linewidth=st["lines"]["thin_pt"], linestyle=dash)
        for v, y in tops.items():
            self._line(np.array([v, 0.0]), np.array([v, y]), dict(aux), z=2.4, join=False)

        def dot(v, y, colour, filled):
            self.ax.plot(v, y, "o", markersize=d_pt, zorder=6, color=colour,
                         markerfacecolor=colour if filled else st["canvas"]["background"],
                         markeredgecolor=colour, markeredgewidth=st["lines"]["primary_pt"])
            self.obstacles.append(("point", np.array([v, y]), d_pt / 2 * k))
        for o in shown:
            self._own(o.get("id"))
            rs = self.role(o.get("role", "highlight"))
            y = int(o.get("level", 1)) * self.interval_step
            if o["type"] == "number_points":
                closed = o.get("closed") or [True] * len(o["values"])
                for v, inc in zip(o["values"], closed):
                    dot(float(v), y, rs["color"], inc)
                    self._hit(o.get("id"), "point", np.array([float(v), y]))
                continue
            a, b = interval_end(o["ends"][0]), interval_end(o["ends"][1])
            xa = a if math.isfinite(a) else x0 + 0.3 * L
            xb = b if math.isfinite(b) else x1 - 1.6 * L
            self._line(np.array([xa, y]), np.array([xb, y]), dict(rs, linestyle="solid"), z=3.5, join=False)
            self._hit(o.get("id"), "seg", np.array([xa, y]), np.array([xb, y]))
            closed = o.get("closed", [True, True])
            for v, inc in ((a, closed[0]), (b, closed[1])):
                if math.isfinite(v):
                    dot(v, y, rs["color"], inc)
        gap = 1.2 * st["labels"]["point_gap_pt"] * k + d_pt / 2 * k
        for y, pieces in rows.items():
            owner = next((p[4] for p in pieces if p[4].get("label")), None)
            if owner is None:
                continue
            pieces = sorted(pieces, key=lambda p: p[0])
            cands = []
            if pieces[-1][3]:                          # room after a finite right end
                xr = pieces[-1][1]
                cands.append((lambda hw, hh, xr=xr, y=y: np.array([xr + gap + hw, y]), 0))
            if pieces[0][2]:                           # room before a finite left end
                xl = pieces[0][0]
                cands.append((lambda hw, hh, xl=xl, y=y: np.array([xl - gap - hw, y]), 1))
            for (_, r1, _, f1, _), (l2, _, f2, _, _) in zip(pieces, pieces[1:]):   # in a gap of the row
                if f1 and f2:
                    cands.append((lambda hw, hh, r1=r1, l2=l2, y=y: np.array([(r1 + l2) / 2, y]), 2))
            if not cands:                              # a row from edge to edge: just above it
                cands.append((lambda hw, hh, y=y: np.array([(x0 + x1) / 2, y + hh + 3 * k]), 3))
            self.queue.append((3, functools.partial(self._choose, owner=owner.get("id")),
                               (cands, owner["label"], f"row {owner.get('id')}", 1,
                                self.label_color(self.lrole(owner, owner.get("role", "highlight"))))))

    def _graph_end_xs(self):
        out = []
        if self.window is None:
            return out
        for g in self.sc.graphs.values():
            if g["domain"]:
                for x in g["domain"]:
                    y = g["f"](x)
                    # ends on the x axis get their number too (no dashed line needed there); the origin does not
                    if self.window[0] < x < self.window[1] and np.isfinite(y) and abs(x) > 1e-12 \
                            and self.window[2] <= y <= self.window[3]:
                        v = int(round(x)) if abs(x - round(x)) < 1e-9 else round(float(x), 6)
                        if v not in out:
                            out.append(v)
        return out

    def _domain_ends(self, gid):
        """Where a graph stops because of its domain (not because it leaves the window), show
        the end with a dashed vertical line to the x axis and the end's x value on the axis."""
        g = self.sc.graphs[gid]
        if not g["domain"] or self.window is None:
            return
        styles = self.sc.objects.get(gid, {}).get("domain_lines") or {}
        for x in g["domain"]:
            if not (self.window[0] < x < self.window[1]) or abs(x) < 1e-12:   # x = 0 would repeat the y axis
                continue
            ds = styles.get(mark_key(x)) or {}
            rs = self.role(ds.get("role", "auxiliary"))
            if ds.get("role"):                            # a colour chosen in the editor: still dashed and thin
                rs["linestyle"] = (0, tuple(self.st["roles"]["auxiliary"]["dash_pt"]))
                rs["linewidth"] = self.st["lines"]["thin_pt"]
            self.domain_ends_drawn.append((gid, x))           # for the editor (also the hidden ones)
            if ds.get("show") is False:
                self.domain_numbers.add(round(float(x), 9))
                continue
            y = g["f"](x)
            if not (np.isfinite(y) and self.window[2] <= y <= self.window[3]):
                continue
            key = round(float(x), 9)          # the boundary spans the window, as far as the y axis does
            if key in self.domain_numbers:
                continue
            a, b = np.array([x, self.window[2]]), np.array([x, self.window[3]])
            self._own(f"{gid}:dline:{mark_key(x)}")
            self._line(a, b, rs, z=2.5)
            self._hit(f"{gid}:dline:{mark_key(x)}", "seg", a, b)
            self.domain_numbers.add(key)

    def _graph_label(self, obj, paths, color):
        """Name of the graph (f, g, p = 3, ...) next to its curve. Among the spots along the curve,
        prefer the right part, and never take one that is nearer to another curve than to this one."""
        gid = obj["id"]
        gap = self.st["labels"]["segment_gap_pt"] * self.k
        others = [p for g2, ps in self.graph_paths.items() if g2 != gid and self.sc.visible(g2) for p in ps]

        def dist_to(paths_, x):
            best = math.inf
            for p in paths_:
                q = p[::4]
                best = min(best, float(np.min(np.hypot(q[:, 0] - x[0], q[:, 1] - x[1]))))
            return best
        cands = []
        longest = max(len(p) for p in paths)
        for p in paths:
            if len(p) < 5:
                continue
            short = 30 * (1 - len(p) / longest)       # a small stray piece of the curve is a poor place
            for i, frac in enumerate((0.92, 0.85, 0.78, 0.7, 0.62, 0.55, 0.47, 0.4, 0.32, 0.25, 0.15, 0.08)):
                j = min(len(p) - 2, max(1, int(frac * (len(p) - 1))))
                d = unit(p[j + 1] - p[j - 1])
                for s, pen in ((rot90(d), 0), (-rot90(d), 3)):
                    def centre(hw, hh, a=p[j], s=s):
                        return a + s * (gap + self._support(s, hw, hh))
                    probe = p[j] + s * gap * 3
                    amb = 60 if others and dist_to(others, probe) < dist_to([p], probe) else 0
                    cands.append((centre, pen + i * 1.5 + amb + short))
        self._choose(cands, obj["label"], f"graph {gid}", self.st["labels"]["segment_gap_pt"],
                     self.label_color(self.lrole(obj, obj.get("role", "given")))
                     if self.lrole(obj, obj.get("role", "given")) != "given" else None, owner=gid)

    # ------------------------------------------------------------ 3D: projected angle marks
    def draw_paths(self):
        st, k = self.st, self.k
        for p in getattr(self.sc, "paths", []):
            self._own(p.get("key"))
            color = self.role(p.get("role", "given"))["color"]
            if "dot" in p:
                d = p["dot"]
                self.ax.plot(d[0], d[1], "o", markersize=st["angle"]["right_angle_dot_pt"], color=color,
                             markeredgewidth=0, zorder=6)
                self.obstacles.append(("point", d, st["angle"]["right_angle_dot_pt"] / 2 * k))
                continue
            pts = np.asarray(p["pts"])
            kind = "frame" if p.get("frame") else "seg"
            dash = (0, tuple(st["roles"]["auxiliary"]["dash_pt"])) if p.get("dashed") else "solid"
            z = 3 if p.get("weight") else 5            # outlines of solids lie under labels and angle marks
            self.ax.plot(pts[:, 0], pts[:, 1], color=color, lw=st["lines"]["primary_pt"], linestyle=dash,
                         solid_capstyle="butt", dash_capstyle="butt", solid_joinstyle="miter", zorder=z)
            self._hit(p.get("key"), "path", pts)
            if len(pts) == 2 and not p.get("dashed"):
                self.join_lines.append((pts[0], pts[1], color, st["lines"]["primary_pt"], z))
            step = max(1, len(pts) // 60)
            sub = pts[::step].tolist() + [pts[-1].tolist()]
            self.obstacles += [(kind, np.array(a), np.array(b)) for a, b in zip(sub, sub[1:])]
        for fl in getattr(self.sc, "free_labels", []):
            self.queue.append((1, self._free_label, (fl,)))
        for pl in getattr(self.sc, "plane_labels", []):
            self.queue.append((6, self._plane_label, (pl,)))      # last: it takes the corner left free

    def _plane_label(self, pl):
        """The plane's name in whichever corner of its parallelogram (or of a section's polygon, of any number
        of corners) is free, rotated like its sides."""
        c = [np.asarray(p) for p in pl["corners"]]
        cands = []
        n = len(c)
        for i in range(n):
            nxt, prv = c[(i + 1) % n], c[(i - 1) % n]
            for j, (fa, fb) in enumerate(((0.07, 0.16), (0.1, 0.24), (0.14, 0.32))):
                p = c[i] + fa * (nxt - c[i]) + fb * (prv - c[i])
                cands.append((lambda hw, hh, p=p: p, j * 2))
        # sheared like the plane itself: the baseline stays level, the upright strokes lean parallel to the
        # slanted sides; the italic letter already leans right, so only the rest is added (upright names stay)
        lean = -pl.get("rotation", 0.0)                       # lean of the sides from the vertical, to the right
        shear = None
        if lean:
            italic = math.tan(math.radians(self.st["font"].get("italic_slant_deg", 0.0)))
            shear = math.degrees(math.atan(math.tan(math.radians(lean)) - italic))
        self._choose(cands, pl["label"], "plane", 2, self.label_color(pl.get("role", "given")), shear=shear,
                     owner=pl.get("key"))

    def _free_label(self, fl):
        gap = self.st["angle"]["label_gap_pt"] * self.k
        base, d = np.asarray(fl["anchor"]), np.asarray(fl["dir"])
        cands = []
        # inside the angle first; beside its arc when the angle is too narrow in the drawing
        for i, rot in enumerate((0, 15, -15, 30, -30, 55, -55, 80, -80)):
            dd = rot90(d) * math.sin(math.radians(rot)) + d * math.cos(math.radians(rot))
            for j in range(18):         # far enough out to leave a narrow corner for open space
                cands.append((lambda hw, hh, dd=dd, e=(gap + 2 * j * self.k): base + dd * (e + self._support(dd, hw, hh)),
                              i * 2 + j * 1.0))
        self._choose(cands, fl["label"], "3D angle", self.st["angle"]["label_clearance_pt"],
                     self.label_color(fl.get("role", "given")), owner=fl.get("key"))

    # ------------------------------------------------------------ set theory (Venn diagrams)
    def draw_venns(self):
        import venn as _venn
        from matplotlib.path import Path as MPath
        st, k = self.st, self.k
        for vid, v in self.sc.venns.items():
            universe, circles, regions = _venn.shapes(v)
            shade = _venn.shaded(v, regions)
            if shade is not None and not shade.is_empty:      # the asked set: the one fill colour
                verts, codes = [], []
                for poly in getattr(shade, "geoms", [shade]):
                    for ring in [poly.exterior] + list(poly.interiors):
                        xy = list(ring.coords)
                        verts += xy
                        codes += [MPath.MOVETO] + [MPath.LINETO] * (len(xy) - 2) + [MPath.CLOSEPOLY]
                path = MPath(verts, codes)
                from matplotlib.patches import PathPatch
                shade_colour = self.fill_hex(v.get("fill_color", "red"))
                self._own(f"{vid}:shade")
                self.ax.add_patch(PathPatch(path, facecolor=shade_colour, edgecolor="none", zorder=0.5))
                for poly in getattr(shade, "geoms", [shade]):
                    self._hit(f"{vid}:shade", "area", [np.array(c) for c in list(poly.exterior.coords)[:-1]])
                self.shade_colours = getattr(self, "shade_colours", []) + [(shade, shade_colour)]
                self.fill_shapes = getattr(self, "fill_shapes", []) + [shade]
            rs = self.role("given")
            centres, rad = _venn.layout(v)
            for s, c in centres.items():
                self._own(f"{vid}:set:{s}")
                self.ax.add_patch(Circle(c, rad, fill=False, edgecolor=rs["color"], linewidth=rs["linewidth"], zorder=2))
                self.obstacles.append(("circle", np.array(c), rad))
                self._hit(f"{vid}:set:{s}", "circle", np.array(c), rad)
            if v.get("universe"):
                x0, y0, x1, y1 = _venn.UNIVERSE
                corners = [np.array(p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))]
                self._own(f"{vid}:universe")
                self._plot([p[0] for p in corners], [p[1] for p in corners], rs, 2)
                self._hit(f"{vid}:universe", "path", np.array(corners))
                self.obstacles += [("seg", a, b) for a, b in zip(corners, corners[1:])]
                if v.get("universe_label", v["universe"]):
                    self.queue.append((0, self._venn_universe_label, (v.get("universe_label", v["universe"]),
                                                                      f"{vid}:universe")))
            for i, s in enumerate(v["sets"]):
                self.queue.append((0, self._venn_set_label, (v, s, i, f"{vid}:set:{s}")))
            for code in _venn.region_codes(v["sets"]):
                entry = _venn.region_entry(v, code)
                if entry and str(entry[0]).strip() and not regions[code].is_empty:
                    self.queue.append((2, self._venn_region_label, (entry, regions[code], f"{vid}:region:{code}")))

    def _venn_set_label(self, v, s, i, owner=None):
        import venn as _venn
        centres, rad = _venn.layout(v)
        c = np.array(centres[s])
        base = {1: [135], 2: [135, 45], 3: [135, 45, 270]}[len(v["sets"])][i]
        gap = self.st["labels"]["point_gap_pt"] * self.k * 2
        cands = []
        for j, da in enumerate((0, 12, -12, 24, -24)):
            d = _dir(base + da)
            cands.append((lambda hw, hh, d=d: c + d * (rad + gap + self._support(d, hw, hh)), j * 3))
        shown = (v.get("set_labels") or {}).get(s, s)         # a display name set in the editor
        if shown:
            self._choose(cands, shown, f"set {s}", 2, owner=owner)

    def _venn_universe_label(self, name, owner=None):
        import venn as _venn
        x0, y0, x1, y1 = _venn.UNIVERSE
        gap = self.st["labels"]["segment_gap_pt"] * self.k
        corner = np.array([x0, y1])
        cands = [(lambda hw, hh: corner + np.array([gap + hw, -(gap + hh)]), 0),        # inside the top-left corner
                 (lambda hw, hh: corner + np.array([gap + hw, gap + hh]), 6)]           # just above it
        self._choose(cands, name, "universe", 2, owner=owner)

    def _venn_region_label(self, entry, geom, owner=None):
        import venn as _venn
        text, _, role = entry
        x, y = _venn.label_point(geom)
        p = np.array([x, y])
        cands = [(lambda hw, hh, p=p: p, 0)]
        for ring in range(1, 6):
            for a in range(0, 360, 45):
                q = p + ring * 3 * self.k * _dir(a)
                if geom.contains(__import__("shapely.geometry", fromlist=["Point"]).Point(*q)):
                    cands.append((lambda hw, hh, q=q: q, ring * 2))
        color = self.label_color(role) if role else None
        t = str(text).replace("∅", r"\emptyset").replace(" ", "")
        t = self._wrap_list(t, geom, p)
        self._choose(cands, t, "venn region", 2, color, raw=True, owner=owner)

    def _wrap_list(self, t, geom, p):
        """A list of elements ("1;3;5;7;9") wider than its region goes on several balanced lines, each
        line but the last ending with its semicolon."""
        from shapely.geometry import Point as _P
        items = [x for x in t.split(";") if x]
        if len(items) < 3:
            return t
        room = 2 * geom.boundary.distance(_P(*p)) * 0.9          # across the region at the label's point
        width = 2 * self._measure(t)[0]
        if width <= room:
            return t
        def split(n):
            per = math.ceil(len(items) / n)
            lines = [items[i:i + per] for i in range(0, len(items), per)]
            return [";".join(line) + (";" if j < len(lines) - 1 else "") for j, line in enumerate(lines)]
        # more lines until the widest one fits (two-digit numbers are wider than their count says)
        n = max(2, math.ceil(width / max(room, 1e-9)))
        lines = split(n)
        while n < len(items) and max(2 * self._measure(line)[0] for line in lines) > room:
            n += 1
            lines = split(n)
        return "\n".join(lines)

    # ------------------------------------------------------------ axes (rules 58-63)
    def pi_axis(self):
        """Trigonometric functions: the x axis in units of π (ticks every π/2, numbers as fractions of π).
        Automatic when a graph uses sin, cos, tan or cot; axes "pi_units" decides explicitly."""
        ax_spec = self.sc.axes or {}
        if "pi_units" in ax_spec:
            return bool(ax_spec["pi_units"])
        return any(re.search(r"\b(sin|cos|tan|cot|ctg|tg)\s*\(", str(g.get("expr", ""))) for g in self.sc.graphs.values())

    @staticmethod
    def pi_label(v):
        """A value as a multiple of π: π/2, -π, 3π/2, 2π (a decimal if it is not a simple multiple)."""
        from fractions import Fraction
        q = Fraction(v / math.pi).limit_denominator(12)
        if abs(float(q) * math.pi - v) > 1e-6 or q.denominator not in (1, 2, 3, 4, 6, 12):
            return f"{v:g}"
        sign = "-" if q < 0 else ""
        n, d = abs(q.numerator), q.denominator
        top = "\\pi" if n == 1 else f"{n}\\pi"
        return f"{sign}{top}" if d == 1 else f"{sign}\\frac{{{top}}}{{{d}}}"

    def draw_axes(self):
        ax_spec, st, k = self.sc.axes, self.st, self.k
        if ax_spec is None:
            return
        acfg = st["axes"]
        rs = {"color": acfg["color"], "linewidth": st["lines"][acfg["weight"] + "_pt"], "linestyle": "solid"}
        x0, x1, y0, y1 = self.axes_ext
        L, hw = acfg["arrow_length_pt"] * k, acfg["arrow_width_pt"] / 2 * k
        tick_spec = ax_spec.get("tick", 1)
        tl = acfg["tick_length_pt"] / 2 * k
        for axis in (("x",) if ax_spec.get("numberline") else ("x", "y")):      # a number line: one axis
            e = np.array([1.0, 0.0]) if axis == "x" else np.array([0.0, 1.0])
            tick = tick_spec.get(axis, 1) if isinstance(tick_spec, dict) else tick_spec
            pi_x = axis == "x" and self.pi_axis()
            if pi_x:                                       # trigonometry: a tick every π/2
                tick = math.pi / 2 * float(ax_spec.get("pi_tick", 1))
            sa = 1.0 if axis == "x" else self.ysc      # drawn length of one unit on this axis
            n = rot90(e)
            lo, hi = (x0, x1) if axis == "x" else (y0, y1)
            start, tip = lo * e, hi * e
            self._plot([start[0], (tip - L * e)[0]], [start[1], (tip - L * e)[1]], rs, 1.2)
            self.ax.add_patch(Polygon([tip, tip - L * e + hw * n, tip - L * e - hw * n], closed=True,
                                      facecolor=rs["color"], edgecolor="none", zorder=1.2))
            self.obstacles += [("seg", start, tip)]
            v = math.ceil(lo / sa / tick) * tick
            while acfg["ticks"] and v * sa <= hi - 1.5 * L:
                if abs(v) > 1e-9:
                    c = v * sa * e
                    self._plot([(c - tl * n)[0], (c + tl * n)[0]], [(c - tl * n)[1], (c + tl * n)[1]], rs, 1.2)
                v += tick
            off = (acfg["tick_length_pt"] / 2 + acfg["number_gap_pt"]) * k
            d = -n if axis == "x" else n        # numbers below the x axis, left of the y axis
            # no "labels" in the spec: style decides; "auto" or an explicit list in the spec is always honoured
            labels = ax_spec.get("labels", "auto" if acfg["numbers"] else [])
            if isinstance(labels, dict):            # per axis: {"x": [2], "y": [1]}
                labels = labels.get(axis, [])
            if labels != "auto":                    # values may be written as formulas: "pi/2", "sqrt(2)"
                from expr import compile_expr
                labels = [float(compile_expr(v)(0.0)) if isinstance(v, str) else v for v in labels]
            given_x = isinstance(ax_spec.get("labels"), list) or \
                (isinstance(ax_spec.get("labels"), dict) and "x" in ax_spec["labels"])
            if pi_x and (labels == "auto" or not given_x):   # every multiple of π/2 in the window
                labels = [m * math.pi / 2 for m in range(math.ceil(lo / (math.pi / 2)), math.floor((hi - 1.5 * L) / (math.pi / 2)) + 1)
                          if m != 0]
            if axis == "x" and self.sc.intervals:      # the intervals' ends get their numbers
                labels = [] if labels == "auto" else list(labels)
                labels += sorted(v for v in self._interval_end_xs()
                                 if not any(abs(v - u) < 1e-6 * (1 + abs(u)) for u in labels))
            if axis == "x" and labels != "auto":
                labels = list(labels) + sorted(v for v in self._graph_end_xs()
                                               if not any(abs(v - u) < 1e-6 * (1 + abs(u)) for u in labels))
            if labels == "auto":
                # label one tick to show the scale: the first free positive tick, on the usual side
                cand = [m * tick for m in range(1, int((hi - 1.5 * L) / sa / tick) + 1)]
                cand += [-m * tick for m in range(1, int(-lo / sa / tick) + 1)]   # negatives only if no positive fits
                self.queue.append((5, self._auto_tick_label, (cand, e, d, off, sa)))   # last: pick a free tick
            else:
                marks = ax_spec.get("marks") or {}
                for val in labels:
                    m = marks.get(f"{axis}:{mark_key(val)}") or {}          # set in the editor
                    text = m.get("text", self.pi_label(val) if pi_x else str(val))
                    color = (self.label_color(self.LABEL_ROLES[m["label_color"]]) if m.get("label_color") in self.LABEL_ROLES
                             else self._axis_value_color(axis, val))
                    tick_color = (self.role(self.LABEL_ROLES[m["tick_color"]])["color"]
                                  if m.get("tick_color") in self.LABEL_ROLES else None)
                    self.queue.append((-1, self._fixed_label, (text, val * sa * e, d, off, True, color, True,
                                                                m.get("tick", True) is not False, tick_color,
                                                                f"{ax_spec.get('id', 'axes')}:mark:{axis}:{mark_key(val)}")))
                    self.marks_drawn.append((axis, val, self._axis_value_color(axis, val)))   # for the editor
            # axis names: x beneath the right arrowhead, y left of the upward arrowhead
            name_anchor = tip - 0.5 * L * e
            self.queue.append((-2, self._fixed_label, (axis, name_anchor, -n if axis == "x" else n, off,
                                                        False, None, False, True, None,
                                                        f"{ax_spec.get('id', 'axes')}:name:{axis}")))

    def _auto_tick_label(self, values, e, d, off, sa=1.0):
        def fmt(v):
            return str(int(v)) if abs(v - round(v)) < 1e-9 else f"{v:g}"
        # best: a free spot outside filled shapes (a number inside the figure reads like a length)
        def box_gap(x, hw, hh):   # distance to other labels, so a number never reads as part of one
            return min((max(abs(x[0] - c[0]) - hw - bw, abs(x[1] - c[1]) - hh - bh) for c, bw, bh in self.boxes),
                       default=math.inf) / self.k
        far = self.font
        for need_outside, need_clear, need_far in ((True, 1.5, far), (True, 1.5, 0), (True, 0.5, 0), (False, 0.5, 0)):
            ok = []
            for v in values:
                hw, hh = self._measure(tex(fmt(v), self.st))
                x = v * sa * e + d * (off + self._support(d, hw, hh))
                if self._clearance(x, hw, hh) >= need_clear and box_gap(x, hw, hh) >= need_far \
                        and not (need_outside and self.inside_fill(x)):
                    if need_far:          # first pass: the smallest free tick wins
                        self._fixed_label(fmt(v), v * sa * e, d, off)
                        return
                    ok.append((box_gap(x, hw, hh), -abs(v), v))
            if ok:                        # later passes: the tick farthest from other labels
                v = max(ok)[2]
                self._fixed_label(fmt(v), v * sa * e, d, off)
                return
        if values:
            self._fixed_label(fmt(values[0]), values[0] * sa * e, d, off, True)

    def _axis_value_color(self, axis, val):
        """An axis number that is the coordinate of a highlighted point takes that point's colour (not in
        function figures: there the axes' numbers and ticks are always black)."""
        if self.sc.graphs:
            return None
        found = set()
        for pid, P in self.sc.points.items():
            if not self.sc.visible(pid):
                continue
            col = self._point_highlight(pid)
            coord = P[0] if axis == "x" else P[1] / self.ysc
            if col and abs(coord - val) < 1e-9 * (1 + abs(val)):
                found.add(col)
        return found.pop() if len(found) == 1 else None

    def _fixed_label(self, text, anchor, d, off, flip=False, color=None, number=True, tick=True, tick_color=None,
                     owner=None):
        """Number or name at a fixed place next to an axis. With flip, it may also go to the other
        side of the axis or beside its tick (e.g. next to a zero, where the curve crosses)."""
        e = np.array([abs(d[1]), abs(d[0])])       # along the axis
        g = self.st["labels"]["point_gap_pt"] * self.k
        opts = [(d, 0.0, 0), (-d, 0.0, 6)]
        if flip:
            opts += [(d, -1, 10), (d, 1, 10), (-d, -1, 14), (-d, 1, 14)]
        cands = []
        for s, side, pen in opts:
            probe = anchor + s * 2 * off + side * e * 2 * off
            # a number inside a filled shape reads like a value of that shape: avoid it
            pen += 25 if self.inside_fill(probe) else 0
            cands.append((lambda hw, hh, s=s, side=side: anchor + s * (off + self._support(s, hw, hh))
                          + side * e * (hw + g), pen))
        if number:     # mark a numbered position with a longer tick across the axis
            acfg = self.st["axes"]
            tl = acfg["number_tick_length_pt"] / 2 * self.k
            rs = {"color": tick_color or acfg["color"], "linewidth": self.st["lines"][acfg["weight"] + "_pt"],
                  "linestyle": "solid"}
            if tick:
                self._plot([anchor[0] - tl * d[0], anchor[0] + tl * d[0]], [anchor[1] - tl * d[1], anchor[1] + tl * d[1]],
                           rs, 1.3, join=False)
            self._hit(owner, "seg", anchor - 2 * tl * d, anchor + 2 * tl * d)
            off = off + (acfg["number_tick_length_pt"] - acfg["tick_length_pt"]) / 2 * self.k
        if text:
            self._choose(cands if flip else cands[:1], text, f"axis label {text}", 1, color, owner=owner)

    # ------------------------------------------------------------ fills (rules 23-27)
    def draw_fills(self):
        sc = self.sc
        self.filled = set()                 # ids of shapes that carry a fill (their labels take its colour)
        for pid, poly in sc.polygons.items():
            self._own(pid)
            obj = sc.objects[pid]
            if obj.get("show", True) and obj.get("fill", True) and self.keep_fill_gray(obj, poly, "polygon"):
                color = self.fill_hex(self.fill_name(obj))
                self.ax.add_patch(Polygon(poly, closed=True, facecolor=color, edgecolor="none", zorder=0.5))
                self._hit(pid, "area", list(poly))
                path = Path(np.array(list(poly) + [poly[0]]), closed=True)
                self.fill_regions.append(path)
                self.fill_colors.append((path, color))
                self.filled.add(pid)
        for rid, poly in sc.regions.items():
            self._own(rid)
            obj = sc.objects[rid]
            if obj.get("show", True):
                color = self.fill_hex(self.fill_name(obj))
                self.ax.add_patch(Polygon(poly, closed=True, facecolor=color, edgecolor="none", zorder=0.5))
                self._hit(rid, "area", list(poly))
                path = Path(np.array(poly + [poly[0]]), closed=True)
                self.fill_regions.append(path)
                self.fill_colors.append((path, color))
                self.filled.add(rid)
                if obj.get("label") is not None:
                    self.queue.append((4, self._region_label, (obj, poly)))
        for cid, (ctr, r) in sc.circles.items():
            self._own(f"{cid}:disc")
            obj = sc.objects[cid]
            fill = obj.get("fill", "auto")
            if fill == "auto":
                # rule 27, extended: fill the circle only if no polygon lies inside it or overlaps it
                fill = not any(self._touches(poly, ctr, r) for poly in sc.polygons.values())
            if obj.get("show", True) and fill and self.keep_fill_gray(obj, [ctr + r * _dir(a) for a in range(0, 360, 30)], "circle"):
                color = self.fill_hex(self.fill_name(obj))
                self.ax.add_patch(Circle(ctr, r, facecolor=color, edgecolor="none", zorder=0.4))
                self._hit(f"{cid}:disc", "disc", ctr, r)
                self.fill_regions.append(Path.circle(ctr, r))
                self.fill_colors.append((Path.circle(ctr, r), color))
                self.filled.add(cid)

    @staticmethod
    def _touches(poly, ctr, r):
        """True if the polygon is inside or crosses the circle (tangency does not count)."""
        if Path(np.array(poly + [poly[0]])).contains_point(ctr):
            return True
        for a, b in zip(poly, poly[1:] + poly[:1]):
            d = b - a
            t = min(1.0, max(0.0, float(np.dot(ctr - a, d) / np.dot(d, d))))
            if np.hypot(*(a + t * d - ctr)) < r * (1 - 1e-6):
                return True
        return False

    # ------------------------------------------------------------ label machinery
    def _ink(self, t):
        """Ink box (x0, y0, x1, y1) of rendered math text t, in points, baseline at y = 0."""
        if not t:
            return (0.0, 0.0, 0.0, 0.0)
        bb = TextPath((0, 0), f"${t}$", size=self.font, prop=FontProperties(family=self.family)).get_extents()
        return (bb.x0, bb.y0, bb.x1, bb.y1)

    LINE_SPACING = 1.25

    def _measure(self, t):
        if "\n" in t:                     # several lines (a long Venn list): the widest, and all heights together
            sizes = [self._measure(line) for line in t.split("\n")]
            hw = max(w for w, _ in sizes)
            line_h = max(h for _, h in sizes) * 2
            return hw, (line_h * self.LINE_SPACING * (len(sizes) - 1) + line_h) / 2
        x0, y0, x1, y1 = self._ink(t)
        pad = self.st["labels"]["halo_pt"] / 2
        return ((x1 - x0) / 2 + pad) * self.k, ((y1 - y0) / 2 + pad) * self.k

    @staticmethod
    def _box_offset(d, hw, hh, dist):
        """Distance t along d at which a hw x hh box centred at t*d is exactly `dist` away from the
        origin (nearest edge or corner). Unlike the support function this does not push a wide
        label far away when it sits mostly above or below its point."""
        def gap(t):
            dx, dy = max(abs(t * d[0]) - hw, 0.0), max(abs(t * d[1]) - hh, 0.0)
            return math.hypot(dx, dy)
        lo, hi = 0.0, dist + hw + hh + 1e-9
        while gap(hi) < dist:
            hi *= 2
        for _ in range(40):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if gap(mid) < dist else (lo, mid)
        return hi

    @staticmethod
    def _support(n, hw, hh):
        return abs(n[0]) * hw + abs(n[1]) * hh

    # ------------------------------------------------------------ closed outlines: their labels stay outside
    def _outlines(self):
        """The figure's closed outlines: visible polygons, circles and the silhouettes of solids (a 3D scene's
        "hulls"), each as (vertices, matplotlib Path). Vertex and side labels on one are placed outside it."""
        if getattr(self, "_outline_cache", None) is None:
            sc, out = self.sc, []

            def focus(oid):                 # the shape the solution is about: highlighted, then filled
                return 2 * str(sc.objects[oid].get("role", "given")).startswith("highlight") \
                    + (oid in getattr(self, "filled", ()))
            for pgid, poly in sc.polygons.items():
                if sc.visible(pgid) and len(poly) >= 3:
                    out.append((np.array(poly, float), focus(pgid), False))
            for cid, (c, r) in sc.circles.items():
                if sc.visible(cid):
                    t = np.linspace(0, 2 * np.pi, 145)[:-1]
                    out.append((np.c_[c[0] + r * np.cos(t), c[1] + r * np.sin(t)], focus(cid), True))
            for hull in getattr(sc, "hulls", {}).values():
                if len(hull) >= 3:
                    out.append((np.array(hull, float), 0, False))
            self._outline_cache = [(pts, Path(np.vstack([pts, pts[:1]]))) for pts, _, _ in out]
            self._focus = {id(path): f for (_, path), (_, f, _) in zip(self._outline_cache, out)}
            self._round = {id(path) for (_, path), (_, _, rnd) in zip(self._outline_cache, out) if rnd}  # circles
        return self._outline_cache

    # ------------------------------------------------------------ rows: labels along a horizontal side
    def _plan_rows(self):
        """A horizontal side of a polygon or a solid (a base, a top): the labels outside it (its vertices', the
        points' on it, the side's own) on one baseline, as far from the line as the tallest of them needs."""
        self.row_of, rows, tol = {}, {}, 0.5 * self.k
        for pts, path in self._outlines():
            if id(path) in self._round:
                continue
            for a, b in zip(pts, np.roll(pts, -1, axis=0)):
                dx, dy = b - a
                if abs(dx) < 6 * self.k or abs(dy) > 0.009 * abs(dx):       # (within half a degree)
                    continue
                m, up = (a + b) / 2, np.array([0.0, 3 * self.k])
                shapes = self._outlines_at(a, b)
                if all(any(p.contains_point(m + s * up) for p in shapes) for s in (1, -1)):
                    shapes = self._in_focus(shapes)
                if not shapes:
                    continue
                up_in = any(p.contains_point(m + up) for p in shapes)
                if up_in == any(p.contains_point(m - up) for p in shapes):
                    continue
                side = -1 if up_in else 1                                    # the outer side: below or above
                key = (round(float(m[1]) / self.k), side)
                r = rows.setdefault(key, {"y": float(m[1]), "side": side, "x0": math.inf, "x1": -math.inf, "texts": []})
                r["x0"], r["x1"] = min(r["x0"], a[0], b[0]), max(r["x1"], a[0], b[0])
        if not rows:
            return

        def row_at(*ps):
            for r in rows.values():
                if all(abs(p[1] - r["y"]) < tol and r["x0"] - tol <= p[0] <= r["x1"] + tol for p in ps):
                    return r
            return None
        for _, fn, args in self.queue:
            fn = getattr(fn, "__func__", None)
            if fn is Renderer._point_label:
                pid, label = args[0], args[1]
                if self._pin(pid) is not None or "label_dir_deg" in self.sc.objects[pid]:
                    continue
                r = row_at(self.sc.points[pid])
                key = ("point", pid)
            elif fn is Renderer._segment_label and args[1] == "segment" and not args[0].get("label_flip"):
                label = args[0]["label"]
                r = row_at(args[2], args[3])
                key = ("side", id(args[0]))
            else:
                continue
            if r is not None:
                text = label if isinstance(label, str) else "".join(p[0] for p in label)
                r["texts"].append(re.sub(r"\\underline\{([^{}]*)\}", r"\1", str(text)))
                self.row_of[key] = r
        gap = self.st["labels"]["segment_gap_pt"]
        for r in rows.values():
            inks = [self._ink(tex(t, self.st)) for t in r["texts"]] or [(0, 0, 0, 0)]
            if r["side"] < 0:       # below the line: the tallest label's top one gap under it
                r["base"] = r["y"] - (gap + max(i[3] for i in inks)) * self.k
            else:                   # above: the deepest label's bottom one gap over it
                r["base"] = r["y"] + (gap + max(max(-i[1], 0.0) for i in inks)) * self.k

    def _row_y(self, row, label):
        """The centre height of a label standing on its row's baseline."""
        t = label if isinstance(label, str) else "".join(p[0] for p in label)
        x0, y0, x1, y1 = self._ink(tex(re.sub(r"\\underline\{([^{}]*)\}", r"\1", str(t)), self.st))
        return row["base"] + (y0 + y1) / 2 * self.k

    def _in_focus(self, shapes):
        """Of shapes meeting at a side or point with no outside to all of them (a shared side): the ones in
        focus (highlighted, else filled), if some stand out; otherwise none (the usual placement)."""
        top = max((self._focus.get(id(p), 0) for p in shapes), default=0)
        tops = [p for p in shapes if self._focus.get(id(p), 0) == top]
        return tops if top > 0 and len(tops) < len(shapes) else []

    @staticmethod
    def _to_outline(pts, x):
        """Distance of x from a closed polyline."""
        a, b = pts, np.roll(pts, -1, axis=0)
        d = b - a
        t = np.clip(np.einsum("ij,ij->i", x - a, d) / np.maximum(np.einsum("ij,ij->i", d, d), 1e-300), 0, 1)
        return float(np.min(np.hypot(*(a + t[:, None] * d - x).T)))

    def _outlines_at(self, P, Q=None):
        """The outlines P lies on; with Q, the ones the whole segment PQ lies on (a side, a solid's outer edge)."""
        tol = 0.5 * self.k
        xs = [P] if Q is None else [P, (P + Q) / 2, Q]
        return [path for pts, path in self._outlines() if all(self._to_outline(pts, x) < tol for x in xs)]

    @staticmethod
    def _inside_share(x, hw, hh, paths):
        """How much of a label box (9 sample points) lies inside the given outlines: 0 = all outside."""
        s = np.array([[x[0] + i * 0.85 * hw, x[1] + j * 0.85 * hh] for i in (-1, 0, 1) for j in (-1, 0, 1)])
        inside = np.zeros(len(s), bool)
        for p in paths:
            inside |= p.contains_points(s)
        return float(inside.mean())

    def _free_dir(self, P, paths):
        """The middle of the widest gap of directions from P that lead outside every given outline: the exterior
        bisector at a corner, the outer normal on a side or a circle. None if every direction is free (or none)."""
        n, eps = 72, 3 * self.k
        free = [not any(p.contains_point(P + eps * _dir(360 / n * i)) for p in paths) for i in range(n)]
        if all(free) or not any(free):
            return None
        i0, best, run = free.index(False), (0, 0), None
        for j in range(1, n + 1):
            if free[(i0 + j) % n]:
                run = j if run is None else run
                if j - run + 1 > best[0]:
                    best = (j - run + 1, run)
            else:
                run = None
        return _dir(360 / n * (i0 + best[1] + (best[0] - 1) / 2))

    def _clearance(self, x, hw, hh, edge=True):
        """How far (pt) a label box is from everything drawn and the other labels; with edge, from the canvas
        edge too (without: a label may go beyond it, and the canvas grows to hold it, see _fit_labels)."""
        best = math.inf
        for ob in self.obstacles:
            y = _closest(ob, x)
            v = x - y
            d = float(np.hypot(*v))
            if d < 1e-12:      # the label centre lies on a line: as bad as possible, but comparable
                best = min(best, -(hw + hh))
                continue
            best = min(best, d - self._support(v / d, hw, hh))
        for (c, bw, bh) in self.boxes:
            best = min(best, max(abs(x[0] - c[0]) - hw - bw, abs(x[1] - c[1]) - hh - bh))
        if edge:
            b = self.box
            best = min(best, x[0] - hw - b[0], b[1] - x[0] - hw, x[1] - hh - b[2], b[3] - x[1] - hh)
        return best / self.k

    def _ambiguous(self, x, hw, hh, a, b):
        """True if some other straight line is clearly nearer to the label than its own segment."""
        def gap(p, q):
            y = _closest(("seg", p, q), x)
            v = x - y
            d = float(np.hypot(*v))
            return (d - self._support(v / d, hw, hh)) / self.k if d > 1e-12 else -1.0
        own = gap(a, b)
        min_len = 3 * self.st["point"]["diameter_pt"] * self.k      # ignore ticks and tiny marks
        for ob in self.obstacles:
            if ob[0] != "seg" or np.hypot(*(ob[2] - ob[1])) < min_len:
                continue
            p, q = ob[1], ob[2]
            same = (np.hypot(*(p - a)) < 1e-6 and np.hypot(*(q - b)) < 1e-6) or \
                   (np.hypot(*(p - b)) < 1e-6 and np.hypot(*(q - a)) < 1e-6)
            if not same and gap(p, q) < own - 1.0:
                return True
        return False

    # ------------------------------------------------------------ the editor: what can be clicked
    HIT_ORDER = {"area": 0, "disc": 0, "circle": 1, "arc": 2, "path": 2, "seg": 2, "point": 3}

    def _key(self, oid):
        """The editor's name of an element: its id, or the key its scene gives it (a solid's vertex or edge:
        "<solid>:vertex:A", "<solid>:edge:AB", as the tables name them)."""
        if oid is None:
            return None
        o = self.sc.objects.get(oid) if isinstance(oid, str) else None
        return str((o or {}).get("_key", oid))

    def _hit(self, key, kind, *geom):
        """Remember a drawn shape for the editor (data coordinates; turned into SVG points at the end)."""
        if key is not None:
            self.hits.append((self._key(key), kind, geom))

    def _own(self, key):
        """From here on, what is drawn belongs to element `key` (None: to no element), for the layer order."""
        ch = self.ax._children
        if getattr(self, "_owner", None) is not None:
            self.arts.setdefault(self._owner, []).extend(ch[self._owner_from:])
        self._owner, self._owner_from = self._key(key), len(ch)

    LAYER_LO, LAYER_HI = 0.3, 6.6          # the editor's layers fill this z range (below the labels at 8)

    def _apply_order(self):
        """The editor's layer order (layout "order": element keys, bottom first): those elements get evenly
        spaced z values in their order, each keeping its own parts' order (a line under its tick marks).
        Every other element keeps its z. self.order: every drawn element, bottom first, as now drawn."""
        arts = {k: a for k, a in self.arts.items() if a}
        top = {k: max(x.get_zorder() for x in a) for k, a in arts.items()}
        order = [k for k in ((getattr(self.sc, "layout", None) or {}).get("order") or []) if k in arts]
        for i, key in enumerate(dict.fromkeys(order)):
            base = self.LAYER_LO + (self.LAYER_HI - self.LAYER_LO) * (i + 1) / (len(order) + 1)
            low = min(x.get_zorder() for x in arts[key])
            for x in arts[key]:
                x.set_zorder(base + (x.get_zorder() - low) * 1e-3)
            top[key] = base + (top[key] - low) * 1e-3
        first = {k: i for i, k in enumerate(arts)}
        self.order = sorted(arts, key=lambda k: (top[k], first[k]))
        self.layer_z = top

    def _pin(self, owner):
        """The hand-placed centre of a label, in drawing coordinates, or None."""
        p = self.pinned.get(self._key(owner)) if owner is not None else None
        if not p:
            return None
        return np.array([float(p[0]), float(p[1]) * self.ysc])

    def hit_map(self):
        """The editor's map of the finished drawing: every clickable shape and label in SVG points
        (origin top left, as the SVG's viewBox), plus what turns SVG points back into drawing data."""
        x0, x1, y0, y1 = self.box
        k = self.k

        def S(p):
            return [round((float(p[0]) - x0) / k, 2), round((y1 - float(p[1])) / k, 2)]
        items = []
        rank = {k: i for i, k in enumerate(self.order)}
        for key, kind, g in sorted(self.hits, key=lambda h: (rank.get(h[0], -1), self.HIT_ORDER.get(h[1], 2))):
            if kind == "seg":
                items.append({"key": key, "kind": "line", "pts": [S(g[0]), S(g[1])]})
            elif kind == "path":
                pts = np.asarray(g[0])
                step = max(1, len(pts) // 200)
                items.append({"key": key, "kind": "line", "pts": [S(p) for p in list(pts[::step]) + [pts[-1]]]})
            elif kind in ("circle", "disc"):
                items.append({"key": key, "kind": "area" if kind == "disc" else "ring", "c": S(g[0]),
                              "r": round(float(g[1]) / k, 2)})
            elif kind == "arc":
                V, r, start, sweep = g
                items.append({"key": key, "kind": "line",
                              "pts": [S(V + r * _dir(start + sweep * s)) for s in np.linspace(0, 1, 24)]})
            elif kind == "area":
                items.append({"key": key, "kind": "area", "pts": [S(p) for p in g[0]]})
            elif kind == "point":
                items.append({"key": key, "kind": "point", "c": S(g[0])})
        labels = [{"key": owner, "gid": gid, "c": S(c), "hw": round(hw / k, 2), "hh": round(hh / k, 2),
                   "at": [round(float(c[0]), 6), round(float(c[1]) / self.ysc, 6)], "pinned": pinned}
                  for owner, gid, c, hw, hh, pinned in self.label_hits]
        # angle marks: dragging one in the editor sizes it (radius in points = SVG units; angles in SVG's turn)
        angles = {key: {"v": S(V), "r": round(float(r), 2), "start": round(float(st), 3), "sweep": round(float(sw), 3),
                        "n": int(n), "step": self.st["angle"]["mark_spacing_pt"], "right": bool(right)}
                  for key, (V, r, st, sw, n, right) in self.angle_hits.items()}
        return {"size": [round((x1 - x0) / k, 2), round((y1 - y0) / k, 2)], "box": [x0, x1, y0, y1], "k": k,
                "ysc": self.ysc, "scale": self.scale, "items": items, "labels": labels, "angles": angles,
                "order": [k for k in self.order if k in {h[0] for h in self.hits}]}

    def _choose(self, cands, label, what, gap, color=None, own_seg=None, raw=False, rotation=0.0, shear=None,
                owner=None, avoid=None, edge=True):
        """avoid: outlines (Paths) the label must stay out of (a vertex's or a side's own shapes);
        edge=False: the canvas edge does not push the label (the canvas grows instead)."""
        owner = self._key(owner)
        pieces = None
        if isinstance(label, list):          # several colours in one label, e.g. "H_max = Q(6;0)"
            pieces = [(str(p[0]), p[1] if len(p) > 1 else None) for p in label]
            label = "".join(p for p, _ in pieces)
        # vector names: \underline{a} (guide rule 32). Mathtext cannot underline, so the text is
        # drawn plain and the underlines are added as lines under the right characters.
        parts = re.split(r"(\\underline\{[^{}]*\})", str(label))
        groups = [(p[11:-1], True) if p.startswith("\\underline{") else (p, False) for p in parts if p]
        has_ul = any(u for _, u in groups)
        t = "".join(g for g, _ in groups) if raw else tex("".join(g for g, _ in groups), self.st)
        hw, hh = self._measure(t)
        if shear:                                    # a sheared letter is wider by its lean
            hw += hh * abs(math.tan(math.radians(shear)))
        if has_ul:
            hh += self.st["labels"]["underline_gap_pt"] * self.k
        pinned = self._pin(owner)
        if pinned is not None:                       # placed by hand in the editor: exactly there, no warnings
            best = pinned
            held = self.reserved.pop(str(owner), None)            # its reserved place (see render)
            self.boxes = [bx for bx in self.boxes if bx is not held]
        else:
            best, best_score, best_clear, best_pen = None, -math.inf, None, 0
            for centre_fn, penalty in cands:
                x = centre_fn(hw, hh)
                clear = self._clearance(x, hw, hh, edge)
                if avoid:                            # inside its own shape: worse than touching a line
                    penalty += 400 * self._inside_share(x, hw, hh, avoid)
                score = (min(clear, gap) * 6 if clear >= 0 else clear * 40 - 100) - penalty
                if score > best_score:
                    best, best_score, best_clear, best_pen = x, score, clear, penalty
            if own_seg is not None and best_clear >= 0 and self._ambiguous(best, hw, hh, *own_seg):
                self.warnings.append(f"label '{label}' ({what}) is closer to another line than to its own")
            # under 1 pt the label's halo hides the touch; enlarging the canvas for it only thins the lines
            if best_clear < -1.0:
                self.warnings.append(f"label '{label}' ({what}) overlaps the drawing by {-best_clear:.1f} pt")
        self.boxes.append((best, hw, hh))
        gid = None
        if owner is not None:
            gid = f"lbl{len(self.label_hits)}"
            self.label_hits.append((str(owner), gid, best, hw, hh, pinned is not None))
        self._gid, self._gid_n = gid, 0
        halo_color = self.fill_at(best) or self.st["canvas"]["background"]
        if pieces:
            self._draw_pieces(pieces, best, halo_color)
            return
        if shear:                                    # drawn as a sheared outline: baseline level, strokes leaned
            from matplotlib.patches import PathPatch
            from matplotlib.transforms import Affine2D
            tp = TextPath((0, 0), f"${t}$", size=self.font, prop=FontProperties(family=self.family))
            bb = tp.get_extents()
            tr = (Affine2D().translate(-(bb.x0 + bb.x1) / 2, -(bb.y0 + bb.y1) / 2).scale(self.k)
                  .skew_deg(shear, 0).translate(best[0], best[1]))
            patch = PathPatch(tr.transform_path(tp), facecolor=color or self.st["font"]["color"], edgecolor="none",
                              zorder=8)
            if self.st["labels"]["halo_pt"]:
                patch.set_path_effects([pe.withStroke(linewidth=self.st["labels"]["halo_pt"], foreground=halo_color)])
            self._tag(self.ax.add_patch(patch))
            return
        shown_text = "\n".join(f"${line}$" for line in t.split("\n"))
        txt = self.ax.text(best[0], best[1], shown_text, ha="center", va="center", fontsize=self.font,
                           multialignment="center", linespacing=self.LINE_SPACING,
                           color=color or self.st["font"]["color"], zorder=8, rotation=rotation,
                           rotation_mode="anchor")
        self._tag(txt)
        if self.st["labels"]["halo_pt"]:
            txt.set_path_effects([pe.withStroke(linewidth=self.st["labels"]["halo_pt"], foreground=halo_color)])
        if has_ul:
            self._underline(groups, best, color or self.st["font"]["color"])

    def _draw_pieces(self, pieces, centre, halo_color):
        """Draw a label piece by piece, each in its own colour, laid out like one text."""
        from matplotlib.mathtext import MathTextParser
        parser = MathTextParser("path")
        prop = FontProperties(family=self.family, size=self.font)

        def advance(s):
            return parser.parse(f"${s}$", prop=prop)[0] if s else 0.0
        texs = [tex(p, self.st) for p, _ in pieces]
        full = "".join(texs)
        x0, y0, x1, y1 = self._ink(full)
        left = centre[0] - (x0 + x1) / 2 * self.k
        baseline = centre[1] - (y0 + y1) / 2 * self.k
        pos = 0.0
        for (p, role), t in zip(pieces, texs):
            col = self.st["roles"][role]["color"] if role and role.startswith("highlight") else self.st["font"]["color"]
            txt = self.ax.text(left + pos * self.k, baseline, f"${t}$", ha="left", va="baseline",
                               fontsize=self.font, color=col, zorder=8)
            self._tag(txt)
            if self.st["labels"]["halo_pt"]:
                txt.set_path_effects([pe.withStroke(linewidth=self.st["labels"]["halo_pt"], foreground=halo_color)])
            pos += advance(t)

    _gid, _gid_n = None, 0

    def _text_label(self, t):
        """A free text from the editor, at its place: words upright, $…$ formulas as in any label."""
        text = str(t["text"])
        shown = tex(text, self.st) if "$" in text else _text_part(text, self.st)
        role = self.LABEL_ROLES.get(t.get("color"), "given")
        self._choose([], shown, "text", 0, self.label_color(role), raw=True, owner=f"text:{t['id']}")

    def _tag(self, artist):
        """Give the label being drawn its id in the SVG (lbl<n>_<part>), so the editor can move it."""
        if self._gid:
            artist.set_gid(f"{self._gid}_{self._gid_n}")
            self._gid_n += 1
        return artist

    def _underline(self, groups, centre, color):
        k = self.k
        x0, y0, x1, y1 = self._ink(tex("".join(g for g, _ in groups), self.st))
        left = centre[0] - (x0 + x1) / 2 * k
        baseline = centre[1] - (y0 + y1) / 2 * k
        y_line = baseline + (min(y0, 0) - self.st["labels"]["underline_gap_pt"]) * k
        prefix = ""
        for g, ul in groups:
            if ul:
                px = self._ink(tex(prefix, self.st))[2] if prefix else 0.0
                gx0, _, gx1, _ = self._ink(tex(g, self.st))
                a, b = left + (px + gx0) * k, left + (px + gx1) * k
                for ln in self.ax.plot([a, b], [y_line, y_line], color=color,
                                       linewidth=self.st["labels"]["underline_pt"], solid_capstyle="butt", zorder=8):
                    self._tag(ln)
            prefix += g

    LABEL_ROLES = {"black": "given", "red": "highlight", "green": "highlight_green", "blue": "highlight_blue"}

    def lrole(self, obj, default):
        """The role whose colour a label takes: one set in the editor ("label_color"), else the default."""
        return self.LABEL_ROLES.get((obj or {}).get("label_color"), default)

    def label_color(self, role):
        """Labels are black, except labels of highlighted elements, which share their colour."""
        return self.st["roles"][role]["color"] if role.startswith("highlight") else self.st["font"]["color"]

    def _point_highlight(self, pid):
        """Colour a point itself carries: its own highlight role, or that of the highlighted circle
        it is the centre of. None if it has none."""
        sc = self.sc
        role = sc.objects[pid].get("role", "given")
        if role.startswith("highlight"):
            return self.st["roles"][role]["color"]
        for cid, (ctr, _) in sc.circles.items():
            crole = sc.objects[cid].get("role", "given")
            if sc.visible(cid) and crole.startswith("highlight") and np.hypot(*(ctr - sc.points[pid])) < 1e-9:
                return self.st["roles"][crole]["color"]
        return None

    def _highlight_endpoint_color(self, pid):
        """Colour of the highlighted segments/arcs ending at this point: their shared colour,
        black if they differ, None if there are none."""
        sc, found = self.sc, set()
        for lid, L in sc.lines.items():
            obj = sc.objects[lid]
            role = obj.get("role", "given")
            if obj.get("show", True) and role.startswith("highlight") and L["kind"] == "segment" \
                    and pid in (obj["from"], obj["to"]):
                found.add(self.st["roles"][role]["color"])
        for o in sc.decor:
            role = o.get("role", "highlight")
            if o["type"] == "arc" and role.startswith("highlight") and pid in (o["from"], o["to"]):
                found.add(self.st["roles"][role]["color"])
        if not found:
            return None
        return found.pop() if len(found) == 1 else self.st["roles"]["given"]["color"]

    # ------------------------------------------------------------ geometry
    def draw_circles(self):
        for cid, (ctr, r) in self.sc.circles.items():
            self._own(cid)
            obj = self.sc.objects[cid]
            if obj.get("show", True):
                rs = self.styled(obj)
                self.ax.add_patch(Circle(ctr, r, fill=False, edgecolor=rs["color"],
                                         linewidth=rs["linewidth"], linestyle=rs["linestyle"], zorder=2))
                self.obstacles.append(("circle", ctr, r))
                self._hit(cid, "circle", ctr, r)

    def draw_polygons(self):
        """Polygons that share sides (a shape split by a diagonal) are outlined together: the outer
        boundary as one closed line with sharp joins, the shared sides as plain lines ending at the
        corners. Outlining each part separately would give spiky double joins at the corners."""
        from collections import defaultdict
        groups = defaultdict(list)                       # outline role -> polygons
        for pid, poly in self.sc.polygons.items():
            obj = self.sc.objects[pid]
            if not obj.get("show", True):
                continue
            if obj.get("outline", True):
                groups[obj.get("role", "given")].append((pid, obj))
            if obj.get("label") is not None:
                self.queue.append((4, self._region_label, (obj, poly)))
        drawn = set()
        # sides that a visible segment of their own draws (with its own style: dashed, coloured...)
        own = {frozenset((o["from"], o["to"])) for sid, o in self.sc.objects.items()
               if o.get("type") == "segment" and self.sc.visible(sid) and "from" in o}
        for role, members in groups.items():
            rs = self.role(role)
            for pid, obj in members:
                vs = obj["vertices"]
                for a, b in zip(vs, vs[1:] + vs[:1]):
                    self._own(f"{pid}:side:{a}{b}")
                    key = (role, frozenset((a, b)))
                    if key in drawn or frozenset((a, b)) in own:   # shared side: once; own segment: by it
                        continue
                    drawn.add(key)
                    sides = obj.get("sides") or {}
                    so = next((sides[k] for k in (a + b, b + a) if k in sides), {})   # set in the editor
                    if so.get("show") is False:
                        continue
                    srs = self.styled({"role": so.get("role", role), "dashed": so.get("dashed"), "thin": so.get("thin")})
                    pa, pb = self.sc.points[a], self.sc.points[b]
                    self.obstacles.append(("seg", pa, pb))
                    self._plot([pa[0], pb[0]], [pa[1], pb[1]], dict(srs), 3)
                    self._hit(f"{pid}:side:{a}{b}", "seg", pa, pb)
                    if so.get("label"):
                        side_obj = {"id": f"{pid}_{a}{b}", "label": so["label"], "label_flip": so.get("label_flip"),
                                    "role": so.get("role", role), "label_color": so.get("label_color"),
                                    "_owner": f"{pid}:side:{a}{b}"}
                        self.queue.append((3, self._segment_label, (side_obj, "segment", pa, pb)))

    def _region_label(self, obj, poly):
        """Area label (e.g. T_1) inside the polygon, as close to its centroid as possible."""
        if self._pin(obj.get("id")) is not None:
            return self._choose([], obj["label"], "region", 0, self._region_label_colour(obj, poly),
                                owner=obj.get("id"))
        P = np.array(poly)
        x, y = P[:, 0], P[:, 1]
        cr = np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)
        A = cr / 2
        cx = np.sum((x + np.roll(x, -1)) * (x * np.roll(y, -1) - np.roll(x, -1) * y)) / (6 * A)
        cy = np.sum((y + np.roll(y, -1)) * (x * np.roll(y, -1) - np.roll(x, -1) * y)) / (6 * A)
        centre = np.array([cx, cy])
        path = Path(np.vstack([P, P[:1]]))
        cands = []
        ohw, ohh = self._measure(tex(obj["label"], self.st))

        def near_labels(p):          # box-to-box gap below one font height
            return any(max(abs(p[0] - c[0]) - bw - ohw, abs(p[1] - c[1]) - bh - ohh) < self.font * self.k
                       for c, bw, bh in self.boxes)
        for ring in range(0, 30):
            for i in range(max(1, 8 * ring)):
                p = centre + ring * 4 * self.k * _dir(360 * i / max(1, 8 * ring))
                if path.contains_point(p):
                    cands.append((lambda hw, hh, p=p: p, ring * 1.5 + (40 if near_labels(p) else 0)))
        self._choose(cands, obj["label"], f"region {obj['id']}", 4, self._region_label_colour(obj, poly),
                     owner=obj.get("id"))

    def _region_label_colour(self, obj, poly):
        role = obj.get("label_role", obj.get("role", "given"))
        if obj.get("id") in getattr(self, "filled", set()):       # the label matches its fill: red, green, blue
            role = self.ROLE_OF_FILL[self.fill_name(obj)]
        elif "label_role" not in obj and len(poly) >= 3:
            # an unfilled area (t1 inside a filled quadrilateral): its label takes the colour of the fill under it
            under = self.fill_at(np.mean(np.array(poly, float), axis=0))
            for name in ("red", "green", "blue"):
                if under is not None and under == self.fill_hex(name):
                    role = self.ROLE_OF_FILL[name]
        return self.label_color(self.lrole(obj, role))

    def draw_lines(self):
        k, st = self.k, self.st
        for lid, L in self.sc.lines.items():
            self._own(lid)
            obj = self.sc.objects[lid]
            if not obj.get("show", True):
                # a hidden part of a drawn line (AE on the chord AB, hidden so as not to draw it twice) keeps
                # its label: the line is already there, the given length must not disappear with it
                if L["kind"] == "segment" and obj.get("label") is not None and self._covered(L["p"], L["q"], lid):
                    self.queue.append((3, self._segment_label, (obj, "segment", L["p"], L["q"])))
                continue
            rs = self.role(obj.get("role", "given"))
            if obj.get("thin"):          # dense graphs: thinner edges (asked for explicitly)
                rs["linewidth"] = self.st["lines"]["thin_pt"]
            if self.sc.graphs and L["kind"] in ("segment", "line", "ray") \
                    and not str(obj.get("role", "")).startswith("highlight"):
                dvec = L["q"] - L["p"]
                if abs(dvec[0]) < 1e-9 * (1 + abs(dvec[1])) or abs(dvec[1]) < 1e-9 * (1 + abs(dvec[0])):
                    # function figures: vertical and horizontal helper lines (asymptotes, boundaries,
                    # projections to the axes) are dashed, at the axes' width
                    rs["linestyle"] = (0, tuple(self.st["roles"]["auxiliary"]["dash_pt"]))
                    rs["linewidth"] = self.st["lines"]["thin_pt"]
            if obj.get("dashed"):        # e.g. a game not played, an uncoloured edge: dashed in the role's colour
                rs["linestyle"] = (0, tuple(self.st["roles"]["auxiliary"]["dash_pt"]))
            d = unit(L["q"] - L["p"])
            if L["kind"] == "vector":
                self._vector(lid, L, rs)
                self._hit(lid, "seg", L["p"], L["q"])
                if obj.get("label") is not None:
                    self.queue.append((3, self._segment_label, (obj, "segment", L["p"], L["q"])))
                continue
            if L["kind"] == "segment":
                a, b = L["p"], L["q"]
            elif L["kind"] == "tangent_line":
                a, b = L["draw"]
            else:
                seg = _clip(L["p"], d, self.clipbox, ray=L["kind"] == "ray")
                if seg is None:
                    continue
                a, b = seg
            self._line(a, b, rs, z=3.5 if obj.get("role", "given").startswith("highlight") else 3)
            self._hit(lid, "seg", a, b)

            n_div = obj.get("divisions", 0)
            if n_div and n_div > 1 and L["kind"] == "segment":
                # division points of the segment (felező-, harmadoló-, negyedelőpontok): a short
                # tick across the segment at each of them, also where no point is named
                nrm = rot90(d)
                tl = st["axes"]["number_tick_length_pt"] * k / 2   # as the ticks marking numbered points on the axes
                tick_rs = dict(self.role("internal"), color=rs["color"])
                for j in range(1, n_div):
                    c = a + (b - a) * j / n_div
                    self._line(c - tl * nrm, c + tl * nrm, tick_rs, z=4, join=False)

            n_ticks = obj.get("ticks", 0)
            if n_ticks:
                mid, nrm = (a + b) / 2, rot90(d)
                tl, sp = st["ticks"]["length_pt"] * k / 2, st["ticks"]["spacing_pt"] * k
                tick_rs = dict(self.role("internal"), color=rs["color"])
                for i in range(n_ticks):
                    c = mid + (i - (n_ticks - 1) / 2) * sp * d
                    self._line(c - tl * nrm, c + tl * nrm, tick_rs, z=4, join=False)

            if obj.get("label") is not None:
                self.queue.append((3, self._segment_label, (obj, L["kind"], a, b)))

    def _vector(self, lid, L, rs):
        """Arrow with a filled triangular head (guide rule 53); its start is marked with a short
        perpendicular tick in the vector's colour (in place of the guide's dot, rule 51)."""
        vc = self.st["vector"]
        k = self.k
        p, q = L["p"], L["q"]
        d = unit(q - p)
        hl, hw = vc["head_length_pt"] * k, vc["head_width_pt"] / 2 * k
        base = q - hl * d
        self._plot([p[0], base[0]], [p[1], base[1]], rs, 3.6)
        self.ax.add_patch(Polygon([q, base + hw * rot90(d), base - hw * rot90(d)], closed=True,
                                  facecolor=rs["color"], edgecolor="none", zorder=3.6))
        self.obstacles += [("seg", p, q)]
        # the start is marked with a short perpendicular tick in the vector's colour (not a dot)
        tl = vc["start_tick_pt"] / 2 * k
        n = rot90(d)
        self._plot([p[0] - tl * n[0], p[0] + tl * n[0]], [p[1] - tl * n[1], p[1] + tl * n[1]],
                   dict(rs, linestyle="solid"), 3.6)
        self.obstacles.append(("seg", p - tl * n, p + tl * n))

    def _touches_other(self, P, lid):
        tol = 1e-6 * (1 + float(np.hypot(*P)))
        if self.sc.axes is not None and (abs(P[0]) < tol or abs(P[1]) < tol):
            return True
        for oid, L in self.sc.lines.items():
            if oid == lid or not self.sc.visible(oid):
                continue
            a, b = L.get("draw", (L["p"], L["q"]))
            d = b - a
            if abs(cross(unit(d), P - a)) < tol:
                t = float(np.dot(P - a, d) / np.dot(d, d))
                if L["kind"] not in ("segment", "vector") or -1e-9 <= t <= 1 + 1e-9:
                    return True
        for poly in self.sc.polygons.values():
            for a, b in zip(poly, poly[1:] + poly[:1]):
                d = b - a
                t = float(np.dot(P - a, d) / np.dot(d, d))
                if abs(cross(unit(d), P - a)) < tol and -1e-9 <= t <= 1 + 1e-9:
                    return True
        return any(abs(np.hypot(*(P - c)) - r) < tol for c, r in self.sc.circles.values())

    def _covered(self, a, b, own):
        """True if the segment ab lies along a visible straight line or segment of the figure."""
        d = b - a
        n = float(np.hypot(*d))
        if n < 1e-12:
            return False
        tol = 1e-6 * (1 + n)
        for lid, L in self.sc.lines.items():
            if lid == own or not self.sc.visible(lid) or L["kind"] not in ("segment", "line", "ray"):
                continue
            p, q = L.get("draw", (L["p"], L["q"]))
            e = q - p
            m = float(np.hypot(*e))
            if m < 1e-12 or abs(cross(e, a - p)) / m > tol or abs(cross(e, b - p)) / m > tol:
                continue                                    # not on that line
            if L["kind"] != "segment":
                return True
            ta, tb = float(np.dot(a - p, e)) / m ** 2, float(np.dot(b - p, e)) / m ** 2
            if min(ta, tb) >= -1e-6 and max(ta, tb) <= 1 + 1e-6:
                return True
        return False

    def _segment_label(self, obj, kind, a, b):
        d, n = unit(b - a), rot90(unit(b - a))
        gap_pt = self.st["labels"]["segment_gap_pt"]
        gap = gap_pt * self.k
        if kind == "segment":   # rule 41: centred; slide only if the centre is blocked
            ts = [0.5, 0.44, 0.56, 0.38, 0.62, 0.32, 0.68, 0.26, 0.74, 0.2, 0.8]
            side = obj.get("label_side")
            pref = n if (side == "left" or (side is None and np.dot((a + b) / 2 - self.centroid, n) >= 0)) else -n
        else:
            ts = [0.93, 0.87, 0.8, 0.72]
            pref = n if np.dot(b - self.centroid, n) >= 0 else -n
        shapes = self._outlines_at(a, b) if kind == "segment" else []
        m = (a + b) / 2
        boxed = lambda sh: all(any(p.contains_point(m + s * 3 * self.k * n) for p in sh) for s in (1, -1))
        if shapes and boxed(shapes):        # shapes on both sides (a shared side): outside the one in focus
            shapes = self._in_focus(shapes)
            if shapes and boxed(shapes):
                shapes = []                 # (none stands out: the usual placement)
        if shapes and obj.get("label_side") is None:   # a side of a closed outline: on its outer side
            pref = n if not any(p.contains_point(m + 3 * self.k * n) for p in shapes) else -n
        other_pen = 4
        if obj.get("label_flip"):            # "másik oldal" in the editor: the other side of where it would go
            pref, other_pen, shapes = -pref, 40, []
        cands = []
        for i, t in enumerate(ts):
            for s, pen in ((pref, 0), (-pref, other_pen)):
                for j, extra in enumerate((0, 2, 4)):   # stay within the guide's 15-25 px offset
                    base = a + t * (b - a)
                    cands.append((lambda hw, hh, base=base, s=s, e=extra * self.k:
                                  base + s * (gap + e + self._support(s, hw, hh)), pen + i * 4 + j * 2))
        row = getattr(self, "row_of", {}).get(("side", id(obj)))
        if row is not None:             # a horizontal base / top: on the row's baseline with the vertices' labels
            yc = self._row_y(row, obj["label"])
            for i, t in enumerate(ts):
                cands.append((lambda hw, hh, x=float(a[0] + t * (b[0] - a[0])): np.array([x, yc]), -120 + i * 4))
        self._choose(cands, obj["label"], f"segment {obj['id']}", gap_pt,
                     self.label_color(self.lrole(obj, obj.get("role", "given"))), own_seg=(a, b) if kind == "segment" else None,
                     owner=obj.get("_owner", obj.get("id")), avoid=shapes, edge=not shapes)

    def _angle_geometry(self, o):
        V = self.sc.point(o["vertex"])
        u, w = unit(self.sc.point(o["from"]) - V), unit(self.sc.point(o["to"]) - V)
        deg = math.degrees(math.atan2(abs(cross(u, w)), float(np.dot(u, w))))
        start, sweep = angle_of(u), (angle_of(w) - angle_of(u)) % 360
        if sweep > 180:
            start, sweep = angle_of(w), 360 - sweep
        mark = o.get("mark", "auto")
        if mark == "auto":
            mark = "right" if abs(deg - 90) < 1e-3 else "arc"
        n = 1 if mark == "right" else o.get("arcs", 1)
        return V, u, w, deg, start, sweep, mark, n

    def _angle_radii(self):
        """Arc radius per angle mark. Marks sharing a vertex and overlapping in direction are
        nested: the wider angle goes outside the narrower one by nest_step_pt."""
        acfg = self.st["angle"]
        marks = [(i, o) + self._angle_geometry(o) for i, o in enumerate(self.sc.decor) if o["type"] == "angle"]
        radii = {}

        def overlaps(s1, w1, s2, w2):
            small, big = ((s1, w1), (s2, w2)) if w1 <= w2 else ((s2, w2), (s1, w1))
            return any(0 < (small[0] + small[1] * f - big[0]) % 360 < big[1] for f in np.linspace(0.02, 0.98, 25))

        def adjacent(s1, w1, s2, w2):      # side by side, sharing an arm
            ends1, ends2 = (s1 % 360, (s1 + w1) % 360), (s2 % 360, (s2 + w2) % 360)
            return any(min(abs(a - b), 360 - abs(a - b)) < 1e-6 for a in ends1 for b in ends2)

        labelled = {}
        # right-angle signs first, at the standard size and never moved; then the others, narrowest first,
        # nesting outside whatever they overlap (a right angle containing a narrow angle stays small)
        for m in sorted(marks, key=lambda m: (m[8] != "right", m[7], m[0])):
            labelled[m[0]] = m[1].get("label") is not None
            i, o, V, u_, w_, deg, start, sweep, mark_kind, n = m
            r = self.arc_radius_pt(deg)
            own = o.get("radius_pt")
            if isinstance(own, (int, float)) and own > 0:       # sized by hand in the editor: kept as it is
                radii[i] = (float(own), n, (V, start, sweep))
                continue
            if mark_kind == "right":
                radii[i] = (r, n, (V, start, sweep))
                continue
            if self.st["angle"].get("labels_inside") and o.get("label") is not None:
                r = max(r, self._inside_label_geometry(o, deg)[1])   # the arc encloses its label
            else:
                r = max(r, self._label_fit_radius(o, deg, u_, w_))
            others = [(radii[j][0], radii[j][1], radii[j][2], labelled[j]) for j in radii]
            for _ in range(3):             # settle against all earlier marks at this vertex
                for r_in, n_in, (V2, s2, w2), lab_in in others:
                    if np.hypot(*(V - V2)) > 1e-9:
                        continue
                    outer_in = r_in + (n_in - 1) * acfg["mark_spacing_pt"]
                    if overlaps(start, sweep, s2, w2):
                        # an enclosing angle goes outside; if the inner one has a label, far enough
                        # out that the inner label fits between the two arcs
                        room = (1.5 * self.font + self.st["angle"]["label_gap_pt"]
                                if lab_in and not self.st["angle"].get("labels_inside") else 0)
                        r = max(r, outer_in + acfg["nest_step_pt"] + room)
                    elif adjacent(start, sweep, s2, w2) and abs(r - r_in) < acfg["adjacent_step_pt"]:
                        # processed narrowest first: this one is the wider, so it goes inside
                        r = max(acfg["min_radius_pt"], r_in - acfg["adjacent_step_pt"])
            radii[i] = (r, n, (V, start, sweep))
        return {i: v[0] for i, v in radii.items()}

    def draw_decor(self):
        sc, st, k = self.sc, self.st, self.k
        acfg = st["angle"]
        radii = self._angle_radii()
        for idx, o in enumerate(sc.decor):
            self._own(o.get("id"))
            rs = self.styled(dict(o, role=o.get("role", "highlight" if o["type"] == "arc" else "given")))
            color = rs["color"]
            if o.get("show", True) is False:          # hidden in the editor
                continue
            if o["type"] == "arc":
                ctr, r = sc.circle(o["circle"])
                t1, t2 = angle_of(sc.point(o["from"]) - ctr), angle_of(sc.point(o["to"]) - ctr)
                sweep = (t2 - t1) % 360
                self.ax.add_patch(Arc(ctr, 2 * r, 2 * r, theta1=t1, theta2=t2, zorder=4, color=color,
                                      linewidth=rs["linewidth"] + st["lines"]["overdraw_pt"], linestyle=rs["linestyle"]))
                self._hit(o.get("id"), "arc", ctr, r, t1, sweep)
                if o.get("label") is not None:
                    self.queue.append((2, self._arc_label, (o, ctr, r, t1, sweep)))
                continue

            V, u, w, deg, start, sweep, mark, n = self._angle_geometry(o)
            lw = st["lines"]["thin_pt"] if o.get("thin") else st["lines"]["primary_pt"]   # rule 48
            base_r = radii[idx]
            if o.get("id") is not None:          # the editor sizes the arc by dragging it: where it is
                self.angle_hits[self._key(o["id"])] = (V, base_r, start, sweep, n, mark == "right")
            for i in range(n):
                rr = (base_r + i * acfg["mark_spacing_pt"]) * k
                self.ax.add_patch(Arc(V, 2 * rr, 2 * rr, theta1=start, theta2=start + sweep,
                                      color=color, linewidth=lw, capstyle="butt", zorder=5,
                                      linestyle=rs["linestyle"] if o.get("dashed") else "solid"))
                self.obstacles.append(("arc", V, rr, start, sweep))
                self._hit(o.get("id"), "arc", V, rr, start, sweep)
            if mark == "right":                             # rules 46-47: arc + centred dot
                dot = V + _dir(start + sweep / 2) * base_r * 0.5 * k
                self.ax.plot(dot[0], dot[1], "o", markersize=acfg["right_angle_dot_pt"], color=color,
                             markeredgewidth=0, zorder=6)
                self.obstacles.append(("point", dot, acfg["right_angle_dot_pt"] / 2 * k))
            r_out = base_r + (n - 1) * acfg["mark_spacing_pt"]
            if o.get("arrow"):     # turning direction: filled head at the 'to' end of the arc
                vc = st["vector"]
                end_ang = angle_of(w)
                ccw = abs(((end_ang - start) % 360) - sweep) < 1e-6   # 'to' is at the ccw end
                tip = V + _dir(end_ang) * base_r * k
                tang = rot90(_dir(end_ang)) * (1 if ccw else -1)
                hl, hw2 = vc["head_length_pt"] * k, vc["head_width_pt"] / 2 * k
                bse = tip - hl * tang
                self.ax.add_patch(Polygon([tip, bse + hw2 * _dir(end_ang), bse - hw2 * _dir(end_ang)], closed=True,
                                          facecolor=color, edgecolor="none", zorder=5.5))

            label = o.get("label")
            if label is not None:
                if label == "value":
                    v = f"{round(deg)}" if abs(deg - round(deg)) < 0.05 else f"{deg:.1f}"
                    label = v + r"\degree"
                self.queue.append((1, self._angle_label, (o, V, start, sweep, r_out, label)))

    def arc_radius_pt(self, deg):
        """Uniform radius from the threshold up; narrower angles get a proportionally
        larger arc (linear growth, capped), so the mark and its label stay readable."""
        a = self.st["angle"]
        thr, full, cap = a["narrow_threshold_deg"], a["narrow_full_scale_deg"], a["narrow_max_scale"]
        if deg >= thr:
            return a["radius_pt"]
        f = min(1.0, (thr - deg) / (thr - full))
        return a["radius_pt"] * (1 + (cap - 1) * f)

    def _inside_label_geometry(self, o, deg):
        """Labels inside the arcs: (distance of the label's centre from the vertex, arc radius) in points,
        so the label fits between the angle's sides and the arc just encloses it."""
        label = o.get("label")
        text = (f"{round(deg)}\\degree" if abs(deg - round(deg)) < 0.05 else f"{deg:.1f}\\degree") \
            if label == "value" else str(label)
        hw, hh = self._measure(tex(text, self.st))
        hw, hh = hw / self.k, hh / self.k
        rho = math.hypot(hw, hh)                                 # the label's footprint as a circle
        clear = self.st["angle"]["label_clearance_pt"]
        half = math.radians(min(deg, 179.0) / 2)
        d = max((rho + clear) / math.sin(half), rho + clear)     # fits between the sides, clear of the vertex
        return d, d + rho + self.st["angle"]["label_gap_pt"]

    def _label_fit_radius(self, o, deg, u, w):
        """For a labelled narrow angle: the arc radius at which the label, placed just outside the
        arc, still fits inside the angle. Without this the label ends up far beyond a small arc."""
        label = o.get("label")
        if label is None or deg >= 90:
            return 0.0
        text = f"{round(deg)}\\degree" if label == "value" else str(label)
        hw, hh = self._measure(tex(text, self.st))
        hw, hh = hw / self.k, hh / self.k                       # points
        half = math.radians(deg / 2)
        rho = 0.85 * math.hypot(hw, hh)                         # the label's footprint as a circle
        clear = self.st["angle"]["fit_clearance_pt"]          # arc sizing keeps its own margins,
        d_fit = (rho + clear) / math.sin(half)                  # so label tweaks never change arcs
        r_fit = d_fit - rho - self.st["angle"]["fit_gap_pt"]
        # never longer than about half of the shorter arm
        V = self.sc.point(o["vertex"])
        arms = min(np.hypot(*(self.sc.point(o["from"]) - V)), np.hypot(*(self.sc.point(o["to"]) - V))) / self.k
        return max(0.0, min(r_fit, 0.5 * arms))

    def _angle_label(self, o, V, start, sweep, r_out, label):
        """Keep the label close to its arc: try many directions inside the angle, and only
        move outward when nothing near the arc is free."""
        gap_pt = self.st["angle"]["label_gap_pt"]
        cands = []
        if self.st["angle"].get("labels_inside"):
            # inside the arc: as far out as the arc allows, near the angle's middle
            r_in = r_out * self.k
            for f in np.linspace(0.3, 0.7, 9):
                dvec = _dir(start + f * sweep)
                for j in range(8):
                    cands.append((lambda hw, hh, dvec=dvec, j=j: V + dvec * (r_in - gap_pt * self.k - j * self.k
                                                                             - self._support(dvec, hw, hh)),
                                  abs(f - 0.5) * 6 + j * 0.8))
            self._choose(cands, label, f"angle at {o['vertex']}", self.st["angle"]["label_clearance_pt"],
                         self.label_color(self.lrole(o, o.get("role", "given"))), owner=o.get("id"))
            return
        for f in np.linspace(0.1, 0.9, 17):
            dvec = _dir(start + f * sweep)
            for j in range(int(7 * self.font / 2)):
                dist = (r_out + gap_pt + 2 * j) * self.k
                cands.append((lambda hw, hh, dvec=dvec, dist=dist: V + dvec * (dist + self._support(dvec, hw, hh)),
                              abs(f - 0.5) * 8 + j * 1.5))
        if sweep < self.st["angle"]["narrow_label_outside_deg"]:
            # last resort only: if nothing inside the angle is free, the label may sit just outside
            # the arc, beside one of its ends (the arc radius is normally chosen so it fits inside)
            for i, off in enumerate((25, 40, 60)):        # degrees beyond either end of the arc
                for direction in (start - off, start + sweep + off):
                    dvec = _dir(direction)
                    for j in range(6):
                        dist = (r_out * 0.8 + gap_pt + 2 * j) * self.k
                        cands.append((lambda hw, hh, dvec=dvec, dist=dist:
                                      V + dvec * (dist + self._support(dvec, hw, hh)), 40 + i * 2 + j * 1.5))
        self._choose(cands, label, f"angle at {o['vertex']}", self.st["angle"]["label_clearance_pt"],
                     self.label_color(self.lrole(o, o.get("role", "given"))), owner=o.get("id"))

    def _arc_label(self, o, ctr, r, t1, sweep):
        gap_pt = self.st["labels"]["segment_gap_pt"]
        cands = []
        for f in (0.5, 0.4, 0.6, 0.3, 0.7):
            dvec = _dir(t1 + f * sweep)
            for j in range(6):
                dist = r + (gap_pt + 2 * j) * self.k
                cands.append((lambda hw, hh, dvec=dvec, dist=dist: ctr + dvec * (dist + self._support(dvec, hw, hh)),
                              abs(f - 0.5) * 12 + j * 0.5))
        self._choose(cands, o["label"], "arc", gap_pt, self.label_color(self.lrole(o, o.get("role", "highlight"))),
                     owner=o.get("id"))

    # ------------------------------------------------------------ points
    def _incident(self, pid):
        """Directions used around a point, the colours of elements meeting there, outward normal."""
        sc = self.sc
        P = sc.points[pid]
        occ, colors, outward = [], set(), None
        tol = 1e-6 * (1 + float(np.hypot(*P)))
        segs = []
        for lid, L in sc.lines.items():
            if sc.visible(lid):
                segs.append((L["kind"], *L.get("draw", (L["p"], L["q"])), sc.objects[lid].get("role", "given")))
        for pgid, poly in sc.polygons.items():
            if sc.visible(pgid):
                closed = poly + [poly[0]]
                segs += [("segment", a, b, sc.objects[pgid].get("role", "given")) for a, b in zip(closed, closed[1:])]
        for kind, p, q, role in segs:
            length = float(np.hypot(*(q - p)))
            dd = (q - p) / length
            if abs(cross(dd, P - p)) > tol:
                continue
            t = float(np.dot(P - p, dd))
            seglike = kind in ("segment", "vector")
            if (seglike and not -tol <= t <= length + tol) or (kind == "ray" and t < -tol):
                continue
            colors.add(self.st["roles"][role]["color"])
            if not seglike or t > tol:
                occ.append(-dd)
            if not seglike or t < length - tol:
                occ.append(dd)
        for gid, paths in getattr(self, "graph_paths", {}).items():
            if not sc.visible(gid):
                continue
            f = sc.graphs[gid]["f"]
            y = f(P[0])
            if np.isfinite(y) and abs(y - P[1]) < 1e-6 * (1 + abs(y)):
                from geometry import derivative
                m = derivative(f, P[0])
                if np.isfinite(m):
                    d = unit(np.array([1.0, m]))
                    occ += [d, -d]
                colors.add(self.st["roles"][sc.objects[gid].get("role", "given")]["color"])
        for cid, (ctr, r) in sc.circles.items():
            v = P - ctr
            dv = float(np.hypot(*v))
            if dv > 1e-9 and abs(dv - r) < 1e-6 * max(1.0, r):
                occ += [rot90(v / dv), -rot90(v / dv)]
                outward = v / dv
                if sc.visible(cid):
                    colors.add(self.st["roles"][sc.objects[cid].get("role", "given")]["color"])
        for pgid, obj in sc.objects.items():
            if obj.get("type") == "polygon" and pid in obj["vertices"] and outward is None:
                cen = np.mean(sc.polygons[pgid], axis=0)
                if np.hypot(*(P - cen)) > 1e-9:
                    outward = unit(P - cen)
        for o in sc.decor:
            if o["type"] == "angle" and o["vertex"] == pid:
                b = unit(sc.point(o["from"]) - P) + unit(sc.point(o["to"]) - P)
                if np.hypot(*b) > 1e-9:
                    occ.append(unit(b))
        return occ, colors, outward

    def _point_label(self, pid, label, color=None):
        if self._pin(pid) is not None:
            return self._choose([], label, f"point {pid}", 0, color, owner=pid)
        P = self.sc.points[pid]
        obj = self.sc.objects[pid]
        occ, _, outward = self._incident(pid)
        # a point on a closed outline (a polygon's or a solid's vertex, a point on a side or a circle): its label
        # outside, in the middle of the free gap there (at a corner: on the exterior bisector)
        shapes = self._outlines_at(P)
        free = self._free_dir(P, shapes) if shapes else None
        if shapes and free is None:          # no way out of all of them: outside the shape in focus
            shapes = self._in_focus(shapes)
            free = self._free_dir(P, shapes) if shapes else None
        pull = 20
        if free is not None:
            outward, pull = free, 45
        else:                    # no way out (a point inside the figure, on a shared inner side): as before
            shapes = []
        gap_pt = self.st["labels"]["point_gap_pt"]
        base = (self.st["point"]["diameter_pt"] / 2 + gap_pt) * self.k
        dirs = [_dir(obj["label_dir_deg"])] if "label_dir_deg" in obj else [_dir(10 * i) for i in range(36)]
        ohw, ohh = self._measure(tex(label if isinstance(label, str) else "".join(p[0] for p in label), self.st))

        def crowded(c):    # right next to another label (e.g. an axis number), it would read as one label
            for b, bw, bh in self.boxes:
                dx, dy = abs(c[0] - b[0]) - bw - ohw, abs(c[1] - b[1]) - bh - ohh
                if dy < 0 and dx < 1.2 * self.font * self.k:      # on the same line: "H_min −1" reads as a formula
                    return True
                if max(dx, dy) < 0.5 * self.font * self.k:
                    return True
            return False
        cands = []
        for d in dirs:
            ang = min((math.degrees(math.acos(max(-1.0, min(1.0, float(np.dot(d, o)))))) for o in occ),
                      default=90.0)
            bonus = ang + (pull * float(np.dot(d, outward)) if outward is not None else 0)
            bonus += 1e-3 * float(np.dot(d, [0.7071, 0.7071]))
            for j, extra in enumerate((0, 5, 10)):
                centre = P + d * self._box_offset(d, ohw, ohh, base + extra * self.k)
                cands.append((lambda hw, hh, d=d, e=extra * self.k: P + d * self._box_offset(d, hw, hh, base + e),
                              -bonus * 0.3 + j * 8 + (60 if crowded(centre) else 0)))
        row = getattr(self, "row_of", {}).get(("point", pid))
        if row is not None:             # on a horizontal base / top: on the row's baseline, preferred when free;
            yc = self._row_y(row, label)    # at a corner shifted outward (by the exterior bisector), else centred
            o = outward if outward is not None else np.array([0.0, row["side"]])
            target = float(np.clip(o[0] / max(abs(o[1]), 0.35), -1.2, 1.2)) if abs(o[0]) > 0.2 else 0.0
            for t in np.linspace(-1.6, 1.6, 17):
                crowd = 200 if crowded(np.array([P[0] + t * ohw, yc])) else 0     # (not next to "y" or a number)
                cands.append((lambda hw, hh, t=t: np.array([P[0] + t * hw, yc]), -120 + 10 * abs(t - target) + crowd))
        self._choose(cands, label, f"point {pid}", gap_pt, color, owner=pid, avoid=shapes, edge=False)

    def _wants_dot(self, pid):
        """Dots mark points that matter as points. A polygon vertex that is only a corner of its
        own polygon gets none; it gets one if it lies on another line, circle or graph, if the
        figure has coordinate axes, or if the point itself is sought (highlight role)."""
        obj = self.sc.objects[pid]
        if "marker" in obj:
            return obj["marker"] is not False
        P = self.sc.points[pid]
        for lid, L in self.sc.lines.items():     # a vector's start has its tick instead of a dot
            if L["kind"] == "vector" and self.sc.visible(lid) and np.hypot(*(L["p"] - P)) < 1e-9:
                return False
        for cid, o in self.sc.objects.items():   # a circle's centre always gets a dot
            if o.get("type") in ("circle", "incircle", "circumcircle") and self.sc.visible(cid) and cid in self.sc.circles:
                if np.hypot(*(self.sc.circles[cid][0] - P)) < 1e-9 * (1 + float(np.hypot(*P))):
                    return True
        corners = [pg for pgid, pg in self.sc.objects.items()
                   if pg.get("type") == "polygon" and self.sc.visible(pgid) and pid in pg["vertices"]]
        if not corners or self.sc.axes is not None or obj.get("role", "given").startswith("highlight"):
            return True
        return self._on_other_element(pid)

    def _on_other_element(self, pid):
        sc = self.sc
        P = sc.points[pid]
        tol = 1e-6 * (1 + float(np.hypot(*P)))
        for lid, L in sc.lines.items():
            if not sc.visible(lid):
                continue
            a, b = L.get("draw", (L["p"], L["q"]))
            d = b - a
            if abs(cross(unit(d), P - a)) > tol:
                continue
            t = float(np.dot(P - a, d) / np.dot(d, d))
            if L["kind"] in ("segment", "vector"):
                if 1e-9 < t < 1 - 1e-9:          # passes through it (an end at the vertex does not count)
                    return True
            elif L["kind"] == "ray":
                if t > 1e-9:
                    return True
            elif L["kind"] != "tangent_line" or abs(t) > 1e-9:
                return True
        for pgid, pg in sc.objects.items():      # inside a side of another polygon
            if pg.get("type") != "polygon" or not sc.visible(pgid) or pid in pg["vertices"]:
                continue
            poly = sc.polygons[pgid]
            for a, b in zip(poly, poly[1:] + poly[:1]):
                d = b - a
                t = float(np.dot(P - a, d) / np.dot(d, d))
                if abs(cross(unit(d), P - a)) < tol and 1e-9 < t < 1 - 1e-9:
                    return True
        for cid, (c, rr) in sc.circles.items():
            if abs(np.hypot(*(P - c)) - rr) > tol * max(1.0, rr):
                continue
            if sc.visible(cid):                  # a full circle through the vertex (cyclic polygon)
                return True
            for o in sc.decor:                   # an arc counts only if it passes through, not if it ends there
                if o["type"] == "arc" and o["circle"] == cid:
                    a0 = angle_of(sc.point(o["from"]) - c)
                    sweep = (angle_of(sc.point(o["to"]) - c) - a0) % 360
                    s = (angle_of(P - c) - a0) % 360
                    if 1e-6 < s < sweep - 1e-6:
                        return True
        for gid, g in sc.graphs.items():
            if sc.visible(gid):
                y = g["f"](P[0])
                if np.isfinite(y) and abs(y - P[1]) < tol * (1 + abs(y)):
                    return True
        return False

    def draw_points(self):
        st = self.st
        black = st["roles"]["given"]["color"]
        for pid, P in self.sc.points.items():
            self._own(pid)
            obj = self.sc.objects[pid]
            if not obj.get("show", True):
                continue
            if self._wants_dot(pid):
                # endpoints of a highlighted segment/arc take its colour; otherwise rule 52:
                # the colour of the elements meeting here, black if mixed
                _, colors, _ = self._incident(pid)
                color = self._point_highlight(pid) or self._highlight_endpoint_color(pid) \
                    or (colors.pop() if len(colors) == 1 else black)
                if obj.get("marker") == "open":   # hollow dot: an excluded endpoint or a hole
                    self.ax.plot(P[0], P[1], "o", markersize=st["point"]["diameter_pt"] + 1,
                                 markerfacecolor=st["canvas"]["background"], markeredgecolor=color,
                                 markeredgewidth=st["lines"]["thin_pt"], zorder=6.5)
                else:
                    self.ax.plot(P[0], P[1], "o", markersize=st["point"]["diameter_pt"], color=color,
                                 markeredgewidth=0, zorder=6)
                self.obstacles.append(("point", P, st["point"]["diameter_pt"] / 2 * self.k))
            self._hit(pid, "point", P)
            label = obj.get("label", pid)
            if label is not None:
                pobj = self.sc.objects.get(pid, {})
                pcol = (self.label_color(self.LABEL_ROLES[pobj["label_color"]]) if pobj.get("label_color") in self.LABEL_ROLES
                        else self._point_highlight(pid))
                self.queue.append((0, self._point_label, (pid, label, pcol)))

    # ------------------------------------------------------------ main
    def render(self, out_base, formats=("svg", "png")):
        st = self.st
        self.family = setup_fonts(st)
        plt.rcParams.update({
            "mathtext.fontset": "custom",
            "mathtext.rm": self.family,
            "mathtext.it": f"{self.family}:italic",
            "mathtext.bf": f"{self.family}:bold",
            # the symbol font: Bonum Math, as its private copy with the large signs when there is one
            "mathtext.sf": (BIG_FAMILY if BIG and st["labels"].get("paren_family") == "TeX Gyre Bonum Math"
                            else st["labels"].get("paren_family") or self.family),
            "mathtext.tt": self.family,
            "mathtext.cal": st["font"].get("greek_family") or self.family,     # Greek upright (Matekos Doksi)
            "font.family": self.family,
            "lines.scale_dashes": False,
            "svg.fonttype": "path",
        })
        add_angle_chords(self.sc)
        self._apply_y_scale()
        self._layout()
        fig = plt.figure(figsize=(self.W, self.H))
        fig.patch.set_facecolor(st["canvas"]["background"])
        fig.patch.set_alpha(1.0)
        self.ax = fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(self.box[0], self.box[1])
        self.ax.set_ylim(self.box[2], self.box[3])
        self.ax.axis("off")
        for step in (self.draw_fills, self.draw_venns, self.draw_axes, self.draw_circles, self.draw_polygons,
                     self.draw_graphs, self.draw_intervals, self.draw_lines, self.draw_decor, self.draw_paths,
                     self.join_corners, self.draw_points):
            step()
            self._own(None)                         # what a step draws after its elements belongs to none
        self._apply_order()
        for key, p in self.pinned.items():          # hand-placed labels first: the automatic ones avoid them
            if isinstance(p, (list, tuple)) and len(p) >= 4:
                box = (np.array([float(p[0]), float(p[1]) * self.ysc]), float(p[2]) * self.k, float(p[3]) * self.k)
                self.reserved[str(key)] = box
                self.boxes.append(box)
        for t in self.texts:
            self.queue.append((7, self._text_label, (t,)))
        self._plan_rows()                           # labels along a horizontal base / top: one baseline
        for _, fn, args in sorted(self.queue, key=lambda q: q[0]):
            fn(*args)
        unused = [id(b) for b in self.reserved.values()]      # a hand-placed label that is not drawn any more
        self.boxes = [b for b in self.boxes if id(b) not in unused]
        self._fit_labels(fig)
        for fmt in formats:
            clear = bool(st["canvas"].get("transparent"))       # the user's choice: white or transparent
            fig.savefig(f"{out_base}.{fmt}", dpi=st["canvas"]["dpi"],
                        facecolor="none" if clear else st["canvas"]["background"], transparent=clear)
        plt.close(fig)
        if self.family not in st["font"]["families"][:1]:
            self.warnings.append(f"font '{st['font']['families'][0]}' not installed, used '{self.family}'")
        return self.warnings


LAST_FILLED = set()      # ids of the shapes the last drawing filled (the editor reads a grey drawing's fills)
LAST_DRAWN = {"marks": [], "domain_ends": []}   # what the last drawing put on the axes (for the editor)


def render(sc, style, out_base, formats=("svg", "png"), scale=1.0):
    """Draws the scene to <out_base>.<format>; with an SVG also <out_base>.hits.json, the editor's map of
    what is where in it (Renderer.hit_map)."""
    global LAST_FILLED
    R = Renderer(sc, style, scale)
    out = R.render(out_base, formats)
    if "svg" in formats:
        import json
        with open(f"{out_base}.hits.json", "w", encoding="utf-8") as f:
            json.dump(R.hit_map(), f, ensure_ascii=False)
    LAST_FILLED = set(getattr(R, "filled", set()))
    LAST_DRAWN.update(marks=list(R.marks_drawn), domain_ends=list(R.domain_ends_drawn))
    return out
