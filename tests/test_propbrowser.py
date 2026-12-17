"""The prop browser (propbrowser.py) and the add-on's answers it reads
(cwview.read_props, read_mesh), from hand-made answer files: no CodeWalker."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mlo_studio import cwview, propbrowser as PB  # noqa: E402
from mlo_studio.model import Project, Room  # noqa: E402

try:
    import tkinter as tk
    tk.Tk().destroy()
    HAVE_TK = True
except Exception:  # noqa: BLE001
    HAVE_TK = False

LIST = ("prop_chair_01a\tx64c.rpf\\levels\\gta5\\props\\furniture\\v_chair.rpf\\v_chair.ytyp\t"
        "-0.3 -0.25 0\t0.3 0.3 1.1\t\n"
        "Prop_Plant_01A\tx64c.rpf\\levels\\gta5\\props\\plants.ytyp\t-0.4 -0.4 0\t0.4 0.4 1.5\ttime\n"
        "id2_19_diner\tx64j.rpf\\levels\\gta5\\_citye\\indust_02\\id2_19.ytyp\t-9 -19 -5\t9 19 5\t\n"
        "broken line\n")
CUBE = "\n".join(["v 0 0 0", "v 1 0 0", "v 1 1 0", "v 0 1 0", "v 0 0 1", "v 1 0 1", "v 1 1 1", "v 0 1 1",
                  "f 0 1 2", "f 0 2 3", "f 4 6 5", "f 4 7 6", "f 0 4 5", "f 0 5 1", "f 9 9 9"])


def cache_with(props=LIST, meshes=None):
    tmp = tempfile.TemporaryDirectory()
    if props is not None:
        with open(cwview.props_file(tmp.name), "w", encoding="utf-8") as fh:
            fh.write(props)
    for name, text in (meshes or {}).items():
        os.makedirs(os.path.dirname(cwview.mesh_file(name, tmp.name)), exist_ok=True)
        with open(cwview.mesh_file(name, tmp.name), "w", encoding="utf-8") as fh:
            fh.write(text)
    return tmp


class TheList(unittest.TestCase):
    def test_read(self):
        with cache_with() as c:
            found = cwview.read_props(c)
            self.assertEqual([g.name for g in found], ["id2_19_diner", "prop_chair_01a", "prop_plant_01a"])
            chair = cwview.find_prop("PROP_CHAIR_01A", c)
            self.assertEqual(chair.bb_min, (-0.3, -0.25, 0.0))
            self.assertAlmostEqual(chair.size[2], 1.1)
            self.assertTrue(cwview.find_prop("prop_plant_01a", c).timed)
            self.assertIsNone(cwview.find_prop("nothing", c))

    def test_not_listed_yet(self):
        with cache_with(props=None) as c:
            self.assertIsNone(cwview.read_props(c))
            self.assertIsNone(cwview.find_prop("prop_chair_01a", c))

    def test_props_only(self):
        with cache_with() as c:
            kept = [g.name for g in cwview.read_props(c) if PB.is_prop(g)]
        self.assertEqual(kept, ["prop_chair_01a", "prop_plant_01a"])

    def test_mesh(self):
        with cache_with(meshes={"cube": CUBE, "nope": "missing\n"}) as c:
            verts, tris = cwview.read_mesh("cube", c)
            self.assertEqual(len(verts), 8)
            self.assertEqual(len(tris), 6)  # the one naming a corner that isn't there is dropped
            self.assertEqual(cwview.read_mesh("nope", c), "missing")
            self.assertIsNone(cwview.read_mesh("not_asked", c))


class Placing(unittest.TestCase):
    def setUp(self):
        self.p = Project(wall_thickness=0.2)
        self.p.rooms.append(Room("shop", 0, 0, 6, 5, 0, 3, make_walls=True))
        self.chair = cwview.GameProp("prop_chair_01a", "", (-0.3, -0.25, 0.0), (0.3, 0.3, 1.1))

    def test_backs_onto_the_south_wall(self):
        x, y, h = PB.snap_to_wall(self.p, 3.0, 0.4, self.chair)
        self.assertAlmostEqual(x, 3.0)
        self.assertAlmostEqual(y, 0.1 + 0.25)  # the wall's inside face, plus the chair's back
        self.assertAlmostEqual(h, 0.0)          # facing +Y, into the room

    def test_backs_onto_the_east_wall(self):
        x, y, h = PB.snap_to_wall(self.p, 5.7, 2.0, self.chair)
        self.assertAlmostEqual(x, 6 - 0.1 - 0.25)
        self.assertAlmostEqual(y, 2.0)
        self.assertAlmostEqual(h, 90.0)         # +Y turned to face -X

    def test_away_from_walls(self):
        self.assertIsNone(PB.snap_to_wall(self.p, 3.0, 2.5, self.chair))

    def test_rooms_without_walls(self):
        self.p.rooms[0].make_walls = False
        self.assertIsNone(PB.snap_to_wall(self.p, 3.0, 0.4, self.chair))

    def test_on_the_floor(self):
        sunk = cwview.GameProp("x", "", (0, 0, -0.5), (1, 1, 1))
        self.assertEqual(PB.floor_z(2.0, sunk), 2.5)
        self.assertEqual(PB.floor_z(2.0, None), 2.0)


class Preview(unittest.TestCase):
    def test_far_faces_first(self):
        # Seen from above (pitch 89), the cube's top (z = 1) is nearest: drawn last.
        with cache_with(meshes={"cube": CUBE}) as c:
            verts, tris = cwview.read_mesh("cube", c)
        faces = PB.shaded(verts, tris, 0, 89)
        self.assertEqual(len(faces), 6)
        self.assertTrue(all(0.3 <= level <= 1.0 for _, level in faces))
        top = {tuple(round(v, 6) for v in q) for t in tris[2:4] for q in
               [PB.project([verts[i]], 0, 89)[0][:2] for i in t]}
        last = {tuple(round(v, 6) for v in q) for f, _ in faces[-2:] for q in f}
        self.assertEqual(last, top)

    def test_limit(self):
        with cache_with(meshes={"cube": CUBE}) as c:
            verts, tris = cwview.read_mesh("cube", c)
        self.assertEqual(len(PB.shaded(verts, tris, 0, 0, limit=2)), 2)


@unittest.skipUnless(HAVE_TK, "no display")
class BrowserUi(unittest.TestCase):
    def setUp(self):
        self.tmp = cache_with(meshes={"prop_chair_01a": CUBE})
        self.addCleanup(self.tmp.cleanup)
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        send = mock.patch("mlo_studio.cwview.send", return_value=False)
        send.start()
        self.addCleanup(send.stop)

    def test_find_and_choose(self):
        d = PB.PropBrowser(self.root, cache=self.tmp.name)
        self.root.update()
        self.assertEqual(d.list.get(0, "end"), ("prop_chair_01a", "prop_plant_01a"))  # props only
        d.only_props.set(False)
        d._filter()
        self.assertEqual(d.list.size(), 3)
        d.search.set("chair 01")
        self.assertEqual(d.list.get(0, "end"), ("prop_chair_01a",))
        d.list.selection_set(0)
        d._pick_selected()
        self.root.update()
        self.assertIsNotNone(d.mesh)
        self.assertGreater(len(d.view.find_all()), 1)  # its picture
        self.assertIn("0.60 x 0.55 x 1.10 m", d.details.cget("text"))
        d._ok()
        self.assertEqual(d.result, "prop_chair_01a")

    def test_opens_on_the_current_one(self):
        d = PB.PropBrowser(self.root, current="Prop_Plant_01A", cache=self.tmp.name)
        self.root.update()
        self.assertEqual(d.chosen, "prop_plant_01a")
        self.assertEqual(d.list.curselection(), (1,))
        d.destroy()

    def test_without_the_3d_view(self):
        with cache_with(props=None) as c:
            d = PB.PropBrowser(self.root, cache=c)
            self.root.update()
            self.assertIn("open it", d.status.cget("text"))
            d.destroy()


if __name__ == "__main__":
    unittest.main()
