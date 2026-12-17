"""Cutting openings into the game's buildings (buildings.py), without the
game: small hand-made XML in the shapes CodeWalker writes."""
import math
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mlo_studio import buildings as B, gamefiles  # noqa: E402
from mlo_studio.model import Building, BuildingMove, GameModel, Opening, Project  # noqa: E402
from mlo_studio.validate import validate_project  # noqa: E402


def box(lo, hi) -> B.CutBox:
    """An upright box from corner to corner, in whatever space the test uses."""
    corners = B._box_corners(lo, hi)
    sides = []
    for i in range(3):
        n = [0.0, 0.0, 0.0]
        n[i] = 1.0
        sides.append((tuple(n), hi[i]))
        n[i] = -1.0
        sides.append((tuple(n), -lo[i]))
    return B.CutBox(sides, corners)


# A wall 4 m wide (x 0..4) and 3 m high (z 0..3) at y = 0, facing -y, as two
# triangles; and a floor nowhere near it, in a second part.
WALL_VERTS = [
    (0, 0, 0, 0, -1, 0, 255, 0, 0, 255, 0, 0),
    (4, 0, 0, 0, -1, 0, 255, 0, 0, 255, 4, 0),
    (4, 0, 3, 0, -1, 0, 0, 0, 255, 255, 4, 3),
    (0, 0, 3, 0, -1, 0, 0, 0, 255, 255, 0, 3),
]


def _vline(v):
    return (f"       {v[0]} {v[1]} {v[2]}   {v[3]} {v[4]} {v[5]}   "
            f"{v[6]} {v[7]} {v[8]} {v[9]}   {v[10]} {v[11]}")


def geometry(verts, idx):
    return ("    <Item>\n     <ShaderIndex value=\"0\" />\n     <VertexBuffer>\n"
            "      <Flags value=\"0\" />\n      <Layout type=\"GTAV1\">\n       <Position />\n"
            "       <Normal />\n       <Colour0 />\n       <TexCoord0 />\n      </Layout>\n"
            "      <Data>\n" + "\n".join(_vline(v) for v in verts) + "\n      </Data>\n"
            "     </VertexBuffer>\n     <IndexBuffer>\n      <Data>\n       "
            + " ".join(str(i) for i in idx) + "\n      </Data>\n     </IndexBuffer>\n    </Item>\n")


FLOOR = geometry([(20, 20, 0, 0, 0, 1, 9, 9, 9, 255, 0, 0), (21, 20, 0, 0, 0, 1, 9, 9, 9, 255, 1, 0),
                  (21, 21, 0, 0, 0, 1, 9, 9, 9, 255, 1, 1)], [0, 1, 2])
YDR = ("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<Drawable>\n <Name>wall</Name>\n"
       " <DrawableModelsHigh>\n  <Item>\n   <Geometries>\n"
       + geometry(WALL_VERTS, [0, 1, 2, 2, 3, 0]) + FLOOR
       + "   </Geometries>\n  </Item>\n </DrawableModelsHigh>\n</Drawable>\n")

# A doorway: 1 m wide (x 1.5..2.5), 2 m high, through the wall's plane.
DOOR = box((1.5, -0.3, 0.0), (2.5, 0.3, 2.0))


def area(tris):
    return sum(B._area(list(t)) for t in tris)


class CuttingTriangles(unittest.TestCase):
    def test_missing_triangle_is_kept(self):
        tri = [(10, 0, 0), (11, 0, 0), (11, 0, 1)]
        self.assertIsNone(B.cut_triangle(tri, [DOOR]))

    def test_hole_through_a_wall(self):
        wall = [(0, 0, 0), (4, 0, 0), (4, 0, 3), (0, 0, 3)]
        tris = []
        for t in ([wall[0], wall[1], wall[2]], [wall[2], wall[3], wall[0]]):
            tris += B.cut_triangle(t, [DOOR]) or [t]
        self.assertAlmostEqual(area(tris), 12 - 2, places=6)  # minus the 1 x 2 m doorway
        for t in tris:
            c = [sum(v[i] for v in t) / 3 for i in range(3)]
            inside = 1.5 < c[0] < 2.5 and c[2] < 2.0
            self.assertFalse(inside, t)

    def test_pieces_keep_facing(self):
        tri = [(0, 0, 0), (4, 0, 0), (4, 0, 3)]
        n0 = B._cross(B._sub(tri[1], tri[0]), B._sub(tri[2], tri[0]))
        for t in B.cut_triangle(tri, [DOOR]):
            n = B._cross(B._sub(t[1], t[0]), B._sub(t[2], t[0]))
            self.assertGreater(B._dot(n, n0), 0)


class CuttingModels(unittest.TestCase):
    def test_cut_and_untouched_parts(self):
        r = B.cut_model_xml(YDR, [DOOR], "wall")
        self.assertEqual(r.cut, 2)
        self.assertEqual(r.notes, [])
        self.assertIn(FLOOR, r.text)  # a part the opening misses keeps its text exactly
        tris = B.model_triangles(r.text)
        wall = [t for t in tris if t[0][1] == 0 and t[0][2] < 10 and t[0][0] < 10]
        self.assertAlmostEqual(area(wall), 10, places=5)

    def test_new_corners_are_blended(self):
        r = B.cut_model_xml(YDR, [DOOR], "wall")
        data = re.search(r"<Data>(.*?)</Data>", r.text, re.S).group(1)
        rows = [[float(x) for x in l.split()] for l in data.splitlines() if l.strip()]
        self.assertGreater(len(rows), 4)
        for v in rows[4:]:  # the new ones
            x, z = v[0], v[2]
            self.assertAlmostEqual(v[10], x, places=4)   # texture position follows the position
            self.assertAlmostEqual(v[11], z, places=4)
            self.assertEqual(v[3:6], [0, -1, 0])          # normal still facing out
            self.assertTrue(all(c == int(c) for c in v[6:10]))  # colours whole numbers
        line = [l for l in data.splitlines() if l.strip()][4]
        self.assertEqual(len(line.strip().split("   ")), 4)  # same grouping as CodeWalker's

    def test_nothing_reached(self):
        r = B.cut_model_xml(YDR, [box((50, 50, 50), (51, 51, 51))])
        self.assertEqual((r.cut, r.text), (0, YDR))

    def test_unknown_layout_is_left(self):
        odd = YDR.replace("<TexCoord0 />", "<Mystery />", 1)
        r = B.cut_model_xml(odd, [DOOR], "wall")
        self.assertEqual(r.cut, 0)
        self.assertTrue(r.notes)


YBN = """<?xml version="1.0" encoding="UTF-8"?>
<BoundsFile>
 <Bounds type="Composite">
  <Children>
   <Item type="GeometryBVH">
    <CompositeTransform>
     1 0 0 0
     0 1 0 0
     0 0 1 0
     0 0 0 1
    </CompositeTransform>
    <GeometryCenter x="100" y="200" z="10" />
    <Materials>
     <Item>
      <Type value="1" />
     </Item>
    </Materials>
    <Vertices>
     0, 0, 0
     4, 0, 0
     4, 0, 3
     0, 0, 3
     1, -0.1, 0
     3, 0.1, 0
     3, -0.1, 2.5
     1, 0.1, 2.5
    </Vertices>
    <VertexColours>
     1, 2, 3, 4
     1, 2, 3, 4
     1, 2, 3, 4
     1, 2, 3, 4
     1, 2, 3, 4
     1, 2, 3, 4
     1, 2, 3, 4
     1, 2, 3, 4
    </VertexColours>
    <Polygons>
     <Triangle m="0" v1="0" v2="1" v3="2" f1="1" f2="0" f3="0" />
     <Triangle m="0" v1="2" v2="3" v3="0" f1="0" f2="1" f3="0" />
     <Box m="2" v1="4" v2="5" v3="6" v4="7" />
     <Capsule m="0" v1="4" v2="6" radius="0.1" />
    </Polygons>
   </Item>
   <Item type="GeometryBVH">
    <GeometryCenter x="900" y="900" z="0" />
    <Vertices>
     0, 0, 0
     1, 0, 0
     1, 1, 0
    </Vertices>
    <Polygons>
     <Triangle m="0" v1="0" v2="1" v3="2" f1="0" f2="0" f3="0" />
    </Polygons>
   </Item>
  </Children>
 </Bounds>
</BoundsFile>
"""


# The wall model with one shader, the way CodeWalker writes a ShaderGroup.
SHADED = YDR.replace(" <DrawableModelsHigh>", """ <ShaderGroup>
  <Shaders>
   <Item>
    <Name>default</Name>
    <FileName>default.sps</FileName>
    <RenderBucket value="0" />
    <Parameters />
   </Item>
  </Shaders>
 </ShaderGroup>
 <DrawableModelsHigh>""")


class PaintingModels(unittest.TestCase):
    def test_lower_wall_painted(self):
        low = box((-1, -0.3, -1), (5, 0.3, 1.0))  # the bottom metre of the wall
        r = B.paint_model_xml(SHADED, [(low, "bricks", 1.0)], "wall")
        self.assertEqual(r.notes, [])
        self.assertEqual(r.textures, ["bricks"])
        self.assertIn(FLOOR, r.text)                     # untouched part keeps its text
        self.assertEqual(r.text.count("<RenderBucket "), 2)  # a shader for the paint
        self.assertIn("<Name>bricks</Name>", r.text)
        self.assertIn("<TextureDictionary>", r.text)     # embedded
        geos = re.findall(r"<ShaderIndex value=\"(\d+)\"", r.text)
        self.assertEqual(sorted(geos), ["0", "0", "1"])  # wall, floor, painted piece
        tris = B.model_triangles(r.text)
        wall = [t for t in tris if max(c[0] for c in t) < 10]
        self.assertAlmostEqual(area(wall), 12, places=5)  # nothing lost or doubled

    def test_whole_geometry_painted_goes(self):
        all_wall = box((-1, -0.3, -1), (5, 0.3, 4))
        r = B.paint_model_xml(SHADED, [(all_wall, "bricks", 1.0)], "wall")
        geos = re.findall(r"<ShaderIndex value=\"(\d+)\"", r.text)
        self.assertEqual(sorted(geos), ["0", "1"])        # floor, and the wall as bricks

    def test_nothing_reached(self):
        r = B.paint_model_xml(SHADED, [(box((50, 50, 50), (51, 51, 51)), "bricks", 1.0)])
        self.assertEqual(r.text, SHADED)

    def test_last_paint_on_top(self):
        under = box((-1, -0.3, -1), (5, 0.3, 4))
        over = box((-1, -0.3, -1), (2, 0.3, 4))
        r = B.paint_model_xml(SHADED, [(under, "a", 1.0), (over, "b", 1.0)])
        tris = B.model_triangles(r.text)
        self.assertAlmostEqual(area([t for t in tris if max(c[0] for c in t) < 10]), 12, places=5)
        self.assertEqual(r.text.count("<RenderBucket "), 3)


# The wall model with its bounds, the way CodeWalker writes them: the
# whole model's at the top, each part's after its shader number.
BOUNDED = (YDR.replace(" <Name>wall</Name>\n", " <Name>wall</Name>\n"
                       ' <BoundingSphereCenter x="2" y="0" z="1.5" />\n'
                       ' <BoundingSphereRadius value="2.5" />\n'
                       ' <BoundingBoxMin x="0" y="0" z="0" />\n'
                       ' <BoundingBoxMax x="21" y="21" z="3" />\n')
           .replace('<ShaderIndex value="0" />\n     <VertexBuffer>',
                    '<ShaderIndex value="0" />\n     <BoundingBoxMin x="0" y="0" z="0" w="0" />\n'
                    '     <BoundingBoxMax x="4" y="0" z="3" w="4" />\n     <VertexBuffer>', 1))
TOP_EDGE = box((-1, -0.5, 2.5), (5, 0.5, 3.5))  # round the wall's top corners


def rows(text, n=0):
    data = re.findall(r"<Data>(.*?)</Data>", text, re.S)[n]
    return [[float(x) for x in l.split()] for l in data.splitlines() if l.strip()]


def wall_tris(text):
    return [t for t in B.model_triangles(text) if max(c[0] for c in t) < 10]


class MovingModels(unittest.TestCase):
    def test_top_half_moves_as_one(self):
        # The wall's top half (z 1.5..3) up 0.2 m; the band below it (0.3 m:
        # never thinner than 1.5 x the move) stretches, the rest stays.
        upper = box((-1, -0.5, 1.5), (5, 0.5, 3.5))
        r = B.move_model_xml(BOUNDED, [(upper, (0, 0, 0.2), 0.3)], "wall")
        self.assertEqual(r.notes, [])
        zs = sorted({round(v[2], 6) for v in rows(r.text)})
        self.assertEqual(zs, [0, 1.2, 1.7, 3.2])   # cut at 1.2 (band) and 1.5 (box), then moved
        self.assertIn(FLOOR, r.text)
        self.assertAlmostEqual(area(wall_tris(r.text)), 4 * 3.2, places=5)  # whole: no gap, no overlap
        self.assertIn('<BoundingBoxMax x="4" y="0" z="3.2" w="4" />', r.text)  # the part's
        self.assertIn('<BoundingBoxMax x="21" y="21" z="3.2" />', r.text)      # the model's
        radius = float(re.search(r'<BoundingSphereRadius value="([^"]+)"', r.text).group(1))
        self.assertGreaterEqual(radius, math.dist((2, 0, 1.5), (0, 0, 3.2)) - 1e-6)

    def test_texture_follows(self):
        upper = box((-1, -0.5, 1.5), (5, 0.5, 3.5))
        r = B.move_model_xml(YDR, [(upper, (0, 0, 0.2), 0.3)])
        for v in rows(r.text):  # the texture position is where the corner was
            if v[2] > 1.6:
                self.assertAlmostEqual(v[11], v[2] - 0.2, places=4)

    def test_untouched_text_kept(self):
        r = B.move_model_xml(BOUNDED, [(box((50, 50, 50), (51, 51, 51)), (0, 0, 1), 0.25)])
        self.assertEqual((r.cut, r.text), (0, BOUNDED))

    def test_spacing_kept(self):
        r = B.move_model_xml(YDR, [(TOP_EDGE, (0, 0, 0.5), 0.75)])
        line = [l for l in re.search(r"<Data>(.*?)</Data>", r.text, re.S).group(1).splitlines() if l.strip()][2]
        self.assertEqual(line, "       4 0 3.5   0 -1 0   0 0 255 255   4 3")

    def test_moves_add_up(self):
        r = B.move_model_xml(YDR, [(TOP_EDGE, (0, 0, 0.5), 0.75), (TOP_EDGE, (0, 0, 0.25), 0.75)])
        self.assertEqual(max(v[2] for v in rows(r.text)), 3.75)


class Edges(unittest.TestCase):
    def test_flat_face_has_no_diagonal(self):
        quad = [((0, 0, 0), (4, 0, 0), (4, 0, 3)), ((4, 0, 3), (0, 0, 3), (0, 0, 0))]
        self.assertEqual(len(B.feature_edges(quad)), 4)

    def test_fold_shows(self):
        wall = [((0, 0, 0), (4, 0, 0), (4, 0, 3))]
        floor = [((0, 0, 0), (4, -2, 0), (4, 0, 0))]
        edges = B.feature_edges(wall + floor)
        self.assertIn(((0, 0, 0), (4, 0, 0)), edges)  # where they meet
        self.assertEqual(len(edges), 5)


class MovingCollision(unittest.TestCase):
    def test_top_moves(self):
        world = box((99, 199.5, 12.9), (105, 200.5, 13.5))  # the wall's top, in world space
        r = B.move_collision_xml(YBN, [(world, (0, 0, 0.2), 0.3)])
        self.assertGreater(r.cut, 0)
        verts = re.search(r"<Vertices>(.*?)</Vertices>", r.text, re.S).group(1)
        zs = [float(l.split(",")[2]) for l in verts.splitlines() if l.strip()]
        self.assertEqual(zs[:8], [0, 0, 3.2, 3.2, 0, 0, 2.5, 2.5])  # the box below isn't reached
        self.assertEqual(r.text.count("<VertexColours>"), 1)
        colours = re.search(r"<VertexColours>(.*?)</VertexColours>", r.text, re.S).group(1)
        self.assertEqual(len([l for l in colours.splitlines() if l.strip()]), len(zs))
        self.assertIn("<Box ", r.text)
        self.assertIn("<Capsule ", r.text)

    def test_nothing_reached(self):
        r = B.move_collision_xml(YBN, [(box((0, 0, 0), (1, 1, 1)), (0, 0, 1), 0.25)])
        self.assertEqual((r.cut, r.text), (0, YBN))


class CuttingCollision(unittest.TestCase):
    WORLD_DOOR = box((101.5, 199.7, 10.0), (102.5, 200.3, 12.0))  # in world space

    def test_cut(self):
        r = B.cut_collision_xml(YBN, [self.WORLD_DOOR], "c")
        self.assertEqual(r.cut, 3)  # the wall's two triangles and the box
        first = r.text[:r.text.index('<GeometryCenter x="900"')]
        verts = re.search(r"<Vertices>(.*?)</Vertices>", first, re.S).group(1)
        cols = re.search(r"<VertexColours>(.*?)</VertexColours>", first, re.S).group(1)
        nv = len([l for l in verts.splitlines() if l.strip()])
        self.assertGreater(nv, 8)
        self.assertEqual(nv, len([l for l in cols.splitlines() if l.strip()]))
        self.assertIn("1, 2, 3, 4", cols.splitlines()[-2])
        pts = [tuple(float(x) for x in l.replace(",", " ").split()) for l in verts.splitlines() if l.strip()]
        tris = [[pts[int(i)] for i in t] for t in
                re.findall(r'<Triangle m="\d+" v1="(\d+)" v2="(\d+)" v3="(\d+)"', first)]
        wall = [t for t in tris if all(v[1] == 0 for v in t)]
        self.assertAlmostEqual(area(wall), 10, places=5)  # 12 m² less the 1 x 2 m doorway
        for t in tris:  # nothing left in the doorway
            c = [sum(v[i] for v in t) / 3 for i in range(3)]
            self.assertFalse(1.5 < c[0] < 2.5 and -0.3 < c[1] < 0.3 and 0 < c[2] < 2.0, t)
        self.assertNotIn("<Box", first)
        self.assertIn('<Capsule m="0" v1="4" v2="6" radius="0.1" />', first)  # kept...
        self.assertTrue(any("capsules" in n for n in r.notes))  # ...and said
        self.assertTrue(r.text.endswith(YBN[YBN.index('   <Item type="GeometryBVH">\n    <GeometryCenter x="900"'):]))

    def test_box_becomes_triangles(self):
        r = B.cut_collision_xml(YBN, [self.WORLD_DOOR], "c")
        first = r.text[:r.text.index('<GeometryCenter x="900"')]
        verts = re.search(r"<Vertices>(.*?)</Vertices>", first, re.S).group(1)
        pts = [tuple(float(x) for x in l.replace(",", " ").split()) for l in verts.splitlines() if l.strip()]
        box = [[pts[int(i)] for i in t] for t in
               re.findall(r'<Triangle m="2" v1="(\d+)" v2="(\d+)" v3="(\d+)"', first)]
        # 2 x 0.2 x 2.5 m slab: 11.8 m² of sides, less the doorway's 1 x 2 m
        # out of its front and back. Its bottom is on the doorway's floor, so
        # it stays: something to stand on in the doorway.
        self.assertAlmostEqual(area(box), 11.8 - 4, places=5)
        for t in box:  # every side still faces out of the box
            n = B._cross(B._sub(t[1], t[0]), B._sub(t[2], t[0]))
            c = [sum(v[i] for v in t) / 3 for i in range(3)]
            self.assertGreater(B._dot(n, B._sub(c, (2, 0, 1.25))), 0)

    def test_untouched_box_stays_a_box(self):
        far = box((50, 50, 50), (51, 51, 51))
        tris = B.box_triangles([(1, -0.1, 0), (3, 0.1, 0), (3, -0.1, 2.5), (1, 0.1, 2.5)])
        self.assertEqual(len(tris), 12)
        self.assertAlmostEqual(area(tris), 11.8, places=6)
        self.assertEqual(B.cut_collision_xml(YBN, [far]).text, YBN)

    def test_nothing_reached(self):
        r = B.cut_collision_xml(YBN, [box((0, 0, 0), (1, 1, 1))])
        self.assertEqual((r.cut, r.text), (0, YBN))


PICK = ("model\tid2_19_diner\tx64j.rpf\\a\\id2_19.rpf\\id2_19_diner.ydr\tx64j.rpf\\a\\id2_19_strm_0.ymap\t"
        "100 200 10\t0 0 0.7071068 0.7071068\t1 1 1\t-8 -19 -5\t9 19 5\n"
        "part\tid2_19_diner_decal\tx64j.rpf\\a\\id2_19.rpf\\id2_19_diner_decal.ydr\tx\t"
        "100 200 10\t0 0 0 1\t1 1 1\t-8 -19 -5\t9 19 5\n"
        "collision\tx64j.rpf\\a\\id2_19.rpf\\hi@id2_19_0.ybn\n")


class Picking(unittest.TestCase):
    def test_parse(self):
        b = B.parse_pick(PICK)
        self.assertEqual(b.name, "id2_19_diner")
        self.assertEqual([m.archetype for m in b.models], ["id2_19_diner", "id2_19_diner_decal"])
        self.assertEqual(b.models[0].pos, [100, 200, 10])
        self.assertEqual(b.collisions, ["x64j.rpf\\a\\id2_19.rpf\\hi@id2_19_0.ybn"])

    def test_props_are_never_cut(self):
        prop = ("part\tprop_bin_01a\tx64c.rpf\\levels\\gta5\\props\\bins.rpf\\prop_bin_01a.ydr\tx\t"
                "100 200 10\t0 0 0 1\t1 1 1\t-1 -1 0\t1 1 1\n")
        b = B.parse_pick(PICK + prop)
        self.assertNotIn("prop_bin_01a", [m.archetype for m in b.models])
        with self.assertRaises(B.PickError):  # a prop picked as the building
            B.parse_pick(prop.replace("part", "model", 1))

    def test_unsupported(self):
        with self.assertRaises(B.PickError):
            B.parse_pick("unsupported\tit's a fragment")

    def test_saved_and_loaded(self):
        p = Project()
        p.buildings.append(B.parse_pick(PICK))
        q = Project.from_dict(p.to_dict())
        self.assertEqual(q.buildings[0], p.buildings[0])
        self.assertIsInstance(q.buildings[0].models[0], GameModel)


class Spaces(unittest.TestCase):
    def test_model_round_trip(self):
        m = GameModel("a", "a.ydr", pos=[100, 200, 10], rot=[0, 0, math.sin(0.4), math.cos(0.4)],
                      scale=[1, 1, 1])
        v = (1.5, -2.0, 3.0)
        w = B.model_to_world(m, v)
        for a, b in zip(B.world_to_model(m, w), v):
            self.assertAlmostEqual(a, b)
        # A quarter turn about Z takes +X to +Y.
        q = GameModel("a", "a.ydr", rot=[0, 0, math.sin(math.pi / 4), math.cos(math.pi / 4)])
        for a, b in zip(B.model_to_world(q, (1, 0, 0)), (0, 1, 0)):
            self.assertAlmostEqual(a, b)

    def test_opening_box_follows_heading(self):
        p = Project(pos_x=10, pos_y=20, pos_z=5, heading=90)
        o = Opening(0, 0, 2, 0, 0, 2, depth=0.4)  # along local X: world +Y once turned
        bx = B.opening_box(p, o)
        lo, hi = bx.bounds()
        self.assertAlmostEqual(lo[0], 9.8)
        self.assertAlmostEqual(hi[0], 10.2)
        self.assertAlmostEqual(lo[1], 20)
        self.assertAlmostEqual(hi[1], 22)
        self.assertAlmostEqual(lo[2], 5)
        self.assertAlmostEqual(hi[2], 7)

    def test_box_moved_into_model_space(self):
        m = GameModel("a", "a.ydr", pos=[100, 200, 10], rot=[0, 0, math.sin(math.pi / 4), math.cos(math.pi / 4)])
        bx = box((101, 199, 10), (102, 201, 12))   # world
        local = bx.moved(lambda w: B.world_to_model(m, w))
        lo, hi = local.bounds()
        # A quarter turn back: world +X is the model's -Y, world +Y its +X.
        for a, b in zip(lo, (-1, -2, 0)):
            self.assertAlmostEqual(a, b)
        for a, b in zip(hi, (1, -1, 2)):
            self.assertAlmostEqual(a, b)
        inside = (0.0, -1.5, 1.0)
        self.assertTrue(all(B._dot(n, inside) <= d for n, d in local.sides))
        outside = (0.0, 1.5, 1.0)
        self.assertFalse(all(B._dot(n, outside) <= d for n, d in local.sides))


def diner_project():
    """A project at the world origin, with a building whose wall is the one
    in YDR (model at world 0,0,0, unturned) and a doorway on it."""
    p = Project(rooms=[])
    m = GameModel("wall", "x64j.rpf\\t\\t.rpf\\wall.ydr", pos=[0, 0, 0], bb_min=[0, -0.5, 0], bb_max=[4, 0.5, 3])
    p.buildings.append(Building("wall", [m], ["x64j.rpf\\t\\t.rpf\\hi@t_0.ybn"]))
    p.openings.append(Opening(1.5, 0, 2.5, 0, 0, 2, depth=0.6))
    return p


class Writing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = os.path.join(self.tmp.name, "cache")
        p = diner_project()
        ydr = gamefiles.xml_path(p.buildings[0].models[0].ydr, self.cache)
        os.makedirs(os.path.join(os.path.dirname(ydr), "wall"))
        with open(ydr, "w", encoding="utf-8") as fh:
            fh.write(YDR)
        with open(os.path.join(os.path.dirname(ydr), "wall", "tex.dds"), "wb") as fh:
            fh.write(b"DDS ")
        ybn = gamefiles.xml_path(p.buildings[0].collisions[0], self.cache)
        os.makedirs(os.path.dirname(ybn))
        with open(ybn, "w", encoding="utf-8") as fh:
            fh.write(YBN.replace('x="100" y="200" z="10"', 'x="0" y="0" z="0"'))
        self.p = p

    def tearDown(self):
        self.tmp.cleanup()

    def test_writes_cut_copies(self):
        out = os.path.join(self.tmp.name, "xml")
        paths, notes = B.write_xml(self.p, out, "unused: all in the cache", cache=self.cache)
        self.assertEqual([os.path.basename(x) for x in paths], ["wall.ydr.xml", "hi@t_0.ybn.xml"])
        self.assertTrue(os.path.isfile(os.path.join(out, "tex.dds")))  # its textures next to it
        with open(paths[0], encoding="utf-8") as fh:
            self.assertAlmostEqual(area([t for t in B.model_triangles(fh.read()) if t[0][0] < 10]), 10, places=5)

    def test_model_only_for_the_view(self):
        out = os.path.join(self.tmp.name, "xml")
        paths, _ = B.write_xml(self.p, out, "unused", collisions=False, cache=self.cache)
        self.assertEqual([os.path.basename(x) for x in paths], ["wall.ydr.xml"])

    def test_moves_without_openings(self):
        self.p.openings = []
        self.p.building_moves = [BuildingMove(-1, -0.5, 5, 0.5, 2.5, 3.5, dz=0.5)]
        paths, notes = B.write_xml(self.p, os.path.join(self.tmp.name, "xml"), "unused", cache=self.cache)
        self.assertEqual([os.path.basename(x) for x in paths], ["wall.ydr.xml", "hi@t_0.ybn.xml"])
        with open(paths[0], encoding="utf-8") as fh:
            self.assertEqual([v[2] for v in rows(fh.read())][:4], [0, 0, 3.5, 3.5])

    def test_moved_then_cut(self):
        # The doorway is cut where the wall ended up: its top (2 m) is
        # below the raised edge, so the wall above the door still reaches 3.5.
        self.p.building_moves = [BuildingMove(-1, -0.5, 5, 0.5, 2.5, 3.5, dz=0.5)]
        paths, _ = B.write_xml(self.p, os.path.join(self.tmp.name, "xml"), "unused", cache=self.cache)
        with open(paths[0], encoding="utf-8") as fh:
            tris = [t for t in B.model_triangles(fh.read()) if t[0][0] < 10]
        self.assertAlmostEqual(area(tris), 4 * 3.5 - 2, places=5)

    def test_still_box_does_nothing(self):
        self.p.openings = []
        self.p.building_moves = [BuildingMove(-1, -0.5, 5, 0.5, 2.5, 3.5)]
        paths, _ = B.write_xml(self.p, os.path.join(self.tmp.name, "xml"), "unused", cache=self.cache)
        self.assertEqual(paths, [])

    def test_move_follows_heading(self):
        self.p.heading = 90.0  # local +x is world +y
        self.p.building_moves = [BuildingMove(-5, -5, 5, 5, -5, 5, dx=1.0)]
        (box_, off, band), = B.moving(self.p, self.p.buildings[0])
        self.assertAlmostEqual(band, 1.5)  # 1.5 x the move: wider than the 0.25 blend
        self.assertAlmostEqual(off[0], 0, places=6)
        self.assertAlmostEqual(off[1], 1, places=6)

    def test_saved_and_removed(self):
        mv = BuildingMove(0, 0, 1, 1, 0, 2, dz=0.1, name="door top")
        self.p.building_moves = [mv]
        q = Project.from_dict(self.p.to_dict())
        self.assertEqual(q.building_moves, [mv])
        q.remove(q.building_moves[0])
        self.assertEqual(q.building_moves, [])

    def test_nothing_without_openings(self):
        self.p.openings = []
        paths, notes = B.write_xml(self.p, os.path.join(self.tmp.name, "xml"), "unused", cache=self.cache)
        self.assertEqual((paths, notes), ([], []))

    def test_wall_lines(self):
        lines = B.wall_lines(self.p, self.p.buildings[0], cache=self.cache)
        self.assertEqual(len(lines), 1)  # both triangles of the wall give the same line
        (x1, y1), (x2, y2) = lines[0]
        self.assertAlmostEqual(abs(x2 - x1), 4)
        self.assertAlmostEqual(y1, 0)

    def test_not_a_stray_opening(self):
        problems = [i.message for i in validate_project(self.p)]
        self.assertFalse(any("isn't on a wall" in m for m in problems), problems)
        self.p.buildings = []  # without the building it would be a stray
        self.assertTrue(any("isn't on a wall" in i.message for i in validate_project(self.p)))


class NoFrameOnBuildings(unittest.TestCase):
    def test_deep_opening_on_a_building_has_no_frame(self):
        from mlo_studio import walls
        from mlo_studio.model import Room
        p = Project(rooms=[Room("shop", 0, -2, 4, 0, 0, 3, make_walls=True)])
        p.openings.append(Opening(1.5, 0, 2.5, 0, 0, 2, depth=1.2))  # deeper than the 0.2 m wall

        def frames():
            return [f for piece in walls.room_pieces(p) for f in piece.slab.frames]
        self.assertEqual(len(frames()), 1)  # MLO Studio's own wall: framed
        m = GameModel("wall", "x64j.rpf\\t\\t.rpf\\wall.ydr", pos=[0, 0, 0],
                      bb_min=[0, -0.5, 0], bb_max=[4, 0.5, 3])
        p.buildings.append(Building("wall", [m]))
        self.assertEqual(frames(), [])  # it cuts the game's wall: no frame sticking out


if __name__ == "__main__":
    unittest.main()
