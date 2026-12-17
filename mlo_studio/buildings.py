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

from . import gamefiles, meshgen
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


def _vec_to_model(m: GameModel, off):
    """A world direction and length (an offset) in the model's own space."""
    a, b = world_to_model(m, (0.0, 0.0, 0.0)), world_to_model(m, off)
    return (b[0] - a[0], b[1] - a[1], b[2] - a[2])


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


# ------------------------------------------------------------ painting models
# Texture areas that tick "Game building" (model.TextureArea) repaint the
# building's main model: the part of each triangle inside an area's box
# moves to a new geometry of its own, with a plain shader and the area's
# texture, mapped a repeat per `size` metres the way MLO Studio's walls are
# (walls.py), so it runs on across the building's faces. The texture is
# copied into the model (the building's own texture dictionary doesn't
# have it).
def area_box(p: Project, a) -> CutBox:
    """A texture area's box (MLO-local, upright) in world space."""
    (x1, y1, z1), (x2, y2, z2) = a.bounds()
    corners = [local_to_world(p, (x, y, z)) for x in (x1, x2) for y in (y1, y2) for z in (z1, z2)]
    t = math.radians(p.heading)
    c, s = math.cos(t), math.sin(t)
    sides = []
    for axis in ((c, s, 0.0), (-s, c, 0.0), (0.0, 0.0, 1.0)):
        vals = [_dot(axis, x) for x in corners]
        sides += [(axis, max(vals)), ((-axis[0], -axis[1], -axis[2]), -min(vals))]
    return CutBox(sides, corners)


def painting(p: Project, b: Building) -> list:
    """(area, its world box) for each texture area painting the building's
    main model, in drawing order (the last one wins)."""
    if not b.models:
        return []
    main = model_world_bounds(b.models[0])
    out = []
    for a in p.texture_areas:
        if "building" in a.targets:
            box = area_box(p, a)
            if _overlap(box.bounds(), main, GROW):
                out.append((a, box))
    return out


def _divide(poly, box: CutBox):
    """(the part of a polygon inside the box, [the parts outside]), or None
    if it misses the box."""
    pieces, rest = [], list(poly)
    for n, d in box.sides:
        out, rest = _split(rest, n, d)
        if _area(rest) < TINY:
            return None
        if _area(out) >= TINY:
            pieces.append(out)
    return rest, pieces


def _planar_uv(pos, n, size: float):
    """A repeat per `size` metres, as walls.py maps its walls: floors and
    roofs by x and y, walls along them and up."""
    L = math.sqrt(_dot(n, n)) or 1.0
    if abs(n[2]) / L >= 0.7:
        return (pos[0] / size, pos[1] / size)
    h = math.hypot(n[0], n[1]) or 1.0
    return ((pos[0] * -n[1] / h + pos[1] * n[0] / h) / size, -pos[2] / size)


_GITEM = re.compile(r"([ \t]*)<Item>\s*<ShaderIndex value=\"\d+\" />.*?</Item>[ \t]*\n?", re.S)


def _geometry_xml(indent: str, shader: int, tris) -> str:
    """A geometry of triangles of (position, normal, colour, uv) corners, in
    the layout MLO Studio's own models use."""
    pos = [v[0] for t in tris for v in t]
    lo, hi = _bounds(pos)
    i2 = indent + " "
    rows = []
    for t in tris:
        for p_, n, c, uv in t:
            rows.append(f"{i2}     " + "   ".join([" ".join(_num(x) for x in p_), " ".join(_num(x) for x in n),
                                                   " ".join(str(int(x)) for x in c),
                                                   " ".join(_num(x) for x in uv)]))
    idx = list(range(len(rows)))
    irows = [f"{i2}     " + " ".join(str(i) for i in idx[r:r + 24]) for r in range(0, len(idx), 24)]
    v3 = lambda tag, v: f'{i2}<{tag} x="{_num(v[0])}" y="{_num(v[1])}" z="{_num(v[2])}" w="0" />'
    return "\n".join([
        f"{indent}<Item>", f'{i2}<ShaderIndex value="{shader}" />', v3("BoundingBoxMin", lo),
        v3("BoundingBoxMax", hi), f"{i2}<VertexBuffer>", f'{i2} <Flags value="0" />',
        f'{i2} <Layout type="GTAV1">', f"{i2}  <Position />", f"{i2}  <Normal />", f"{i2}  <Colour0 />",
        f"{i2}  <TexCoord0 />", f"{i2} </Layout>", f"{i2} <Data>", *rows, f"{i2} </Data>",
        f"{i2}</VertexBuffer>", f"{i2}<IndexBuffer>", f"{i2} <Data>", *irows, f"{i2} </Data>",
        f"{i2}</IndexBuffer>", f"{indent}</Item>"]) + "\n"


class PaintResult(CutResult):
    def __init__(self, text: str, cut: int, notes: list[str], textures: list[str]):
        super().__init__(text, cut, notes)
        self.textures = textures  # the textures it uses, to embed (as <name>.dds)


def paint_model_xml(xml: str, paints: list, name: str = "model") -> PaintResult:
    """Repaints a .ydr XML: paints are (box in the model's space, texture,
    metres per repeat), the last one on top. Geometries no box touches keep
    their text exactly; a geometry left with nothing goes."""
    notes, total, used = [], 0, []
    sblock = re.search(r"<Shaders>(.*?)</Shaders>", xml, re.S)
    if not sblock:
        return PaintResult(xml, 0, [f"{name}: no shaders found; it wasn't painted."], [])
    first_new = len(re.findall(r"<RenderBucket ", sblock.group(1)))

    def one(m):
        nonlocal total
        item, indent = m.group(0), m.group(1)
        lay = _LAYOUT.search(item)
        names = re.findall(r"<(\w+)\s*/>", lay.group(1)) if lay else []
        if not names or any(n not in LAYOUT for n in names):
            return item
        parts = [LAYOUT[n] for n in names]
        offs, o = {}, 0
        for n, (size, _) in zip(names, parts):
            offs[n] = o
            o += size
        vb_end = item.index("</VertexBuffer>")
        vdata, idata = _DATA.search(item, 0, vb_end), _DATA.search(item, vb_end)
        if not vdata or not idata:
            return item
        vlines = [l for l in vdata.group(2).splitlines() if l.strip()]
        verts = [[float(x) for x in l.split()] for l in vlines]
        if any(len(v) != o for v in verts):
            return item
        idx = [int(x) for x in idata.group(2).split()]
        keep, new_verts, painted, changed = [], [], {}, 0
        for t in range(0, len(idx) - 2, 3):
            tri = [tuple(verts[i]) for i in idx[t:t + 3]]
            tb = _bounds([v[:3] for v in tri])
            polys, mine = [list(tri)], []
            for k in reversed(range(len(paints))):
                box = paints[k][0]
                if not _overlap(tb, box.bounds(), GROW):
                    continue
                rest = []
                for poly in polys:
                    r = _divide(poly, box)
                    if r is None:
                        rest.append(poly)
                    else:
                        mine.append((k, r[0]))
                        rest += r[1]
                polys = rest
            if not mine:
                keep += idx[t:t + 3]
                continue
            changed += 1
            for k, poly in mine:
                painted.setdefault(k, []).append(poly)
            for poly in polys:  # what's left of it stays as it was
                for i in range(1, len(poly) - 1):
                    for v in (poly[0], poly[i], poly[i + 1]):
                        if v in tri:
                            keep.append(idx[t + tri.index(v)])
                        else:
                            new_verts.append(_fix(list(v), parts))
                            keep.append(len(verts) + len(new_verts) - 1)
        if not changed:
            return item
        if len(verts) + len(new_verts) > 65535:
            notes.append(f"{name}: a part would have too many corners after painting; it wasn't painted.")
            return item
        total += changed
        out = ""
        if keep:  # the geometry, without what was painted
            vtext = vdata.group(2).rstrip()
            tail = vdata.group(2)[len(vtext):]
            vind = vlines[0][:len(vlines[0]) - len(vlines[0].lstrip())]
            vtext += "".join("\n" + _vertex_line(v, parts, vind) for v in new_verts) + tail
            itext = idata.group(2)
            iind_m = re.match(r"\s*\n(\s*)", itext)
            iind = iind_m.group(1) if iind_m else vind
            itail = itext[len(itext.rstrip()):]
            rows = [iind + " ".join(str(i) for i in keep[r:r + 24]) for r in range(0, len(keep), 24)]
            out = (item[:vdata.start(2)] + vtext + item[vdata.end(2):idata.start(2)]
                   + "\n" + "\n".join(rows) + itail + item[idata.end(2):])
        for k in sorted(painted):
            _, texture, size = paints[k]
            if texture not in used:
                used.append(texture)
            tris = []
            for poly in painted[k]:
                for i in range(1, len(poly) - 1):
                    corners = [_fix(list(v), parts) for v in (poly[0], poly[i], poly[i + 1])]
                    face = _cross(_sub(corners[1][:3], corners[0][:3]), _sub(corners[2][:3], corners[0][:3]))
                    tri = []
                    for v in corners:
                        n = tuple(v[offs["Normal"]:offs["Normal"] + 3]) if "Normal" in offs else face
                        col = tuple(v[offs["Colour0"]:offs["Colour0"] + 4]) if "Colour0" in offs else (255,) * 4
                        tri.append((tuple(v[:3]), n, col, _planar_uv(v[:3], face, size)))
                    tris.append(tri)
            if len(tris) * 3 > 65535:
                notes.append(f"{name}: too much painted in one part; some of it wasn't painted.")
                continue
            out += _geometry_xml(indent, first_new + used.index(texture), tris)
        return out

    text = _GITEM.sub(one, xml)
    if not total:
        return PaintResult(xml, 0, notes, [])
    # A shader per texture used, after the model's own (their numbers above).
    sind = re.search(r"\n([ \t]*)</Shaders>", text)
    pad = (sind.group(1) if sind else "  ") + " "
    shaders = "".join("\n" + "\n".join(pad + l[3:] for l in meshgen._shader(t).splitlines()) for t in used)
    text = text[:sind.start()] + shaders + text[sind.start():]
    # The textures, in the model's own texture dictionary.
    td = re.search(r"<TextureDictionary>(.*?)</TextureDictionary>", text, re.S)
    have = set(re.findall(r"<Name>([^<]+)</Name>", td.group(1))) if td else set()
    add = [t for t in used if t not in have]
    if add:
        items = "\n".join("\n".join(pad + l[3:] for l in meshgen._embedded(t).splitlines()) for t in add)
        close = re.search(r"\n([ \t]*)</TextureDictionary>", text)
        if close:
            text = text[:close.start()] + "\n" + items + text[close.start():]
        else:
            empty = re.search(r"([ \t]*)<TextureDictionary\s*/>", text)
            at = re.search(r"([ \t]*)<Shaders>", text)
            block = f"{at.group(1)}<TextureDictionary>\n{items}\n{at.group(1)}</TextureDictionary>\n"
            if empty:
                text = text[:empty.start()] + block.rstrip("\n") + text[empty.end():]
            else:
                text = text[:at.start()] + block + text[at.start():]
    return PaintResult(text, total, notes, used)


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


# ------------------------------------------------------------ moving parts
# Move boxes (model.BuildingMove) move part of a building as one piece:
# faces are cut at the box, and what's inside moves rigidly. Round the box a
# blend band (cut too) takes up the difference, stretching the faces there a
# little so nothing tears or overlaps; beyond it nothing changes. Done
# before cutting and painting, which then see the building where it was
# moved to. A move is (box, offset, band width), in the file's space.
def moving(p: Project, b: Building) -> list:
    """(world box, world offset, blend band width) for each move box
    reaching the building, in drawing order."""
    if not b.models:
        return []
    reach = [model_world_bounds(m) for m in b.models]
    a = math.radians(p.heading)
    c, s = math.cos(a), math.sin(a)
    out = []
    for mv in p.building_moves:
        if not (mv.dx or mv.dy or mv.dz):
            continue
        box = area_box(p, mv)
        off = (mv.dx * c - mv.dy * s, mv.dx * s + mv.dy * c, mv.dz)
        # Wider than the move: else the band on the side it moves into folds over.
        band = max(mv.blend, 1.5 * math.sqrt(_dot(off, off)), 0.02)
        if any(_overlap(box.bounds(), r, band + GROW) for r in reach):
            out.append((box, off, band))
    return out


def _offset_at(v, moves):
    """How far a point moves: the whole offset inside a box, less and less
    across its band, nothing beyond. Moves add up. None if it stays."""
    x = y = z = 0.0
    hit = False
    for box, off, band in moves:
        out = max(_dot(n, v) - d for n, d in box.sides)
        if out >= band - EPS:
            continue
        k = 1.0 - max(0.0, out) / band
        x, y, z, hit = x + off[0] * k, y + off[1] * k, z + off[2] * k, True
    return (x, y, z) if hit and (x or y or z) else None


def _split_keep(poly, n, d):
    """Both sides of a convex polygon cut by a plane, the empty ones left out."""
    dist = [_dot(n, v) - d for v in poly]
    if all(x <= EPS for x in dist) or all(x >= -EPS for x in dist):
        return [poly]
    return [q for q in _split(poly, n, d) if len(q) >= 3 and _area(q) > TINY]


def _reshape(poly, moves):
    """Convex pieces of the polygon, cut at each box and its band's outer
    edge that reach it; None if none do (keep it as it is)."""
    lo, hi = _bounds([v[:3] for v in poly])
    pieces, touched = [list(poly)], False
    for box, _off, band in moves:
        if not _overlap((lo, hi), box.bounds(), band + GROW):
            continue
        touched = True
        for n, d in box.sides:
            for at in (d, d + band):
                pieces = [q for pc in pieces for q in _split_keep(pc, n, at)]
    return pieces if touched else None


def _moved(v, moves):
    off = _offset_at(v, moves)
    return v if off is None else (v[0] + off[0], v[1] + off[1], v[2] + off[2]) + tuple(v[3:])


def _vec_attr(text: str, tag: str):
    m = re.search(rf'<{tag} x="([^"]+)" y="([^"]+)" z="([^"]+)"', text)
    return (m, tuple(float(x) for x in m.groups())) if m else (None, None)


def _set_vec(text: str, m, v) -> str:
    """Rewrites the x, y, z of a tag found by _vec_attr (and its w, which
    CodeWalker writes as a copy of x)."""
    tag_end = text.index("/>", m.start())
    tag = text[m.start():tag_end]
    tag = re.sub(r'x="[^"]+" y="[^"]+" z="[^"]+"',
                 f'x="{_num(v[0])}" y="{_num(v[1])}" z="{_num(v[2])}"', tag)
    tag = re.sub(r'w="[^"]+"', f'w="{_num(v[0])}"', tag)
    return text[:m.start()] + tag + text[tag_end:]


def _grow(text: str, lo_tag: str, hi_tag: str, lo, hi) -> str:
    """Widens the first lo_tag/hi_tag pair in text to take in lo..hi."""
    m, old = _vec_attr(text, lo_tag)
    if m and any(lo[i] < old[i] for i in range(3)):
        text = _set_vec(text, m, tuple(min(lo[i], old[i]) for i in range(3)))
    m, old = _vec_attr(text, hi_tag)
    if m and any(hi[i] > old[i] for i in range(3)):
        text = _set_vec(text, m, tuple(max(hi[i], old[i]) for i in range(3)))
    return text


def _with_position(line: str, at: int, pos) -> str:
    """A vertex line with only its three position numbers changed (the
    spacing CodeWalker wrote is kept)."""
    parts = re.split(r"(\s+)", line)
    k = 0
    for j, w in enumerate(parts):
        if w and not w.isspace():
            if at <= k < at + 3:
                parts[j] = _num(pos[k - at])
            k += 1
    return "".join(parts)


def move_model_xml(xml: str, moves: list, name: str = "model") -> CutResult:
    """Moves part of a .ydr XML (moves in the model's own space, see above).
    Parts no move reaches keep their text exactly; each part that changed
    gets its bounding box redone, and the model's grows to hold them.
    .cut is the number of corners moved."""
    notes, total, reach = [], 0, []

    def one(m):
        nonlocal total
        item = m.group(0)
        lay = _LAYOUT.search(item)
        names = re.findall(r"<(\w+)\s*/>", lay.group(1)) if lay else []
        if not names or names[0] != "Position" or any(n not in LAYOUT for n in names):
            if names:
                notes.append(f"{name}: a part with an unusual vertex layout ({', '.join(names)}) wasn't moved.")
            return item
        parts = [LAYOUT[n] for n in names]
        width = sum(s for s, _ in parts)
        vb_end = item.index("</VertexBuffer>")
        vdata, idata = _DATA.search(item, 0, vb_end), _DATA.search(item, vb_end)
        if not vdata or not idata:
            return item
        raw = vdata.group(2)
        body = raw.rstrip()
        lines = body.split("\n")
        rows = [i for i, l in enumerate(lines) if l.strip()]
        verts = [tuple(float(x) for x in lines[i].split()) for i in rows]
        if any(len(v) != width for v in verts):
            notes.append(f"{name}: a part's vertices didn't match its layout; it wasn't moved.")
            return item
        idx = [int(x) for x in idata.group(2).split()]
        indent = lines[rows[0]][:len(lines[rows[0]]) - len(lines[rows[0]].lstrip())] if rows else ""
        new_verts, new_idx, known, cut = [], [], {}, 0
        for t in range(0, len(idx) - 2, 3):
            tri = [verts[i] for i in idx[t:t + 3]]
            pieces = _reshape(tri, moves)
            if pieces is None or len(pieces) == 1:
                new_idx += idx[t:t + 3]
                continue
            cut += 1
            for piece in pieces:
                ids = []
                for v in piece:
                    if v in tri:  # one of its own corners
                        ids.append(idx[t + tri.index(v)])
                    else:
                        if v not in known:
                            new_verts.append(v)
                            known[v] = len(verts) + len(new_verts) - 1
                        ids.append(known[v])
                for k in range(1, len(ids) - 1):
                    new_idx += [ids[0], ids[k], ids[k + 1]]
        if len(verts) + len(new_verts) > 65535:
            notes.append(f"{name}: a part would have too many corners after moving; it wasn't moved.")
            return item
        moved, pos = 0, []
        for i, v in zip(rows, verts):
            to = _moved(v, moves)
            if to is not v:
                moved += 1
                lines[i] = _with_position(lines[i], 0, to)
            pos.append(to[:3])
        added = []
        for v in new_verts:
            to = _moved(v, moves)
            moved += to is not v
            pos.append(to[:3])
            added.append(_vertex_line(_fix(list(to), parts), parts, indent))
        if not moved:
            return item
        total += moved
        lo, hi = _bounds(pos)
        reach.extend([lo, hi])
        vtext = "\n".join(lines) + "".join("\n" + a for a in added) + raw[len(body):]
        if cut:
            itext = idata.group(2)
            iind_m = re.match(r"\s*\n(\s*)", itext)
            iind = iind_m.group(1) if iind_m else indent
            rows_i = [iind + " ".join(str(i) for i in new_idx[r:r + 24]) for r in range(0, len(new_idx), 24)]
            itext = "\n" + "\n".join(rows_i) + itext[len(itext.rstrip()):]
        else:
            itext = idata.group(2)
        item = (item[:vdata.start(2)] + vtext + item[vdata.end(2):idata.start(2)]
                + itext + item[idata.end(2):])
        head_end = item.index("<VertexBuffer>")
        head = item[:head_end]
        for tag, v in (("BoundingBoxMin", lo), ("BoundingBoxMax", hi)):
            mm, _ = _vec_attr(head, tag)
            if mm:
                head = _set_vec(head, mm, v)
        return head + item[head_end:]

    text = _GITEM.sub(one, xml)
    if reach:  # the whole model's box and ball take in what moved
        lo, hi = _bounds(reach)
        start = text.find("<ShaderGroup>")
        top, rest = (text[:start], text[start:]) if start > 0 else (text, "")
        top = _grow(top, "BoundingBoxMin", "BoundingBoxMax", lo, hi)
        cm, centre = _vec_attr(top, "BoundingSphereCenter")
        rm = re.search(r'<BoundingSphereRadius value="([^"]+)"', top)
        if cm and rm:
            need = max(math.dist(centre, c) for c in _box_corners(lo, hi))
            if need > float(rm.group(1)):
                top = top[:rm.start(1)] + _num(need) + top[rm.end(1):]
        text = top + rest
    return CutResult(text, total, notes)


def move_collision_xml(xml: str, moves: list, name: str = "collision") -> CutResult:
    """Moves part of a .ybn XML (moves in world space): triangles, and boxes
    a move reaches (made triangles), are cut as in move_model_xml; round
    shapes (capsules, spheres...) move with their corners. Each part that
    moved, and the whole, get their boxes widened to hold them."""
    notes, total, reach = [], 0, []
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
            notes.append(f"{name}: a part placed with a turn wasn't moved.")
            continue
        km = re.search(r"(<VertexColours>)(.*?)(</VertexColours>)", seg, re.S)
        centre = tuple(float(v) for v in cm.groups())
        local = [(box.moved(lambda w, c=centre: _sub(w, c)), off, band) for box, off, band in moves]
        vlines = [l for l in vm.group(2).splitlines() if l.strip()]
        verts = [tuple(float(x) for x in l.replace(",", " ").split()) for l in vlines]
        if km:  # a colour per corner, carried along (blended for new corners)
            klines = [l for l in km.group(2).splitlines() if l.strip()]
            if len(klines) != len(verts):
                notes.append(f"{name}: a part's corner colours didn't match its corners; it wasn't moved.")
                continue
            verts = [v + tuple(float(x) for x in k.replace(",", " ").split()) for v, k in zip(verts, klines)]
        indent = vlines[0][:len(vlines[0]) - len(vlines[0].lstrip())] if vlines else ""
        kept, new_verts, known, cut = [], [], {}, 0

        def emit(ind, mat, pieces, own):
            for piece in pieces:
                ids = []
                for v in piece:
                    if v in own:
                        ids.append(own[v])
                    else:
                        if v not in known:
                            new_verts.append(v)
                            known[v] = len(verts) + len(new_verts) - 1
                        ids.append(known[v])
                for k in range(1, len(ids) - 1):
                    kept.append(f'{ind}<Triangle m="{mat}" v1="{ids[0]}" v2="{ids[k]}" v3="{ids[k + 1]}" '
                                f'f1="0" f2="0" f3="0" />')

        for line in pm.group(2).splitlines():
            if not line.strip():
                continue
            t, bm = _TRI.match(line), _BOX.match(line)
            if bm:
                ids = [int(bm.group(i)) for i in (3, 4, 5, 6)]
                faces = box_triangles([verts[i] for i in ids])
                shaped = [_reshape(f, local) for f in faces]
                if any(s is not None for s in shaped):
                    cut += 1
                    emit(bm.group(1), bm.group(2),
                         [pc for f, s in zip(faces, shaped) for pc in (s if s is not None else [f])],
                         {verts[i]: i for i in ids})
                    continue
            elif t:
                ids = [int(t.group(i)) for i in (3, 4, 5)]
                tri = [verts[i] for i in ids]
                pieces = _reshape(tri, local)
                if pieces is not None and len(pieces) > 1:
                    cut += 1
                    emit(t.group(1), t.group(2), pieces, {v: i for v, i in zip(tri, ids)})
                    continue
            kept.append(line)
        if len(verts) + len(new_verts) > 32767:
            notes.append(f"{name}: a part would have too many corners after moving; it wasn't moved.")
            continue
        moved_n, all_pos, rows = 0, [], []
        for v in verts + new_verts:
            to = _moved(v, local)
            moved_n += to is not v
            all_pos.append((to[0] + centre[0], to[1] + centre[1], to[2] + centre[2]))
            rows.append(to)
        if not moved_n:
            continue
        total += moved_n
        lo, hi = _bounds(all_pos)
        reach.extend([lo, hi])
        vtail = vm.group(2)[len(vm.group(2).rstrip()):]
        vtext = "".join(f"\n{indent}{_num(v[0])}, {_num(v[1])}, {_num(v[2])}" for v in rows) + vtail
        edits = [(vm.start(2), vm.end(2), vtext)]
        if km:
            ktail = km.group(2)[len(km.group(2).rstrip()):]
            ktext = "".join(f"\n{indent}" + ", ".join(str(max(0, min(255, int(round(x))))) for x in v[3:7])
                            for v in rows) + ktail
            edits.append((km.start(2), km.end(2), ktext))
        if cut:
            ptail = pm.group(2)[len(pm.group(2).rstrip()):]
            edits.append((pm.start(2), pm.end(2), "\n" + "\n".join(kept) + ptail))
        for start, end, text in sorted(edits, reverse=True):  # back to front: offsets stay right
            seg = seg[:start] + text + seg[end:]
        seg = _grow(seg, "BoxMin", "BoxMax", lo, hi)
        out.append(xml[last:a])
        out.append(seg)
        last = b
    out.append(xml[last:])
    text = "".join(out)
    if reach:
        lo, hi = _bounds(reach)
        text = _grow(text, "BoxMin", "BoxMax", lo, hi)  # the first pair is the whole file's
    return CutResult(text, total, notes)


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
    """Writes the copies of the buildings' files that move boxes move,
    openings cut or texture areas paint into xml_dir, with the textures models need next to
    them. Returns (XML paths in load order, notes). Reads the game's files
    the first time (gamefiles.export): call it off the UI thread."""
    paths, notes = [], []
    for b in p.buildings:
        boxes, paints, moves = cut_boxes(p, b), painting(p, b), moving(p, b)
        if not boxes and not paints and not moves:
            continue
        solid = list(b.collisions) if collisions and (boxes or moves) else []
        wanted = [m.ydr for m in cut_models(b)] + solid
        xml = gamefiles.export(wanted, codewalker, cache)
        os.makedirs(xml_dir, exist_ok=True)
        textures = _paint_textures(paints, xml_dir, codewalker, cache, notes) if paints else {}
        for m in cut_models(b):
            to_model = lambda w, m=m: world_to_model(m, w)
            with open(xml[m.ydr], encoding="utf-8") as fh:
                text = fh.read()
            changed = False
            if moves:
                r = move_model_xml(text, [(box.moved(to_model), _vec_to_model(m, off), band)
                                          for box, off, band in moves], m.archetype)
                notes += r.notes
                if r.cut:
                    text, changed = r.text, True
            if boxes:
                r = cut_model_xml(text, [box.moved(to_model) for box in boxes], m.archetype)
                notes += r.notes
                if r.cut:
                    text, changed = r.text, True
            if paints and m is b.models[0]:
                local = []
                for a, box in paints:
                    if id(a) in textures:
                        s = textures[id(a)]
                        local.append((box.moved(to_model), s[0], s[1]))
                r = paint_model_xml(text, local, m.archetype)
                notes += r.notes
                if r.cut:
                    text, changed = r.text, True
            if not changed:
                continue
            name = file_name(m.ydr)
            paths.append(os.path.join(xml_dir, name + ".xml"))
            with open(paths[-1], "w", encoding="utf-8") as fh:
                fh.write(text)
            tex = os.path.join(os.path.dirname(xml[m.ydr]), os.path.splitext(name)[0])
            if os.path.isdir(tex):
                for t in os.listdir(tex):
                    shutil.copyfile(os.path.join(tex, t), os.path.join(xml_dir, t))
        for c in solid:
            with open(xml[c], encoding="utf-8") as fh:
                text = fh.read()
            changed = False
            for step, arg in ((move_collision_xml, moves), (cut_collision_xml, boxes)):
                if arg:
                    r = step(text, arg, file_name(c))
                    notes += r.notes
                    if r.cut:
                        text, changed = r.text, True
            if changed:
                paths.append(os.path.join(xml_dir, file_name(c) + ".xml"))
                with open(paths[-1], "w", encoding="utf-8") as fh:
                    fh.write(text)
    return paths, notes


def _paint_textures(paints, xml_dir: str, codewalker: str, cache, notes: list) -> dict:
    """{id(area): (texture name, metres per repeat)} for the areas painting a
    building, each texture's .dds put in xml_dir (for the model to embed):
    MLO Studio's plaster, or the game's, read from its texture dictionary.
    An area whose texture can't be found is left out, with a note."""
    from . import cwview, walls  # walls needs this module: import late
    out, where = {}, None
    for a, _ in paints:
        txd, texture, size = walls.surface(a.tex)
        if not txd:
            with open(os.path.join(xml_dir, texture + ".dds"), "wb") as fh:
                fh.write(meshgen.plaster_dds())
            out[id(a)] = (texture, size)
            continue
        ytd = (a.tex or {}).get("ytd")
        if not ytd:
            if where is None:
                where = dict(cwview.read_ytds() or [])
            ytd = where.get(txd)
        if not ytd:
            notes.append(f"Couldn't find the texture file {txd}: choose the area's texture again.")
            continue
        xml = gamefiles.export([ytd], codewalker, cache)[ytd]
        # CodeWalker writes the textures into a folder named after the file
        folder = os.path.join(os.path.dirname(xml), os.path.basename(xml).split(".")[0])
        dds = next((os.path.join(folder, f) for f in
                    (os.listdir(folder) if os.path.isdir(folder) else [])
                    if f.lower() == texture.lower() + ".dds"), None)
        if not dds:
            notes.append(f"{texture} isn't in {txd}: choose the area's texture again.")
            continue
        shutil.copyfile(dds, os.path.join(xml_dir, texture + ".dds"))
        out[id(a)] = (texture, size)
    return out


# ------------------------------------------------------------ drawing
_outline_cache: dict = {}


_edge_cache: dict = {}
CREASE = math.cos(math.radians(20))  # faces meeting more sharply than this show their edge


def feature_edges(tris) -> list:
    """The edges worth drawing of a mesh: where it ends, and where faces
    meet at an angle (not the diagonals across flat faces). Triangles are
    three positions each; the edges are pairs of positions."""
    faces: dict = {}
    for tri in tris:
        n = _cross(_sub(tri[1], tri[0]), _sub(tri[2], tri[0]))
        L = math.sqrt(_dot(n, n))
        if L < 1e-9:
            continue
        n = (n[0] / L, n[1] / L, n[2] / L)
        for i in range(3):
            a, b = tri[i], tri[(i + 1) % 3]
            ka, kb = tuple(round(x, 3) for x in a), tuple(round(x, 3) for x in b)
            if ka == kb:
                continue
            key = (ka, kb) if ka < kb else (kb, ka)
            faces.setdefault(key, []).append(n)
    out = []
    for (a, b), ns in faces.items():
        if len(ns) == 1 or any(_dot(ns[0], n) < CREASE for n in ns[1:]):
            out.append((a, b))
    return out


def model_edges(p: Project, b: Building, cache: str | None = None) -> list | None:
    """The building's main model as edges in MLO-local space (for the side
    views: see feature_edges), from its most detailed version. None until
    its model has been read (gamefiles.export)."""
    m = b.models[0]
    path = gamefiles.xml_path(m.ydr, cache)
    if not os.path.isfile(path):
        return None
    key = (path, os.path.getmtime(path), tuple(m.pos), tuple(m.rot), p.pos_x, p.pos_y, p.pos_z, p.heading)
    if key not in _edge_cache:
        with open(path, encoding="utf-8") as fh:
            xml = fh.read()
        hi = re.search(r"<DrawableModelsHigh>.*?</DrawableModelsHigh>", xml, re.S)
        edges = feature_edges(model_triangles(hi.group(0) if hi else xml))
        to = lambda v: world_to_local(p, model_to_world(m, v))
        if len(_edge_cache) > 16:
            _edge_cache.clear()
        _edge_cache[key] = [(to(a), to(c)) for a, c in edges]
    return _edge_cache[key]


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
