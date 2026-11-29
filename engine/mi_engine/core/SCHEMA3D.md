# 3D spec format (testek)

A 3D spec has `"dimension": 3` and the same top-level fields as a 2D spec: `task`,
`solution` (written first), `color_plan`, optional `variables`, `objects`, `constraints`,
`checks` (the answers, measured in space), optional `remarks`.

## Projection (chosen by the program, not part of the spec)

x to the right, z up, y into the picture. Everything is computed in space; the projection is
only the drawing.
- Polyhedra, and every figure that combines polyhedra with round solids: frontális
  axonometria. The front plane (x, z) is true to shape; depth is drawn to the upper right at
  45°, shortened to 1/2. Circles of round solids become slightly tilted ellipses, so the parts
  fit together exactly.
- Spheres on their own: an exact view from slightly above; the outline is a true circle and every
  circle on the sphere lies exactly on it.
- Other round solids on their own (also with spheres in or on them): the textbook view. Heights are true, depth is drawn straight up and
  shortened to about a third: horizontal circles are upright ellipses, a sphere is a circle (with
  its equator), and the plane through the axis (the axial section) is drawn true to shape.
- Spheres together with polyhedra: by default the textbook custom, the polyhedron in
  frontális axonometria and the sphere as a circle with an upright equator (not exact, but
  familiar). When a point on the sphere is used together with the polyhedron (a point of
  tangency on a face, vertices on a circumscribed sphere, a segment, triangle or angle joining
  the sphere with the polyhedron), the whole figure is drawn in an exact view from slightly
  above and to the side, so the contact is shown correctly. A radius drawn only to show r
  keeps the textbook drawing.
Faces turned away from the viewer are hidden; a polyhedron's edges are dashed when all their
faces are hidden; the back half of a round solid's base circle is dashed; the outline lines
(a cylinder's sides, a cone's tangents from the apex) are computed exactly.

Place solids with their base on the plane z = 0, the front side towards y = 0.

## Solids

| type | fields | vertices (default names) |
|---|---|---|
| `cube` | `a` | base ABCD, top EFGH (E above A, ...) |
| `cuboid` | `a` (x, width), `b` (y, depth), `c` (z, height) | as the cube |
| `regular_prism` | `n`, `a` (base edge), `height` | base A, B, C, ..., then the top in the same order |
| `prism` | `base: [[x, y], ...]` (counter-clockwise seen from above), `height` | as regular_prism |
| `regular_pyramid` | `n`, `a`, `height` | base A, B, C, ..., apex last |
| `pyramid` | `base`, and `height` (apex above the base centroid) or `apex: [x, y, z]` | as regular_pyramid |
| `frustum` | `base`, `top_scale` (top = base scaled about its centroid), `height` | base, then top |

Regular bases are centred at the origin with one edge in front, parallel to x. Base vertices
run counter-clockwise seen from above, starting at the front left: A front left, B front right.
Optional on every solid: `vertices` (names), `origin: [x, y, z]`, `role` (all edges),
`edge_labels: {"AB": "a", "BF": "m"}` (placed outside the solid automatically), `edge_ticks: {"DA": 1}`
(equal-length marks), `vertex_labels: false` (when the solution uses no vertex names, e.g. a crowded
small base; name only what the solution refers to), `edge_roles: {"BE": "highlight"}`, `dots: ["A"]`
(vertices are corners and get no dot unless listed).

## Round solids

| type | fields | named points (optional) |
|---|---|---|
| `cylinder` | `r`, `height`, `center: [x, y]` | `base_center`, `top_center` |
| `cone` | `r`, `height`, `center` | `base_center`, `apex` |
| `frustum_cone` (csonkakúp) | `r` (bottom), `r_top`, `height`, `center` | `base_center`, `top_center` |
| `sphere` | `r`, `center: [x, y, z]` (default: resting on z = 0) | `center_name` |

Points on circles: `point_on_circle3d` with `solid` a circle3d id (`angle_deg` a number or
`"left"` / `"right"`), or a round solid (`circle`: `base` / `top` / `equator`,
`angle_deg`): a number (0° = right, −90° = front, counted counter-clockwise seen from above),
or `"left"` / `"right"` for the point where the outline line touches the base circle. Put a
cone's slant height (alkotó) on the outline: from the apex to the `"right"` point. Draw radii
towards the front right (about −30°), so they are visible.

## Other objects

| type | fields | notes |
|---|---|---|
| `point3d` | `at: [x, y, z]` | |
| `midpoint3d` | `of: [P, Q]` | |
| `point_on_segment3d` | `of: [P, Q]`, `t` (0..1 from P) | e.g. dividing points |
| `centroid3d` | `of: [P, Q, ...]` | e.g. the centre T of a base |
| `foot3d` | `of`, `plane: [A, B, C]` or a plane's id | perpendicular foot on a plane |
| `plane3d` | `x: [x0, x1]`, `y: [y0, y1]`, `z` (default 0), `label` | a horizontal plane (S), drawn as a parallelogram; its id can be used wherever a plane is needed |
| `circle3d` | `center`, `radius` or `through`, `on` (a round solid it lies on), `role` | a horizontal circle (a sphere's section, a base's incircle or circumcircle, a cone's cut); its hidden parts are dashed automatically |
| `foot_on_line3d` | `of`, `line: [A, B]` | perpendicular foot on a line (e.g. a sphere's point of tangency on a slant height) |
| `segment3d` | `from`, `to`, `role`, `label`, `dashed`, `label_side` | measuring lines: heights, radii, diagonals; `label_side` (`left`/`right` of the direction from→to) only for a segment between two filled or bounded areas, where "outside" is not defined |
| `polygon3d` | `vertices`, `fill`, `outline`, `label`, `label_role` | a triangle the solution works in, a section |
| `angle3d` | `vertex`, `from`, `to`, `label` (`"value"` prints it), `role`, `mark` | drawn in the angle's own plane |
| `section3d` | `solid` (a polyhedron), `plane: [P, Q, R]`, `label`, `label_role`, `fill` | the plane section (síkmetszet), computed exactly: filled, its sides solid on visible faces and dashed on hidden ones |

## Textbook conventions

- Every point on a solid's surface (on an edge or a face) except the vertices gets a dot,
  automatically (midpoints, face centres, dividing points, points of tangency), and so does
  every centre of a circle or sphere.
- Line width: never thinner than the base width in 3D (`internal` is drawn at the base width).
- Projections: the perpendicular projection of a point X is named X′ (`"label": "X'"`), and if
  the projection is the sought point, its label is highlighted with it (`"role": "highlight"`).
- Similar solids (a cone cut by a parallel plane, scaling): the original's elements get index 1,
  the image's index 2: O₁, r₁, m₁ and O₂, r₂, m₂; a difference is labelled as such (m₁ − m₂).
- A sphere with a circle drawn around it (a section): no equator (automatic). A sphere whose
  surface or volume is asked can be filled (`"fill": true`) instead of a triangle.
- Equal segments the solution identifies (e.g. a segment and its copy moved onto a face) get the
  same colour.
- **Measuring lines are solid**, even inside the solid: heights, radii, slant heights,
  diagonals the solution uses (`segment3d`). Only the solid's own hidden edges are dashed.
- Fill the shape the solution works in (usually a right triangle inside the solid) with
  `"outline": false`, so its sides keep their own styles.
- Fills are red (light peach); `"fill_color": "green"` or `"blue"` only when one red fill is not
  enough or on request. An area's label takes its fill's colour automatically.
- Colours as in 2D: everything given black, only what is sought coloured, and exactly that
  element. A sought path or section line is the red line itself (`"role": "highlight"` on the
  section, `"fill": false`), not a filled area.
- Notation: edges a, b, c; heights (testmagasság, oldallap magassága) lowercase m, unless the
  task or the teacher says otherwise; a given height is labelled with its value, `"m=6"` (with an
  index if needed, `"m_a=4"`), never a bare number; sugár r (R for the larger one); alkotó a;
  the centre of a circle or sphere O; base centre of a pyramid T (talppont);
  alapterület T_a, palást T_p, felszín A, térfogat V; angles α, β, γ, φ. Use the task's names.
- Given lengths as numbers on the edges (`edge_labels`), sought ones highlighted (`edge_roles`
  or a highlighted `segment3d`), never "?". Right angles of the solution as `angle3d` hints.
- Choose positions that read well in the projection: depth (y) is drawn at 45° and halved, so a
  line running mainly into the depth looks short and slanted and can land on top of another
  line. Let important lines run to the side (x) or up (z), or towards the viewer and down;
  keep lines that must be told apart clearly apart in the drawing.
- Planes (`plane3d`, horizontal, given by its `x` and `y` extent) are drawn as parallelograms;
  their name goes automatically into a free corner, leaned like the plane's slanted sides. Make
  them larger than what lies on them, with room in front of the front-most objects for their
  labels (labels of sides go outside the triangles they bound, automatically).
- Numbers on the figure are only the task's data. Intermediate results the solution computes
  (a height, a projection) are not written as numbers; highlight their segments in the
  secondary colours by solution step, counted backwards: the step just before the final answer
  green, the one before that blue; the final answer red.
- In this projection some lines pass through the image of points that are not on them in space,
  e.g. a cube's diagonal AG runs through D and F. The program reports this; use another line
  (BH or CE for a cube) or other names.

## Space geometry without solids (térelemek)

Points, lines and planes in space: distances from a plane, perpendicular projections, angles
between lines and planes, proofs.
- A plane is a `plane3d`; the points and lines above it are built from `point3d`.
- A line is a long `segment3d` between two helper points with `"label": null, "marker": false`;
  its name (a, b, e) is the segment's label. Its projection: the projections of the two
  helper points (`foot3d` on the plane) joined by a segment named with a prime (a′).
- Projecting segments (CC′) are `auxiliary` (dashed); the right angles of the argument are
  `angle3d` hints; the plane or triangle the argument works in (e.g. [BCC′]) carries the fill.
- General tasks (lengths b, c without numbers) and proofs: draw a numeric instance with
  nothing accidentally equal, label with the task's letters, and check the instance.

## Constraints and checks

| type | fields |
|---|---|
| `length` | `of: [P, Q]`, `value` |
| `angle` | `vertex`, `from`, `to`, `deg` |
| `perpendicular` | `lines: [[A, B], [C, D]]` |
| `line_plane_angle` | `line: [P, Q]`, `plane: [A, B, C]`, `deg` |
| `plane_plane_angle` | `planes: [[A, B, C], [D, E, F]]`, `deg` |
| `distance_point_plane` | `point`, `plane: [A, B, C]`, `value` |
| `volume` / `surface` | `solid`, `value` |
| `area` | `of: [polygon3d or section3d ids]`, `value` |
| `perimeter` | `of: [polygon3d or section3d ids]`, `value` (e.g. a closed path on the faces) |

Checks have a relative tolerance of 0.2 % (per check: `rel_tol`). Every answer of the
solution goes into `checks`; given data that fixes the solid can be checked too.
