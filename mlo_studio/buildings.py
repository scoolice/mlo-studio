"""Cutting doorways and windows into the game's own buildings.

A Building (model.py) is a map model of the game's (plus the models on it,
e.g. lit windows and grime, and the collision files around it). Openings
(the same ones that cut the walls MLO Studio builds) also cut every
triangle of these that lies inside the opening's box: in the models, and
in the collision. The build then streams the cut copies with the game's own
file names, so they replace the game's.

Only what an opening touches changes: the rest of each file's XML is kept
as CodeWalker wrote it, and files no opening reaches aren't written at all.
The game's files themselves come from gamefiles.py.

Cutting a triangle by a box: the triangle is split by each of the box's six
sides in turn. What lies outside a side is kept (as a convex piece, then
triangles); what's inside all six is the hole, and goes. A triangle that
misses the box is kept exactly as it was. New corners are blended from the
triangle's own (position, normal, colour, texture position...), so the
pieces look the same as the triangle did.
"""
from __future__ import annotations

import math
import os
import re
import shutil

from . import gamefiles
from .model import Building, GameModel, Opening, Project

EPS = 1e-5        # metres: a corner this close to a side is on it
TINY = 1e-8       # m^2: pieces smaller than this are dropped
GROW = 0.01       # metres added around a box when deciding what it touches


# ------------------------------------------------------------ picking a building
class PickError(Exception):
    pass


def _floats(s: str) -> list[float]:
    return [float(v) for v in s.split()]


def parse_pick(text: str) -> Building:
    """The add-on's answer to pickbuilding (see Bridge.cs) as a Building."""
    lines = [l.split("\t") for l in text.splitlines() if l.strip()]
    if lines and lines[0][0] == "unsupported":
        raise PickError(lines[0][1] if len(lines[0]) > 1 else "MLO Studio can't edit that.")
    models, collisions = [], []
    for f in lines:
        if f[0] in ("model", "part") and len(f) >= 9:
            models.append(GameModel(archetype=f[1], ydr=f[2], ymap=f[3], pos=_floats(f[4]),
                                    rot=_floats(f[5]), scale=_floats(f[6]),
                                    bb_min=_floats(f[7]), bb_max=_floats(f[8])))
        elif f[0] == "collision" and len(f) >= 2:
            collisions.append(f[1])
    if not models:
        raise PickError("CodeWalker didn't say which building that was.")
    if shared(models[0].ydr):
        raise PickError(f"{models[0].archetype} is a prop the game uses all over the map, not a "
                        "building: right-click the building's wall instead.")
    models = [m for m in models if not shared(m.ydr)]
    return Building(name=models[0].archetype, models=models, collisions=collisions)


# ------------------------------------------------------------ space
def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _rotate(q, v):
    """v turned by the quaternion q (x, y, z, w)."""
    qx, qy, qz, qw = q
    t = _cross((qx, qy, qz), v)
    t = (2 * t[0], 2 * t[1], 2 * t[2])
    c = _cross((qx, qy, qz), t)
    return (v[0] + qw * t[0] + c[0], v[1] + qw * t[1] + c[1], v[2] + qw * t[2] + c[2])


def _unrotate(q, v):
    return _rotate((-q[0], -q[1], -q[2], q[3]), v)


def model_to_world(m: GameModel, v):
    s = m.scale
    r = _rotate(m.rot, (v[0] * s[0], v[1] * s[1], v[2] * s[2]))
    return (m.pos[0] + r[0], m.pos[1] + r[1], m.pos[2] + r[2])


def world_to_model(m: GameModel, v):
    r = _unrotate(m.rot, _sub(v, m.pos))
    s = m.scale
    return (r[0] / s[0], r[1] / s[1], r[2] / s[2])


def local_to_world(p: Project, v):
    """MLO-local (what the views show) to world."""
    a = math.radians(p.heading)
    c, s = math.cos(a), math.sin(a)
    return (p.pos_x + v[0] * c - v[1] * s, p.pos_y + v[0] * s + v[1] * c, p.pos_z + v[2])


def world_to_local(p: Project, v):
    a = math.radians(p.heading)
    c, s = math.cos(a), math.sin(a)
    x, y = v[0] - p.pos_x, v[1] - p.pos_y
    return (x * c + y * s, -x * s + y * c, v[2] - p.pos_z)


def _box_corners(lo, hi):
    return [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]


def _bounds(points):
    return (tuple(min(p[i] for p in points) for i in range(3)),
            tuple(max(p[i] for p in points) for i in range(3)))


def _overlap(a, b, grow=0.0):
    return all(a[0][i] - grow <= b[1][i] and b[0][i] - grow <= a[1][i] for i in range(3))


def model_world_bounds(m: GameModel):
    return _bounds([model_to_world(m, c) for c in _box_corners(m.bb_min, m.bb_max)])


def model_local_corners(p: Project, m: GameModel):
    """The model's box corners in MLO-local space (for drawing it)."""
    return [world_to_local(p, model_to_world(m, c)) for c in _box_corners(m.bb_min, m.bb_max)]


# ------------------------------------------------------------ cut boxes
class CutBox:
    """An opening's box in world space: inside where n . p <= d for all six
    sides (n, d)."""

    def __init__(self, sides, corners):
        self.sides = sides
        self.corners = corners

    def moved(self, to_space):
        """The same box in another space: to_space maps a world point there
        (rigid, maybe scaled). Sides are rebuilt from mapped points."""
        corners = [to_space(c) for c in self.corners]
        sides = []
        for n, d in self.sides:
            # Three points on the side (from the corners on it), mapped.
            on = [c for c in self.corners if abs(_dot(n, c) - d) < 1e-6][:3]
            a, b, c = (to_space(x) for x in on)
            nn = _cross(_sub(b, a), _sub(c, a))
            L = math.sqrt(_dot(nn, nn))
            if L < 1e-12:
                continue
            nn = (nn[0] / L, nn[1] / L, nn[2] / L)
            # Point outward: the box's centre must be inside.
            mid = tuple(sum(x[i] for x in corners) / 8 for i in range(3))
            if _dot(nn, mid) > _dot(nn, a):
                nn = (-nn[0], -nn[1], -nn[2])
            sides.append((nn, _dot(nn, a)))
        return CutBox(sides, corners)

    def bounds(self):
        return _bounds(self.corners)


def opening_box(p: Project, o: Opening) -> CutBox:
    """The opening's box (along its line, its depth across, bottom to top)
    in world space."""
    L = o.length or 1e-6
    u = ((o.x2 - o.x1) / L, (o.y2 - o.y1) / L, 0.0)
    n = (-u[1], u[0], 0.0)
    hd = max(o.depth, 0.01) / 2
    corners = []
    for x, y in ((o.x1, o.y1), (o.x2, o.y2)):
        for s in (-1, 1):
            for z in (min(o.z1, o.z2), max(o.z1, o.z2)):
                corners.append(local_to_world(p, (x + n[0] * hd * s, y + n[1] * hd * s, z)))
    # Its sides, from its own axes (in world space).
    a = math.radians(p.heading)
    c, s_ = math.cos(a), math.sin(a)
    wu = (u[0] * c - u[1] * s_, u[0] * s_ + u[1] * c, 0.0)
    wn = (n[0] * c - n[1] * s_, n[0] * s_ + n[1] * c, 0.0)
    sides = []
    for axis in (wu, wn, (0.0, 0.0, 1.0)):
        vals = [_dot(axis, x) for x in corners]
        sides.append((axis, max(vals)))
        sides.append(((-axis[0], -axis[1], -axis[2]), -min(vals)))
    return CutBox(sides, corners)


def reaching(p: Project, b: Building) -> list[tuple[Opening, CutBox]]:
    """The openings that reach any of the building's models, with their boxes."""
    areas = [model_world_bounds(m) for m in cut_models(b)]
    out = []
    for o in p.openings:
        box = opening_box(p, o)
        if any(_overlap(box.bounds(), a, GROW) for a in areas):
            out.append((o, box))
    return out


def on_buildings(p: Project) -> set[int]:
    """id() of each opening that reaches one of the game's buildings. Those
    get no frame in MLO Studio's walls: it would stick out past the game's
    wall, which the opening cuts instead."""
    return {id(o) for b in p.buildings for o, _ in reaching(p, b)}


def cut_boxes(p: Project, b: Building) -> list[CutBox]:
    return [box for _, box in reaching(p, b)]


# ------------------------------------------------------------ cutting polygons
def _split(poly, n, d):
    """(outside, inside) parts of a convex polygon of vertices whose first
    three values are their position."""
    out, inn = [], []
    k = len(poly)
    dist = [_dot(n, v) - d for v in poly]
    for i in range(k):
        a, b = poly[i], poly[(i + 1) % k]
        da, db = dist[i], dist[(i + 1) % k]
        if da > EPS:
            out.append(a)
        elif da < -EPS:
            inn.append(a)
        else:
            out.append(a)
            inn.append(a)
        if (da > EPS and db < -EPS) or (da < -EPS and db > EPS):
            t = da / (da - db)
            v = tuple(x + (y - x) * t for x, y in zip(a, b))
            out.append(v)
            inn.append(v)
    return out, inn


def _area(poly) -> float:
    if len(poly) < 3:
        return 0.0
    tot = (0.0, 0.0, 0.0)
    a = poly[0]
    for i in range(1, len(poly) - 1):
        c = _cross(_sub(poly[i], a), _sub(poly[i + 1], a))
        tot = (tot[0] + c[0], tot[1] + c[1], tot[2] + c[2])
    return math.sqrt(_dot(tot, tot)) / 2


def subtract(poly, box: CutBox):
    """The polygon minus the box, as convex pieces; None if it misses the
    box (keep it as it is)."""
    pieces, rest = [], list(poly)
    for n, d in box.sides:
        out, rest = _split(rest, n, d)
        if _area(rest) < TINY:
            return None  # all of it was outside this side: it misses the box
        if _area(out) >= TINY:
            pieces.append(out)
    return pieces  # `rest` is inside the box: the hole


def cut_triangle(tri, boxes):
    """Triangles (each 3 vertices) left of `tri` after cutting out the
    boxes, or None if no box touches it."""
    polys, changed = [list(tri)], False
    lo, hi = _bounds([v[:3] for v in tri])
    for box in boxes:
        blo, bhi = box.bounds()
        if not _overlap((lo, hi), (blo, bhi), GROW):
            continue
        nxt = []
        for poly in polys:
            r = subtract(poly, box)
            if r is None:
                nxt.append(poly)
            else:
                nxt += r
                changed = True
        polys = nxt
    if not changed:
        return None
    return [(poly[0], poly[i], poly[i + 1]) for poly in polys for i in range(1, len(poly) - 1)]


# ------------------------------------------------------------ models (.ydr XML)
# Values per vertex for each part of a vertex layout, and how to fix a
# blended one: "unit" vectors are made length 1 again, colours whole numbers.
LAYOUT = {"Position": (3, ""), "Normal": (3, "unit"), "Colour0": (4, "byte"),
          "Colour1": (4, "byte"), "Tangent": (4, "unit3"), "BlendWeights": (4, "byte"),
          "BlendIndices": (4, "byte")}
for _i in range(8):
    LAYOUT[f"TexCoord{_i}"] = (2, "")

_GEOM = re.compile(r"(<VertexBuffer>.*?</VertexBuffer>\s*<IndexBuffer>.*?</IndexBuffer>)", re.S)
_LAYOUT = re.compile(r"<Layout type=\"\w+\">(.*?)</Layout>", re.S)
_DATA = re.compile(r"(<Data>)(.*?)(</Data>)", re.S)


def _num(v: float) -> str:
    s = f"{v:.7g}"
    return "0" if s == "-0" else s


def _fix(v: list, parts) -> list:
    out, i = [], 0
    for size, kind in parts:
        vals = v[i:i + size]
        if kind == "unit" or kind == "unit3":
            L = math.sqrt(sum(x * x for x in vals[:3])) or 1.0
            vals = [x / L for x in vals[:3]] + vals[3:]
            if kind == "unit3":
                vals[3] = 1.0 if vals[3] >= 0 else -1.0
        elif kind == "byte":
            vals = [max(0, min(255, int(round(x)))) for x in vals]
        out += vals
        i += size
    return out


def _vertex_line(v, parts, indent: str) -> str:
    groups, i = [], 0
    for size, kind in parts:
        vals = v[i:i + size]
        groups.append(" ".join(str(int(x)) if kind == "byte" else _num(x) for x in vals))
        i += size
    return indent + "   ".join(groups)


class CutResult:
    def __init__(self, text: str, cut: int, notes: list[str]):
        self.text, self.cut, self.notes = text, cut, notes


def cut_model_xml(xml: str, boxes: list[CutBox], name: str = "model") -> CutResult:
    """Cuts the boxes (in the model's own space) out of a .ydr XML.
    Geometries no box touches keep their text exactly."""
    notes, total = [], 0

    def one(m):
        nonlocal total
        block = m.group(1)
        lay = _LAYOUT.search(block)
        names = re.findall(r"<(\w+)\s*/>", lay.group(1)) if lay else []
        if not names or any(n not in LAYOUT for n in names):
            notes.append(f"{name}: a part with an unusual vertex layout ({', '.join(names)}) wasn't cut.")
            return block
        parts = [LAYOUT[n] for n in names]
        width = sum(s for s, _ in parts)
        vb_end = block.index("</VertexBuffer>")
        vdata = _DATA.search(block, 0, vb_end)
        idata = _DATA.search(block, vb_end)
        if not vdata or not idata:
            return block
        vlines = [l for l in vdata.group(2).splitlines() if l.strip()]
        verts = [[float(x) for x in l.split()] for l in vlines]
        if any(len(v) != width for v in verts):
            notes.append(f"{name}: a part's vertices didn't match its layout; it wasn't cut.")
            return block
        idx = [int(x) for x in idata.group(2).split()]
        indent = vlines[0][:len(vlines[0]) - len(vlines[0].lstrip())] if vlines else ""
        new_verts, new_idx, cut = [], [], 0
        for t in range(0, len(idx) - 2, 3):
            tri = [tuple(verts[i]) for i in idx[t:t + 3]]
            pieces = cut_triangle(tri, boxes)
            if pieces is None:
                new_idx += idx[t:t + 3]
                continue
            cut += 1
            for piece in pieces:
                for v in piece:
                    if v in tri:  # one of its own corners
                        new_idx.append(idx[t + tri.index(v)])
                    else:
                        new_verts.append(_fix(list(v), parts))
                        new_idx.append(len(verts) + len(new_verts) - 1)
        if not cut:
            return block
        if len(verts) + len(new_verts) > 65535:
            notes.append(f"{name}: a part would have too many corners after cutting; it wasn't cut.")
            return block
        total += cut
        vtext = vdata.group(2).rstrip()
        tail = vdata.group(2)[len(vtext):]
        vtext += "".join("\n" + _vertex_line(v, parts, indent) for v in new_verts) + tail
        itext = idata.group(2)
        iind_m = re.match(r"\s*\n(\s*)", itext)
        iind = iind_m.group(1) if iind_m else indent
        itail = itext[len(itext.rstrip()):]
        rows = [iind + " ".join(str(i) for i in new_idx[r:r + 24]) for r in range(0, len(new_idx), 24)]
        itext = "\n" + "\n".join(rows) + itail
        return (block[:vdata.start(2)] + vtext + block[vdata.end(2):idata.start(2)]
                + itext + block[idata.end(2):])

    text = _GEOM.sub(one, xml)
    return CutResult(text, total, notes)


def model_triangles(xml: str):
    """All triangles of a .ydr XML, as three positions each (its own space)."""
    out = []
    for m in _GEOM.finditer(xml):
        block = m.group(1)
        vb_end = block.index("</VertexBuffer>")
        vdata = _DATA.search(block, 0, vb_end)
        idata = _DATA.search(block, vb_end)
        if not vdata or not idata:
            continue
        pos = [tuple(float(x) for x in l.split()[:3]) for l in vdata.group(2).splitlines() if l.strip()]
        idx = [int(x) for x in idata.group(2).split()]
        out += [(pos[idx[t]], pos[idx[t + 1]], pos[idx[t + 2]]) for t in range(0, len(idx) - 2, 3)]
    return out


# ------------------------------------------------------------ collision (.ybn XML)
_CHILD = re.compile(r"<Item type=\"\w+\">|<Bounds type=\"\w+\">")
_VEC = r"x=\"([^\"]+)\" y=\"([^\"]+)\" z=\"([^\"]+)\""
_TRI = re.compile(r"^(\s*)<Triangle m=\"(\d+)\" v1=\"(\d+)\" v2=\"(\d+)\" v3=\"(\d+)\"[^/]*/>\s*$")
_BOX = re.compile(r"^(\s*)<Box m=\"(\d+)\" v1=\"(\d+)\" v2=\"(\d+)\" v3=\"(\d+)\" v4=\"(\d+)\"[^/]*/>\s*$")


def box_triangles(corners: list) -> list:
    """A collision box as its 12 triangles, facing out. The game stores a
    box as four of its corners, no two on the same edge; each missing corner
    is half their sum minus the stored one opposite it. Extra values after
    the position (a corner colour) are taken from the first corner."""
    extra = tuple(corners[0][3:])
    pos = [tuple(c[:3]) for c in corners]
    half = [sum(p[k] for p in pos) / 2 for k in range(3)]
    other = [tuple(half[k] - p[k] for k in range(3)) + extra for p in pos]
    a = [tuple(c) for c in corners]
    centre = [h / 2 for h in half]
    tris = []
    for i, j in ((0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)):
        k, l = [n for n in range(4) if n not in (i, j)]
        quad = [a[i], other[k], a[j], other[l]]  # in order round the face
        n = _cross(_sub(quad[1][:3], quad[0][:3]), _sub(quad[2][:3], quad[0][:3]))
        mid = [sum(q[m] for q in quad) / 4 for m in range(3)]
        if _dot(n, _sub(mid, centre)) < 0:
            quad.reverse()
        tris += [[quad[0], quad[1], quad[2]], [quad[0], quad[2], quad[3]]]
    return tris


def cut_collision_xml(xml: str, boxes: list[CutBox], name: str = "collision") -> CutResult:
    """Cuts the boxes (in world space) out of a .ybn XML's triangles and
    boxes (a box an opening reaches becomes triangles). Its other shapes
    (capsules, spheres...) are kept: notes say if one is in the way. Parts
    no box touches keep their text exactly."""
    notes, total, blocked = [], 0, 0
    starts = [m.start() for m in _CHILD.finditer(xml)] + [len(xml)]
    out, last = [], 0
    for a, b in zip(starts, starts[1:]):
        seg = xml[a:b]
        vm = re.search(r"(<Vertices>)(.*?)(</Vertices>)", seg, re.S)
        pm = re.search(r"(<Polygons>)(.*?)(</Polygons>)", seg, re.S)
        cm = re.search(r"<GeometryCenter " + _VEC, seg)
        if not (vm and pm and cm):
            continue
        tm = re.search(r"<CompositeTransform>(.*?)</CompositeTransform>", seg, re.S)
        if tm and [float(v) for v in tm.group(1).split()] != [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]:
            notes.append(f"{name}: a moved part wasn't cut.")
            continue
        km = re.search(r"(<VertexColours>)(.*?)(</VertexColours>)", seg, re.S)
        centre = tuple(float(v) for v in cm.groups())
        local = [box.moved(lambda w, c=centre: _sub(w, c)) for box in boxes]
        vlines = [l for l in vm.group(2).splitlines() if l.strip()]
        verts = [tuple(float(x) for x in l.replace(",", " ").split()) for l in vlines]
        if km:  # a colour per corner (4 numbers): carried along, blended for new corners
            klines = [l for l in km.group(2).splitlines() if l.strip()]
            if len(klines) != len(verts):
                notes.append(f"{name}: a part's corner colours didn't match its corners; it wasn't cut.")
                continue
            verts = [v + tuple(float(x) for x in k.replace(",", " ").split()) for v, k in zip(verts, klines)]
        indent = vlines[0][:len(vlines[0]) - len(vlines[0].lstrip())] if vlines else ""
        plines = pm.group(2).splitlines()
        kept, added, new_verts, cut = [], [], [], 0

        def index_of(v, known):
            """A corner's number: one it already has, else a new one."""
            if v in known:
                return known[v]
            new_verts.append(v)
            known[v] = len(verts) + len(new_verts) - 1
            return known[v]

        def emit(ind, mat, pieces, known):
            for piece in pieces:
                vi = [index_of(v, known) for v in piece]
                added.append(f'{ind}<Triangle m="{mat}" v1="{vi[0]}" v2="{vi[1]}" v3="{vi[2]}" '
                             f'f1="0" f2="0" f3="0" />')

        for line in plines:
            t = _TRI.match(line)
            bm = _BOX.match(line)
            if bm:  # a box an opening goes through becomes triangles, then is cut
                ids = [int(bm.group(i)) for i in (3, 4, 5, 6)]
                faces = box_triangles([verts[i] for i in ids])
                cuts = [cut_triangle(f, local) for f in faces]
                if any(c is not None for c in cuts):
                    cut += 1
                    known = {verts[i]: i for i in ids}
                    emit(bm.group(1), bm.group(2),
                         [piece for f, c in zip(faces, cuts) for piece in (c if c is not None else [f])],
                         known)
                    continue
                kept.append(line)
                continue
            if not t:
                if line.strip().startswith("<") and not line.strip().startswith("<Triangle"):
                    vs = [int(v) for v in re.findall(r"\bv\d?=\"(\d+)\"", line)]
                    rm = re.search(r"radius=\"([^\"]+)\"", line)
                    reach = GROW + (float(rm.group(1)) if rm else 0.0)
                    if vs and any(_overlap(_bounds([verts[i] for i in vs]), bx.bounds(), reach)
                                  for bx in local):
                        blocked += 1
                kept.append(line)
                continue
            ind, mat = t.group(1), t.group(2)
            ids = [int(t.group(i)) for i in (3, 4, 5)]
            tri = [verts[i] for i in ids]
            pieces = cut_triangle(tri, local)  # only the first 3 values (position) decide
            if pieces is None:
                kept.append(line)
                continue
            cut += 1
            emit(ind, mat, pieces, {v: i for v, i in zip(tri, ids)})
        if not cut:
            continue
        if len(verts) + len(new_verts) > 32767:
            notes.append(f"{name}: a part would have too many corners after cutting; it wasn't cut.")
            continue
        total += cut
        vtext = vm.group(2).rstrip()
        vtail = vm.group(2)[len(vtext):]
        vtext += "".join(f"\n{indent}{_num(v[0])}, {_num(v[1])}, {_num(v[2])}" for v in new_verts) + vtail
        if km:
            ktext = km.group(2).rstrip()
            ktail = km.group(2)[len(ktext):]
            ktext += "".join(f"\n{indent}" + ", ".join(str(max(0, min(255, int(round(x))))) for x in v[3:7])
                             for v in new_verts) + ktail
        body = [l for l in kept if l.strip()]
        ptail = pm.group(2)[len(pm.group(2).rstrip()):]
        ptext = "\n" + "\n".join(body + added) + ptail
        edits = [(vm.start(2), vm.end(2), vtext), (pm.start(2), pm.end(2), ptext)]
        if km:
            edits.append((km.start(2), km.end(2), ktext))
        for start, end, text in sorted(edits, reverse=True):  # back to front: offsets stay right
            seg = seg[:start] + text + seg[end:]
        out.append(xml[last:a])
        out.append(seg)
        last = b
    out.append(xml[last:])
    if blocked:
        notes.append(f"{name}: {blocked} round solid shape(s) (capsules, spheres...) "
                     "overlap an opening and were kept. If you can't walk through, that's why.")
    return CutResult("".join(out), total, notes)


# ------------------------------------------------------------ building files
def file_name(game_path: str) -> str:
    return game_path.replace("/", "\\").rsplit("\\", 1)[-1]


def shared(ydr: str) -> bool:
    """A prop (fence, bin, plant) used all over the map: a cut copy would
    replace it everywhere, so it's never cut."""
    return "\\props\\" in ydr.replace("/", "\\").lower()


def cut_models(b: Building) -> list[GameModel]:
    return [m for m in b.models if not shared(m.ydr)]


def game_paths(b: Building) -> list[str]:
    return [m.ydr for m in cut_models(b)] + list(b.collisions)


def write_xml(p: Project, xml_dir: str, codewalker: str, collisions: bool = True,
              cache: str | None = None) -> tuple[list[str], list[str]]:
    """Writes the cut copies of the buildings' files that openings reach
    into xml_dir, with the textures models need next to them. Returns (XML
    paths in load order, notes). Reads the game's files the first time
    (gamefiles.export): call it off the UI thread."""
    paths, notes = [], []
    for b in p.buildings:
        boxes = cut_boxes(p, b)
        if not boxes:
            continue
        wanted = [m.ydr for m in cut_models(b)] + (list(b.collisions) if collisions else [])
        xml = gamefiles.export(wanted, codewalker, cache)
        os.makedirs(xml_dir, exist_ok=True)
        for m in cut_models(b):
            local = [box.moved(lambda w, m=m: world_to_model(m, w)) for box in boxes]
            with open(xml[m.ydr], encoding="utf-8") as fh:
                r = cut_model_xml(fh.read(), local, m.archetype)
            notes += r.notes
            if not r.cut:
                continue
            name = file_name(m.ydr)
            paths.append(os.path.join(xml_dir, name + ".xml"))
            with open(paths[-1], "w", encoding="utf-8") as fh:
                fh.write(r.text)
            tex = os.path.join(os.path.dirname(xml[m.ydr]), os.path.splitext(name)[0])
            if os.path.isdir(tex):
                for t in os.listdir(tex):
                    shutil.copyfile(os.path.join(tex, t), os.path.join(xml_dir, t))
        for c in (b.collisions if collisions else []):
            with open(xml[c], encoding="utf-8") as fh:
                r = cut_collision_xml(fh.read(), boxes, file_name(c))
            notes += r.notes
            if r.cut:
                paths.append(os.path.join(xml_dir, file_name(c) + ".xml"))
                with open(paths[-1], "w", encoding="utf-8") as fh:
                    fh.write(r.text)
    return paths, notes


# ------------------------------------------------------------ drawing
_outline_cache: dict = {}


def wall_lines(p: Project, b: Building, cache: str | None = None) -> list | None:
    """The building's walls seen from above, as line segments in MLO-local
    space ((x1, y1), (x2, y2)): the upright triangles of its main model,
    flattened. None until its model has been read (gamefiles.export)."""
    m = b.models[0]
    path = gamefiles.xml_path(m.ydr, cache)
    if not os.path.isfile(path):
        return None
    key = (path, os.path.getmtime(path), tuple(m.pos), tuple(m.rot), p.pos_x, p.pos_y, p.heading)
    if key not in _outline_cache:
        with open(path, encoding="utf-8") as fh:
            tris = model_triangles(fh.read())
        seen, segs = set(), []
        for tri in tris:
            n = _cross(_sub(tri[1], tri[0]), _sub(tri[2], tri[0]))
            L = math.sqrt(_dot(n, n))
            if L < 1e-9 or abs(n[2]) / L > 0.3:
                continue  # flat (floor, roof) or a sliver
            pts = [world_to_local(p, model_to_world(m, v)) for v in tri]
            a, c = max(((pts[i], pts[j]) for i in range(3) for j in range(i + 1, 3)),
                       key=lambda ab: math.hypot(ab[0][0] - ab[1][0], ab[0][1] - ab[1][1]))
            if math.hypot(a[0] - c[0], a[1] - c[1]) < 0.05:
                continue
            k = tuple(sorted((round(a[0], 1), round(a[1], 1), round(c[0], 1), round(c[1], 1))))
            if k in seen:
                continue
            seen.add(k)
            segs.append(((a[0], a[1]), (c[0], c[1])))
        if len(_outline_cache) > 16:
            _outline_cache.clear()
        _outline_cache[key] = segs
    return _outline_cache[key]
