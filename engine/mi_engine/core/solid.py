"""3D figures (testek): construction, textbook projection, hidden edges, checks.

Coordinates: x to the right, y into the picture (depth), z up.
Projection: frontális axonometria. The front plane (x, z) is true to shape; depth is drawn to
the upper right at 45 degrees, shortened to 1/2. (Round solids follow later: on their own with
upright textbook ellipses, combined with polyhedra in this same projection.)

Everything is built and checked in 3D. The projected figure is handed to the 2D renderer as
an ordinary 2D scene, so all style rules and the label placement apply unchanged.
"""
import math
import re

import numpy as np
from scipy.optimize import least_squares

from geometry import GeometryError, Scene

DEPTH_ANGLE = math.radians(45)
DEPTH_SCALE = 0.5
ROUND_ELEVATION = math.radians(20)
TEXTBOOK_FLAT = math.sin(ROUND_ELEVATION)      # upright ellipses: height / width


class View:
    """How space is drawn. 'oblique': frontális axonometria (polyhedra, and every figure that mixes
    polyhedra with round solids, so the parts fit exactly). 'round': round solids on their own, seen
    from slightly above: horizontal circles become upright ellipses and a sphere stays a circle, as
    in the textbook."""

    def __init__(self, kind="oblique"):
        self.kind = kind
        if kind == "ortho":            # B: exact view from slightly above and 30° to the side
            e, a = ROUND_ELEVATION, math.radians(30)
            c = np.array([math.cos(e) * math.sin(a), -math.cos(e) * math.cos(a), math.sin(e)])   # towards the viewer
            e1 = np.cross([0, 0, 1.0], c)
            e1 /= np.linalg.norm(e1)
            if e1[0] < 0:
                e1 = -e1
            e2 = np.cross(c, e1)
            if e2[2] < 0:
                e2 = -e2
            self.c, self.e1, self.e2 = c, e1, e2

    def project(self, p):
        x, y, z = p
        if self.kind == "ortho":
            p = np.asarray(p, float)
            return np.array([p @ self.e1, p @ self.e2])
        if self.kind == "spheres":     # spheres only: exact view from slightly above, the outline a true circle
            e = ROUND_ELEVATION
            return np.array([x, z * math.cos(e) + y * math.sin(e)])
        if self.kind == "round":       # textbook: heights true, depth drawn straight up and shortened
            return np.array([x, z + TEXTBOOK_FLAT * y])
        return np.array([x + DEPTH_SCALE * y * math.cos(DEPTH_ANGLE), z + DEPTH_SCALE * y * math.sin(DEPTH_ANGLE)])

    def direction(self):
        """Direction of the projection rays, into the picture."""
        if self.kind == "spheres":
            e = ROUND_ELEVATION
            return np.array([0.0, math.cos(e), -math.sin(e)])
        if self.kind == "ortho":
            return -self.c
        if self.kind == "round":
            return _u(np.array([0.0, 1.0, -TEXTBOOK_FLAT]))
        v = np.array([-DEPTH_SCALE * math.cos(DEPTH_ANGLE), 1.0, -DEPTH_SCALE * math.sin(DEPTH_ANGLE)])
        return v / np.linalg.norm(v)


VIEW = View()          # set per figure in build_scene3d (drawing runs one figure at a time)


def project(p):
    return VIEW.project(p)


def view_direction():
    return VIEW.direction()


def cross2(a, b):
    """The z component of the cross product of two vectors in the drawing plane. (np.cross refuses
    2-component vectors in recent NumPy versions.)"""
    return float(a[0] * b[1] - a[1] * b[0])


def _u(v):
    n = float(np.linalg.norm(v))
    if n < 1e-12:
        raise GeometryError("zero-length direction (two points coincide)")
    return v / n


def _letters(n, start=0):
    return [chr(ord("A") + start + i) for i in range(n)]


# ---------------------------------------------------------------- solids
class Solid:
    def __init__(self, sid, names, points, faces, obj):
        self.id, self.names, self.obj = sid, names, obj
        self.P = dict(zip(names, points))
        self.faces = faces              # lists of names, any orientation
        c = np.mean(points, axis=0)
        self.normals = []
        for f in faces:                 # outward normal (Newell's method), oriented away from the centre
            pts = [self.P[n] for n in f]
            nrm = np.zeros(3)
            for a, b in zip(pts, pts[1:] + pts[:1]):
                nrm += np.array([(a[1] - b[1]) * (a[2] + b[2]), (a[2] - b[2]) * (a[0] + b[0]),
                                 (a[0] - b[0]) * (a[1] + b[1])])
            nrm = _u(nrm)
            if np.dot(nrm, np.mean(pts, axis=0) - c) < 0:
                nrm = -nrm
            self.normals.append(nrm)

    def edges(self):
        seen = {}
        for fi, f in enumerate(self.faces):
            for a, b in zip(f, f[1:] + f[:1]):
                seen.setdefault(frozenset((a, b)), (a, b, []))[2].append(fi)
        return list(seen.values())

    def visible_faces(self):
        d = view_direction()
        return {i for i, n in enumerate(self.normals) if np.dot(n, d) < -1e-9}

    def face_area(self, f):
        pts = [self.P[n] for n in f]
        s = np.zeros(3)
        for a, b in zip(pts, pts[1:] + pts[:1]):
            s += np.cross(a, b)
        return float(np.linalg.norm(s)) / 2

    def surface(self):
        return sum(self.face_area(f) for f in self.faces)

    def volume(self):
        c = np.mean(list(self.P.values()), axis=0)
        v = 0.0
        for f in self.faces:            # pyramids from the centre to every face (convex solids)
            pts = [self.P[n] for n in f]
            for i in range(1, len(pts) - 1):
                v += abs(np.dot(pts[0] - c, np.cross(pts[i] - c, pts[i + 1] - c))) / 6
        return v


def _regular_base(n, a, rot_deg=0.0):
    """Regular n-gon with edge a, centred at the origin, one edge in front parallel to x."""
    R = a / (2 * math.sin(math.pi / n))
    start = -math.pi / 2 - math.pi / n + math.radians(rot_deg)
    return [(R * math.cos(start + 2 * math.pi * i / n), R * math.sin(start + 2 * math.pi * i / n)) for i in range(n)]


def build_solid(obj, num):
    t = obj["type"]
    org = np.array([num(v) for v in obj.get("origin", [0, 0, 0])], float)
    if t in ("cube", "cuboid"):
        a = num(obj["a"])
        b = num(obj.get("b", obj["a"])) if t == "cuboid" else a
        c = num(obj.get("c", obj["a"])) if t == "cuboid" else a
        names = obj.get("vertices") or _letters(8)
        base = [(0, 0), (a, 0), (a, b), (0, b)]
        pts = [org + np.array([x, y, 0.0]) for x, y in base] + [org + np.array([x, y, c]) for x, y in base]
        faces = [names[0:4], names[4:8]] + [[names[i], names[(i + 1) % 4], names[4 + (i + 1) % 4], names[4 + i]]
                                            for i in range(4)]
        return Solid(obj["id"], names, pts, faces, obj)
    if t in ("prism", "regular_prism", "frustum"):
        base = _regular_base(int(obj["n"]), num(obj["a"]), obj.get("rotation_deg", 0)) if t == "regular_prism" \
            else [(num(x), num(y)) for x, y in obj["base"]]
        n = len(base)
        h = num(obj["height"])
        names = obj.get("vertices") or _letters(2 * n)
        bottom = [org + np.array([x, y, 0.0]) for x, y in base]
        if t == "frustum":
            s = num(obj["top_scale"])
            cx, cy = np.mean(base, axis=0)
            top = [org + np.array([cx + s * (x - cx), cy + s * (y - cy), h]) for x, y in base]
        else:
            top = [p + np.array([0, 0, h]) for p in bottom]
        faces = [names[:n], names[n:]] + [[names[i], names[(i + 1) % n], names[n + (i + 1) % n], names[n + i]]
                                          for i in range(n)]
        return Solid(obj["id"], names, bottom + top, faces, obj)
    if t in ("pyramid", "regular_pyramid"):
        base = _regular_base(int(obj["n"]), num(obj["a"]), obj.get("rotation_deg", 0)) if t == "regular_pyramid" \
            else [(num(x), num(y)) for x, y in obj["base"]]
        n = len(base)
        names = obj.get("vertices") or _letters(n + 1)
        bottom = [org + np.array([x, y, 0.0]) for x, y in base]
        if "apex" in obj:
            apex = org + np.array([num(v) for v in obj["apex"]], float)
        else:
            cx, cy = np.mean(base, axis=0)
            apex = org + np.array([cx, cy, num(obj["height"])])
        faces = [names[:n]] + [[names[i], names[(i + 1) % n], names[n]] for i in range(n)]
        return Solid(obj["id"], names, bottom + [apex], faces, obj)
    raise GeometryError(f"unknown solid type '{t}'")


SOLID_TYPES = {"cube", "cuboid", "prism", "regular_prism", "pyramid", "regular_pyramid", "frustum"}
ROUND_TYPES = {"cylinder", "cone", "frustum_cone", "sphere"}


# ---------------------------------------------------------------- round solids
def circle_point(c, r, t):
    return np.asarray(c, float) + r * np.array([math.cos(t), math.sin(t), 0.0])


def silhouette_params(c, r, apex=None):
    """Parameters t of a horizontal circle where the solid's outline touches it: tangents from the
    projected apex (cone), or tangents parallel to the vertical axis (cylinder). Two values."""
    off = 0.0123                    # start off any special angle, so no touching point falls on the seam
    ts = np.linspace(off, off + 2 * math.pi, 3601)
    P = np.array([project(circle_point(c, r, t)) for t in ts])
    dP = np.gradient(P, axis=0)
    if apex is None:
        ref = np.tile(np.array([0.0, 1.0]), (len(ts), 1))           # the projected axis is vertical
    else:
        ref = P - project(apex)
    f = dP[:, 0] * ref[:, 1] - dP[:, 1] * ref[:, 0]
    out = [0.5 * (ts[i] + ts[i + 1]) for i in range(len(ts) - 1) if f[i] * f[i + 1] < 0]
    if len(out) < 2:
        return None                                                  # apex seen inside the base: no outline
    return out[0], out[1]


def split_circle(c, r, t1, t2, n=361):
    """The two arcs of a horizontal circle between t1 and t2; the front one (nearer the viewer) first."""
    a = np.linspace(t1, t2, n)
    b = np.linspace(t2, t1 + 2 * math.pi, n)
    d = view_direction()
    front, back = (a, b) if np.mean([np.dot(circle_point(c, r, t), d) for t in a]) < \
        np.mean([np.dot(circle_point(c, r, t), d) for t in b]) else (b, a)
    return front, back


class RoundSolid:
    def __init__(self, obj, num):
        self.obj, self.id, self.type = obj, obj["id"], obj["type"]
        org = np.array([num(v) for v in obj.get("origin", [0, 0, 0])], float)
        cx, cy = (num(v) for v in obj.get("center", [0, 0])[:2])
        self.r = num(obj["r"])
        self.base = org + np.array([cx, cy, 0.0])
        if self.type == "sphere":
            cz = num(obj["center"][2]) if len(obj.get("center", [])) == 3 else self.r
            self.c = org + np.array([cx, cy, cz])
            self.h = 2 * self.r
        else:
            self.h = num(obj["height"])
            self.top = self.base + np.array([0, 0, self.h])
            self.r_top = {"cylinder": self.r, "cone": 0.0, "frustum_cone": num(obj.get("r_top", 0))}[self.type]
        self.points = {}                                             # named points of the solid
        names = {"cylinder": ("base_center", "top_center"), "cone": ("base_center", "apex"),
                 "frustum_cone": ("base_center", "top_center"), "sphere": ("center_name",)}[self.type]
        where = {"base_center": self.base, "top_center": getattr(self, "top", None), "apex": getattr(self, "top", None),
                 "center_name": getattr(self, "c", None)}
        for key in names:
            if obj.get(key):
                self.points[obj[key]] = where[key]

    def slant(self):
        return math.hypot(self.h, self.r - self.r_top)

    def volume(self):
        if self.type == "sphere":
            return 4 / 3 * math.pi * self.r ** 3
        R, q, h = self.r, self.r_top, self.h
        return math.pi * h / 3 * (R * R + R * q + q * q)

    def surface(self):
        if self.type == "sphere":
            return 4 * math.pi * self.r ** 2
        R, q = self.r, self.r_top
        return math.pi * (R * R + q * q) + math.pi * (R + q) * self.slant()

    def circle(self, which):
        if which == "base":
            return self.base, self.r
        if which == "top":
            return self.top, self.r_top
        if which == "equator":
            return self.c, self.r
        raise GeometryError(f"a {self.type} has no circle '{which}'")

    def point_on(self, which, angle):
        c, r = self.circle(which)
        if isinstance(angle, str):
            if angle in ("left", "right"):
                sil = self.silhouette()
                if sil is None:
                    raise GeometryError("this solid has no outline line to put the point on")
                pts = [circle_point(self.base, self.r, t) for t in sil]
                pts.sort(key=lambda p: project(p)[0])
                base_pt = pts[0] if angle == "left" else pts[1]
                if which == "base":
                    return base_pt
                return c + (base_pt - self.base) * (r / self.r if self.r else 0)
            t = {"front": -math.pi / 2, "back": math.pi / 2}[angle]
        else:
            t = math.radians(angle)
        return circle_point(c, r, t)

    def silhouette(self):
        if self.type == "sphere":
            return None
        if self.type == "cylinder" or abs(self.r - self.r_top) < 1e-12:
            return silhouette_params(self.base, self.r)
        apex = self.base + np.array([0, 0, self.h * self.r / (self.r - self.r_top)])   # cone or its extension
        return silhouette_params(self.base, self.r, apex)

    def textbook_equator_point(self, t):
        """C: where a point of the equator is drawn on the textbook sphere's upright ellipse."""
        c2 = project(self.c)
        return c2 + np.array([self.r * math.cos(t), TEXTBOOK_FLAT * self.r * math.sin(t)])

    def drawing(self, textbook=False):
        """Polylines (2D points, dashed?) of the solid: outline, visible and hidden circle arcs."""
        out = []
        if self.type == "sphere" and textbook:
            c2 = project(self.c)
            ts = np.linspace(0, 2 * math.pi, 361)
            out.append((np.array([c2 + self.r * np.array([math.cos(t), math.sin(t)]) for t in ts]), False))
            lower = np.linspace(math.pi, 2 * math.pi, 181)       # the front half of the equator
            upper = np.linspace(0, math.pi, 181)
            out.append((np.array([self.textbook_equator_point(t) for t in lower]), False))
            out.append((np.array([self.textbook_equator_point(t) for t in upper]), True))
            return out
        if self.type == "sphere":
            d = view_direction()
            e1 = np.cross(d, [0, 0, 1.0])
            e1 = e1 / np.linalg.norm(e1)
            e2 = np.cross(d, e1)
            ts = np.linspace(0, 2 * math.pi, 361)
            out.append((np.array([project(self.c + self.r * (math.cos(t) * e1 + math.sin(t) * e2)) for t in ts]), False))
            # the equator: the half facing the viewer solid, the back half dashed
            vis = [np.dot(circle_point(self.c, self.r, t) - self.c, d) < 0 for t in ts]
            start = next(i for i in range(len(ts)) if vis[i] != vis[i - 1])
            order = list(range(start, len(ts) - 1)) + list(range(0, start))
            run, cur = [order[0]], vis[order[0]]
            for i in order[1:] + [order[0]]:
                run.append(i)
                if vis[i] != cur:
                    out.append((np.array([project(circle_point(self.c, self.r, ts[j])) for j in run]), not cur))
                    run, cur = [i], vis[i]
            out.append((np.array([project(circle_point(self.c, self.r, ts[j])) for j in run]), not cur))
            return out
        sil = self.silhouette()
        if sil is None:            # seen from so high that the base shows entirely
            ts = np.linspace(0, 2 * math.pi, 361)
            out.append((np.array([project(circle_point(self.base, self.r, t)) for t in ts]), False))
        else:
            front, back = split_circle(self.base, self.r, *sil)
            out.append((np.array([project(circle_point(self.base, self.r, t)) for t in front]), False))
            out.append((np.array([project(circle_point(self.base, self.r, t)) for t in back]), True))
            for t in sil:          # outline lines up the side
                b = circle_point(self.base, self.r, t)
                tp = self.top + (b - self.base) * (self.r_top / self.r) if self.r_top else self.top
                out.append((np.array([project(b), project(tp)]), False))
        if self.r_top > 0:         # the top circle is seen from above: fully visible
            ts = np.linspace(0, 2 * math.pi, 361)
            out.append((np.array([project(circle_point(self.top, self.r_top, t)) for t in ts]), False))
        return out


# ---------------------------------------------------------------- plane sections of polyhedra
def section_polygon(solid, A, nrm):
    """The cut of a convex polyhedron by a plane: its corners in order, and for each side the face
    it lies on."""
    pts = []
    for a, b, _ in solid.edges():
        P, Q = solid.P[a], solid.P[b]
        dp, dq = np.dot(P - A, nrm), np.dot(Q - A, nrm)
        if abs(dp) < 1e-9:
            pts.append(P)
        if abs(dq) < 1e-9:
            pts.append(Q)
        if dp * dq < -1e-18:
            pts.append(P + (Q - P) * dp / (dp - dq))
    uniq = []
    for p in pts:
        if all(np.linalg.norm(p - q) > 1e-7 for q in uniq):
            uniq.append(p)
    if len(uniq) < 3:
        raise GeometryError("the plane does not cut the solid in a polygon")
    c = np.mean(uniq, axis=0)
    e1 = _u(uniq[0] - c)
    e2 = np.cross(nrm, e1)
    uniq.sort(key=lambda p: math.atan2(np.dot(p - c, e2), np.dot(p - c, e1)))
    faces = []
    for p, q in zip(uniq, uniq[1:] + uniq[:1]):
        mid = (p + q) / 2
        best = None
        for fi, f in enumerate(solid.faces):
            F0 = solid.P[f[0]]
            if abs(np.dot(mid - F0, solid.normals[fi])) < 1e-7:
                best = fi
                break
        faces.append(best)
    return uniq, faces


# ---------------------------------------------------------------- the 3D scene
class Scene3D:
    def __init__(self, spec):
        self.spec = spec
        self.solids, self.points, self.segments, self.polygons, self.angles, self.objects = {}, {}, {}, {}, [], {}
        self.vertex_of = {}             # point name -> solid id
        self.sections = {}              # id -> (corners, face index per side, solid)
        self.equator_points = {}        # point -> (sphere id, angle) for points on a sphere's equator
        self.planes = {}                # id -> (corners, normal): planes drawn as parallelograms
        self.circles3d = {}             # id -> (centre, radius, obj): horizontal circles in space
        self.textbook_spheres = set()   # spheres drawn the textbook way (C)

    def point(self, n):
        if n not in self.points:
            raise GeometryError(f"unknown point '{n}'")
        return self.points[n]

    def plane(self, names):
        if isinstance(names, str):      # a drawn plane, by its id
            if names not in self.planes:
                raise GeometryError(f"unknown plane '{names}'")
            corners, nrm = self.planes[names]
            return corners[0], nrm
        A, B, C = (self.point(n) for n in names)
        return A, _u(np.cross(B - A, C - A))


def build_scene3d(spec, values=None):
    variables = dict(spec.get("variables", {}))
    variables.update(values or {})

    def num(x):
        if isinstance(x, str):
            if x not in variables:
                raise GeometryError(f"unknown variable '{x}'")
            return float(variables[x])
        return float(x)

    global VIEW
    types = {o["type"] for o in spec["objects"]}
    if types & ROUND_TYPES and not types & SOLID_TYPES:
        VIEW = View("spheres" if types & ROUND_TYPES == {"sphere"} else "round")
        return _build(spec, num)
    VIEW = View("oblique")
    sc = _build(spec, num)
    spheres = [s for s in sc.solids.values() if isinstance(s, RoundSolid) and s.type == "sphere"]
    if spheres and types & SOLID_TYPES:
        if sphere_meets_polyhedron(sc, spheres):
            VIEW = View("ortho")            # B: exact, so the contact is shown correctly
            sc = _build(spec, num)
        else:
            sc.textbook_spheres = {s.id for s in spheres}    # C: the textbook circle
    return sc


def sphere_meets_polyhedron(sc, spheres):
    """True if a point on a sphere is used together with a polyhedron: it lies on the polyhedron
    (a point of tangency, a vertex of an inscribed solid), or a segment, triangle or angle joins it
    with a point of the polyhedron. A radius drawn only to show r does not count."""
    polys = [s for s in sc.solids.values() if isinstance(s, Solid)]

    def on_sphere(P):
        return any(abs(np.linalg.norm(P - s.c) - s.r) < 1e-6 * max(1.0, s.r) for s in spheres)

    def on_poly(P):
        for s in polys:
            if all(np.dot(P - s.P[f[0]], n) < 1e-6 for f, n in zip(s.faces, s.normals)) and \
                    any(abs(np.dot(P - s.P[f[0]], n)) < 1e-6 for f, n in zip(s.faces, s.normals)):
                return True
        return False
    sphere_pts = {n for n, P in sc.points.items() if on_sphere(P)}
    poly_pts = {n for n, P in sc.points.items() if on_poly(P)}
    if sphere_pts & poly_pts:
        return True
    groups = [[o["from"], o["to"]] for o in sc.segments.values()]
    groups += [list(o["vertices"]) for o in sc.polygons.values()]
    groups += [[o["vertex"], o["from"], o["to"]] for o in sc.angles]
    return any(set(g) & sphere_pts and set(g) & poly_pts for g in groups)


def _build(spec, num):
    sc = Scene3D(spec)
    for obj in spec["objects"]:
        t = obj["type"]
        oid = obj.get("id")
        if t != "angle3d" and oid is None:
            raise GeometryError(f"object of type '{t}' needs an id")
        if t in SOLID_TYPES:
            s = build_solid(obj, num)
            for n in s.names:
                if n in sc.points:
                    raise GeometryError(f"point name '{n}' is used twice")
                sc.points[n] = s.P[n]
                sc.vertex_of[n] = s.id
            sc.solids[oid] = s
        elif t in ROUND_TYPES:
            s = RoundSolid(obj, num)
            for n, P in s.points.items():
                if n in sc.points:
                    raise GeometryError(f"point name '{n}' is used twice")
                sc.points[n] = P
                if t == "cone" and n == obj.get("apex"):
                    sc.vertex_of[n] = oid            # the apex is a corner: no dot
            sc.solids[oid] = s
        elif t == "circle3d":            # a horizontal circle: centre, and radius or a point it passes through
            c = sc.point(obj["center"])
            r = num(obj["radius"]) if "radius" in obj else float(np.linalg.norm(sc.point(obj["through"]) - c))
            sc.circles3d[oid] = (c, r, obj)
        elif t == "foot_on_line3d":
            P, (A, B) = sc.point(obj["of"]), (sc.point(n) for n in obj["line"])
            d = B - A
            sc.points[oid] = A + float(np.dot(P - A, d) / np.dot(d, d)) * d
        elif t == "point_on_circle3d" and obj.get("solid") in sc.circles3d:
            c, r, _ = sc.circles3d[obj["solid"]]
            ang = obj.get("angle_deg", -30)
            if isinstance(ang, str):          # left / right: the circle's ends in the drawing
                ends = sorted((circle_point(c, r, t) for t in np.linspace(0, 2 * math.pi, 721)), key=lambda p: project(p)[0])
                sc.points[oid] = ends[0] if ang == "left" else ends[-1]
            else:
                sc.points[oid] = circle_point(c, r, math.radians(num(ang)))
        elif t == "point_on_circle3d":
            s = sc.solids.get(obj["solid"])
            if not isinstance(s, RoundSolid):
                raise GeometryError(f"'{obj['solid']}' is not a round solid")
            ang = obj.get("angle_deg", "right")
            sc.points[oid] = s.point_on(obj.get("circle", "base"), ang if isinstance(ang, str) else num(ang))
            if s.type == "sphere" and not isinstance(ang, str):
                sc.equator_points[oid] = (s.id, math.radians(num(ang)))
        elif t == "section3d":
            s = sc.solids.get(obj["solid"])
            if not isinstance(s, Solid):
                raise GeometryError(f"sections are made of polyhedra; '{obj['solid']}' is not one")
            A, nrm = sc.plane(obj["plane"])
            corners, faces = section_polygon(s, A, nrm)
            sc.sections[oid] = (corners, faces, s)
        elif t == "plane3d":            # a horizontal plane, drawn as a parallelogram (textbook style)
            z = num(obj.get("z", 0))
            (x0, x1), (y0, y1) = [num(v) for v in obj["x"]], [num(v) for v in obj["y"]]
            corners = [np.array([x0, y0, z]), np.array([x1, y0, z]), np.array([x1, y1, z]), np.array([x0, y1, z])]
            sc.planes[oid] = (corners, np.array([0.0, 0.0, 1.0]))
        elif t == "point3d":
            sc.points[oid] = np.array([num(v) for v in obj["at"]], float)
        elif t == "midpoint3d":
            a, b = obj["of"]
            sc.points[oid] = (sc.point(a) + sc.point(b)) / 2
        elif t == "point_on_segment3d":
            a, b = obj["of"]
            sc.points[oid] = sc.point(a) + num(obj["t"]) * (sc.point(b) - sc.point(a))
        elif t == "centroid3d":
            sc.points[oid] = np.mean([sc.point(n) for n in obj["of"]], axis=0)
        elif t == "foot3d":            # perpendicular foot of a point on a plane given by three points
            P = sc.point(obj["of"])
            A, nrm = sc.plane(obj["plane"])
            sc.points[oid] = P - np.dot(P - A, nrm) * nrm
        elif t == "segment3d":
            sc.point(obj["from"]), sc.point(obj["to"])
            sc.segments[oid] = obj
        elif t == "polygon3d":
            [sc.point(n) for n in obj["vertices"]]
            sc.polygons[oid] = obj
        elif t == "angle3d":
            [sc.point(obj[k]) for k in ("vertex", "from", "to")]
            sc.angles.append(obj)
        else:
            raise GeometryError(f"unknown 3D object type '{t}'")
        if oid is not None:
            sc.objects[oid] = obj
    return sc


# ---------------------------------------------------------------- checks
def _angle(sc, v, a, b):
    V = sc.point(v)
    u, w = _u(sc.point(a) - V), _u(sc.point(b) - V)
    return math.degrees(math.atan2(np.linalg.norm(np.cross(u, w)), np.dot(u, w)))


def _poly_area(sc, names):
    pts = [sc.point(n) for n in names]
    s = np.zeros(3)
    for a, b in zip(pts, pts[1:] + pts[:1]):
        s += np.cross(a, b)
    return float(np.linalg.norm(s)) / 2


def evaluate3d(sc, c):
    """(solver residual, deviation, actual, target) for one 3D constraint or check."""
    t = c["type"]
    if t == "length":
        a, b = c["of"]
        act = float(np.linalg.norm(sc.point(a) - sc.point(b)))
        return act - c["value"], abs(act - c["value"]), act, c["value"]
    if t == "angle":
        act = _angle(sc, c["vertex"], c["from"], c["to"])
        return math.radians(act - c["deg"]), abs(act - c["deg"]), act, c["deg"]
    if t == "line_plane_angle":
        a, b = c["line"]
        u = _u(sc.point(b) - sc.point(a))
        _, nrm = sc.plane(c["plane"])
        act = math.degrees(math.asin(min(1.0, abs(float(np.dot(u, nrm))))))
        return math.radians(act - c["deg"]), abs(act - c["deg"]), act, c["deg"]
    if t == "plane_plane_angle":
        _, n1 = sc.plane(c["planes"][0])
        _, n2 = sc.plane(c["planes"][1])
        act = math.degrees(math.acos(min(1.0, abs(float(np.dot(n1, n2))))))
        return math.radians(act - c["deg"]), abs(act - c["deg"]), act, c["deg"]
    if t == "distance_point_plane":
        A, nrm = sc.plane(c["plane"])
        act = abs(float(np.dot(sc.point(c["point"]) - A, nrm)))
        return act - c["value"], abs(act - c["value"]), act, c["value"]
    if t == "perpendicular":
        (a, b), (p, q) = c["lines"]
        u, w = _u(sc.point(b) - sc.point(a)), _u(sc.point(q) - sc.point(p))
        act = math.degrees(math.acos(min(1.0, abs(float(np.dot(u, w))))))
        return float(np.dot(u, w)), abs(90 - act), act, 90.0
    if t in ("volume", "surface"):
        s = sc.solids.get(c["solid"])
        if s is None:
            raise GeometryError(f"unknown solid '{c['solid']}'")
        act = s.volume() if t == "volume" else s.surface()
        return act - c["value"], abs(act - c["value"]), act, c["value"]
    if t == "perimeter":                # of sections or polygons, e.g. a closed path on the faces
        act = 0.0
        for pid in c["of"]:
            if pid in sc.sections:
                pts = sc.sections[pid][0]
            elif pid in sc.polygons:
                pts = [sc.point(n) for n in sc.polygons[pid]["vertices"]]
            else:
                raise GeometryError(f"unknown polygon or section '{pid}'")
            act += sum(float(np.linalg.norm(p - q)) for p, q in zip(pts, pts[1:] + pts[:1]))
        return act - c["value"], abs(act - c["value"]), act, c["value"]
    if t == "area":
        act = 0.0
        for pid in c["of"]:
            if pid in sc.polygons:
                act += _poly_area(sc, sc.polygons[pid]["vertices"])
            elif pid in sc.sections:
                pts = sc.sections[pid][0]
                acc = np.zeros(3)
                for a, b in zip(pts, pts[1:] + pts[:1]):
                    acc += np.cross(a, b)
                act += float(np.linalg.norm(acc)) / 2
            else:
                raise GeometryError(f"unknown polygon or section '{pid}'")
        return act - c["value"], abs(act - c["value"]), act, c["value"]
    raise GeometryError(f"unknown 3D constraint type '{t}'")


ANGULAR3D = {"angle", "line_plane_angle", "plane_plane_angle", "perpendicular"}


def notation_errors3d(spec):
    import re
    from constraints import _LETTERS, _plain
    errs = []
    for o in spec["objects"]:
        names = list(o.get("vertices", [])) if o["type"] in SOLID_TYPES else []
        if o["type"].startswith("point") or o["type"] in ("midpoint3d", "centroid3d", "foot3d"):
            shown = o["label"] if "label" in o else o.get("id")
            if shown is not None:                    # an unnamed point (label null) has nothing to check
                names.append(_plain(str(shown).split("(")[0]))
        if o["type"] in ROUND_TYPES:             # the named points of a round solid (a pyramid's apex is coordinates)
            for key in ("base_center", "top_center", "apex", "center_name"):
                if isinstance(o.get(key), str):
                    names.append(o[key])
        for n in names:
            core = re.sub(r"_.*$", "", _plain(n)).replace("'", "").strip()
            if len(re.findall(f"[{_LETTERS}]", core)) > 1:
                errs.append(f"point name '{n}': use a single letter (with an index or a prime if needed)")
        labels = [o.get("label")] + list((o.get("edge_labels") or {}).values())
        for lab in labels:
            if lab is None or lab == "value":
                continue
            w = re.search(f"[{_LETTERS}]{{3,}}", _plain(lab))
            if w:
                errs.append(f"label of {o.get('id', o['type'])} contains the word '{w.group(0)}': use notation only")
    return errs


def solve3d(spec, checks):
    """Like constraints.solve, for 3D specs: (report, 2D scene for the renderer)."""
    names = list(spec.get("variables", {}))
    cons = spec.get("constraints", [])
    values = {n: float(v) for n, v in spec.get("variables", {}).items()}
    if names and cons:
        def fun(x):
            try:
                s = build_scene3d(spec, dict(zip(names, x)))
                return np.array([evaluate3d(s, c)[0] for c in cons])
            except GeometryError:
                return np.full(len(cons), 1e3)
        res = least_squares(fun, np.array([values[n] for n in names]), xtol=1e-15, ftol=1e-15, gtol=1e-15,
                            max_nfev=10000)
        values = dict(zip(names, (float(v) for v in res.x)))
    sc = build_scene3d(spec, values)
    report = []
    for c in cons:
        _, dev, act, target = evaluate3d(sc, c)
        tol = checks["tolerance_deg"] if c["type"] in ANGULAR3D else checks["tolerance_len"] * max(1.0, abs(target))
        report.append({"constraint": c, "ok": bool(dev <= tol), "actual": round(float(act), 9),
                       "target": round(float(target), 9)})
    check_report = []
    for chk in spec.get("checks", []):
        _, dev, act, target = evaluate3d(sc, chk)
        rel = chk.get("rel_tol", checks["answer_rel_tol"])
        check_report.append({"check": chk, "ok": bool(dev <= rel * max(1.0, abs(target))),
                             "actual": round(float(act), 6), "expected": target})
    style_errors = notation_errors3d(spec)
    style_errors += [f"label '?' on {o.get('id', o['type'])}: never use '?'" for o in spec["objects"]
                     if str(o.get("label", "")).strip() == "?"]
    if not spec.get("checks"):
        style_errors.append("spec has no 'checks': add the expected answers from the solution")
    warnings = projection_coincidences(sc)
    result = {"ok": bool(all(r["ok"] for r in report) and all(r["ok"] for r in check_report) and not style_errors),
              "checks": check_report, "style_errors": style_errors,
              "variables": {n: round(v, 9) for n, v in values.items()}, "constraints": report, "warnings": warnings}
    return result, to_scene2d(sc)


def projection_coincidences(sc):
    """In frontális axonometria some lines pass through the image of a point that is not on them in
    space (a cube's diagonal AG through D and F). Such figures mislead; report them so the model picks
    another line (e.g. the diagonal BH) or other names."""
    lines = []
    for sid, s in sc.solids.items():
        if isinstance(s, Solid):
            lines += [(a, b) for a, b, _ in s.edges()]
    lines += [(o["from"], o["to"]) for o in sc.segments.values() if o.get("show", True)]
    proj = {n: project(P) for n, P in sc.points.items()}
    allp = np.array(list(proj.values()))
    tol = 1e-6 * (float(max(np.ptp(allp, axis=0))) or 1.0)
    out = []
    for a, b in lines:
        A3, B3, A2, B2 = sc.points[a], sc.points[b], proj[a], proj[b]
        d2 = B2 - A2
        L2 = float(np.dot(d2, d2))
        if L2 < 1e-18:
            continue
        hits = []
        for n, P2 in proj.items():
            if n in (a, b):
                continue
            t = float(np.dot(P2 - A2, d2) / L2)
            if 1e-6 < t < 1 - 1e-6 and abs(cross2(d2, P2 - A2)) / math.sqrt(L2) < tol:
                P3 = sc.points[n]
                # coordinates written by the model are rounded: allow a tiny distance from the line in space
                L3 = float(np.linalg.norm(B3 - A3))
                on3d = np.linalg.norm(np.cross(B3 - A3, P3 - A3)) / max(L3, 1e-12) < 2e-3 * max(1.0, L3)
                if not on3d:
                    hits.append(n)
        if hits:
            out.append(f"in the projection the line {a}{b} passes through {', '.join(hits)} although it does not contain "
                       f"{'it' if len(hits) == 1 else 'them'} in space: use another line or other vertex names "
                       f"(e.g. the space diagonal BH or CE instead of AG)")
    return out


# ---------------------------------------------------------------- 3D -> 2D scene for the renderer
def _on_solid_surface(sc, P):
    for s in sc.solids.values():
        if isinstance(s, Solid):
            dists = [float(np.dot(P - s.P[f[0]], nrm)) for f, nrm in zip(s.faces, s.normals)]
            if max(dists) < 1e-6 and min(abs(d) for d in dists) < 1e-6:
                return True
        elif isinstance(s, RoundSolid) and s.type == "sphere":
            if abs(np.linalg.norm(P - s.c) - s.r) < 1e-6 * max(1.0, s.r):
                return True
    return False


def _surface_normal(s, P):
    """Outward normal of a round solid's surface at a point on it."""
    if s.type == "sphere":
        return _u(P - s.c)
    radial = P - s.base
    radial[2] = 0.0
    u = _u(radial)
    if s.type == "cylinder":
        return u
    return _u(np.array([u[0] * s.h, u[1] * s.h, s.r - s.r_top]))


def point_hidden(sc, P, on=None):
    """True if the point is not seen: on a round solid's surface turned away from the viewer, or
    behind (or inside the base of) a polyhedron of the figure."""
    d = view_direction()
    if on is not None and on in sc.solids and isinstance(sc.solids[on], RoundSolid):
        return float(np.dot(_surface_normal(sc.solids[on], P), d)) > 0
    for s in sc.solids.values():
        if not isinstance(s, Solid):
            continue
        lo, hi = 1e-6, math.inf             # the ray towards the viewer: P - t d, t > 0
        for f, n in zip(s.faces, s.normals):
            a = float(np.dot(n, P - s.P[f[0]]))
            b = -float(np.dot(n, d))
            if abs(b) < 1e-12:
                if a > 1e-9:
                    lo, hi = 1, 0
                    break
                continue
            t = -a / b
            if b > 0:
                hi = min(hi, t)
            else:
                lo = max(lo, t)
        if hi - lo > 1e-6:
            return True
    return False


def _side_rotation(corners):
    """For a horizontal quadrilateral (like a plane's parallelogram): the angle that turns a letter's
    axis along its slanted sides; other shapes: upright."""
    if len(corners) == 4 and max(abs(p[2] - corners[0][2]) for p in corners) < 1e-9:
        side = project(corners[3]) - project(corners[0])
        if abs(side[0]) > 1e-9:
            return math.degrees(math.atan2(side[1], side[0])) - 90
    return -(0.0)


def _hull2d(pts):
    """Convex hull of 2D points (monotone chain), counter-clockwise, without repeated points."""
    P = sorted({(round(float(x), 9), round(float(y), 9)) for x, y in pts})
    if len(P) < 3:
        return [np.array(p) for p in P]

    def half(seq):
        h = []
        for p in seq:
            while len(h) >= 2 and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0]) <= 0:
                h.pop()
            h.append(p)
        return h[:-1]
    return [np.array(p) for p in half(P) + half(P[::-1])]


def to_scene2d(sc):
    """Project everything and build an ordinary 2D scene: solid edges as segments (dashed when hidden),
    measuring lines as solid segments, polygons for fills, 3D angle marks as projected arcs."""
    s2 = Scene({"objects": []})
    s2.paths, s2.free_labels, s2.plane_labels = [], [], []
    centres = {o["center"] for _, _, o in sc.circles3d.values()}
    for s_ in sc.solids.values():
        if isinstance(s_, RoundSolid):
            centres |= {n for n in s_.points if n != s_.obj.get("apex")}
    for n, P in sc.points.items():
        s2.points[n] = project(P)
        if n in sc.equator_points and sc.equator_points[n][0] in sc.textbook_spheres and VIEW.kind != "round":
            sph, t = sc.equator_points[n]
            s2.points[n] = sc.solids[sph].textbook_equator_point(t)
        src = sc.objects.get(n, {})
        default = re.sub(r"^([A-Za-z])(\d+)$", r"\1_\2", n)   # O1 -> O₁ when the name is the label
        obj = {"id": n, "type": "point", "label": src.get("label", default)}
        if n in sc.vertex_of:           # solid vertices are corners: no dot, as in the textbook
            solid_obj = sc.solids[sc.vertex_of[n]].obj
            obj["marker"] = n in (solid_obj.get("dots") or [])
            obj["role"] = (solid_obj.get("vertex_roles") or {}).get(n, "given")
            if solid_obj.get("vertex_labels") is False:      # names the solution does not use
                obj["label"] = None
        for s_ in sc.solids.values():   # a vertex label changed or hidden in the editor
            vstyle = (s_.obj.get("vertex_style") or {}).get(n) or {}
            if vstyle.get("label_color"):
                obj["label_color"] = vstyle["label_color"]
            names = s_.obj.get("vertex_names") or {}
            if n in names:
                obj["label"] = names[n]
                if n not in sc.vertex_of and (s_.obj.get("vertex_roles") or {}).get(n):
                    obj["role"] = s_.obj["vertex_roles"][n]
        else:
            obj.update({k: v for k, v in src.items() if k in ("role", "marker", "show", "label_dir_deg", "label_color")})
            if "marker" not in obj and (_on_solid_surface(sc, P) or n in centres):
                obj["marker"] = True            # on an edge or face of a solid, or a centre: always a dot
        s2.objects[n] = obj
    for sid, s in sc.solids.items():
        if isinstance(s, RoundSolid):
            role = s.obj.get("role", "given")
            textbook = sid in sc.textbook_spheres or (s.type == "sphere" and VIEW.kind == "round")
            around = any(o.get("on") == sid for _, _, o in sc.circles3d.values())
            show_equator = s.obj.get("equator", not around)
            drawn = s.drawing(textbook=textbook)
            if s.type == "sphere" and not show_equator:
                drawn = drawn[:1]                         # the outline only
            if s.type == "sphere" and s.obj.get("fill"):  # the sphere itself is what the task asks about
                s2.polygons[sid] = [np.asarray(p, float) for p in drawn[0][0][:-1]]
                s2.objects[sid] = {"id": sid, "type": "polygon", "vertices": [], "outline": False,
                                   "label": s.obj.get("label"), "label_role": s.obj.get("label_role", "given"),
                                   "fill_color": s.obj.get("fill_color")}
            for pts, dashed in drawn:
                s2.paths.append({"pts": pts, "role": role, "dashed": dashed, "weight": "primary", "key": sid})
            continue
        vis = s.visible_faces()
        labels = s.obj.get("edge_labels") or {}
        roles = s.obj.get("edge_roles") or {}
        for a, b, fs in s.edges():
            hidden = not any(f in vis for f in fs)
            key = next((k for k in (a + b, b + a) if k in labels or k in roles), a + b)
            eid = f"{sid}_{a}{b}"
            s2.lines[eid] = {"kind": "segment", "p": s2.points[a], "q": s2.points[b]}
            o = {"id": eid, "type": "segment", "from": a, "to": b, "role": roles.get(key, s.obj.get("role", "given")),
                 "_key": f"{sid}:edge:{a}{b}"}          # the editor's name for it (editor.rows)
            if hidden:
                o["dashed"] = True
            ticks = s.obj.get("edge_ticks") or {}
            tkey = next((k for k in (a + b, b + a) if k in ticks), None)
            if tkey:
                o["ticks"] = ticks[tkey]
            if key in labels:
                o["label"] = labels[key]
                # outside the solid: on the side of the edge away from the solid's centre in the drawing
                A2, B2 = s2.points[a], s2.points[b]
                cen2 = np.mean([s2.points[v] for v in s.names], axis=0)
                o["label_side"] = "right" if cross2(B2 - A2, cen2 - A2) > 0 else "left"
            style_ = s.obj.get("edge_style") or {}
            es = next((style_[k] for k in (a + b, b + a) if k in style_), None)
            if es:                                     # set in the editor; "dashed" absent = by visibility
                if es.get("show") is False:
                    o["show"] = False
                if "dashed" in es:
                    o["dashed"] = bool(es["dashed"])
                if es.get("thin"):
                    o["thin"] = True
                if es.get("label_flip"):
                    o["label_flip"] = True
                if es.get("label_color"):
                    o["label_color"] = es["label_color"]
            s2.objects[eid] = o
    # every solid's silhouette in the drawing: its vertex labels and the labels of its outer edges go outside it
    s2.hulls = {}
    for sid, s_ in sc.solids.items():
        if s_.obj.get("show", True) is False:
            continue
        if isinstance(s_, RoundSolid):
            pts_ = [np.asarray(p["pts"], float) for p in s2.paths if p.get("key") == sid and len(p["pts"])]
            pts_ = np.vstack(pts_) if pts_ else np.zeros((0, 2))
        else:
            pts_ = np.array([s2.points[v] for v in s_.names], float)
        if len(pts_) >= 3:
            s2.hulls[sid] = _hull2d(pts_)
    for sid, s_ in sc.solids.items():                 # the editor's names of the solids' points (editor.rows)
        if isinstance(s_, RoundSolid):
            names = [s_.obj[k] for k in ("base_center", "top_center", "apex", "center_name") if isinstance(s_.obj.get(k), str)]
        else:
            names = list(s_.names)
        for n in names:
            if n in s2.objects and "_key" not in s2.objects[n]:
                s2.objects[n]["_key"] = f"{sid}:vertex:{n}"
    # triangles that count for "outside": filled ones, and ones drawn from three segments of the figure
    # (a solid's edges do not make a triangle with a helper line)
    seg_pairs = {frozenset((o["from"], o["to"])) for o in sc.segments.values()}
    outward = {}                                       # side (a, b) -> outward unit normal in the drawing
    for sid, o in sc.segments.items():
        a, b = o["from"], o["to"]
        thirds = [n for poly in sc.polygons.values() for n in poly["vertices"]
                  if a in poly["vertices"] and b in poly["vertices"] and n not in (a, b)]
        thirds += [x for x in sc.points if x not in (a, b) and frozenset((a, x)) in seg_pairs
                   and frozenset((b, x)) in seg_pairs]
        A2, B2 = s2.points[a], s2.points[b]
        sides = {np.sign(cross2(B2 - A2, s2.points[x] - A2)) for x in thirds} - {0.0}
        if len(sides) == 1:                            # everything this side bounds lies on one side
            left_inside = sides.pop() > 0
            n = np.array([-(B2 - A2)[1], (B2 - A2)[0]])
            outward[(a, b)] = -n / np.linalg.norm(n) if left_inside else n / np.linalg.norm(n)
            if o.get("label") is not None and "label_side" not in o:
                o = dict(o, label_side="right" if left_inside else "left")
        s2.lines[sid] = {"kind": "segment", "p": s2.points[o["from"]], "q": s2.points[o["to"]]}
        s2.objects[sid] = {k: v for k, v in o.items() if k != "type"} | {"type": "segment", "id": sid}
        if s2.objects[sid].get("role") == "internal":   # 3D: never thinner than the base line width
            s2.objects[sid]["role"] = "given"
    for n, P in sc.points.items():                     # a point inside such a side: label outside it
        obj = s2.objects[n]
        if n in sc.vertex_of or "label_dir_deg" in obj or obj.get("label") is None:
            continue
        for (a, b), nrm in outward.items():
            A, B = sc.points[a], sc.points[b]
            t = float(np.dot(P - A, B - A) / np.dot(B - A, B - A))
            if 1e-6 < t < 1 - 1e-6 and np.linalg.norm(np.cross(B - A, P - A)) < 1e-9 * (1 + np.linalg.norm(B - A)):
                obj["label_dir_deg"] = math.degrees(math.atan2(nrm[1], nrm[0]))
                break
    for xid, (corners, faces, solid_) in sc.sections.items():
        o = sc.objects[xid]
        vis = solid_.visible_faces()
        pts2 = [project(p) for p in corners]
        if o.get("fill", True):                           # the cut surface carries the fill
            s2.polygons[xid] = pts2
            s2.objects[xid] = {"id": xid, "type": "polygon", "vertices": [], "outline": False,
                               "label": o.get("label"), "label_role": o.get("label_role", o.get("role", "given")),
                               "fill_color": o.get("fill_color")}
        elif o.get("label"):                              # an outline-only section names a plane: name in a free corner
            s2.plane_labels.append({"corners": pts2, "label": o["label"], "rotation": _side_rotation(corners),
                                    "role": o.get("label_role", "given"), "key": xid})
        for i, (p, q) in enumerate(zip(pts2, pts2[1:] + pts2[:1])):
            hidden = faces[i] is not None and faces[i] not in vis
            s2.paths.append({"pts": np.array([p, q]), "role": o.get("role", "given"), "dashed": hidden,
                             "weight": "primary", "key": xid})
    for cid, (c, r, o) in sc.circles3d.items():
        ts = np.linspace(0, 2 * math.pi, 241)
        pts3 = [circle_point(c, r, t) for t in ts]
        hid = [point_hidden(sc, p, o.get("on")) for p in pts3]
        if o.get("dashed"):
            hid = [True] * len(hid)
        run = [0]
        for i in range(1, len(ts)):
            run.append(i)
            if hid[i] != hid[run[0]] or i == len(ts) - 1:
                s2.paths.append({"pts": np.array([project(pts3[j]) for j in run]), "role": o.get("role", "given"),
                                 "dashed": hid[run[0]], "weight": "primary", "key": cid})
                run = [i]
    for plid, (corners, _) in sc.planes.items():
        o = sc.objects[plid]
        pts2 = [project(p) for p in corners] + [project(corners[0])]
        s2.paths.append({"pts": np.array(pts2), "role": o.get("role", "given"), "weight": "primary", "frame": True,
                         "key": plid})
        if o.get("label"):
            c2 = [project(p) for p in corners]
            side = c2[3] - c2[0]                         # a slanted side of the parallelogram
            # the letter is turned so its axis runs along the slanted sides (the renderer subtracts the
            # font's italic lean, which already tilts the letter to the right)
            s2.plane_labels.append({"corners": c2, "label": o["label"], "role": o.get("role", "given"), "key": plid,
                                    "rotation": math.degrees(math.atan2(side[1], side[0])) - 90})
    for pid, o in sc.polygons.items():
        if o.get("fill", True) is False and o.get("outline", True) is False:
            # a polygon drawn as nothing but a name stands for a plane (e.g. S = [ABCD]): name in a free corner
            if o.get("label"):
                corners3 = [sc.point(n) for n in o["vertices"]]
                s2.plane_labels.append({"corners": [s2.points[n] for n in o["vertices"]], "label": o["label"],
                                        "rotation": _side_rotation(corners3), "role": o.get("label_role", "given"),
                                        "key": pid})
            continue
        s2.polygons[pid] = [s2.points[n] for n in o["vertices"]]
        s2.objects[pid] = {k: v for k, v in o.items() if k != "type"} | {"type": "polygon", "id": pid}
    allpts = list(s2.points.values()) + [p for path in s2.paths if "pts" in path for p in np.asarray(path["pts"])]
    proj = np.array(allpts) if allpts else np.zeros((1, 2))
    extent = float(max(np.ptp(proj, axis=0))) or 1.0          # size of everything drawn; about 340 pt on the canvas
    for o in sc.angles:                 # the arc lies in the angle's own plane in space
        V, A, B = (sc.point(o[k]) for k in ("vertex", "from", "to"))
        u = _u(A - V)
        w = B - V
        w = _u(w - np.dot(w, u) * u)
        theta = math.radians(_angle(sc, o["vertex"], o["from"], o["to"]))
        deg = math.degrees(theta)
        narrow = 1 + 0.8 * min(1.0, max(0.0, (80 - deg) / 60))       # as in 2D: narrow angles get larger arcs
        rho = min(0.3 * min(np.linalg.norm(A - V), np.linalg.norm(B - V)), 0.06 * extent * narrow / 0.85)
        # an angle lying almost edge-on looks tiny in the drawing: enlarge it until its arc is clearly
        # visible, but keep it within its arms
        target = 0.05 * extent
        for _ in range(12):
            probe = np.array([project(V + rho * (math.cos(t) * u + math.sin(t) * w)) for t in np.linspace(0, theta, 9)])
            size = max(float(np.linalg.norm(p - project(V))) for p in probe)
            if size >= target or rho >= 0.45 * min(np.linalg.norm(A - V), np.linalg.norm(B - V)):
                break
            rho *= 1.2
        ts = np.linspace(0, theta, 60)
        arc = np.array([project(V + rho * (math.cos(t) * u + math.sin(t) * w)) for t in ts])
        right = abs(math.degrees(theta) - 90) < 1e-3 and o.get("mark", "auto") != "arc"
        s2.paths.append({"pts": arc, "role": o.get("role", "given"), "key": o.get("id")})
        mid = V + rho * (math.cos(theta / 2) * u + math.sin(theta / 2) * w)
        if right:
            s2.paths.append({"dot": project(V + 0.5 * rho * (math.cos(theta / 2) * u + math.sin(theta / 2) * w)),
                             "role": o.get("role", "given"), "key": o.get("id")})
        lab = o.get("label")
        if lab is not None:
            text = f"{math.degrees(theta):.1f}".rstrip("0").rstrip(".") + r"\degree" if lab == "value" else lab
            out = _u(project(mid) - project(V)) if np.linalg.norm(project(mid) - project(V)) > 1e-9 else np.array([1, 0])
            s2.free_labels.append({"anchor": project(mid), "dir": out, "label": text, "role": o.get("role", "given"),
                                   "key": o.get("id")})
    return s2
