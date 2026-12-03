"""Tests for the non-UI core: model, xmlgen, packager, validate."""
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mlo_studio import validate as V  # noqa: E402
from mlo_studio.model import (Project, Room, Portal, Entity, EntitySet, LIMBO,  # noqa: E402
                              example_project)
from mlo_studio.packager import build_resource  # noqa: E402
from mlo_studio.xmlgen import build_ytyp, build_ymap, ymap_name  # noqa: E402


def two_rooms():
    p = Project(name="t_mlo", resource_name="t_mlo")
    a = Room("a", 0, 0, 4, 4, 0, 3)
    b = Room("b", 4, 0, 8, 4, 0, 3)
    p.rooms += [a, b]
    return p, a, b


def messages(issues, severity=None):
    return [i.message for i in issues if severity is None or i.severity == severity]


def has(issues, text, severity=V.ERROR):
    return any(text.lower() in m.lower() for m in messages(issues, severity))


class ModelTests(unittest.TestCase):
    def test_example_has_no_errors(self):
        issues = V.validate_project(example_project())
        self.assertEqual(messages(issues, V.ERROR), [])

    def test_roundtrip(self):
        p = example_project()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x.mlo.json")
            p.save(path)
            q = Project.load(path)
        self.assertEqual(p, q)
        self.assertEqual(build_ytyp(p), build_ytyp(q))

    def test_detect_shared_wall(self):
        p, a, b = two_rooms()
        pt = Portal(4, 1, 4, 2)
        p.detect_portal_rooms(pt)
        self.assertEqual({pt.room_from, pt.room_to}, {a.id, b.id})

    def test_detect_exterior_either_direction(self):
        p, a, _ = two_rooms()
        for coords in ((1, 0, 2, 0), (2, 0, 1, 0)):
            pt = Portal(*coords)
            p.detect_portal_rooms(pt)
            self.assertEqual((pt.room_from, pt.room_to), (a.id, LIMBO))

    def test_portal_winding_points_from_to(self):
        # Rockstar's exterior portals face from roomFrom towards roomTo,
        # whichever way the line was drawn. Normal = (c1-c0) x (c2-c0).
        def normal_xy(c):
            u = [c[1][k] - c[0][k] for k in range(3)]
            w = [c[2][k] - c[0][k] for k in range(3)]
            return (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2])

        p, a, b = two_rooms()
        cases = [((1, 0, 2, 0), a.id, LIMBO, (0, -1)),   # a's south wall, out
                 ((2, 0, 1, 0), a.id, LIMBO, (0, -1)),
                 ((4, 1, 4, 2), a.id, b.id, (1, 0)),     # a -> b
                 ((4, 2, 4, 1), a.id, b.id, (1, 0)),
                 ((4, 1, 4, 2), b.id, a.id, (-1, 0)),    # b -> a
                 ((8, 1, 8, 2), LIMBO, b.id, (1, 0))]    # written as b -> limbo, out
        for coords, rf, rt, want in cases:
            pt = Portal(*coords, room_from=rf, room_to=rt)
            nx, ny = normal_xy(p.portal_corners(pt))
            self.assertGreater(nx * want[0] + ny * want[1], 0, (coords, rf, rt))
            pt.flip = True
            nx, ny = normal_xy(p.portal_corners(pt))
            self.assertLess(nx * want[0] + ny * want[1], 0, ("flip", coords))

    def test_exterior_portal_written_room_to_limbo(self):
        p, a, _ = two_rooms()
        p.portals.append(Portal(1, 0, 2, 0, room_from=LIMBO, room_to=a.id))
        mlo = ET.fromstring(build_ytyp(p)).find("archetypes/Item")
        pt = mlo.find("portals/Item")
        self.assertEqual((pt.find("roomFrom").get("value"), pt.find("roomTo").get("value")),
                         ("1", "0"))

    def test_room_index(self):
        p, a, b = two_rooms()
        self.assertEqual(p.room_index(LIMBO), 0)
        self.assertEqual(p.room_index(a.id), 1)
        self.assertEqual(p.room_index(b.id), 2)

    def test_entity_room(self):
        p, a, b = two_rooms()
        self.assertEqual(p.entity_room_id(Entity("x", 1, 1, 0)), a.id)
        self.assertEqual(p.entity_room_id(Entity("x", 6, 1, 1)), b.id)
        self.assertEqual(p.entity_room_id(Entity("x", 20, 20, 0)), LIMBO)
        self.assertEqual(p.entity_room_id(Entity("x", 1, 1, 10)), LIMBO)  # above ceiling
        self.assertEqual(p.entity_room_id(Entity("x", 1, 1, 0, room=b.id)), b.id)
        self.assertEqual(p.entity_room_id(Entity("x", 1, 1, 0, room=LIMBO)), LIMBO)
        self.assertEqual(p.entity_room_id(Entity("x", 1, 1, 0, room="gone")), LIMBO)

    def test_remove_room_resets_refs(self):
        p, a, b = two_rooms()
        pt = Portal(4, 1, 4, 2, room_from=a.id, room_to=b.id)
        e = Entity("x", room=a.id)
        p.portals.append(pt)
        p.entities.append(e)
        p.remove(a)
        self.assertEqual(pt.room_from, LIMBO)
        self.assertEqual(e.room, "auto")


class XmlTests(unittest.TestCase):
    def setUp(self):
        self.p = example_project()
        self.root = ET.fromstring(build_ytyp(self.p))
        self.mlo = self.root.find("archetypes/Item")

    def test_limbo_first(self):
        rooms = self.mlo.findall("rooms/Item")
        self.assertEqual([r.findtext("name") for r in rooms], ["limbo", "shop", "backroom"])

    def test_portal_counts(self):
        counts = [int(r.find("portalCount").get("value")) for r in self.mlo.findall("rooms/Item")]
        self.assertEqual(counts, [1, 2, 1])  # limbo: front door; shop: both; back: inner

    def test_portals(self):
        ports = self.mlo.findall("portals/Item")
        self.assertEqual(len(ports), 2)
        self.assertEqual(ports[0].find("roomFrom").get("value"), "1")
        self.assertEqual(ports[0].find("roomTo").get("value"), "0")
        # CodeWalker reads corners as <Item>x, y, z, w</Item>; any other layout
        # silently zeroes X/Y on conversion.
        corners = [[float(v) for v in i.text.split(",")]
                   for i in ports[0].findall("corners/Item")]
        # Wound so the normal points out of the shop (-Y), towards limbo.
        self.assertEqual(corners, [[1, -3, 2.4, 0], [-1, -3, 2.4, 0],
                                   [-1, -3, 0, 0], [1, -3, 0, 0]])

    def test_attached_objects_and_sets(self):
        names = [e.findtext("archetypeName") for e in self.mlo.findall("entities/Item")]
        self.assertEqual(names, ["example_shop_shell", "prop_till_01"])
        rooms = self.mlo.findall("rooms/Item")
        shop_attached = rooms[1].findtext("attachedObjects").split()
        self.assertEqual(shop_attached, ["0", "1"])
        self.assertIsNone(rooms[2].find("attachedObjects").text)
        sets = self.mlo.findall("entitySets/Item")
        self.assertEqual(len(sets), 1)
        self.assertEqual(sets[0].findtext("name"), "stock_full")
        self.assertEqual(sets[0].findtext("locations").split(), ["2"])
        self.assertEqual([e.findtext("archetypeName") for e in sets[0].findall("entities/Item")],
                         ["prop_boxpile_07d"])

    def test_bounds(self):
        bb = self.mlo.find("bbMin")
        self.assertEqual(float(bb.get("x")), -4.0)
        self.assertEqual(float(self.mlo.find("bbMax").get("x")), 8.0)

    def test_ymap(self):
        root = ET.fromstring(build_ymap(self.p))
        self.assertEqual(root.findtext("name"), ymap_name(self.p))
        inst = root.find("entities/Item")
        self.assertEqual(inst.get("type"), "CMloInstanceDef")
        self.assertEqual(inst.findtext("archetypeName"), "example_shop")
        self.assertEqual(inst.find("numExitPortals").get("value"), "1")
        self.assertEqual([i.text for i in inst.findall("defaultEntitySets/Item")], ["stock_full"])
        self.assertEqual(float(inst.find("position").get("x")), 200.0)

    def test_escaping(self):
        p = example_project()
        p.rooms[0].name = "a&b<c>"
        ET.fromstring(build_ytyp(p))  # must stay well-formed


class ValidateTests(unittest.TestCase):
    def test_no_rooms(self):
        self.assertTrue(has(V.validate_project(Project()), "No rooms"))

    def test_room_without_portals_and_no_exterior(self):
        p, _, _ = two_rooms()
        iss = V.validate_project(p)
        self.assertTrue(has(iss, "has no portals"))
        self.assertTrue(has(iss, "No portal leads outside"))

    def test_overlap(self):
        p = Project()
        p.rooms += [Room("a", 0, 0, 4, 4), Room("b", 2, 2, 6, 6)]
        self.assertTrue(has(V.validate_project(p), "overlap", V.WARN))

    def test_touching_rooms_do_not_overlap(self):
        p, _, _ = two_rooms()
        self.assertFalse(has(V.validate_project(p), "overlap", V.WARN))

    def test_same_room_portal(self):
        p, a, _ = two_rooms()
        p.portals.append(Portal(1, 1, 2, 1, room_from=a.id, room_to=a.id))
        self.assertTrue(has(V.validate_project(p), "connects a room to itself"))

    def test_bad_names(self):
        p = example_project()
        p.name = "My Shop"
        p.resource_name = "my-shop"
        iss = V.validate_project(p)
        self.assertTrue(has(iss, "MLO name"))
        self.assertTrue(has(iss, "Resource name"))

    def test_missing_entity_set(self):
        p = example_project()
        p.entities[0].entity_set = "nope"
        self.assertTrue(has(V.validate_project(p), "missing entity set"))

    def test_entity_outside(self):
        p = example_project()
        p.entities.append(Entity("prop_x", 50, 50, 0))
        self.assertTrue(has(V.validate_project(p), "not inside any room", V.WARN))


class PackagerScanTests(unittest.TestCase):
    def test_build_resource(self):
        p = example_project()
        with tempfile.TemporaryDirectory() as d:
            assets = os.path.join(d, "assets")
            os.makedirs(os.path.join(assets, "sub"))
            for fn in ("example_shop_shell.ydr", "sub/example_shop_shell.ybn", "notes.txt"):
                with open(os.path.join(assets, fn), "wb") as fh:
                    fh.write(b"x")
            p.assets_folder = assets
            out = os.path.join(d, "out")
            root, log = build_resource(p, out)
            self.assertEqual(root, os.path.join(out, "example_shop"))
            with open(os.path.join(root, "fxmanifest.lua"), encoding="utf-8") as fh:
                man = fh.read()
            self.assertIn("stream/example_shop.ytyp", man)
            self.assertIn("this_is_a_map", man)
            self.assertTrue(os.path.isfile(os.path.join(root, "xml_source", "example_shop.ytyp.xml")))
            self.assertTrue(os.path.isfile(os.path.join(root, "xml_source",
                                                        "example_shop_milo_.ymap.xml")))
            self.assertTrue(os.path.isfile(os.path.join(root, "NEXT_STEPS.txt")))
            self.assertEqual(sorted(os.listdir(os.path.join(root, "stream"))),
                             ["example_shop_shell.ybn", "example_shop_shell.ydr"])
            # Freshly built (unconverted) resource: the ytyp is requested but missing.
            self.assertTrue(has(V.scan_resource(root), "doesn't exist"))

    def _res(self, d, manifest=True, files=()):
        os.makedirs(os.path.join(d, "stream"), exist_ok=True)
        if manifest:
            with open(os.path.join(d, "fxmanifest.lua"), "w") as fh:
                fh.write(manifest if isinstance(manifest, str)
                         else "fx_version 'cerulean'\ngame 'gta5'\nthis_is_a_map 'yes'\n")
        for fn in files:
            with open(os.path.join(d, "stream", fn), "wb") as fh:
                fh.write(b"data")

    def test_missing_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            self._res(d, manifest=False, files=["a.ydr", "a.ybn"])
            self.assertTrue(has(V.scan_resource(d), "No fxmanifest.lua"))

    def test_xml_in_stream_and_no_collision(self):
        with tempfile.TemporaryDirectory() as d:
            self._res(d, files=["a.ydr", "a.ytyp.xml"])
            iss = V.scan_resource(d)
            self.assertTrue(has(iss, "XML file in stream"))
            self.assertTrue(has(iss, "no collision", V.WARN))

    def test_oversized(self):
        with tempfile.TemporaryDirectory() as d:
            self._res(d, files=["big.ytd"])
            old = V.OVERSIZED_BYTES
            V.OVERSIZED_BYTES = 2
            try:
                self.assertTrue(has(V.scan_resource(d), "MiB", V.WARN))
            finally:
                V.OVERSIZED_BYTES = old

    def test_unlisted_and_missing_ytyp(self):
        with tempfile.TemporaryDirectory() as d:
            self._res(d, manifest="fx_version 'cerulean'\ngame 'gta5'\nthis_is_a_map 'yes'\n"
                                  "data_file 'DLC_ITYP_REQUEST' 'stream/gone.ytyp'\n",
                      files=["mine.ytyp", "mine_milo_.ymap"])
            iss = V.scan_resource(d)
            self.assertTrue(has(iss, "'mine.ytyp' is not listed", V.WARN))
            self.assertTrue(has(iss, "stream/gone.ytyp"))

    def test_listed_ytyp_ok(self):
        with tempfile.TemporaryDirectory() as d:
            self._res(d, manifest="fx_version 'cerulean'\ngame 'gta5'\nthis_is_a_map 'yes'\n"
                                  "data_file 'DLC_ITYP_REQUEST' 'stream/mine.ytyp'\n",
                      files=["mine.ytyp", "mine_milo_.ymap", "a.ydr", "a.ybn"])
            iss = V.scan_resource(d)
            self.assertEqual(messages(iss, V.ERROR) + messages(iss, V.WARN), [])

    def test_duplicate_names(self):
        with tempfile.TemporaryDirectory() as d:
            self._res(d, files=["a.ydr", "a.ybn"])
            os.makedirs(os.path.join(d, "stream", "sub"))
            with open(os.path.join(d, "stream", "sub", "a.ydr"), "wb") as fh:
                fh.write(b"x")
            self.assertTrue(has(V.scan_resource(d), "Duplicate file name"))


if __name__ == "__main__":
    unittest.main()
