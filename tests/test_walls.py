"""Walls MLO Studio makes: the wall shape, its XML, and the project's files."""
import dataclasses
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mlo_studio import cwconvert, meshgen, walls  # noqa: E402
from mlo_studio.model import Project, Room, Entity  # noqa: E402
from mlo_studio.packager import build_resource, fxmanifest  # noqa: E402
from mlo_studio.xmlgen import build_ytyp  # noqa: E402


def project(heading=0.0):
    p = Project(name="test_mlo", resource_name="test_mlo", pos_x=100.0, pos_y=200.0, pos_z=30.0,
                heading=heading)
    p.walls["test_wall"] = dataclasses.asdict(meshgen.Wall())
    r = Room("shop", 0, 0, 6, 5, 0, 3.2)
    p.rooms.append(r)
    p.entities.append(Entity("test_wall", 1.0, 0.0, 0.0, room=r.id))
    return p


class WallShape(unittest.TestCase):
    def test_door_leaves_three_boxes(self):
        boxes = meshgen.Wall().solid_boxes()
        self.assertEqual(boxes, [(0.0, 0.0, 0.0, 1.5, 0.2, 3.0), (2.5, 0.0, 0.0, 4.0, 0.2, 3.0),
                                 (1.5, 0.0, 2.1, 2.5, 0.2, 3.0)])

    def test_no_door_and_door_at_the_end(self):
        self.assertEqual(len(meshgen.Wall(door_x=None).solid_boxes()), 1)
        self.assertEqual(len(meshgen.Wall(door_x=0.0).solid_boxes()), 2)

    def test_bad_door(self):
        for w in (meshgen.Wall(door_x=3.5), meshgen.Wall(door_height=3.0), meshgen.Wall(width=0)):
            with self.assertRaises(ValueError):
                w.check()

    def test_faces_point_out(self):
        # Each triangle's winding gives its normal: counter-clockwise seen
        # from the side the game draws, as in Rockstar's models.
        m = meshgen.Wall().mesh()
        for i in range(0, len(m.indices), 3):
            a, b, c = (m.positions[j] for j in m.indices[i:i + 3])
            u = [b[k] - a[k] for k in range(3)]
            v = [c[k] - b[k] for k in range(3)]
            cross = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            n = m.normals[m.indices[i]]
            self.assertGreater(sum(x * y for x, y in zip(cross, n)), 0, (a, b, c, n))

    def test_no_holes_in_the_door(self):
        # Nothing of the wall is drawn inside the door opening.
        w = meshgen.Wall()
        m = w.mesh()
        for x, y, z in m.positions:
            inside = w.door_x < x < w.door_x + w.door_width and z < w.door_height and 0 < y < w.thickness
            self.assertFalse(inside, (x, y, z))


class Xml(unittest.TestCase):
    def test_parse(self):
        m = meshgen.Wall().mesh()
        ydr = ET.fromstring(meshgen.ydr_xml("w", m, "tex"))
        data = ydr.find("DrawableModelsHigh/Item/Geometries/Item/VertexBuffer/Data").text.split()
        self.assertEqual(len(data), len(m.positions) * 12)  # pos, normal, colour, uv
        ybn = ET.fromstring(meshgen.ybn_xml([meshgen.box_corners(b) for b in meshgen.Wall().solid_boxes()]))
        child = ybn.find("Bounds/Children/Item")
        self.assertEqual(len(child.findall("Polygons/Box")), 3)
        self.assertEqual(len(child.find("Vertices").text.strip().splitlines()), 12)
        ET.fromstring(meshgen.archetype_ytyp_xml("w_walls", [("w", m, 100.0)]))

    def test_dds_header(self):
        dds = meshgen.plaster_dds(64)
        self.assertEqual(dds[:4], b"DDS ")
        self.assertEqual(len(dds), 128 + 64 * 64 * 4)


class ProjectFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def test_collision_follows_the_wall(self):
        p = project()
        before = walls.collision_boxes(p)
        p.entities[0].x += 2.0
        after = walls.collision_boxes(p)
        for b, a in zip(before, after):
            for pb, pa in zip(b, a):
                self.assertAlmostEqual(pa[0], pb[0] + 2.0)

    def test_turned_wall_and_world_copy(self):
        p = project(heading=90.0)
        p.entities[0].heading = 90.0
        local = walls.collision_boxes(p)[0][0]   # wall corner (0,0,0) at the entity
        self.assertEqual(tuple(round(v, 6) for v in local), (1.0, 0.0, 0.0))
        corner = walls.collision_boxes(p)[0][1]  # (1.5, 0, 3) turned 90 degrees: (0, 1.5, 3) + (1, 0, 0)
        self.assertEqual(tuple(round(v, 6) for v in corner), (1.0, 1.5, 3.0))
        world = walls.collision_boxes(p, world=True)[0][1]  # then the interior turned 90 and moved
        self.assertEqual(tuple(round(v, 6) for v in world), (98.5, 201.0, 33.0))

    def test_files_and_link(self):
        p = project()
        names = [os.path.basename(x) for x in walls.write_xml(p, self.dir, preview=True)]
        self.assertEqual(names, ["test_wall.ydr.xml", "test_mlo.ybn.xml", "test_mlo_preview.ybn.xml",
                                 "test_mlo_walls.ytyp.xml"])
        self.assertTrue(os.path.isfile(os.path.join(self.dir, walls.TEXTURE + ".dds")))
        mlo = ET.fromstring(build_ytyp(p)).find("archetypes/Item")
        self.assertEqual(mlo.findtext("physicsDictionary"), "test_mlo")

    def test_without_walls(self):
        p = project()
        p.walls.clear()
        self.assertEqual(walls.write_xml(p, self.dir), [])
        self.assertEqual(ET.fromstring(build_ytyp(p)).find("archetypes/Item").findtext("physicsDictionary") or "", "")

    def test_build_resource(self):
        p = project()
        root, log = build_resource(p, self.dir)
        xml = sorted(os.listdir(os.path.join(root, "xml_source")))
        self.assertIn("test_mlo.ybn.xml", xml)
        self.assertNotIn("test_mlo_preview.ybn.xml", xml)  # the preview is for the 3D view only
        self.assertIn("stream/test_mlo_walls.ytyp", fxmanifest(p))

    def test_saved_project_keeps_walls(self):
        p = project()
        path = os.path.join(self.dir, "w.mlo.json")
        p.save(path)
        self.assertEqual(Project.load(path).walls, p.walls)


@unittest.skipUnless(cwconvert.supported() and cwconvert.find_codewalker(), "needs CodeWalker")
class CodeWalkerConverts(unittest.TestCase):
    def test_all_files_convert(self):
        with tempfile.TemporaryDirectory() as d:
            files = walls.write_xml(project(), os.path.join(d, "xml"), preview=True)
            names = cwconvert.convert(files, d, cwconvert.find_codewalker())
            self.assertEqual(sorted(names), ["test_mlo.ybn", "test_mlo_preview.ybn", "test_mlo_walls.ytyp",
                                             "test_wall.ydr"])


if __name__ == "__main__":
    unittest.main()
