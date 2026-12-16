"""Generate simple models and collisions as CodeWalker XML.

MLO Studio building walls itself (see HANDOFF.md, "the one-stop shop"):
straight wall pieces with rectangular holes (Slab), as

  * a model (.ydr.xml) with a small generated texture (.dds) embedded, or
    textures from the game's own texture dictionaries, and
  * a collision (.ybn.xml) made of boxes (and triangles for shaped floors),
    which is what stops you walking through it in game.

CodeWalker converts both to the binary files FiveM streams (cwconvert).
The XML follows what CodeWalker exports for Rockstar's own files
(v_66_duct.ydr and v_shop_247.ybn from the 24/7 were the reference).
"""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field


@dataclass
class Mesh:
    """Triangles with one normal and UV per vertex (flat faces, so vertices
    aren't shared between faces)."""
    positions: list = field(default_factory=list)  # (x, y, z)
    normals: list = field(default_factory=list)
    uvs: list = field(default_factory=list)
    indices: list = field(default_factory=list)    # 3 per triangle

    def quad(self, corners, normal, uvs):
        """Adds a flat quad. `corners` go counter-clockwise seen from the side
        the normal points to, which is the side the game draws."""
        base = len(self.positions)
        self.positions += corners
        self.normals += [normal] * 4
        self.uvs += uvs
        self.indices += [base, base + 1, base + 2, base + 2, base + 3, base]

    def tri(self, corners, normal, uvs):
        """Adds a flat triangle, counter-clockwise seen from the normal side.
        (quads() only works on meshes made of quads alone.)"""
        base = len(self.positions)
        self.positions += corners
        self.normals += [normal] * 3
        self.uvs += uvs
        self.indices += [base, base + 1, base + 2]

    def extend(self, other: "Mesh"):
        """Adds all of `other`'s triangles."""
        base = len(self.positions)
        self.positions += other.positions
        self.normals += other.normals
        self.uvs += other.uvs
        self.indices += [base + i for i in other.indices]

    def bounds(self):
        xs, ys, zs = zip(*self.positions)
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))

    def quads(self):
        """Each quad as (corners, normal, uvs), in the order added."""
        for i in range(0, len(self.positions), 4):
            yield self.positions[i:i + 4], self.normals[i], self.uvs[i:i + 4]


EPS = 1e-6


def _face(m: Mesh, axis: int, sign: int, at: float, u1, u2, v1, v2):
    """Adds an axis-aligned quad in the plane coordinate[axis] == at, facing
    +axis (sign 1) or -axis (sign -1). It spans u1..u2 and v1..v2 on the
    other two axes, in cyclic order (axis + 1, axis + 2), so the corners
    below go counter-clockwise seen from +axis. UVs are 1 per metre."""
    def pt(u, v):
        p = [0.0, 0.0, 0.0]
        p[axis], p[(axis + 1) % 3], p[(axis + 2) % 3] = at, u, v
        return tuple(p)
    corners = [pt(u1, v1), pt(u2, v1), pt(u2, v2), pt(u1, v2)]
    if sign < 0:
        corners.reverse()
    normal = tuple(float(sign) if i == axis else 0.0 for i in range(3))
    # Walls (X and Y faces): along, and up the texture; floors: X and Y.
    uv = {0: lambda c: (c[1], -c[2]), 1: lambda c: (c[0], -c[2]), 2: lambda c: (c[0], c[1])}[axis]
    m.quad(corners, normal, [uv(c) for c in corners])


FRAME = 0.1  # m: the border of a frame round an opening deeper than its wall


@dataclass
class Slab:
    """A straight piece of wall with rectangular holes (doors, windows,
    openings between rooms). X runs along it from 0 to `length`, Y through it
    from `y1` (front) to `y2` (back), Z from `z1` to `z2`. Holes are
    (x1, z1, x2, z2). Framed holes are (x1, z1, x2, z2, depth) deeper than
    the slab: a boxed frame FRAME wide round the sides and top (and bottom,
    off the floor) fills a hole that much bigger, sticking out both sides.
    No two may overlap, frames included."""
    length: float
    z1: float
    z2: float
    y1: float
    y2: float
    holes: list = field(default_factory=list)
    frames: list = field(default_factory=list)

    def _frame_hole(self, f):
        x1, z1, x2, z2, _ = f
        sill = z1 > self.z1 + EPS  # a window: framed underneath too
        return (x1 - FRAME, z1 - FRAME if sill else z1, x2 + FRAME, z2 + FRAME)

    def frame_boxes(self):
        """The frames as boxes (x1, y1, z1, x2, y2, z2): two jambs the full
        height, a head over the opening and, for a window, a sill."""
        mid = (self.y1 + self.y2) / 2
        out = []
        for f in self.frames:
            x1, z1, x2, z2, depth = f
            hx1, hz1, hx2, hz2 = self._frame_hole(f)
            hz2 = min(hz2, self.z2)
            ya, yb = mid - depth / 2, mid + depth / 2
            parts = [(hx1, hz1, x1, hz2), (x2, hz1, hx2, hz2), (x1, z2, x2, hz2)]
            if hz1 < z1 - EPS:
                parts.append((x1, hz1, x2, z1))
            out += [(a, ya, b, c, yb, d) for a, b, c, d in parts if c - a > EPS and d - b > EPS]
        return out

    def clipped_holes(self):
        out = []
        for x1, z1, x2, z2 in self.holes + [self._frame_hole(f) for f in self.frames]:
            x1, x2 = max(min(x1, x2), 0.0), min(max(x1, x2), self.length)
            z1, z2 = max(min(z1, z2), self.z1), min(max(z1, z2), self.z2)
            if x2 - x1 > EPS and z2 - z1 > EPS:
                out.append((x1, z1, x2, z2))
        return sorted(out)

    def rects(self):
        """The solid parts in (x, z) as rectangles (x1, z1, x2, z2): the slab cut
        at every hole's sides, minus the holes, with equal neighbours merged."""
        holes = self.clipped_holes()
        xs = sorted({0.0, self.length} | {h[0] for h in holes} | {h[2] for h in holes})
        cols = []  # [x1, x2, [(z1, z2), ...]]
        for a, b in zip(xs, xs[1:]):
            if b - a <= EPS:
                continue
            pieces, z = [], self.z1
            for c1, c2 in sorted((h[1], h[3]) for h in holes if h[0] <= a + EPS and h[2] >= b - EPS):
                if c1 > z + EPS:
                    pieces.append((z, c1))
                z = max(z, c2)
            if self.z2 > z + EPS:
                pieces.append((z, self.z2))
            if cols and cols[-1][2] == pieces and abs(cols[-1][1] - a) <= EPS:
                cols[-1][1] = b
            else:
                cols.append([a, b, pieces])
        return [(a, z1, b, z2) for a, b, pieces in cols for z1, z2 in pieces]

    def solid_boxes(self):
        """The solid parts as boxes (x1, y1, z1, x2, y2, z2), for collision:
        the wall's, then the frames'."""
        return [(x1, self.y1, z1, x2, self.y2, z2) for x1, z1, x2, z2 in self.rects()] + self.frame_boxes()

    def mesh(self, m: Mesh | None = None, front=True, back=True, ends=True, top=True,
             bottom=False) -> Mesh:
        """The visible faces, added to `m`: the front (facing -Y) and back
        (+Y), the holes' insides ("reveals"), and where solid, the ends, top and
        bottom (left out by default: it sits on the floor)."""
        m = m if m is not None else Mesh()
        y1, y2, length = self.y1, self.y2, self.length
        for x1, z1, x2, z2 in self.rects():
            if front:
                _face(m, 1, -1, y1, z1, z2, x1, x2)
            if back:
                _face(m, 1, 1, y2, z1, z2, x1, x2)
            if ends and x1 <= EPS:
                _face(m, 0, -1, 0.0, y1, y2, z1, z2)
            if ends and x2 >= length - EPS:
                _face(m, 0, 1, length, y1, y2, z1, z2)
            if top and z2 >= self.z2 - EPS:
                _face(m, 2, 1, z2, x1, x2, y1, y2)
            if bottom and z1 <= self.z1 + EPS:
                _face(m, 2, -1, z1, x1, x2, y1, y2)
        for x1, z1, x2, z2 in self.clipped_holes():  # facing into the opening
            if x1 > EPS:
                _face(m, 0, 1, x1, y1, y2, z1, z2)
            if x2 < length - EPS:
                _face(m, 0, -1, x2, y1, y2, z1, z2)
            if z2 < self.z2 - EPS:
                _face(m, 2, -1, z2, x1, x2, y1, y2)
            if z1 > self.z1 + EPS:
                _face(m, 2, 1, z1, x1, x2, y1, y2)
        for x1, fy1, z1, x2, fy2, z2 in self.frame_boxes():  # every side but one on the floor
            _face(m, 1, -1, fy1, z1, z2, x1, x2)
            _face(m, 1, 1, fy2, z1, z2, x1, x2)
            _face(m, 0, -1, x1, fy1, fy2, z1, z2)
            _face(m, 0, 1, x2, fy1, fy2, z1, z2)
            _face(m, 2, 1, z2, x1, x2, fy1, fy2)
            if z1 > self.z1 + EPS:
                _face(m, 2, -1, z1, x1, x2, fy1, fy2)
        return m


@dataclass
class Wall:
    """A wall type: one straight wall with an optional door, placed in an
    interior like any prop. Its own space: X along it from 0, Y through it
    from 0 (front) to `thickness`, Z up from the floor."""
    width: float = 4.0
    height: float = 3.0
    thickness: float = 0.2
    door_x: float | None = 1.5   # None: no door
    door_width: float = 1.0
    door_height: float = 2.1

    def check(self) -> None:
        if min(self.width, self.height, self.thickness) <= 0:
            raise ValueError("The wall's width, height and thickness must be above 0.")
        if self.door_x is None:
            return
        if self.door_width <= 0 or self.door_height <= 0:
            raise ValueError("The door's width and height must be above 0.")
        if self.door_x < 0 or self.door_x + self.door_width > self.width + EPS:
            raise ValueError("The door must fit inside the wall's width.")
        if self.door_height >= self.height:
            raise ValueError("The door must be lower than the wall.")

    def slab(self) -> Slab:
        self.check()
        holes = [] if self.door_x is None else [
            (self.door_x, 0.0, self.door_x + self.door_width, self.door_height)]
        return Slab(self.width, 0.0, self.height, 0.0, self.thickness, holes)

    def solid_boxes(self):
        """The solid parts as boxes (x1, y1, z1, x2, y2, z2): the whole wall,
        or left of, above and right of the door."""
        return self.slab().solid_boxes()

    def mesh(self) -> Mesh:
        return self.slab().mesh()


# ------------------------------------------------------------------ texture
def plaster_dds(size: int = 64) -> bytes:
    """A plain light plaster texture with faint lines every half metre (at
    1 texture repeat per metre), so the UVs can be seen. Uncompressed BGRA."""
    px = bytearray()
    for y in range(size):
        for x in range(size):
            v = 200 if (x % (size // 2) == 0 or y % (size // 2) == 0) else 222
            px += bytes((v - 8, v - 4, v, 255))  # B, G, R, A: slightly warm
    header = struct.pack(
        "<4sIIIIIII44sIIIIIIIIIIIII", b"DDS ", 124,
        0x1 | 0x2 | 0x4 | 0x8 | 0x1000,  # caps, height, width, pitch, pixel format
        size, size, size * 4, 0, 1, b"\0" * 44,
        32, 0x1 | 0x40, 0, 32,           # pixel format: alpha + RGB, 32 bits
        0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000,
        0x1000, 0, 0, 0, 0)              # caps: texture
    return header + bytes(px)


# ------------------------------------------------------------------ XML
def _f(v: float) -> str:
    return f"{v:.6f}".rstrip("0").rstrip(".") if v != 0 else "0"


def _xyz(tag, v, pad):
    return f'{pad}<{tag} x="{_f(v[0])}" y="{_f(v[1])}" z="{_f(v[2])}" />'


def _sphere(lo, hi):
    c = tuple((a + b) / 2 for a, b in zip(lo, hi))
    return c, math.dist(lo, hi) / 2


def joined(meshes) -> Mesh:
    """One Mesh with all of `meshes`' triangles."""
    out = Mesh()
    for m in meshes:
        out.extend(m)
    return out


def _embedded(texture: str) -> str:
    return f"""   <Item>
    <Name>{texture}</Name>
    <Unk32 value="128" />
    <Usage>DIFFUSE</Usage>
    <UsageFlags>UNK24</UsageFlags>
    <ExtraFlags value="0" />
    <Width value="64" />
    <Height value="64" />
    <MipLevels value="1" />
    <Format>D3DFMT_A8R8G8B8</Format>
    <FileName>{texture}.dds</FileName>
   </Item>"""


def _shader(texture: str) -> str:
    return f"""   <Item>
    <Name>default</Name>
    <FileName>default.sps</FileName>
    <RenderBucket value="0" />
    <Parameters>
     <Item name="DiffuseSampler" type="Texture">
      <Name>{texture}</Name>
     </Item>
     <Item name="matMaterialColorScale" type="Vector" x="1" y="0" z="0" w="1" />
     <Item name="HardAlphaBlend" type="Vector" x="1" y="0" z="0" w="0" />
     <Item name="useTessellation" type="Vector" x="0" y="0" z="0" w="0" />
     <Item name="wetnessMultiplier" type="Vector" x="1" y="0" z="0" w="0" />
     <Item name="globalAnimUV1" type="Vector" x="0" y="1" z="0" w="0" />
     <Item name="globalAnimUV0" type="Vector" x="1" y="0" z="0" w="0" />
    </Parameters>
   </Item>"""


def _geometry(i: int, mesh: Mesh) -> str:
    lo, hi = mesh.bounds()
    verts = "\n".join(
        f"       {_f(p[0])} {_f(p[1])} {_f(p[2])}   {_f(n[0])} {_f(n[1])} {_f(n[2])}"
        f"   255 255 255 255   {_f(u[0])} {_f(u[1])}"
        for p, n, u in zip(mesh.positions, mesh.normals, mesh.uvs))
    idx = mesh.indices
    rows = "\n".join("       " + " ".join(str(i) for i in idx[r:r + 24]) for r in range(0, len(idx), 24))
    return f"""    <Item>
     <ShaderIndex value="{i}" />
     <BoundingBoxMin x="{_f(lo[0])}" y="{_f(lo[1])}" z="{_f(lo[2])}" w="0" />
     <BoundingBoxMax x="{_f(hi[0])}" y="{_f(hi[1])}" z="{_f(hi[2])}" w="0" />
     <VertexBuffer>
      <Flags value="0" />
      <Layout type="GTAV1">
       <Position />
       <Normal />
       <Colour0 />
       <TexCoord0 />
      </Layout>
      <Data>
{verts}
      </Data>
     </VertexBuffer>
     <IndexBuffer>
      <Data>
{rows}
      </Data>
     </IndexBuffer>
    </Item>"""


def ydr_xml(name: str, parts: list) -> str:
    """A drawable with a geometry per part, (Mesh, texture, embedded), each
    with the default shader and that diffuse texture: embedded from
    `texture`.dds next to the XML, or, not embedded, a game texture found
    through the archetype's texture dictionary."""
    lo, hi = joined(m for m, _, _ in parts).bounds()
    centre, radius = _sphere(lo, hi)
    embedded = list(dict.fromkeys(t for _, t, e in parts if e))
    textures = ("  <TextureDictionary>\n" + "\n".join(_embedded(t) for t in embedded)
                + "\n  </TextureDictionary>\n") if embedded else ""
    shaders = "\n".join(_shader(t) for _, t, _ in parts)
    geometries = "\n".join(_geometry(i, m) for i, (m, _, _) in enumerate(parts))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Drawable>
 <Name>{name}</Name>
{_xyz("BoundingSphereCenter", centre, " ")}
 <BoundingSphereRadius value="{_f(radius)}" />
{_xyz("BoundingBoxMin", lo, " ")}
{_xyz("BoundingBoxMax", hi, " ")}
 <LodDistHigh value="9998" />
 <LodDistMed value="9998" />
 <LodDistLow value="9998" />
 <LodDistVlow value="9998" />
 <FlagsHigh value="1" />
 <FlagsMed value="0" />
 <FlagsLow value="0" />
 <FlagsVlow value="0" />
 <ShaderGroup>
{textures}  <Shaders>
{shaders}
  </Shaders>
 </ShaderGroup>
 <DrawableModelsHigh>
  <Item>
   <RenderMask value="255" />
   <Flags value="0" />
   <HasSkin value="0" />
   <BoneIndex value="0" />
   <Unknown1 value="0" />
   <Geometries>
{geometries}
   </Geometries>
  </Item>
 </DrawableModelsHigh>
 <Lights />
</Drawable>
"""


def archetype_ytyp_xml(file_name: str, models: list) -> str:
    """A .ytyp defining plain archetypes, one per model: (name, Mesh, lod
    distance, texture dictionary). The game needs one before it can place a
    model. The texture dictionary ("" for none: everything embedded) is where
    the game looks for textures the .ydr doesn't hold, such as one of the
    game's own .ytd files."""
    items = []
    for name, mesh, lod, txd in models:
        lo, hi = mesh.bounds()
        centre, radius = _sphere(lo, hi)
        items.append(f"""  <Item type="CBaseArchetypeDef">
   <lodDist value="{_f(lod)}" />
   <flags value="0" />
   <specialAttribute value="0" />
{_xyz("bbMin", lo, "   ")}
{_xyz("bbMax", hi, "   ")}
{_xyz("bsCentre", centre, "   ")}
   <bsRadius value="{_f(radius)}" />
   <hdTextureDist value="{_f(lod)}" />
   <name>{name}</name>
   {f"<textureDictionary>{txd}</textureDictionary>" if txd else "<textureDictionary />"}
   <clipDictionary />
   <drawableDictionary />
   <physicsDictionary />
   <assetType>ASSET_TYPE_DRAWABLE</assetType>
   <assetName>{name}</assetName>
   <extensions />
  </Item>""")
    body = "\n".join(items)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<CMapTypes>
 <extensions />
 <archetypes>
{body}
 </archetypes>
 <name>{file_name}</name>
 <dependencies />
 <compositeEntityTypes />
</CMapTypes>
"""


def triangulate(pts) -> list:
    """Splits a simple polygon (x, y) going counter-clockwise into triangles
    (index triples, counter-clockwise), by clipping ears."""
    idx = list(range(len(pts)))
    out = []

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def inside(p, a, b, c):
        return cross(a, b, p) >= -EPS and cross(b, c, p) >= -EPS and cross(c, a, p) >= -EPS

    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        n = len(idx)
        for k in range(n):
            i, j, m = idx[k - 1], idx[k], idx[(k + 1) % n]
            a, b, c = pts[i], pts[j], pts[m]
            if cross(a, b, c) <= EPS:
                continue  # not a convex corner
            if any(inside(pts[q], a, b, c) for q in idx if q not in (i, j, m)
                   and pts[q] not in (a, b, c)):
                continue
            out.append((i, j, m))
            idx.pop(k)
            break
        else:
            break  # no ear (shouldn't happen for a simple polygon): fan the rest
    for k in range(1, len(idx) - 1):
        out.append((idx[0], idx[k], idx[k + 1]))
    return out


def flat_polygon(m: Mesh, pts, z: float, up: bool) -> None:
    """A horizontal polygon (x, y corners, counter-clockwise from above) at
    height z, facing up or down. UVs are 1 per metre, as _face's."""
    normal = (0.0, 0.0, 1.0 if up else -1.0)
    for i, j, k in triangulate(pts):
        tri = [pts[i], pts[j], pts[k]] if up else [pts[k], pts[j], pts[i]]
        m.tri([(x, y, z) for x, y in tri], normal, [(x, y) for x, y in tri])


def prism_triangles(pts, z1: float, z2: float, place=None) -> list:
    """Collision triangles (3 vertices each) closing a vertical prism: the
    polygon `pts` (counter-clockwise from above) from z1 up to z2."""
    place = place or (lambda q: q)
    out = []
    for i, j, k in triangulate(pts):
        out.append([place((*pts[i], z2)), place((*pts[j], z2)), place((*pts[k], z2))])
        out.append([place((*pts[k], z1)), place((*pts[j], z1)), place((*pts[i], z1))])
    for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
        a1, b1, b2, a2 = (place(q) for q in ((ax, ay, z1), (bx, by, z1), (bx, by, z2), (ax, ay, z2)))
        out += [[a1, b1, b2], [b2, a2, a1]]
    return out


def box_corners(box, place=None):
    """The 4 vertices GTA uses for a box: two opposite corners of each pair
    of faces (as in Rockstar's files), optionally placed by `place`, a function
    taking (x, y, z) to the interior's space."""
    x1, y1, z1, x2, y2, z2 = box
    pts = [(x1, y1, z1), (x2, y1, z2), (x1, y2, z2), (x2, y2, z1)]
    return [place(p) for p in pts] if place else pts


def ybn_xml(boxes: list, material: int = 0, triangles: list = ()) -> str:
    """A collision made of boxes, each given by its 4 vertices (box_corners),
    and triangles (3 vertices, counter-clockwise from the solid's outside),
    in the interior's own space. `material` is a GTA collision material
    number (0 is the default). CodeWalker builds the BVH (the lookup tree)
    itself when it converts the file. Rockstar's files mix both in one
    GeometryBVH, with f1-f3 (neighbours) 0."""
    pts = [p for b in boxes for p in b] + [p for t in triangles for p in t]
    lo = tuple(min(p[i] for p in pts) for i in range(3))
    hi = tuple(max(p[i] for p in pts) for i in range(3))
    centre, radius = _sphere(lo, hi)
    verts = "\n".join(f"     {_f(p[0] - centre[0])}, {_f(p[1] - centre[1])}, {_f(p[2] - centre[2])}"
                      for p in pts)  # offsets from GeometryCenter
    polys = "\n".join(f'     <Box m="0" v1="{4 * i}" v2="{4 * i + 1}" v3="{4 * i + 2}" v4="{4 * i + 3}" />'
                      for i in range(len(boxes)))
    first = 4 * len(boxes)
    polys += "".join(f'\n     <Triangle m="0" v1="{first + 3 * i}" v2="{first + 3 * i + 1}" '
                     f'v3="{first + 3 * i + 2}" f1="0" f2="0" f3="0" />'
                     for i in range(len(triangles)))

    def head(pad, margin):  # the fields every bound starts with
        lines = [_xyz("BoxMin", lo, pad), _xyz("BoxMax", hi, pad), _xyz("BoxCenter", centre, pad),
                 _xyz("SphereCenter", centre, pad), f'{pad}<SphereRadius value="{_f(radius)}" />',
                 f'{pad}<Margin value="{margin}" />', f'{pad}<Volume value="1" />',
                 f'{pad}<Inertia x="1" y="1" z="1" />']
        lines += [f'{pad}<{tag} value="{v}" />' for tag, v in (
            ("MaterialIndex", 0), ("MaterialColourIndex", 0), ("ProceduralID", 0), ("RoomID", 0),
            ("PedDensity", 0), ("UnkFlags", 0), ("PolyFlags", 0), ("UnkType", 1))]
        return "\n".join(lines)

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<BoundsFile>
 <Bounds type="Composite">
{head("  ", "0")}
  <Children>
   <Item type="GeometryBVH">
{head("    ", "0.005")}
    <CompositeTransform>
     1 0 0 0
     0 1 0 0
     0 0 1 0
     0 0 0 1
    </CompositeTransform>
    <CompositeFlags1>MAP_WEAPON, MAP_DYNAMIC, MAP_ANIMAL, MAP_COVER, MAP_VEHICLE</CompositeFlags1>
    <CompositeFlags2>VEHICLE_NOT_BVH, VEHICLE_BVH, PED, RAGDOLL, ANIMAL, ANIMAL_RAGDOLL, OBJECT, PLANT, PROJECTILE, EXPLOSION, FORKLIFT_FORKS, TEST_WEAPON, TEST_CAMERA, TEST_AI, TEST_SCRIPT, TEST_VEHICLE_WHEEL, GLASS</CompositeFlags2>
{_xyz("GeometryCenter", centre, "    ")}
    <UnkFloat1 value="0" />
    <UnkFloat2 value="0.0025" />
    <Materials>
     <Item>
      <Type value="{material}" />
      <ProceduralID value="0" />
      <RoomID value="0" />
      <PedDensity value="0" />
      <Flags>NONE</Flags>
      <MaterialColourIndex value="0" />
      <Unk value="0" />
     </Item>
    </Materials>
    <Vertices>
{verts}
    </Vertices>
    <Polygons>
{polys}
    </Polygons>
   </Item>
  </Children>
 </Bounds>
</BoundsFile>
"""
