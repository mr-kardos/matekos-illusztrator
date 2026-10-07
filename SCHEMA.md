# Spec format (2D geometry, coordinate geometry, vectors, function graphs, graph theory, set theory)

A spec is one JSON object. This document doubles as the reference the LLM will
receive later, when it writes specs from task text.

```json
{
  "task": "original task text",
  "solution": "worked solution with the final answers (write this first)",
  "color_plan": "which unknowns get which highlight colour, by solution step",
  "variables": { "b": 320 },
  "objects": [ ... ],
  "constraints": [ ... ],
  "checks": [ ... ],
  "remarks": "optional: only when a given teacher's solution contains a mistake"
}
```

Write `solution` before anything else: solve the task completely, then build
the figure from it. `checks` repeats the answers of the solution; the validator
measures them in the finished geometry, so the solution and the drawing confirm
each other. A spec without checks is rejected.

## Objects

Objects are listed in dependency order and computed exactly from earlier ones.
Any numeric field may be a variable name instead of a number.

| type | fields | notes |
|---|---|---|
| `point` | `at: [x, y]` | free point |
| `point_on_circle` | `circle`, `angle_deg` | angle measured counter-clockwise from the positive x-axis |
| `antipode` | `circle`, `of` | the other end of the diameter through `of` |
| `midpoint` | `of: [A, B]` | |
| `foot` | `of`, `line` | perpendicular projection of a point onto a line |
| `point_on_line` | `line`, `t` | distance `t` along the line from its first point |
| `tangent_point` | `circle`, `from`, `side` | touching point of a tangent from an external point; `side` is `left`/`right` as seen from the point looking at the centre |
| `intersection` | `of: [id, id]`, `which`, `not`, `x_range` | any two of line, circle, graph; `which` counts from 0 (along the line, or by increasing x for graphs); `not: "A"` picks the intersection other than A; `x_range` limits the search on graphs |
| `circle` | `center`, `radius` or `through` | |
| `polygon` | `vertices: [A, B, C, ...]` | closed shape, filled (e.g. an inscribed triangle); `label` puts an area name such as `T_1` inside it; `label_role` colours that name without colouring the outline (use it when the area is sought) |
| `segment` | `from`, `to` | chords, radii, sides |
| `line` | `through: [A, B]` | drawn across the whole picture |
| `ray` | `from`, `through` | |
| `tangent_line` | `circle`, `at` | tangent at a point of the circle |
| `perpendicular` / `parallel` | `through`, `to` (line id or `[A, B]`) | line through a point, perpendicular / parallel to a line |
| `reflect` | `of`, `across` (line id) | mirror image of a point, e.g. in a symmetry axis |
| `reflect_point` | `of`, `center` | point reflection (central symmetry) |
| `rotate` | `of`, `center`, `angle_deg` | rotation, counter-clockwise for positive angles |
| `translate` | `of`, `by` | translation by a vector id, a point pair `[A, B]` or numbers `[dx, dy]` |
| `dilate` | `of`, `center`, `factor` | central enlargement (negative factor allowed) |
| `centroid` / `incenter` / `circumcenter` / `orthocenter` | `of: [A, B, C]` | special points of a triangle |
| `center` | `of` (circle id) | centre of a constructed circle |
| `incircle` / `circumcircle` | `of: [A, B, C]` | inscribed / circumscribed circle of a triangle |
| `angle_bisector` | `vertex`, `from`, `to` | internal bisector of an angle, as a line |
| `vector` | `from`, `to` | arrow with a filled head; name it with an underline: `"\\underline{a}"` |
| `graph` | `expr`, optional `domain: [a, b]` | function graph, `expr` in x, e.g. `"x**2 - 4*x + 3"` |
| `point_on_graph` | `graph`, `x` | the point (x; f(x)) |
| `tangent_to_graph` | `graph`, `x` | tangent line of the graph at x |
| `region` | `between: [id, id]`, `from_x`, `to_x` | filled area between two graphs or a graph and a line (`"xaxis"`), e.g. an integral; `label` puts `T` inside |
| `region` | `boundary: {start, path}` | filled area bounded by straight pieces and circular arcs: `{"start": "E", "path": [{"line_to": "B"}, {"line_to": "P"}, {"arc_to": "E", "circle": "k", "direction": "cw"}]}`; arc ends must lie on the circle |
| `venn` | `sets`, `universe`, `regions`, `shade`, `content` | Venn diagram for set theory; see "Set theory" |
| `axes` | `tick`, `labels`, `window`, `y_scale` | coordinate axes; see "Coordinate geometry", "Function graphs" and "Parameter families" |
| `angle` | `vertex`, `from`, `to` | decoration: angle mark (always the non-reflex angle) |
| `arc` | `circle`, `from`, `to` | decoration: arc from `from` to `to`, counter-clockwise |

Presentation fields (any object where they make sense):

- `role` (the only visual choice a spec makes; colours and widths come from `style.json`):
  - `given` (default): black, primary weight. Circles, polygon sides, chords, tangents.
  - `internal`: black, thinner. Radii, heights, diagonals, midpoint lines (guide rule 12-13).
  - `auxiliary`: black, thinner, dashed.
  - `highlight`: red, primary weight. The default for whatever is being calculated or emphasised.
  - `highlight_green`, `highlight_blue`: only when the user explicitly asks for them.
  - `hint`: a derived fact shown to help solving (currently black, primary weight;
    recolour all hints at once in `style.json`).
- `label`: TeX-style text, e.g. `"A_1"`, `"\\alpha"`, `"x"`. Never `"?"` (a spec using it fails).
  A label in several colours is a list of `[text, role]` pieces, e.g. when a sought point
  coincides with a given one: `[["H_{\\mathrm{max}}", "highlight"], ["=Q(6;0)", null]]`
  (and the other point gets `"label": null`). For angles,
  `"value"` prints the measured angle. Points are labelled with their id by
  default; `"label": null` hides the label.
- `show: false` builds the object but does not draw it (construction helpers).
- `fill`: polygons are filled by default. Circles use `"auto"`: filled only if
  no polygon lies inside them or overlaps them (guide rule 27, extended to
  overlapping shapes). `true`/`false` overrides.
- Points: a dot is drawn by default, except at polygon corners: a vertex gets a dot
  only if another line, circle, arc or graph passes through it (e.g. an inscribed
  square's vertex on the outer side, a cyclic polygon's vertex on its circle; a line or
  arc that merely ends at the vertex does not count), if the figure has
  coordinate axes, or if the point itself is sought. Endpoints of a highlighted
  segment or arc take the highlight colour; other dots are coloured like the elements
  meeting there (black if mixed). `"marker": true/false` overrides.
- Labels are black, except the label of a highlighted segment, angle or arc,
  which takes its highlight colour. Decimal points are converted to decimal commas
  (`"4.5"` renders as 4,5).
- Segments: `ticks: 1|2|3` (equal-length marks), `divisions: n` (a tick across the
  segment at each of its n − 1 division points), `label_side: left|right`,
  `"dashed": true` (dashed in the role's colour), `"thin": true` (internal line weight).
- Angles: `arcs: 1|2|3` (equal-angle marks), `mark: auto|arc|right`
  (`auto` draws the right-angle symbol, an arc with a dot, for exact right angles).
  For inscribed and central angles the chord between the two points where the
  arms meet the circle is drawn automatically if it is not already in the spec
  and the angle is not an interior angle of a drawn polygon (that would add a diagonal)
  (`"chord": false` turns this off, `"chord_role"` sets its role).
- Points: `label_dir_deg` forces the label direction; `"marker": "open"` draws a hollow dot
  (a single missing point of a graph, e.g. a removable gap; never for interval ends).
- Angles: `"arrow": true` adds an arrowhead at the `to` end of the arc (direction of a rotation).

## Coordinate geometry

Give points their real coordinates. Add `{ "type": "axes", "tick": 1 }` only
when the axes matter for the task (always for function graphs and for vectors given
by coordinates): a point or side lies on an axis, a line's
intersection with an axis is needed, a region is bounded by the axes, and so on.
Otherwise leave the axes out; the coordinate labels carry the information.
The axes always include the origin, reach a little beyond the figure and get
arrowheads at the positive ends and the names x and y (guide rules 58-61).
Small, subtle ticks mark every `tick` units (choose it so they are not crammed:
1 up to about 25 units, 2 or 5 beyond).

Axis numbers follow the important points, and nothing else gets a number:
- a point whose label shows its coordinates (`"P(-4;10)"`) needs no numbers on the axes;
- an important point that is only named (`"M"`, `"x_1"`, `"A"`) gets its coordinates
  marked on the axes: list them per axis, e.g. `"labels": {"x": [1, 3], "y": [-1]}`;
  such a number takes the point's highlight colour automatically, and its position is
  marked with a longer tick;
- leave out a number that is obvious from its marked neighbours (2 between 1 and 3);
- no dashed projection lines from points to the axes.
Without points of that kind the axes carry no numbers at all.
Word problems turned into coordinates (an island at the origin, a ship's route): the
points the model introduces get their coordinates in their labels: the origin S(0;0), the
given places H(16;0), T(0;-24), and the point the solution computes, F(20;-4). The axes
then carry no numbers.

Conventions: O is the origin, so the circle's centre is K. Label given points
with their coordinates, `"E(-7;5)"` (Hungarian semicolon, no space; the minus
sign is handled automatically). Sought points get only their letter and
a highlight `role` on the point itself, which colours its dot and its letter.
Unnamed lines get lowercase letters: tangent e, symmetry axis t, other lines f, g.

## Triangles, polygons and transformations

Build triangles from their given data with points and constraints (lengths, angles),
then use the special constructions: `foot` for altitudes (with a right-angle hint),
`midpoint` for medians, `angle_bisector` + `intersection` for bisectors, `incircle` /
`circumcircle` with `center` for the circles. Conventions: circumcentre O, incentre K,
centroid S, orthocentre M, foot of an altitude T (or T_a, T_b, T_c). Altitudes m_a, m_b,
m_c; medians s_a, s_b, s_c; inradius r, circumradius R.

Transformations: build the image point by point (`rotate`, `translate`, `dilate`,
`reflect`, `reflect_point`); name images with a prime: A', B', C'. Draw the original
in `given`, the image in a highlight role if it is sought, and show the defining
element (centre, axis, vector, angle with `"arrow": true`) as a hint.

## Vectors

`vector` draws an arrow from `from` to `to`; its endpoints are usually hidden points
(`"show": false`). Its start is marked automatically with a short perpendicular tick in
the vector's colour (no dot). Name vectors given by a letter with underlines:
`"\\underline{a}"`, `"\\underline{a}+\\underline{b}"`, `"2\\underline{a}"`. A vector named by
its start and end points gets an arrow over the two letters: `"\\overrightarrow{PH}"`.
Always label vectors. Given vectors are black like all given data; only the sought vectors are
coloured (e.g. a+b red, a−b green). In a coordinate system, mark the points where the vectors'
arrows end and write their coordinates in the labels. Show sums with the parallelogram or the
head-to-tail rule, the helper sides `auxiliary`.

## Function graphs

Use axes with a `window: [xmin, xmax, ymin, ymax]` that shows everything the task needs
with a little margin; the figure is drawn at true scale, so a very tall window gives a
narrow figure. Graphs are clipped to the window and split automatically at poles and
gaps of the domain. Name graphs with their function letter (`"label": "f"`).
Formulas use x, numbers, + − * / and ** (or ^), the functions sin, cos, tan, asin, acos,
atan, sqrt, abs, exp, ln, lg (base 10), log2, floor, ceil, sign, the constants pi and e,
and spec variables (for parameters the task asks to determine).
The built-in lines `"xaxis"` and `"yaxis"` can be used in `intersection` (zeros,
y-intercept) and `region`. Interval ends are shown
never with dots: where a graph ends because of its `domain`, the program draws a
dashed vertical line across the whole window, as far as the y axis reaches (none at
x = 0, which is the y axis itself), and writes the end's x value on the x axis,
automatically.

Graph colours follow the colour rules below: given graphs are black, told apart by their names
(f, g); a graph is coloured only if the graph itself is what is sought (e.g. the parameter
of a family: blue, green, red, the last one red). Pieces of one piecewise function share one colour. Zeros are
labelled with their values, `"x_1=-4"`, `"x_2=4"` (and those values are then not repeated as
axis numbers); asymptotes are `auxiliary` lines. In function figures every vertical or horizontal
helper line (asymptotes, domain boundaries, lines to the axes) is drawn dashed and thin automatically;
only a highlighted one (a sought distance) stays solid.
Axis numbers follow the rule in "Coordinate geometry" (coordinates in the label, or
marked on the axes, never both, never other numbers).

## Trigonometric functions and axis numbers

- When a graph uses sin, cos, tan or cot, the x axis is in units of π automatically: a tick every π/2
  and the numbers as fractions of π (π/2, π, 3π/2...); without `"labels"` every multiple of π/2 in the
  window is numbered. Choose the window in multiples of π/2 (e.g. `[-0.5, 6.8, -1.6, 1.6]` for 0..2π),
  and give special numbers as formulas: `"labels": {"x": ["pi/6", "5*pi/6"]}`.
- In function figures the axes' numbers and ticks are always black, also where they mark a
  highlighted point's coordinate (the program draws them so).

## Number line and intervals

- In the Függvények tab a task is illustrated with a function graph; intervals are added over the graph
  only when the teacher asks for graph and intervals together. A number line alone belongs to the
  Számegyenes tab: if the teacher asks for one in the Függvények tab, return {"wrong_field": "numberline"}.
- An interval: `{"id": "I1", "type": "interval", "ends": [-2, 4], "closed": [true, false], "level": 1,
  "role": "highlight"}`. Ends are numbers, or `"-inf"` / `"inf"`. `closed`: true when the end belongs
  to the interval (a filled dot), false when it does not (a hollow circle). An infinite end gets no dot
  and runs to the edge of the picture (its `closed` value is false).
- Each interval on its own level, 1, 2, 3… from the bottom up, in the order of the solution; the final
  solution on top. One interval is red; with several, the final solution is red, the one before it
  green, the one before that blue (the colour rules count backwards from the result).
- Single numbers (a solution set like {−2; 2}, or excluded points): `{"id": "P", "type":
  "number_points", "values": [-2, 2], "level": 1, "role": "highlight"}`, dots only, on their own row like
  an interval; `"closed": [true, false]` per value gives a hollow circle for an excluded number.
- Every row has a label, in line with it (the program puts it to the right, the left or in a gap of the
  row): the condition or what the row represents, e.g. `"x>0"`, `"|x-1|≤3"`, `"D"`; give it to one
  interval or number_points of the row. The final solution's row is labelled `"M"`.
- The ends' numbers on the axis and the thin dashed lines from the axis up to the ends are drawn
  automatically: do not add axis labels or points for them.
- A number line's window: `"window": [xmin, xmax, 0, 0]`, all finite ends inside with a margin of about
  one tick; `"tick": 1` unless the numbers are large.
- Check every interval: `{"type": "interval", "interval": "I1", "ends": [-2, 4]}`, and single numbers:
  `{"type": "number_points", "of_points": "P", "values": [-2, 2]}`.

## Number line tab

In the Számegyenes tab every figure is a number line: an `axes` object with `"numberline": true` and
the intervals, nothing else (no function graphs, no y axis), whatever the task's wording. A task that
is solved graphically elsewhere is still shown here by its solution set (and its steps) on the number
line. The program rejects a spec without a number line or with a function graph.

## Functions of one variable only

Draw functions of one variable in the plane (y = f(x)) only. Never draw a surface, a function of two
variables or a 3D graph, not even imitated with an oblique drawing. If a task involves one, draw only
what belongs in the plane (a function of one variable, a section) and say in the solution that the
function of two variables is not drawn.

## Parameter families

A function with a parameter (f(x) = −3x³ + (p − 3)x² + p²x − 6) is shown by its graphs for
two or three representative parameter values, each written out as its own `graph` and
labelled with its value (`"label": "p = 3"`). Choose values that show the typical shapes
and anything special the formula reveals (a double root, a common point). Mark what is
common to every member as a hint (here the point (0;−6), since f(0) = −6 for every p).
If nothing is sought, all graphs stay black and are told apart by their labels.

When the y values span much more than the x values, use `"y_scale"` in the axes (e.g.
0.2: one y unit is drawn a fifth as long as one x unit) and per-axis ticks
(`"tick": {"x": 1, "y": 5}`). Only for function graphs: `y_scale` would distort circles
and angles, so the program refuses it when the figure has any.

## Graph theory

Vertices are points, edges are segments. Place the vertices for a clear drawing: on a
hidden circle for complete or symmetric graphs (`point_on_circle`, evenly spaced angles,
the circle `"show": false`), in rows or groups when the task has groups (boys and girls,
two teams). Name vertices with the initials of the people or with the task's letters;
a vertex's degree is shown when the solution uses it, always in brackets: after the
name, `"B\\:(5)"`, or alone if the vertex has no name, `"(3)"`.
Edges that are known not to exist or are not chosen (a game not played, an uncoloured
edge of a complete graph) are `"dashed": true`, in the colour of their role. Very dense
graphs use `"thin": true` edges. Colour the sought edges or vertices as usual; when the
answer is that an edge does not exist, draw it dashed and highlighted.
Checks: `degree` (`point`, `value`) and `edge_count` (`value`, optional `role`,
`include_dashed`) count the drawn solid segments.

## Set theory

A Venn diagram is one object:
`{"id": "V", "type": "venn", "sets": ["A", "B"], "universe": "H", "regions": {...}, "shade": "A∩B"}`.
- `sets`: one to three single letters, in the task's names (A for angol, N for német, ...).
- `universe`: the universal set's letter (usually H); `null` if the task gives none (no rectangle).
- `regions`: what each region shows. A region is named by the sets it lies in: with sets
  A, B, C, `"AB"` is inside A and B but outside C, `"ABC"` the middle, `""` the part of the
  universe outside every set. The value is a number (`"14"`), a list of elements
  (`"1; 3; 5"`, `"∅"`), or `{"text": "x", "value": 3, "role": "highlight"}` for a sought
  value (a letter, never "?"), with its true value for the checks. Leave a region out to
  show nothing in it.
- `content`: `"counts"` (default: regions show numbers of elements) or `"elements"`
  (regions list the elements; the checks then count them).
- `shade`: the set asked for, as an expression with ∪ ∩ \ and ' (complement) and
  parentheses, e.g. `"A∩B"`, `"A\\B"`, `"(A∪B)'"`, `"A∩(B∪C)"`; the universe's letter is the
  whole universe. It gets the one fill colour, so shade at most one set; when two sets are
  asked, colour their region contents instead (red, green) and shade nothing.
- Counting tasks: derive every region's count in the solution, show them (they are the
  hints), and mark the sought one. Check with `set_count` (`venn`, `expr`, `value`): every
  number the task gives (|A| = 20, |A∩B| = 6, |H| = 32) and every answer.

## Constraints

Constraints encode the task's givens. They are enforced by the solver (when
variables exist) and always verified before rendering.

| type | fields |
|---|---|
| `angle` | `vertex`, `from`, `to`, `deg` |
| `length` | `of: [A, B]`, `value` |
| `equal_length` | `of: [[A, B], [C, D]]` |
| `perpendicular` / `parallel` | `lines: [ref, ref]`, where a ref is a line id or `[A, B]` |
| `on_circle` | `point`, `circle` |
| `tangent` | `line`, `circle` |
| `collinear` | `points: [A, B, C]` |
| `area` | `of: [polygon or region ids]`, `value` (sum of their areas) |
| `horizontal` / `vertical` | `points: [A, B]` (guide rule 67: level bases, upright heights) |
| `coords` | `point`, `value: [x, y]` (checks only: coordinates of a sought point) |
| `function_value` | `graph`, `x`, `value` |
| `slope` | `line`, `value` (e.g. a tangent's slope) |
| `degree` | `point`, `value` (checks: number of solid segments at a vertex) |
| `edge_count` | `value`, optional `role`, `include_dashed` (checks: number of solid segments) |
| `set_count` | `venn`, `expr`, `value` (sum of the region counts where the set expression holds) |

## Checks

Same types as constraints, listed under `checks`. They are never enforced,
only measured, with a relative tolerance of 0.2 % (per check: `rel_tol`), so
answers rounded to 4 significant digits pass.

## Solving rules

- Variables hold the initial sketch values. When a spec has more variables than
  constraints, the solver picks the exact solution closest to the sketch, so
  the author controls the layout.
- A spec is rendered only if every constraint holds within tolerance
  (0.001 degrees, 1e-6 relative length, set in `style.json` under `checks`).
- Visual warnings (points too close, tiny angles, overlapping labels) do not
  block rendering, but they are reported so a later AI step can fix the layout.

## Filling the shape the solution works in

When the solution works in one triangle (or other shape) of a larger figure, e.g. the triangle
BCD of a trapezoid ABCD, the law of cosines in a triangle cut off by a diagonal, a right triangle
inside a circle: add that shape as its own `polygon` with the fill (it may share its sides with
segments already drawn), and leave the larger figure unfilled (`"fill": false`). In black-and-white
figures this inner shape is exactly the one that stays filled.

## Colours

1. Black is the default. Everything given stays black: the figure, the data, given vectors,
   given graphs, given circles, the hints.
2. Only what is sought is coloured, and exactly that element: a sought radius is the red
   radius segment (the circle itself stays black), a sought segment, angle, point, vector or
   path is that element in red, a sought area is its fill with its name.
3. The colours count backwards from the result: the final result (the last thing asked, or
   the end of the solution) is always red. One coloured element: red. Two: the earlier step
   green (`highlight_green`), the final one red. Three: the first step blue (`highlight_blue`),
   the second green, the final red. Quantities asked side by side count in the order the task
   asks them (the last asked is red). Things found in the same step share a colour, and the
   parts of one sought object (the four vertices of a sought trapezoid) share one colour. A key
   intermediate result the solution computes on the way counts as a step; otherwise it stays
   black. Record the plan in `"color_plan"`.
4. Fills: the shape the solution works in, or the sought area, gets the red (light peach)
   fill; a circle whose radius or area is sought may carry the fill on its disc while its
   outline stays black. `"fill_color": "green"` or `"blue"` only when one red fill is not
   enough (several areas to tell apart) or when the teacher asks. An area's label takes its
   fill's colour automatically; do not set `label_role` on filled areas. With several filled
   areas the same backwards order holds: the final one red, the one before green, then blue.
5. Dots where differently coloured highlights meet are black. (Black-and-white figures are
   chosen by the teacher on the page; the program draws them from the same spec.)

## Notation rules

- A height (altitude, magasság) is labelled with m and its value: `"m=1,5"`, or with the
  index of the side or vertex it belongs to: `"m_c=1,5"`. If its value is sought, only `"m"`
  or `"m_c"`. Never a bare number on a height.
- Indices are written as indices: `"A_1"`, `"T_1"`, `"x_2"` (a plain `A1` is shown as A₁ anyway).

These four are checked by the program; a spec breaking them is sent back:
- Labels are mathematical notation only: letters, numbers, short formulas. Never words
  ("északkelet", "sziget", "hajó"); an object that needs no letter stays unlabelled.
- Point names are single letters, with an index or a prime if needed (S for a sziget,
  H for a hajótörés, not Sz).
- A coordinate is never shown twice: either in the point's label or as a number on the axis.
- A segment lying on an axis gets no length label (it would read like an axis number):
  mark its endpoints instead, on the axis or in their labels.

1. If the task names an object (point A, segment BD, angle AOB), use exactly that
   name. A named segment or angle that is asked for gets the `highlight` role but
   no extra label; its name is already visible from the endpoint letters.
2. If the task does not name an object and a name is needed to solve it, use the
   usual school conventions:
   - triangle: vertices A, B, C counter-clockwise; side a opposite A (= BC),
     b opposite B, c opposite C; angles α, β, γ at A, B, C;
   - quadrilateral: vertices A, B, C, D counter-clockwise; sides a = AB, b = BC,
     c = CD, d = DA; angles α, β, γ, δ at A, B, C, D;
   - circle: centre O, radius r (R for a circumscribed circle), tangent point T;
   - other unknown lengths: x, y, z; other unknown angles: φ, ε.
3. Given values are written as numbers (`"3"`, `"value"` for angles) with no units.
4. Show every circle's centre with its dot and its name (O unless the task names it).
5. Proof tasks and tasks with letters instead of numbers: draw a generic numeric
   instance (no accidental isosceles or equal sides), label with the task's letters,
   and put the instance's values in `checks`.
6. Label every drawn segment that carries a known or sought quantity, even if the
   same letter appears elsewhere: each radius shown gets its `r`/`R` label, each
   equal tangent segment its length. Repeated labels make the relations visible.
7. Name only what the solution refers to, but do name every point the solution uses
   (e.g. the foot F of an altitude that the calculation works with). Unnamed objects that need no name stay
   unlabelled (`"label": null`), e.g. the vertices of an inner square when only the
   division of the sides is asked.
8. Area to compute: split the figure the way the solution does and label the
   parts `T_1`, `T_2`, ... (single region: `T`).

## What to draw

- Draw what the asked question needs. Tasks often carry data for other parts of a
  longer problem (another function, a circle used only in a later question); leave
  those out of the figure and mention them in `solution`.
- Several solutions: draw all of them. The first one fully (filled, highlighted);
  each further one dashed (`role: "auxiliary"`, `"fill": false`) with primed names
  (A', B', ...), its sought points still highlighted.
- Nested or overlapping polygons: fill only the shape that matters for the solution
  (e.g. the right triangle the Pythagorean theorem is applied to, even if it is only a
  part of the figure) and give the others `"fill": false`; with one fill colour, two
  filled shapes on top of each other cannot be told apart.
- When a length is divided into parts (x and 1 − x), label every part that shows the
  relation, also repeated ones, so that the parts visibly add up.
- Whenever the task speaks of dividing points (felezőpont, harmadolópont, negyedelőpont,
  n-edelőpont), mark the whole division on that segment: draw the full segment with
  `"divisions": n` (n − 1 ticks), also at the division points that have no name. E.g. a
  side with a "negyedelőpont" gets `"divisions": 4`, three ticks.
- Keep the window and the figure compact: a figure is drawn at true scale, so very
  long thin windows give small, crowded figures.

## Completeness and layout

- Draw every object the task names: all sides of a named polygon (a trapezoid ABCD has its
  four sides, even if the solution works in the triangle BCD), every named point and segment.
- Every circle's centre is shown with its dot and named (O, unless the task names it).
- A given point outside the figure from which lines start (the point the tangents are drawn
  from) gets `"marker": true`, even if it is a corner of a helper triangle.
- Choose positions in general position unless the task implies a special one: no accidental
  diameters, right angles, parallels, equal lengths or collinear points (an inscribed angle's
  side must not run along the centre's line by chance).
- Spread the figure so it reads well: points around a circle spread over it, chords crossing
  well inside, not crowded into one corner.

## Solution hints

Always add the facts a solver needs, with role `hint` (or `highlight` for an
arc that must stand out against the circle):
- Thales: right angle at a point that sees a diameter;
- radius perpendicular to a tangent at the touching point;
- equal tangent segments from an external point (`ticks`);
- inscribed and central angles on the same arc: highlight the arc;
- the chord of an inscribed/central angle (added automatically).
Several angle marks at one vertex are arranged automatically: an angle containing others
is drawn outside them, and of two angles side by side the wider one gets the smaller
radius (it stays visible because it is wide).
