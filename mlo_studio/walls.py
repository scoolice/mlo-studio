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

  * a model per room shell and the exterior (.ydr.xml, with its texture as
    a .dds),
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

from . import meshgen
from .model import LIMBO, Entity, Opening, Project

TEXTURE = "mlos_plaster"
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


def _openings_through(p: Project, e, wall, frames_too=True):
    """The openings lying on a placed wall, in its own space: holes
    (x1, z1, x2, z2) and, deeper than the wall, framed holes (..., depth)."""
    a = math.radians(e.heading)
    along, across = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
    t = wall.thickness
    holes, frames = [], []
    for o in p.openings:
        ends = []
        for x, y in ((o.x1, o.y1), (o.x2, o.y2)):
            rx, ry = x - e.x, y - e.y
            ends.append((rx * along[0] + ry * along[1], rx * across[0] + ry * across[1]))
        (a1, b1), (a2, b2) = ends
        if abs(b1 - t / 2) > t / 2 + ON_LINE or abs(b2 - t / 2) > t / 2 + ON_LINE \
                or abs(a2 - a1) <= meshgen.EPS:
            continue
        h1, h2 = sorted((a1, a2))
        hole = (h1, min(o.z1, o.z2) - e.z, h2, max(o.z1, o.z2) - e.z)
        if o.depth > t + meshgen.EPS and frames_too:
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
    return Piece(slab, lambda q: _turn(q, e.heading, (e.x, e.y, e.z)),
                 lambda n: _turn(n, e.heading, (0.0, 0.0, 0.0)))


def placed_pieces(p: Project) -> list:
    return [placed_piece(p, e, wall) for e, wall in wall_entities(p)]


def footprints(p: Project, e, wall) -> list:
    """For drawing: each solid part of a placed wall as (corners, z1, z2,
    on_floor), the 4 corners in the interior's (x, y)."""
    piece = placed_piece(p, e, wall)
    out = []
    for x1, y1, z1, x2, y2, z2 in piece.slab.solid_boxes():
        corners = [piece.place((x, y, 0.0))[:2] for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2))]
        out.append((corners, e.z + z1, e.z + z2, z1 <= piece.slab.z1 + meshgen.EPS))
    return out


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
    ("x", at y = line) or along Y ("y", at x = line)."""
    out = []
    for r in walled_rooms(p):
        (x1, y1, z1), (x2, y2, z2) = r.bounds()
        out += [("x", y1, x1, x2, z1, z2), ("x", y2, x1, x2, z1, z2),
                ("y", x1, y1, y2, z1, z2), ("y", x2, y1, y2, z1, z2)]
    return out


def room_pieces(p: Project) -> list[Piece]:
    """The walls of the walled rooms: one run per stretch of line with the
    same height, with holes where portals lie on it. The ends of runs along
    X stick out by half the thickness, filling the outside corners (runs
    along Y end inside them)."""
    t = p.wall_thickness
    lines: dict = {}
    for axis, line, a1, a2, z1, z2 in _edges(p):
        lines.setdefault((axis, round(line, 4)), []).append((a1, a2, z1, z2))
    pieces = []
    for (axis, line), spans in sorted(lines.items()):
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
            if axis == "x":  # free ends stick out to fill the corners
                if i == 0 or abs(runs[i - 1][1] - a1) > meshgen.EPS:
                    a1 -= t / 2
                if i == len(runs) - 1 or abs(runs[i + 1][0] - a2) > meshgen.EPS:
                    a2 += t / 2
            holes, frames = [], []
            for o in openings_on(p, axis, line):
                h1, h2 = sorted((o.x1, o.x2) if axis == "x" else (o.y1, o.y2))
                hole = (h1 - a1, min(o.z1, o.z2), h2 - a1, max(o.z1, o.z2))
                if o.depth > t + meshgen.EPS:
                    frames.append(hole + (o.depth,))
                else:
                    holes.append(hole)
            slab = meshgen.Slab(a2 - a1, z1, z2, -t / 2, t / 2, _no_overlaps(holes), frames)
            if axis == "x":  # local X is +X, local Y is +Y
                place = lambda q, a1=a1, line=line: (a1 + q[0], line + q[1], q[2])
                turn = lambda n: n
            else:  # local X is +Y, local Y is -X
                place = lambda q, a1=a1, line=line: (line - q[1], a1 + q[0], q[2])
                turn = lambda n: (-n[1], n[0], n[2])
            pieces.append(Piece(slab, place, turn))
    return pieces


def openings_on(p: Project, axis: str, line: float) -> list:
    """The openings lying on a wall line (within the wall's thickness), with
    some width."""
    t = p.wall_thickness
    out = []
    for o in p.openings:
        a, b = (o.y1, o.y2) if axis == "x" else (o.x1, o.x2)
        if abs(a - line) <= t / 2 + ON_LINE and abs(b - line) <= t / 2 + ON_LINE and o.width > meshgen.EPS:
            out.append(o)
    return out


def stray_openings(p: Project) -> list:
    """Openings that aren't on any wall (a room's or a placed one), so cut
    nothing."""
    lines = {(axis, round(line, 4)) for axis, line, *_ in _edges(p)}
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
    """The room a point is in (inside its box, its edges included): a wall
    face seen from there goes in that room's model."""
    x, y, z = pt
    for r in p.rooms:
        (x1, y1, z1), (x2, y2, z2) = r.bounds()
        if x1 - meshgen.EPS <= x <= x2 + meshgen.EPS and y1 - meshgen.EPS <= y <= y2 + meshgen.EPS \
                and z1 - meshgen.EPS <= z <= z2 + meshgen.EPS:
            return r
    return None


def shell_meshes(p: Project) -> dict:
    """room id (LIMBO for the outside) -> Mesh of what is seen from there."""
    out: dict = {}

    def add(key, corners, normal, uvs):
        out.setdefault(key, meshgen.Mesh()).quad(list(corners), normal, list(uvs))

    for piece in room_pieces(p) + placed_pieces(p):
        for corners, normal, uvs in piece.slab.mesh(bottom=True).quads():
            corners = [piece.place(c) for c in corners]
            normal = piece.turn(normal)
            centre = tuple(sum(c[i] for c in corners) / 4 for i in range(3))
            probe = tuple(centre[i] + normal[i] * 0.02 for i in range(3))
            r = _room_at(p, probe)
            if r is not None and r.make_walls and normal[2] != 0:
                continue  # a wall's top or bottom under a floor or ceiling: covered by it
            add(r.id if r else LIMBO, corners, normal, uvs)
    rooms = walled_rooms(p)
    for r in rooms:
        (x1, y1, z1), (x2, y2, z2) = r.bounds()
        m = out.setdefault(r.id, meshgen.Mesh())
        meshgen._face(m, 2, 1, z1, x1, x2, y1, y2)    # floor
        meshgen._face(m, 2, -1, z2, x1, x2, y1, y2)   # ceiling
        # From outside: the underside and the roof, up to the walls (whose own
        # bottoms and tops cover the rest), unless another walled room sits
        # right there (its own floor or ceiling is in that place).
        t = p.wall_thickness / 2
        ext = out.setdefault(LIMBO, meshgen.Mesh())
        if not _stacked(rooms, r, below=True):
            meshgen._face(ext, 2, -1, z1, x1 + t, x2 - t, y1 + t, y2 - t)
        if not _stacked(rooms, r, below=False):
            meshgen._face(ext, 2, 1, z2, x1 + t, x2 - t, y1 + t, y2 - t)
    order = [r.id for r in p.rooms] + [LIMBO]  # rooms in their order, then the outside
    return {k: out[k] for k in order if k in out and out[k].positions}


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
    return [Entity(shell_name(p, key), 0.0, 0.0, 0.0, lod_dist=p.lod_dist, room=key,
                   id=f"shell:{shell_name(p, key)}")
            for key in shell_meshes(p)]


# ------------------------------------------------------------------ files
def has_walls(p: Project) -> bool:
    return bool(wall_entities(p) or walled_rooms(p))


def model_names(p: Project) -> list[str]:
    """Every model write_xml makes: the room shells and the exterior (placed
    walls are built into them)."""
    return [shell_name(p, key) for key in shell_meshes(p)]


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
        (x1, y1, z1), (x2, y2, z2) = r.bounds()
        for box in ((x1 - t, y1 - t, z1 - SLAB, x2 + t, y2 + t, z1),
                    (x1 - t, y1 - t, z2, x2 + t, y2 + t, z2 + SLAB)):
            out.append(meshgen.box_corners(box, to_world))
    return out


def write_xml(p: Project, xml_dir: str, preview: bool = False) -> list[str]:
    """Writes the generated files into xml_dir. Returns the XML paths in
    CodeWalker's load order (models, collisions, archetypes); none without
    walls. The textures go next to them, where conversion looks."""
    models = {shell_name(p, key): m for key, m in shell_meshes(p).items()}
    if not models:
        return []
    os.makedirs(xml_dir, exist_ok=True)
    with open(os.path.join(xml_dir, TEXTURE + ".dds"), "wb") as fh:
        fh.write(meshgen.plaster_dds())
    files = [(f"{name}.ydr", meshgen.ydr_xml(name, m, TEXTURE)) for name, m in models.items()]
    boxes = collision_boxes(p)
    if boxes:
        files.append((f"{collision_name(p)}.ybn", meshgen.ybn_xml(boxes)))
        if preview:
            files.append((f"{p.name}_preview.ybn", meshgen.ybn_xml(collision_boxes(p, world=True))))
    files.append((f"{ytyp_name(p)}.ytyp", meshgen.archetype_ytyp_xml(
        ytyp_name(p), [(name, m, LOD_DIST) for name, m in models.items()])))
    paths = []
    for fn, text in files:
        paths.append(os.path.join(xml_dir, fn + ".xml"))
        with open(paths[-1], "w", encoding="utf-8") as fh:
            fh.write(text)
    return paths
