import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mlo_studio.model import example_project, Entity, Portal, LIMBO  # noqa: E402
from mlo_studio.xmlgen import build_ytyp, build_ymap  # noqa: E402
from mlo_studio.validate import validate_project, ERROR  # noqa: E402
from mlo_studio.cwbridge import (read_mlo_names, import_ytyp,  # noqa: E402
                                 apply_ymap_placement, parse_coords)


def hdiff(a, b):
    d = (a - b) % 360.0
    return min(d, 360.0 - d)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, text):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path


class RoundTrip(Base):
    def setUp(self):
        super().setUp()
        self.src = example_project()
        self.src.entities.append(Entity("prop_angle", 1.0, -1.0, 0.5, heading=37.5))
        self.src.portals.append(Portal(-4, 0, -4, 1, 0, 2.0, self.src.rooms[0].id, LIMBO,
                                       flip=True))
        self.path = self.write("x.ytyp.xml", build_ytyp(self.src))
        self.p, self.warn = import_ytyp(self.path)

    def test_rooms(self):
        self.assertEqual(self.p.name, "example_shop")
        self.assertEqual(self.p.resource_name, "example_shop")
        self.assertEqual([r.name for r in self.p.rooms], [r.name for r in self.src.rooms])
        for a, b in zip(self.p.rooms, self.src.rooms):
            self.assertEqual(a.bounds(), b.bounds())
            self.assertEqual(a.timecycle, b.timecycle)

    def test_portals(self):
        self.assertEqual(len(self.p.portals), len(self.src.portals))
        for a, b in zip(self.p.portals, self.src.portals):
            for ca, cb in zip(self.p.portal_corners(a), self.src.portal_corners(b)):
                for va, vb in zip(ca, cb):
                    self.assertAlmostEqual(va, vb, places=5)
            self.assertEqual(self.p.room_label(a.room_from), self.src.room_label(b.room_from))
            self.assertEqual(self.p.room_label(a.room_to), self.src.room_label(b.room_to))
            self.assertEqual(a.flip, b.flip)
            self.assertEqual({(a.x1, a.y1), (a.x2, a.y2)}, {(b.x1, b.y1), (b.x2, b.y2)})

    def test_entities(self):
        src = sorted(self.src.entities, key=lambda e: e.archetype)
        got = sorted(self.p.entities, key=lambda e: e.archetype)
        self.assertEqual([e.archetype for e in got], [e.archetype for e in src])
        for a, b in zip(got, src):
            self.assertAlmostEqual(a.x, b.x, 5)
            self.assertAlmostEqual(a.y, b.y, 5)
            self.assertAlmostEqual(a.z, b.z, 5)
            self.assertLess(hdiff(a.heading, b.heading), 1e-4, a.archetype)
            self.assertEqual(a.entity_set, b.entity_set)
            self.assertEqual(self.p.room_label(self.p.entity_room_id(a)),
                             self.src.room_label(self.src.entity_room_id(b)))
            # Imported rooms are pinned so resizing a room can't move props.
            self.assertEqual(a.room, self.p.entity_room_id(a))
            self.assertNotEqual(a.room, "auto")
        self.assertEqual([s.name for s in self.p.entity_sets], ["stock_full"])

    def test_explicit_room_kept(self):
        src = example_project()
        src.entities[0].room = src.rooms[1].id  # shell forced into backroom
        p, _ = import_ytyp(self.write("y.ytyp.xml", build_ytyp(src)))
        e = next(e for e in p.entities if e.archetype == "example_shop_shell")
        self.assertEqual(p.room_label(e.room), "backroom")

    def test_validates(self):
        p, _ = import_ytyp(self.write("z.ytyp.xml", build_ytyp(example_project())))
        self.assertEqual([i.message for i in validate_project(p) if i.severity == ERROR], [])

    def test_no_tilt_warning(self):
        self.assertFalse(any("tilted" in w for w in self.warn))


class Ymap(Base):
    def test_placement(self):
        src = example_project()
        src.heading = 33.0
        src.lod_dist = 350.0
        p, _ = import_ytyp(self.write("a.ytyp.xml", build_ytyp(src)))
        p.entity_sets[0].default_on = False
        w = apply_ymap_placement(p, self.write("a.ymap.xml", build_ymap(src)))
        self.assertEqual(w, [])
        self.assertEqual((p.pos_x, p.pos_y, p.pos_z), (200.0, -800.0, 30.0))
        self.assertAlmostEqual(p.heading, 33.0, 4)
        self.assertEqual(p.lod_dist, 350.0)
        self.assertTrue(p.entity_sets[0].default_on)

    def test_name_mismatch_single_instance(self):
        src = example_project()
        p, _ = import_ytyp(self.write("a.ytyp.xml", build_ytyp(src)))
        src.name = "other"
        w = apply_ymap_placement(p, self.write("a.ymap.xml", build_ymap(src)))
        self.assertTrue(w)
        self.assertEqual(p.pos_x, 200.0)

    def test_no_instance(self):
        path = self.write("e.ymap.xml", "<CMapData><entities/></CMapData>")
        with self.assertRaises(ValueError):
            apply_ymap_placement(example_project(), path)


HAND_XML = """<?xml version="1.0"?>
<CMapTypes>
 <archetypes>
  <Item type="CBaseArchetypeDef"><name>not_mlo</name></Item>
  <Item type="CMloArchetypeDef">
   <name>first_mlo</name>
   <entities>
    <Item type="CEntityDef">
     <archetypeName>tilted_prop</archetypeName>
     <position x="1" y="1" z="0.5"/>
     <rotation x="0.3" y="0" z="0" w="0.954"/>
    </Item>
    <Item type="CEntityDef">
     <archetypeName>bare_prop</archetypeName>
    </Item>
   </entities>
   <rooms>
    <Item><name>limbo</name></Item>
    <Item>
     <name>hall</name>
     <bbMin x="0" y="0" z="0"/><bbMax x="5" y="5" z="3"/>
     <attachedObjects content="int_array">0, 1</attachedObjects>
    </Item>
   </rooms>
   <portals>
    <Item>
     <roomFrom value="1"/><roomTo value="0"/>
     <corners>
      <Item x="1" y="0" z="2"/><Item x="2" y="0" z="2"/>
      <Item x="2" y="0" z="0"/><Item x="1" y="0" z="0"/>
     </corners>
    </Item>
   </portals>
  </Item>
  <Item type="CMloArchetypeDef"><name>second_mlo</name></Item>
 </archetypes>
</CMapTypes>
"""


class HandWritten(Base):
    def setUp(self):
        super().setUp()
        self.path = self.write("h.ytyp.xml", HAND_XML)

    def test_names(self):
        self.assertEqual(read_mlo_names(self.path), ["first_mlo", "second_mlo"])

    def test_item_corners_and_defaults(self):
        p, w = import_ytyp(self.path)
        self.assertEqual(p.name, "first_mlo")
        pt = p.portals[0]
        self.assertEqual((pt.x1, pt.y1, pt.x2, pt.y2, pt.z1, pt.z2), (1, 0, 2, 0, 0, 2))
        self.assertEqual(p.room_label(pt.room_from), "hall")
        self.assertEqual(pt.room_to, LIMBO)
        bare = next(e for e in p.entities if e.archetype == "bare_prop")
        self.assertEqual((bare.x, bare.y, bare.z, bare.heading), (0, 0, 0, 0))
        self.assertEqual(p.rooms[0].timecycle, "")
        self.assertTrue(any("tilted" in x for x in w))

    def test_codewalker_text_corners(self):
        # Exactly what CodeWalker 3.0 writes when exporting a binary ytyp to XML.
        xml = HAND_XML.replace(
            '<Item x="1" y="0" z="2"/><Item x="2" y="0" z="2"/>\n'
            '      <Item x="2" y="0" z="0"/><Item x="1" y="0" z="0"/>',
            "<Item>1, 0, 2, 0</Item><Item>2, 0, 2, 0</Item>"
            "<Item>2, 0, 0, 0</Item><Item>1, 0, 0, 0</Item>")
        self.assertNotEqual(xml, HAND_XML)
        p, _ = import_ytyp(self.write("cw.ytyp.xml", xml))
        pt = p.portals[0]
        self.assertEqual((pt.x1, pt.y1, pt.x2, pt.y2, pt.z1, pt.z2), (1, 0, 2, 0, 0, 2))

    def test_horizontal_portal_warns(self):
        # A stairwell opening in a ceiling at z=3: all corners share one height.
        xml = HAND_XML.replace(
            '<Item x="1" y="0" z="2"/><Item x="2" y="0" z="2"/>\n'
            '      <Item x="2" y="0" z="0"/><Item x="1" y="0" z="0"/>',
            "<Item>1, 1, 3, 0</Item><Item>2, 1, 3, 0</Item>"
            "<Item>2, 2, 3, 0</Item><Item>1, 2, 3, 0</Item>")
        _, w = import_ytyp(self.write("flat.ytyp.xml", xml))
        self.assertTrue(any("1 portal(s) are horizontal" in x for x in w), w)
        _, w = import_ytyp(self.path)
        self.assertFalse(any("horizontal" in x for x in w), w)

    def test_select_by_name(self):
        p, _ = import_ytyp(self.path, "SECOND_MLO")
        self.assertEqual(p.name, "second_mlo")
        self.assertEqual(p.rooms, [])
        with self.assertRaises(ValueError):
            import_ytyp(self.path, "nope")

    def test_no_mlo(self):
        path = self.write("n.ytyp.xml", "<CMapTypes><archetypes/></CMapTypes>")
        with self.assertRaises(ValueError):
            import_ytyp(path)
        self.assertEqual(read_mlo_names(path), [])


class Coords(unittest.TestCase):
    def test_cases(self):
        self.assertEqual(parse_coords("123.4, -56.7, 30.1"), (123.4, -56.7, 30.1))
        self.assertEqual(parse_coords("vector3(1.0, 2.0, 3.0)"), (1.0, 2.0, 3.0))
        self.assertEqual(parse_coords("vector4(1,2,3,90)"), (1.0, 2.0, 3.0, 90.0))
        self.assertEqual(parse_coords("X: 1 Y: 2 Z: 3"), (1.0, 2.0, 3.0))
        self.assertEqual(parse_coords("1.5 2.5 3.5 h=45"), (1.5, 2.5, 3.5, 45.0))
        self.assertIsNone(parse_coords("vector3(1, 2)"))
        self.assertIsNone(parse_coords(""))


if __name__ == "__main__":
    unittest.main()
