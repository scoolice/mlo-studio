"""Generate simple models and collisions as CodeWalker XML.

The first piece of MLO Studio building walls itself (see HANDOFF.md, "the
one-stop shop"): a straight wall with an optional door-sized hole, as

  * a model (.ydr.xml) with a small generated texture (.dds) embedded, and
  * a collision (.ybn.xml) made of boxes, which is what stops you walking
    through it in game.

CodeWalker converts both to the binary files FiveM streams (cwconvert).
The XML follows what CodeWalker exports for Rockstar's own files
(v_66_duct.ydr and v_shop_247.ybn from the 24/7 were the reference).

A wall is built in its own space: X along the wall from 0 to `width`, Y
through it from 0 (front) to `thickness` (back), Z up from the floor. The
door hole goes from `door_x` to `door_x + door_width`, floor to `door_height`.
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

    def bounds(self):
        xs, ys, zs = zip(*self.positions)
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


@dataclass
class Wall:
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
        if self.door_x < 0 or self.door_x + self.door_width > self.width:
            raise ValueError("The door must fit inside the wall's width.")
        if self.door_height >= self.height:
            raise ValueError("The door must be lower than the wall.")

    def solid_boxes(self):
        """The solid parts as boxes (x1, y1, z1, x2, y2, z2): the whole wall,
        or left of, right of and above the door."""
        self.check()
        w, h, t = self.width, self.height, self.thickness
        if self.door_x is None:
            return [(0.0, 0.0, 0.0, w, t, h)]
        d1, d2, dh = self.door_x, self.door_x + self.door_width, self.door_height
        boxes = [(0.0, 0.0, 0.0, d1, t, h), (d2, 0.0, 0.0, w, t, h), (d1, 0.0, dh, d2, t, h)]
        return [b for b in boxes if b[3] - b[0] > 1e-6]  # a door at an end leaves no box there

    def mesh(self) -> Mesh:
        """The wall's visible faces. The bottom is left out (it sits on the floor)."""
        m = Mesh()
        w, h, t = self.width, self.height, self.thickness
        for x1, _, z1, x2, _, z2 in self.solid_boxes():
            # Front (y = 0, facing -Y) and back (y = t, facing +Y) of each part.
            m.quad([(x1, 0, z1), (x2, 0, z1), (x2, 0, z2), (x1, 0, z2)], (0, -1, 0),
                   [(x1, -z1), (x2, -z1), (x2, -z2), (x1, -z2)])
            m.quad([(x2, t, z1), (x1, t, z1), (x1, t, z2), (x2, t, z2)], (0, 1, 0),
                   [(-x2, -z1), (-x1, -z1), (-x1, -z2), (-x2, -z2)])
        # Ends and top.
        m.quad([(0, t, 0), (0, 0, 0), (0, 0, h), (0, t, h)], (-1, 0, 0),
               [(-t, 0), (0, 0), (0, -h), (-t, -h)])
        m.quad([(w, 0, 0), (w, t, 0), (w, t, h), (w, 0, h)], (1, 0, 0),
               [(0, 0), (t, 0), (t, -h), (0, -h)])
        m.quad([(0, 0, h), (w, 0, h), (w, t, h), (0, t, h)], (0, 0, 1),
               [(0, 0), (w, 0), (w, t), (0, t)])
        if self.door_x is not None:
            # The door's sides and top (its "reveal"), facing into the opening.
            d1, d2, dh = self.door_x, self.door_x + self.door_width, self.door_height
            m.quad([(d1, 0, 0), (d1, t, 0), (d1, t, dh), (d1, 0, dh)], (1, 0, 0),
                   [(0, 0), (t, 0), (t, -dh), (0, -dh)])
            m.quad([(d2, t, 0), (d2, 0, 0), (d2, 0, dh), (d2, t, dh)], (-1, 0, 0),
                   [(-t, 0), (0, 0), (0, -dh), (-t, -dh)])
            m.quad([(d1, t, dh), (d2, t, dh), (d2, 0, dh), (d1, 0, dh)], (0, 0, -1),
                   [(d1, t), (d2, t), (d2, 0), (d1, 0)])
        return m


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


def ydr_xml(name: str, mesh: Mesh, texture: str) -> str:
    """A drawable with one geometry and the default shader, its diffuse
    texture embedded from `texture`.dds next to the XML."""
    lo, hi = mesh.bounds()
    centre, radius = _sphere(lo, hi)
    verts = "\n".join(
        f"       {_f(p[0])} {_f(p[1])} {_f(p[2])}   {_f(n[0])} {_f(n[1])} {_f(n[2])}"
        f"   255 255 255 255   {_f(u[0])} {_f(u[1])}"
        for p, n, u in zip(mesh.positions, mesh.normals, mesh.uvs))
    idx = mesh.indices
    rows = "\n".join("       " + " ".join(str(i) for i in idx[r:r + 24]) for r in range(0, len(idx), 24))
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
  <TextureDictionary>
   <Item>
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
   </Item>
  </TextureDictionary>
  <Shaders>
   <Item>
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
   </Item>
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
    <Item>
     <ShaderIndex value="0" />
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
    </Item>
   </Geometries>
  </Item>
 </DrawableModelsHigh>
 <Lights />
</Drawable>
"""


def archetype_ytyp_xml(file_name: str, models: list) -> str:
    """A .ytyp defining plain archetypes, one per model: (name, Mesh, lod
    distance). The game needs one before it can place a model; its textures
    come embedded in the .ydr, so no texture dictionary."""
    items = []
    for name, mesh, lod in models:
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
   <textureDictionary />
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


def box_corners(box, place=None):
    """The 4 vertices GTA uses for a box: two opposite corners of each pair
    of faces (as in Rockstar's files), optionally placed by `place`, a function
    taking (x, y, z) to the interior's space."""
    x1, y1, z1, x2, y2, z2 = box
    pts = [(x1, y1, z1), (x2, y1, z2), (x1, y2, z2), (x2, y2, z1)]
    return [place(p) for p in pts] if place else pts


def ybn_xml(boxes: list, material: int = 0) -> str:
    """A collision made of boxes, each given by its 4 vertices (box_corners),
    in the interior's own space. `material` is a GTA collision material
    number (0 is the default). CodeWalker builds the BVH (the lookup tree)
    itself when it converts the file."""
    pts = [p for b in boxes for p in b]
    lo = tuple(min(p[i] for p in pts) for i in range(3))
    hi = tuple(max(p[i] for p in pts) for i in range(3))
    centre, radius = _sphere(lo, hi)
    verts = "\n".join(f"     {_f(p[0] - centre[0])}, {_f(p[1] - centre[1])}, {_f(p[2] - centre[2])}"
                      for p in pts)  # offsets from GeometryCenter
    polys = "\n".join(f'     <Box m="0" v1="{4 * i}" v2="{4 * i + 1}" v3="{4 * i + 2}" v4="{4 * i + 3}" />'
                      for i in range(len(boxes)))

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
