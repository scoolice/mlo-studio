"""Walls MLO Studio makes itself.

Two kinds, both built into the interior's files:

  * Wall types (Project.walls: name -> meshgen.Wall settings), placed like
    any prop: an entity whose archetype is the wall type's name. That entity
    only says where the wall is: the wall itself is built into the room
    models below, with its own holes, so the entity isn't written out.
  * Rooms with make_walls get walls, a floor and a ceiling. Walls are centred
    on the room's edges, so two rooms side by side share one wall, and every
    opening (Project.openings: doorways and windows, separate from portals)
    on a wall's line is a hole through it. Each room gets a model of
    what is seen from inside it (GTA draws a room's models only while the
    room is visible), and what is seen from outside goes in an exterior model
    in limbo. Their entities are added when the .ytyp is written
    (shell_entities): they aren't props to edit.

Doors and windows are openings (Project.openings) in either kind of wall.

From them this writes, as CodeWalker XML:

  * a model per room shell and the exterior (.ydr.xml, with MLO Studio's
    plaster as a .dds). Each surface (a room's walls, floor and ceiling, and
    the outside) can use a game texture instead (Room.walls_tex...), and
    texture areas (Project.texture_areas) repaint the parts of them inside
    their box, cutting faces at the box's sides (painted). A model
    can only look in one game texture dictionary, so a shell using two gets a
    second model (<shell>_2) for the other's surfaces,
  * <interior>_walls.ytyp.xml defining those models as archetypes,
  * the interior's collision (<interior>.ybn.xml, linked by the MLO's
    physicsDictionary), built from where everything is now, so it follows
    the walls when they move,
  * for the 3D view only, a preview copy of that collision in world space
    (<interior>_preview.ybn.xml). CodeWalker only draws the collision of
    interiors that are already in the game, so it would never show a new
    interior's; this copy it draws as ordinary map collision.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import Callable

from . import buildings, meshgen
from .model import LIMBO, Entity, Opening, Project

TEXTURE = "mlos_plaster"
PLASTER = ("", TEXTURE, 1.0)  # a surface: (game texture dictionary, texture, metres per repeat)
SURFACES = ("walls", "floor", "ceiling")
LOD_DIST = 100.0
SLAB = 0.1      # collision thickness under floors and over ceilings
ON_LINE = 0.01  # how far off a wall's middle a portal may be and still cut it


# ------------------------------------------------------------------ wall types
def wall_types(p: Project) -> dict:
    return {name: meshgen.Wall(**settings) for name, settings in p.walls.items()}


def wall_entities(p: Project):
    """(entity, Wall) for each wall placed in the interior."""
    types = {n.lower(): w for n, w in wall_types(p).items()}
    return [(e, types[e.archetype.lower()]) for e in p.entities if e.archetype.lower() in types]


def wall_of(p: Project, e):
    """The Wall an entity places, or None for an ordinary prop."""
    for name, settings in p.walls.items():
        if name.lower() == e.archetype.lower():
            return meshgen.Wall(**settings)
    return None


def rotate3(q, rx: float, ry: float, rz: float):
    """A point turned rx degrees around X, then ry around Y, then rz around Z."""
    x, y, z = q
    if rx:
        a = math.radians(rx)
        y, z = y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)
    if ry:
        a = math.radians(ry)
        x, z = x * math.cos(a) + z * math.sin(a), -x * math.sin(a) + z * math.cos(a)
    if rz:
        a = math.radians(rz)
        x, y = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
    return (x, y, z)


def unrotate3(q, rx: float, ry: float, rz: float):
    """rotate3 undone."""
    x, y, z = q
    if rz:
        a = math.radians(-rz)
        x, y = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
    if ry:
        a = math.radians(-ry)
        x, z = x * math.cos(a) + z * math.sin(a), -x * math.sin(a) + z * math.cos(a)
    if rx:
        a = math.radians(-rx)
        y, z = y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)
    return (x, y, z)


def wall_place(e):
    """(place, turn) for a placed wall: its own space (X along it, Y across,
    Z up from its base corner) to the interior's, for points and directions."""
    rx, ry, rz = getattr(e, "rot_x", 0.0), getattr(e, "rot_y", 0.0), e.heading
    place = lambda q: tuple(a + b for a, b in zip(rotate3(q, rx, ry, rz), (e.x, e.y, e.z)))
    turn = lambda n: rotate3(n, rx, ry, rz)
    return place, turn


def wall_local(e, pt):
    """A point in the interior's space, in a placed wall's own space."""
    return unrotate3((pt[0] - e.x, pt[1] - e.y, pt[2] - e.z),
                     getattr(e, "rot_x", 0.0), getattr(e, "rot_y", 0.0), e.heading)


def _openings_through(p: Project, e, wall, frames_too=True):
    """The openings lying on a placed wall, in its own space: holes
    (x1, z1, x2, z2) and, deeper than the wall, framed holes (..., depth).
    On a turned-over wall, the part of the opening's box the wall's face
    would see."""
    t = wall.thickness
    holes, frames = [], []
    unframed = buildings.on_buildings(p)
    for o in p.openings:
        zlo, zhi = min(o.z1, o.z2), max(o.z1, o.z2)
        mid = (zlo + zhi) / 2
        (a1, b1, _), (a2, b2, _) = (wall_local(e, (x, y, mid)) for x, y in ((o.x1, o.y1), (o.x2, o.y2)))
        if abs(b1 - t / 2) > t / 2 + ON_LINE or abs(b2 - t / 2) > t / 2 + ON_LINE \
                or abs(a2 - a1) <= meshgen.EPS:
            continue
        corners = [wall_local(e, (x, y, z)) for x, y in ((o.x1, o.y1), (o.x2, o.y2)) for z in (zlo, zhi)]
        h1, h2 = sorted((a1, a2))
        hole = (h1, min(c[2] for c in corners), h2, max(c[2] for c in corners))
        if o.depth > t + meshgen.EPS and frames_too and id(o) not in unframed:
            frames.append(hole + (o.depth,))
        else:
            holes.append(hole)
    return holes, frames


def placed_piece(p: Project, e, wall) -> "Piece":
    """A placed wall as a Piece, with a hole wherever an opening lies on it
    (and the wall type's own door, in projects from before openings)."""
    holes, frames = _openings_through(p, e, wall)
    own = wall.slab()
    slab = meshgen.Slab(own.length, own.z1, own.z2, own.y1, own.y2,
                        _no_overlaps(own.holes + holes), frames)
    return Piece(slab, *wall_place(e))


def placed_pieces(p: Project) -> list:
    return [placed_piece(p, e, wall) for e, wall in wall_entities(p)]


def footprints(p: Project, e, wall) -> list:
    """For drawing: each solid part of a placed wall as (corners, z1, z2,
    on_floor, box): its outline seen from above in the interior's (x, y)
    (4 corners when upright), its lowest and highest points, and its 8
    corners in the interior's space."""
    piece = placed_piece(p, e, wall)
    out = []
    for x1, y1, z1, x2, y2, z2 in piece.slab.solid_boxes():
        box = [piece.place((x, y, z)) for z in (z1, z2) for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2))]
        if getattr(e, "rot_x", 0.0) or getattr(e, "rot_y", 0.0):
            corners = convex_hull([c[:2] for c in box])
        else:
            corners = [c[:2] for c in box[:4]]
        zs = [c[2] for c in box]
        out.append((corners, min(zs), max(zs), z1 <= piece.slab.z1 + meshgen.EPS, box))
    return out


def convex_hull(pts) -> list:
    """Convex hull of 2D points, counter-clockwise."""
    pts = sorted(set((round(x, 9), round(y, 9)) for x, y in pts))
    if len(pts) < 3:
        return pts

    def half(seq):
        h = []
        for q in seq:
            while len(h) >= 2 and ((h[-1][0] - h[-2][0]) * (q[1] - h[-2][1])
                                   - (h[-1][1] - h[-2][1]) * (q[0] - h[-2][0])) <= 0:
                h.pop()
            h.append(q)
        return h
    lower, upper = half(pts), half(reversed(pts))
    return lower[:-1] + upper[:-1]


def doors_to_openings(p: Project) -> int:
    """Wall types used to have a door of their own. Turns each placed wall's
    door into an opening in the same place, then drops the types' doors.
    Returns how many openings it made."""
    made = 0
    for name, s in p.walls.items():
        if s.get("door_x") is None:
            continue
        for e in p.entities:
            if e.archetype.lower() != name.lower():
                continue
            mid = s["thickness"] / 2
            a = _turn((s["door_x"], mid, 0.0), e.heading, (e.x, e.y, e.z))
            b = _turn((s["door_x"] + s["door_width"], mid, 0.0), e.heading, (e.x, e.y, e.z))
            p.openings.append(Opening(a[0], a[1], b[0], b[1], e.z, e.z + s["door_height"],
                                      depth=s["thickness"]))
            made += 1
        s["door_x"] = None
    return made


def _turn(pt, deg, offset):
    a = math.radians(deg)
    x, y, z = pt
    return (offset[0] + x * math.cos(a) - y * math.sin(a),
            offset[1] + x * math.sin(a) + y * math.cos(a), offset[2] + z)


# ------------------------------------------------------------------ room walls
def walled_rooms(p: Project):
    return [r for r in p.rooms if r.make_walls]


def room_wall_parts(p: Project) -> list:
    """For drawing: each solid part of the rooms' walls as (corners, z1, z2,
    on_floor), the 4 corners in the interior's (x, y); on_floor is False for
    the parts over doorways."""
    out = []
    for piece in room_pieces(p):
        for x1, y1, z1, x2, y2, z2 in piece.slab.solid_boxes():
            corners = [piece.place((x, y, 0.0))[:2] for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2))]
            out.append((corners, z1, z2, z1 <= piece.slab.z1 + meshgen.EPS))
    for j in _joints(p).values():
        out.append((j.corners, j.z1, j.z2, True))
    return out


@dataclass
class Piece:
    """A straight run of wall (a room's, or a placed one): a Slab in its own
    space (X along the wall, Y across it), and how to put points and normals
    into the interior's space."""
    slab: meshgen.Slab
    place: Callable
    turn: Callable


def _edges(p: Project):
    """Every walled room's edges as (axis, line, a1, a2, z1, z2): along X
    ("x", at y = line), along Y ("y", at x = line), or at an angle ("a",
    line = (dx, dy, c): the direction and the distance c of the line from
    the origin, measured along the direction's left normal (-dy, dx));
    a1 < a2 are positions along the line."""
    out = []
    for r in walled_rooms(p):
        (x1, y1, z1), (x2, y2, z2) = r.bounds()
        if not r.shaped:
            out += [("x", y1, x1, x2, z1, z2), ("x", y2, x1, x2, z1, z2),
                    ("y", x1, y1, y2, z1, z2), ("y", x2, y1, y2, z1, z2)]
            continue
        pts = r.corners()
        for a, b in zip(pts, pts[1:] + pts[:1]):
            axis, line, a1, a2 = _line_of(a, b)
            out.append((axis, line, min(a1, a2), max(a1, a2), z1, z2))
    return out


ANGLE_EPS = 1e-4  # an edge closer than this to along X or Y counts as along it


def _line_of(a, b):
    """The line an edge lies on, in _edges' terms: (axis, line, a1, a2),
    where a1 and a2 are where a and b are along it."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy)
    dx, dy = dx / L, dy / L
    if abs(dy) < ANGLE_EPS:
        return "x", (a[1] + b[1]) / 2, a[0], b[0]
    if abs(dx) < ANGLE_EPS:
        return "y", (a[0] + b[0]) / 2, a[1], b[1]
    if dx < 0:  # one direction per line, so rooms on both sides share it
        dx, dy = -dx, -dy
    dx, dy = round(dx, 6), round(dy, 6)
    c = round(-dy * a[0] + dx * a[1], 4)
    return "a", (dx, dy, c), dx * a[0] + dy * a[1], dx * b[0] + dy * b[1]


def _line_frame(axis, line):
    """A line's direction d, left normal n and the point at 0 along it."""
    if axis == "x":
        return (1.0, 0.0), (0.0, 1.0), (0.0, line)
    if axis == "y":  # local X is +Y, local Y is -X (as room_pieces has always made them)
        return (0.0, 1.0), (-1.0, 0.0), (line, 0.0)
    dx, dy, c = line
    return (dx, dy), (-dy, dx), (-dy * c, dx * c)


def _key(axis, line):
    return (axis, round(line, 4) if axis != "a" else line)


@dataclass
class Joint:
    """Where a shaped room's wall turns at an angle other than 90 degrees:
    both walls stop short by `cut` and this piece fills the corner (a mitre,
    as a picture frame's corners). corners: (x, y) counter-clockwise."""
    corners: list
    z1: float
    z2: float
    cut: float
    faces: list  # the outside faces: (a, b, outward normal), a to b counter-clockwise


def _joints(p: Project) -> dict:
    """(corner, line key) -> Joint, for each corner of a walled shaped room
    where an edge at an angle meets another edge. Both walls meeting there
    are cut short by the joint's `cut` (see room_pieces)."""
    t = p.wall_thickness / 2
    out = {}
    for r in walled_rooms(p):
        if not r.shaped:
            continue
        pts = r.corners()
        n = len(pts)
        for i in range(n):
            a, v, b = pts[i - 1], pts[i], pts[(i + 1) % n]
            ka, kb = _line_of(a, v), _line_of(v, b)
            if ka[0] != "a" and kb[0] != "a":
                continue  # two edges along X or Y: the usual corner (room_pieces)
            da = _unit(a, v)
            db = _unit(v, b)
            turn = da[0] * db[1] - da[1] * db[0]
            if abs(turn) < 1e-6:
                continue  # straight on
            na, nb = (-da[1], da[0]), (-db[1], db[0])
            s = -1.0 if turn > 0 else 1.0  # the outside of the turn
            k = 1.0 + na[0] * nb[0] + na[1] * nb[1]
            miter = ((na[0] + nb[0]) / k * t, (na[1] + nb[1]) / k * t)
            cut = abs(miter[0] * da[0] + miter[1] * da[1])
            inner = (v[0] - s * miter[0], v[1] - s * miter[1])
            outer = (v[0] + s * miter[0], v[1] + s * miter[1])
            a_out = (v[0] - cut * da[0] + s * na[0] * t, v[1] - cut * da[1] + s * na[1] * t)
            b_out = (v[0] + cut * db[0] + s * nb[0] * t, v[1] + cut * db[1] + s * nb[1] * t)
            quad = [inner, a_out, outer, b_out]
            if _area(quad) < 0:
                quad.reverse()
            faces = [(a_out, outer, (s * na[0], s * na[1])), (outer, b_out, (s * nb[0], s * nb[1]))]
            if s > 0:  # keep each face counter-clockwise seen from outside
                faces = [(y, x, nrm) for x, y, nrm in faces]
            (_, _, z1), (_, _, z2) = r.bounds()
            j = Joint(quad, z1, z2, cut, faces)
            for kind in (ka, kb):
                out[(round(v[0], 4), round(v[1], 4), _key(kind[0], kind[1]))] = j
    return out


def _unit(a, b):
    L = math.dist(a, b)
    return ((b[0] - a[0]) / L, (b[1] - a[1]) / L)


def _area(pts):
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1])) / 2


def _point_on(axis, line, a):
    d, _, o = _line_frame(axis, line)
    return (o[0] + a * d[0], o[1] + a * d[1])


def room_pieces(p: Project) -> list[Piece]:
    """The walls of the walled rooms: one run per stretch of line with the
    same height, with holes where openings lie on it. The ends of runs along
    X stick out by half the thickness, filling the outside corners (runs
    along Y end inside them). Where a shaped room turns at another angle,
    both runs stop short and a Joint fills the corner."""
    t = p.wall_thickness
    joints = _joints(p)
    unframed = buildings.on_buildings(p)
    lines: dict = {}
    for axis, line, a1, a2, z1, z2 in _edges(p):
        lines.setdefault(_key(axis, line), []).append((a1, a2, z1, z2))
    pieces = []
    for (axis, line), spans in sorted(lines.items(), key=lambda kv: kv[0]):  # each axis sorts by its own kind of line
        cuts = sorted({v for s in spans for v in s[:2]})
        runs = []  # [a1, a2, z1, z2]
        for a, b in zip(cuts, cuts[1:]):
            cover = [s for s in spans if s[0] <= a + meshgen.EPS and s[1] >= b - meshgen.EPS]
            if b - a <= meshgen.EPS or not cover:
                continue
            z1, z2 = min(s[2] for s in cover), max(s[3] for s in cover)
            if runs and abs(runs[-1][1] - a) <= meshgen.EPS and runs[-1][2:] == [z1, z2]:
                runs[-1][1] = b
            else:
                runs.append([a, b, z1, z2])
        for i, (a1, a2, z1, z2) in enumerate(runs):
            free1 = i == 0 or abs(runs[i - 1][1] - a1) > meshgen.EPS
            free2 = i == len(runs) - 1 or abs(runs[i + 1][0] - a2) > meshgen.EPS
            j1 = _joint_at(joints, axis, line, a1) if free1 else None
            j2 = _joint_at(joints, axis, line, a2) if free2 else None
            if j1:
                a1 += j1.cut
            elif axis == "x" and free1:  # free ends stick out to fill the corners
                a1 -= t / 2
            if j2:
                a2 -= j2.cut
            elif axis == "x" and free2:
                a2 += t / 2
            holes, frames = [], []
            for o in openings_on(p, axis, line):
                h1, h2 = sorted(_along(axis, line, o))
                hole = (h1 - a1, min(o.z1, o.z2), h2 - a1, max(o.z1, o.z2))
                if o.depth > t + meshgen.EPS and id(o) not in unframed:
                    frames.append(hole + (o.depth,))
                else:
                    holes.append(hole)
            slab = meshgen.Slab(a2 - a1, z1, z2, -t / 2, t / 2, _no_overlaps(holes), frames)
            d, n, o = _line_frame(axis, line)
            place = lambda q, a1=a1, d=d, n=n, o=o: (o[0] + (a1 + q[0]) * d[0] + q[1] * n[0],
                                                     o[1] + (a1 + q[0]) * d[1] + q[1] * n[1], q[2])
            turn = lambda v, d=d, n=n: (v[0] * d[0] + v[1] * n[0], v[0] * d[1] + v[1] * n[1], v[2])
            pieces.append(Piece(slab, place, turn))
    return pieces


def _joint_at(joints, axis, line, a):
    x, y = _point_on(axis, line, a)
    return joints.get((round(x, 4), round(y, 4), _key(axis, line)))


def _along(axis, line, o):
    """Where an opening's two ends are along a wall line."""
    d, _, _ = _line_frame(axis, line)
    return [x * d[0] + y * d[1] for x, y in ((o.x1, o.y1), (o.x2, o.y2))]


def openings_on(p: Project, axis: str, line) -> list:
    """The openings lying on a wall line (within the wall's thickness), with
    some width."""
    t = p.wall_thickness
    d, n, org = _line_frame(axis, line)
    out = []
    for o in p.openings:
        across = [(x - org[0]) * n[0] + (y - org[1]) * n[1] for x, y in ((o.x1, o.y1), (o.x2, o.y2))]
        if all(abs(c) <= t / 2 + ON_LINE for c in across) and o.width > meshgen.EPS:
            out.append(o)
    return out


def stray_openings(p: Project) -> list:
    """Openings that aren't on any wall (a room's or a placed one), so cut
    nothing."""
    lines = {_key(axis, line) for axis, line, *_ in _edges(p)}
    cut = {id(o) for axis, line in lines for o in openings_on(p, axis, line)}
    for e, wall in wall_entities(p):
        holes, _ = _openings_through(p, e, wall, frames_too=False)
        if holes:  # which ones: test each on its own
            for o in p.openings:
                if _openings_through(_only(p, o), e, wall)[0]:
                    cut.add(id(o))
    return [o for o in p.openings if id(o) not in cut]


def opening_under(p: Project, pt):
    """The opening a portal sits on: parallel to it, within a wall's
    thickness of its line, overlapping it the most."""
    L = pt.length
    if L <= meshgen.EPS:
        return None
    ux, uy = (pt.x2 - pt.x1) / L, (pt.y2 - pt.y1) / L
    best, most = None, meshgen.EPS
    for o in p.openings:
        reach = max(o.depth, p.wall_thickness) / 2 + ON_LINE
        ends = [((x - pt.x1) * ux + (y - pt.y1) * uy, (y - pt.y1) * ux - (x - pt.x1) * uy)
                for x, y in ((o.x1, o.y1), (o.x2, o.y2))]
        if any(abs(across) > reach for _, across in ends):
            continue
        a1, a2 = sorted(a for a, _ in ends)
        overlap = min(a2, L) - max(a1, 0.0)
        if overlap > most:
            best, most = o, overlap
    return best


def _only(p: Project, o) -> Project:
    """The project with just one opening, to test that opening alone."""
    q = Project(wall_thickness=p.wall_thickness)
    q.openings = [o]
    return q


def _no_overlaps(holes):
    """Holes must not overlap (Slab): where two do, keep one box around both."""
    out = []
    for h in sorted(holes):
        if out and h[0] < out[-1][2] - meshgen.EPS and h[1] < out[-1][3] and h[3] > out[-1][1]:
            o = out[-1]
            out[-1] = (min(o[0], h[0]), min(o[1], h[1]), max(o[2], h[2]), max(o[3], h[3]))
        else:
            out.append(h)
    return out


def _room_at(p: Project, pt):
    """The room a point is in (inside its shape, its edges included): a
    wall face seen from there goes in that room's model."""
    x, y, z = pt
    for r in p.rooms:
        (_, _, z1), (_, _, z2) = r.bounds()
        if z1 - meshgen.EPS <= z <= z2 + meshgen.EPS and r.contains_xy(x, y, meshgen.EPS):
            return r
    return None


def surface(tex) -> tuple:
    """A texture choice (Room.walls_tex...) as (txd, texture, size): a game
    texture, or MLO Studio's plaster, at `size` metres per repeat."""
    size = 1.0
    if tex:
        try:
            size = max(float(tex.get("size") or 1.0), 0.01)
        except (TypeError, ValueError):
            pass
        if tex.get("txd") and tex.get("name"):
            return (tex["txd"].lower(), tex["name"], size)
    return ("", TEXTURE, size)


def surface_of(p: Project, key: str, kind: str) -> tuple:
    """The surface of a room's (key: its id) walls, floor or ceiling, or of
    everything outside (LIMBO)."""
    if key == LIMBO:
        return surface(p.exterior_tex)
    r = p.room_by_id(key)
    return surface(getattr(r, f"{kind}_tex") if r else None)


# ------------------------------------------------------------------ texture areas
# A face is a flat convex polygon: [((x, y, z), (u, v)), ...]. Texture areas
# (Project.texture_areas) cut faces along their box's sides; the parts inside
# get the area's texture.
def _solid(poly) -> list:
    """The polygon, or [] if it has (next to) no area left."""
    if len(poly) < 3:
        return []
    a = poly[0][0]
    n = [0.0, 0.0, 0.0]
    for (b, _), (c, _) in zip(poly[1:], poly[2:]):
        u, v = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
        n = [n[0] + u[1] * v[2] - u[2] * v[1], n[1] + u[2] * v[0] - u[0] * v[2],
             n[2] + u[0] * v[1] - u[1] * v[0]]
    return poly if math.hypot(*n) / 2 > 1e-8 else []


def _split(poly, axis: int, at: float, above: bool):
    """A face cut by the plane coordinate[axis] == at: (the part on the kept
    side, >= at if `above`, else <= at; the part on the other), each [] if
    there's none. Points on the plane count as both."""
    def side(v):
        s = v[0][axis] - at
        return 0.0 if abs(s) <= meshgen.EPS else (s if above else -s)
    kept, other = [], []
    for a, b in zip(poly, poly[1:] + poly[:1]):
        da, db = side(a), side(b)
        if da >= 0:
            kept.append(a)
        if da <= 0:
            other.append(a)
        if da * db < 0:  # the edge crosses: a new point on both sides
            t = da / (da - db)
            v = (tuple(pa + (pb - pa) * t for pa, pb in zip(a[0], b[0])),
                 tuple(ua + (ub - ua) * t for ua, ub in zip(a[1], b[1])))
            kept.append(v)
            other.append(v)
    return _solid(kept), _solid(other)


def _clip_box(poly, box):
    """(the part of a face inside the box or [], [the parts outside])."""
    (x1, y1, z1), (x2, y2, z2) = box
    inside, outside = poly, []
    for axis, lo, hi in ((0, x1, x2), (1, y1, y2), (2, z1, z2)):
        for at, above in ((lo, True), (hi, False)):
            inside, out = _split(inside, axis, at, above)
            if out:
                outside.append(out)
            if not inside:
                return [], [poly]
    return inside, outside


def painted(p: Project, key: str, kind: str, poly) -> list:
    """A face of a room's walls, floor or ceiling (key: its id; LIMBO and any
    kind: the outside) as [(surface, polygon)]: cut where texture areas for
    that target cover it, the last one drawn on top."""
    base = surface_of(p, key, kind)
    target = "exterior" if key == LIMBO else kind
    areas = [a for a in reversed(p.texture_areas) if target in a.targets]
    out, rest = [], [poly]
    for a in areas:
        left = []
        for q in rest:
            inside, outside = _clip_box(q, a.bounds())
            if inside:
                out.append((surface(a.tex), inside))
            left += outside
        rest = left
    return out + [(base, q) for q in rest]


def shell_parts(p: Project) -> dict:
    """room id (LIMBO for the outside) -> {surface: Mesh} of what is seen
    from there, with each surface's UVs at its size."""
    out: dict = {}

    def add(key, corners, normal, uvs, kind="walls"):
        for s, poly in painted(p, key, kind, list(zip(corners, uvs))):
            m = out.setdefault(key, {}).setdefault(s, meshgen.Mesh())
            pts = [c for c, _ in poly]
            tex = [(u / s[2], v / s[2]) for _, (u, v) in poly]
            if len(poly) == 4:
                m.quad(pts, normal, tex)
            else:  # a triangle, or a cut face: a fan (faces are convex)
                for i in range(1, len(poly) - 1):
                    m.tri([pts[0], pts[i], pts[i + 1]], normal, [tex[0], tex[i], tex[i + 1]])

    def face(key, kind, *args):
        m = meshgen.Mesh()
        meshgen._face(m, *args)
        for corners, normal, uvs in m.quads():
            add(key, corners, normal, uvs, kind)

    def polygon(key, kind, pts, z, up):
        """A flat polygon (meshgen.flat_polygon), on that surface at its size."""
        tmp = meshgen.Mesh()
        meshgen.flat_polygon(tmp, pts, z, up)
        for i in range(0, len(tmp.positions), 3):
            add(key, tmp.positions[i:i + 3], tmp.normals[i], tmp.uvs[i:i + 3], kind)

    for piece in room_pieces(p) + placed_pieces(p):
        for corners, normal, uvs in piece.slab.mesh(bottom=True).quads():
            end = normal[2] != 0  # its top or bottom (in its own space: it may be turned over)
            corners = [piece.place(c) for c in corners]
            normal = piece.turn(normal)
            centre = tuple(sum(c[i] for c in corners) / 4 for i in range(3))
            probe = tuple(centre[i] + normal[i] * 0.02 for i in range(3))
            r = _room_at(p, probe)
            if r is not None and r.make_walls and end:
                continue  # a wall's top or bottom under a floor or ceiling: covered by it
            add(r.id if r else LIMBO, corners, normal, uvs)
    for j in {id(j): j for j in _joints(p).values()}.values():
        for a, b, (nx, ny) in j.faces:
            corners = [(a[0], a[1], j.z1), (b[0], b[1], j.z1), (b[0], b[1], j.z2), (a[0], a[1], j.z2)]
            u = lambda q: q[0] * -ny + q[1] * nx  # along the face
            mid = ((a[0] + b[0]) / 2 + nx * 0.02, (a[1] + b[1]) / 2 + ny * 0.02, (j.z1 + j.z2) / 2)
            r = _room_at(p, mid)
            add(r.id if r else LIMBO, corners, (nx, ny, 0.0), [(u(c), -c[2]) for c in corners])
        for z, up in ((j.z2, True), (j.z1, False)):
            r = _room_at(p, (*_centre(j.corners), z + (0.02 if up else -0.02)))
            if r is None or not r.make_walls:
                polygon(r.id if r else LIMBO, "walls", j.corners, z, up)
    rooms = walled_rooms(p)
    for r in rooms:
        (x1, y1, z1), (x2, y2, z2) = r.bounds()
        if r.shaped:
            _shaped_floor_and_roof(p, r, polygon, rooms)
            continue
        face(r.id, "floor", 2, 1, z1, x1, x2, y1, y2)
        face(r.id, "ceiling", 2, -1, z2, x1, x2, y1, y2)
        # From outside: the underside and the roof, up to the walls (whose own
        # bottoms and tops cover the rest), unless another walled room sits
        # right there (its own floor or ceiling is in that place).
        t = p.wall_thickness / 2
        if not _stacked(rooms, r, below=True):
            face(LIMBO, "walls", 2, -1, z1, x1 + t, x2 - t, y1 + t, y2 - t)
        if not _stacked(rooms, r, below=False):
            face(LIMBO, "walls", 2, 1, z2, x1 + t, x2 - t, y1 + t, y2 - t)
    order = [r.id for r in p.rooms] + [LIMBO]  # rooms in their order, then the outside
    return {k: out[k] for k in order if k in out}


def shell_meshes(p: Project) -> dict:
    """room id (LIMBO for the outside) -> Mesh of what is seen from there."""
    return {k: meshgen.joined(parts.values()) for k, parts in shell_parts(p).items()}


@dataclass
class ShellModel:
    name: str
    key: str      # the room's id, or LIMBO
    txd: str      # the game texture dictionary its archetype names, "" for none
    parts: dict   # surface -> Mesh


def shell_models(p: Project) -> list[ShellModel]:
    """The models write_xml makes: a shell's, plus one per extra game
    texture dictionary it uses (plaster goes in the first)."""
    out = []
    for key, parts in shell_parts(p).items():
        txds = sorted({s[0] for s in parts if s[0]}) or [""]
        base = shell_name(p, key)
        for i, txd in enumerate(txds):
            mine = {s: m for s, m in parts.items() if s[0] == txd or (i == 0 and not s[0])}
            out.append(ShellModel(base if i == 0 else f"{base}_{i + 1}", key, txd, mine))
    return out


def _centre(pts):
    return (sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts))


def offset_outline(pts, d: float) -> list:
    """A counter-clockwise outline moved out by d (in for a negative d), with
    mitred corners: each corner where its two moved edges meet."""
    out = []
    n = len(pts)
    for i in range(n):
        da, db = _unit(pts[i - 1], pts[i]), _unit(pts[i], pts[(i + 1) % n])
        na, nb = (da[1], -da[0]), (db[1], -db[0])  # outward (right-hand) normals
        k = 1.0 + na[0] * nb[0] + na[1] * nb[1]
        out.append((pts[i][0] + (na[0] + nb[0]) / k * d, pts[i][1] + (na[1] + nb[1]) / k * d))
    return out


def _shaped_floor_and_roof(p: Project, r, polygon, rooms) -> None:
    """A shaped room's floor and ceiling, and from outside its underside and
    roof inside the walls (as for a plain room). `polygon(key, kind, pts, z,
    up)` adds one on a surface (shell_parts)."""
    (_, _, z1), (_, _, z2) = r.bounds()
    pts = r.corners()
    polygon(r.id, "floor", pts, z1, True)
    polygon(r.id, "ceiling", pts, z2, False)
    inner = offset_outline(pts, -p.wall_thickness / 2)
    if not _stacked(rooms, r, below=True):
        polygon(LIMBO, "walls", inner, z1, False)
    if not _stacked(rooms, r, below=False):
        polygon(LIMBO, "walls", inner, z2, True)


def _stacked(rooms, r, below: bool) -> bool:
    (x1, y1, z1), (x2, y2, z2) = r.bounds()
    for o in rooms:
        if o is r:
            continue
        (a1, b1, c1), (a2, b2, c2) = o.bounds()
        touching = abs(c2 - z1) <= meshgen.EPS if below else abs(c1 - z2) <= meshgen.EPS
        if touching and a1 < x2 and a2 > x1 and b1 < y2 and b2 > y1:
            return True
    return False


def shell_name(p: Project, key: str) -> str:
    """The model name of a room's shell (by its position in the list), or
    of the exterior."""
    if key == LIMBO:
        return f"{p.name}_exterior"
    i = next(n for n, r in enumerate(p.rooms, 1) if r.id == key)
    return f"{p.name}_room{i}"


def shell_entities(p: Project) -> list:
    """The entities that place the room shells, at the interior's origin, each
    in its room (the exterior in limbo). Added when the .ytyp is written."""
    return [Entity(m.name, 0.0, 0.0, 0.0, lod_dist=p.lod_dist, room=m.key, id=f"shell:{m.name}")
            for m in shell_models(p)]


# ------------------------------------------------------------------ files
def has_walls(p: Project) -> bool:
    return bool(wall_entities(p) or walled_rooms(p))


def model_names(p: Project) -> list[str]:
    """Every model write_xml makes: the room shells and the exterior (placed
    walls are built into them)."""
    return [m.name for m in shell_models(p)]


def collision_name(p: Project) -> str:
    """The interior's collision file: the project's own setting, or for
    generated walls the interior's name (as Rockstar names theirs)."""
    return p.collision or (p.name if has_walls(p) else "")


def ytyp_name(p: Project) -> str:
    return f"{p.name}_walls"


def collision_boxes(p: Project, world: bool = False) -> list:
    """Every generated wall's, floor's and ceiling's boxes (4 vertices each),
    in the interior's space, or in the world where the interior is placed."""
    def to_world(pt):
        return _turn(pt, p.heading, (p.pos_x, p.pos_y, p.pos_z)) if world else pt
    out = []
    for piece in room_pieces(p) + placed_pieces(p):
        place = lambda pt, piece=piece: to_world(piece.place(pt))
        out += [meshgen.box_corners(b, place) for b in piece.slab.solid_boxes()]
    t = p.wall_thickness / 2
    for r in walled_rooms(p):
        if r.shaped:
            continue  # collision_triangles
        (x1, y1, z1), (x2, y2, z2) = r.bounds()
        for box in ((x1 - t, y1 - t, z1 - SLAB, x2 + t, y2 + t, z1),
                    (x1 - t, y1 - t, z2, x2 + t, y2 + t, z2 + SLAB)):
            out.append(meshgen.box_corners(box, to_world))
    return out


def collision_triangles(p: Project, world: bool = False) -> list:
    """Collision for what boxes can't do: shaped rooms' floors and ceilings,
    and the corner joints of their walls."""
    def to_world(pt):
        return _turn(pt, p.heading, (p.pos_x, p.pos_y, p.pos_z)) if world else pt
    out = []
    for r in walled_rooms(p):
        if not r.shaped:
            continue
        (_, _, z1), (_, _, z2) = r.bounds()
        outer = offset_outline(r.corners(), p.wall_thickness / 2)
        out += meshgen.prism_triangles(outer, z1 - SLAB, z1, to_world)
        out += meshgen.prism_triangles(outer, z2, z2 + SLAB, to_world)
    for j in {id(j): j for j in _joints(p).values()}.values():
        out += meshgen.prism_triangles(j.corners, j.z1, j.z2, to_world)
    return out


def write_xml(p: Project, xml_dir: str, preview: bool = False) -> list[str]:
    """Writes the generated files into xml_dir. Returns the XML paths in
    CodeWalker's load order (models, collisions, archetypes); none without
    walls. The textures go next to them, where conversion looks."""
    models = shell_models(p)
    if not models:
        return []
    os.makedirs(xml_dir, exist_ok=True)
    with open(os.path.join(xml_dir, TEXTURE + ".dds"), "wb") as fh:
        fh.write(meshgen.plaster_dds())
    files = [(f"{m.name}.ydr", meshgen.ydr_xml(m.name, [(mesh, s[1], not s[0]) for s, mesh in m.parts.items()]))
             for m in models]
    boxes, tris = collision_boxes(p), collision_triangles(p)
    if boxes or tris:
        files.append((f"{collision_name(p)}.ybn", meshgen.ybn_xml(boxes, triangles=tris)))
        if preview:
            files.append((f"{p.name}_preview.ybn", meshgen.ybn_xml(
                collision_boxes(p, world=True), triangles=collision_triangles(p, world=True))))
    files.append((f"{ytyp_name(p)}.ytyp", meshgen.archetype_ytyp_xml(
        ytyp_name(p), [(m.name, meshgen.joined(m.parts.values()), LOD_DIST, m.txd) for m in models])))
    paths = []
    for fn, text in files:
        paths.append(os.path.join(xml_dir, fn + ".xml"))
        with open(paths[-1], "w", encoding="utf-8") as fh:
            fh.write(text)
    return paths
