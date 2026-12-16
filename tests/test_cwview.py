"""View in CodeWalker: the parts that don't need CodeWalker running."""
import math
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mlo_studio import cwview  # noqa: E402
from mlo_studio.cwbridge import import_ytyp  # noqa: E402
from mlo_studio.model import Project, Room  # noqa: E402
from tests.test_lossless import FIXTURE  # noqa: E402


def new_project(**kw):
    p = Project(name="my_shop", resource_name="my_shop", **kw)
    p.rooms.append(Room("main", -2.0, -1.0, 4.0, 3.0, 0.0, 3.0))
    return p


class CheckProject(unittest.TestCase):
    def test_needs_a_room(self):
        with self.assertRaisesRegex(cwview.ViewError, "room"):
            cwview.check_project(Project(name="x", pos_x=1.0))

    def test_new_project_needs_a_position(self):
        with self.assertRaisesRegex(cwview.ViewError, "position"):
            cwview.check_project(new_project())
        cwview.check_project(new_project(pos_x=100.0))

    def test_import_needs_its_placement(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "v_int_test.ytyp.xml")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(FIXTURE)
            p, _ = import_ytyp(path)
        with self.assertRaisesRegex(cwview.ViewError, "placement"):
            cwview.check_project(p)


class Frame(unittest.TestCase):
    def test_centre_is_rotated_into_the_world(self):
        p = new_project(pos_x=100.0, pos_y=200.0, pos_z=30.0, heading=90.0)
        cx, cy, cz, ex, ey, ez = cwview.frame(p)
        # local centre (1, 1, 1.5) turned 90 degrees anticlockwise is (-1, 1)
        self.assertAlmostEqual(cx, 99.0)
        self.assertAlmostEqual(cy, 201.0)
        self.assertAlmostEqual(cz, 31.5)
        self.assertEqual((ex, ey, ez), (3.0, 2.0, 1.5))

    def test_command_fields(self):
        f = cwview.command([1, 2, 3, 4, 5, 6], ["a.ytyp", "b.ymap"])
        self.assertEqual(f, ["view", "1.000", "2.000", "3.000", "4.000", "5.000", "6.000",
                             "a.ytyp", "b.ymap"])


class WriteXml(unittest.TestCase):
    def test_writes_ytyp_then_ymap(self):
        p = new_project(pos_x=100.0, pos_y=200.0, pos_z=30.0)
        with tempfile.TemporaryDirectory() as d:
            files, frame = cwview.write_xml(p, d)
            self.assertEqual([os.path.basename(f) for f in files],
                             ["my_shop.ytyp.xml", "my_shop_milo_.ymap.xml"])
            for f in files:
                ET.parse(f)  # well-formed
            self.assertEqual(len(frame), 6)


class AssetFiles(unittest.TestCase):
    def test_load_order_and_skips(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "sub"))
            for n in ("my_shop.ytyp", "my_shop_shell.ytyp", "shell.ybn", "shell.ydr",
                      "sub/shop.ytd", "notes.txt", "my_shop_milo_.ymap"):
                open(os.path.join(d, n), "w").close()
            p = new_project(pos_x=1.0, assets_folder=d)
            names = [os.path.basename(f) for f in cwview.asset_files(p)]
        # our own .ytyp/.ymap are rebuilt, so the folder's copies are skipped
        self.assertEqual(names, ["shop.ytd", "shell.ydr", "shell.ybn", "my_shop_shell.ytyp"])

    def test_no_folder(self):
        self.assertEqual(cwview.asset_files(new_project(assets_folder="")), [])


class AddonIsCurrent(unittest.TestCase):
    def test_rebuild_when_missing_or_source_is_newer(self):
        with tempfile.TemporaryDirectory() as d:
            exe, src = os.path.join(d, "addon.exe"), os.path.join(d, "Bridge.cs")
            for path in (src, exe):
                open(path, "w").close()
            self.assertFalse(cwview.addon_is_current(os.path.join(d, "missing.exe"), d))
            os.utime(src, (1000, 1000))
            os.utime(exe, (2000, 2000))
            self.assertTrue(cwview.addon_is_current(exe, d))
            os.utime(src, (3000, 3000))  # e.g. pulled a newer Bridge.cs
            self.assertFalse(cwview.addon_is_current(exe, d))


class Send(unittest.TestCase):
    def test_false_when_no_addon_is_running(self):
        with mock.patch.object(cwview, "PIPE", r"\\.\pipe\MloStudio.Test.NobodyHere"):
            self.assertFalse(cwview.send(["goto", "0", "0", "0"]))


class Pick(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "view", "picked.txt")

    def test_start_clears_an_old_answer_and_sends(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as fh:
            fh.write("1 2 3")
        with mock.patch.object(cwview, "send", return_value=True) as send:
            self.assertTrue(cwview.start_pick(self.path))
        send.assert_called_once_with(["pick", self.path])
        self.assertIsNone(cwview.read_pick(self.path))

    def test_read_once(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as fh:
            fh.write("376.14 329.265 102.566")
        self.assertEqual(cwview.read_pick(self.path), (376.14, 329.265, 102.566))
        self.assertIsNone(cwview.read_pick(self.path))  # used up

    def test_not_running(self):
        with mock.patch.object(cwview, "send", return_value=False):
            self.assertFalse(cwview.start_pick(self.path))


class GameTextures(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = tmp.name

    def test_ytds(self):
        with mock.patch.object(cwview, "send", return_value=True) as send:
            self.assertTrue(cwview.request_ytds(self.cache))
        send.assert_called_once_with(["ytds", cwview.ytds_file(self.cache)])
        self.assertIsNone(cwview.read_ytds(self.cache))  # not answered yet
        with open(cwview.ytds_file(self.cache), "w", encoding="utf-8") as fh:
            fh.write("V_Int_24\tx64i.rpf\\levels\\gta5\\interiors\\v_int_24.rpf\\v_int_24.ytd\n"
                     "aaa\tx64a.rpf\\aaa.ytd\nv_int_24\tsomewhere\\else\n"
                     "v_int_24+hidr\tx64h.rpf\\v_int_24+hidr.ytd\n")
        ytds = cwview.read_ytds(self.cache)
        self.assertEqual([n for n, _ in ytds], ["aaa", "v_int_24"])  # sorted, once each
        self.assertIn("interiors", ytds[1][1])

    def test_textures(self):
        with mock.patch.object(cwview, "send", return_value=True) as send:
            cwview.request_textures("V_Int_24", self.cache)
        folder = cwview.previews_folder("v_int_24", self.cache)
        send.assert_called_once_with(["textures", "v_int_24", folder])
        self.assertIsNone(cwview.read_textures("v_int_24", self.cache))
        os.makedirs(folder)
        with open(os.path.join(folder, "index.txt"), "w", encoding="utf-8") as fh:
            fh.write("v_24_floor\t512\t256\t0.png\nbroken\t64\t64\t\n")
        self.assertEqual(cwview.read_textures("v_int_24", self.cache),
                         [("v_24_floor", 512, 256, os.path.join(folder, "0.png")), ("broken", 64, 64, "")])


class SelectionBothWays(unittest.TestCase):
    """The 3D view numbers entities as the .ytyp does: placed walls and
    entity-set props aren't there, room shells come after the props."""

    def project(self):
        from mlo_studio.model import Entity
        p = Project(name="t")
        r = Room("shop", 0, 0, 6, 5, 0, 3, make_walls=True)
        p.rooms.append(r)
        p.walls["w"] = {"width": 2.0, "height": 3.0, "thickness": 0.2, "door_x": None,
                        "door_width": 1.0, "door_height": 2.1}
        self.wall = Entity("w", 1, 1, 0)
        self.prop_a, self.prop_b = Entity("prop_a", 2, 2, 0), Entity("prop_b", 3, 3, 0)
        self.in_set = Entity("prop_set", 4, 4, 0, entity_set="extras")
        p.entities += [self.wall, self.prop_a, self.in_set, self.prop_b]
        return p, r

    def test_entities_both_ways(self):
        p, r = self.project()
        self.assertEqual(cwview.selection_fields(p, self.prop_b), ["select", "entity", "1"])
        self.assertIs(cwview.selected_object(p, "entity", 1), self.prop_b)
        self.assertIs(cwview.selected_object(p, "entity", 0), self.prop_a)
        self.assertEqual(cwview.selection_fields(p, self.wall), ["select", "none"])  # built into a shell

    def test_shells_and_rooms(self):
        p, r = self.project()
        self.assertIs(cwview.selected_object(p, "entity", 2), r)   # the shop's shell: the shop
        self.assertIsNone(cwview.selected_object(p, "entity", 3))  # the exterior
        self.assertIs(cwview.selected_object(p, "room", 1), r)
        self.assertIsNone(cwview.selected_object(p, "room", 0))    # limbo
        self.assertIsNone(cwview.selected_object(p, "entity", 99))

    def test_reports_are_read_once(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "view", "selected.txt")
            with mock.patch.object(cwview, "send", return_value=True) as send:
                self.assertTrue(cwview.start_watch(path))
            send.assert_called_once_with(["watch", path])
            self.assertIsNone(cwview.read_selected(path))
            with open(path, "w") as fh:
                fh.write("entity\t4")
            self.assertEqual(cwview.read_selected(path), ("entity", 4))
            self.assertIsNone(cwview.read_selected(path))
            with open(path, "w") as fh:
                fh.write("none")
            self.assertEqual(cwview.read_selected(path), ("none", None))


class Show(unittest.TestCase):
    def test_sends_when_running_and_starts_when_not(self):
        with mock.patch.object(cwview, "convert", return_value=["x.ytyp", "x.ymap"]), \
             mock.patch.object(cwview, "start") as start, \
             mock.patch.object(cwview, "addon_exe", return_value="addon.exe"):
            with mock.patch.object(cwview, "send", return_value=True):
                self.assertIn("Sent", cwview.show(["x.ytyp.xml"], [0] * 6, "cw"))
                start.assert_not_called()
            with mock.patch.object(cwview, "send", return_value=False):
                self.assertIn("Starting", cwview.show(["x.ytyp.xml"], [0] * 6, "cw"))
                exe, cw, fields, embed = start.call_args[0]
                self.assertEqual((exe, cw, fields[0], fields[-2:]), ("addon.exe", "cw", "view", ["x.ytyp", "x.ymap"]))
                self.assertIsNone(embed)


class ThreeDView(unittest.TestCase):
    def test_selection_numbers_match_the_ytyp(self):
        from mlo_studio.model import example_project
        p = example_project()
        self.assertEqual(cwview.selection_fields(p, p.rooms[1]), ["select", "room", "2"])  # 0 is limbo
        self.assertEqual(cwview.selection_fields(p, p.portals[0]), ["select", "portal", "0"])
        self.assertEqual(cwview.selection_fields(p, p.entities[1]), ["select", "entity", "1"])
        # In an entity set: not in the MLO's own entity list, so nothing to point at.
        self.assertEqual(cwview.selection_fields(p, p.entities[2]), ["select", "none"])
        self.assertEqual(cwview.selection_fields(p, None), ["select", "none"])

    def test_start_passes_the_pane(self):
        with mock.patch.object(cwview.subprocess, "Popen") as popen:
            cwview.start("C:/a/addon.exe", "C:/cw", ["view", "1", "2"], embed=1234)
        args = popen.call_args[0][0]
        self.assertEqual(args[3:5], ["--embed", "1234"])
        self.assertEqual(args[5:], ["--view", "1", "2"])

    def test_open_uses_the_running_copy(self):
        with mock.patch.object(cwview, "send", return_value=True) as send, \
             mock.patch.object(cwview, "start") as start:
            cwview.open_3d_view("cw", 99)
        send.assert_called_once_with(["embed", "99"])
        start.assert_not_called()

    def test_open_starts_one_when_none_runs(self):
        with mock.patch.object(cwview, "send", return_value=False), \
             mock.patch.object(cwview, "addon_exe", return_value="addon.exe"), \
             mock.patch.object(cwview, "start") as start:
            cwview.open_3d_view("cw", 99)
        start.assert_called_once_with("addon.exe", "cw", embed=99)

    def test_nothing_embedded_in_an_empty_window(self):
        self.assertEqual(cwview.embedded_window(0), 0)


if __name__ == "__main__":
    unittest.main()
