"""UI checks: looking at and clicking on an imported interior must not edit it.
Skipped when no display is available."""
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mlo_studio.cwbridge import import_ytyp, xml_canon  # noqa: E402
from mlo_studio.xmlgen import build_ytyp  # noqa: E402
from tests.test_lossless import FIXTURE  # noqa: E402

try:
    import tkinter as tk
    tk.Tk().destroy()
    HAVE_TK = True
except Exception:  # noqa: BLE001 - no display / no Tk
    HAVE_TK = False


@unittest.skipUnless(HAVE_TK, "no display")
class ImportedInUi(unittest.TestCase):
    def setUp(self):
        from mlo_studio import app as A
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"APPDATA": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        first = mock.patch.object(A.App, "_first_run", lambda self: None)
        first.start()
        self.addCleanup(first.stop)
        # Never start the real CodeWalker from a test.
        no_3d = mock.patch.object(A.App, "_auto_start_3d", lambda self: None)
        no_3d.start()
        self.addCleanup(no_3d.stop)
        path = os.path.join(self.tmp.name, "v_int_test.ytyp.xml")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(FIXTURE)
        self.source = xml_canon(ET.fromstring(FIXTURE))
        self.app = A.App()
        self.addCleanup(self.app.destroy)
        p, _ = import_ytyp(path)
        self.app._set_project(p)
        self.app.update()
        self.p = self.app.project

    def unchanged(self):
        return xml_canon(ET.fromstring(build_ytyp(self.p))) == self.source

    def tab_through_every_field(self, obj):
        self.app.select(obj)
        self.app.update()
        props = self.app.props
        for attr, (_, kind, extra) in list(props.vars.items()):
            if kind not in ("bool", "choice"):
                props._apply(attr, kind, extra)  # what focus-out does

    def test_full_precision_display(self):
        self.app.select(self.p.portals[0])
        self.app.update()
        self.assertEqual(self.app.props.vars["x1"][0].get(), "3.99708152")

    def test_tabbing_through_fields_changes_nothing(self):
        for obj in self.p.rooms + self.p.portals + self.p.entities + [None]:
            self.tab_through_every_field(obj)
        self.assertTrue(self.unchanged())

    def test_jittery_click_changes_nothing(self):
        c = self.app.canvas
        c.fit_view()
        self.app.update()
        for e in self.p.entities:
            sx, sy = c.w2s(e.x, e.y)
            c.on_down(SimpleNamespace(x=sx, y=sy))
            c.on_move(SimpleNamespace(x=sx + 2, y=sy + 1))
            c.on_up(SimpleNamespace(x=sx + 2, y=sy + 1))
        self.assertTrue(self.unchanged())

    def test_typing_portal_height_keeps_links(self):
        pt = self.p.portals[1]
        links = (pt.room_from, pt.room_to)
        self.app.select(pt)
        self.app.update()
        self.app.props.vars["z2"][0].set("2.0")
        self.app.props._apply("z2", "float")
        self.assertEqual(pt.z2, 2.0)
        self.assertEqual((pt.room_from, pt.room_to), links)

    def test_make_copy(self):
        from mlo_studio import app as A
        with mock.patch.object(A.simpledialog, "askstring", return_value="My_Copy"), \
                mock.patch.object(A.messagebox, "askyesno", return_value=False):
            self.app.make_copy()
        self.assertEqual((self.p.name, self.p.resource_name), ("my_copy", "my_copy"))
        self.assertTrue(self.p.is_copy)

    def test_make_copy_cancelled_changes_nothing(self):
        from mlo_studio import app as A
        with mock.patch.object(A.simpledialog, "askstring", return_value=None):
            self.app.make_copy()
        self.assertFalse(self.p.is_copy)
        self.assertTrue(self.unchanged())

    def test_view_in_codewalker_reports_back(self):
        # The work runs on a thread; its result must reach the status bar
        # through the Tk thread (calling Tk from the worker used to fail).
        import time
        from mlo_studio import app as A, cwview
        self.p.placement_raw = "<CMapData />"  # pretend the placement was imported
        with mock.patch.object(A.setup_check, "find_codewalker", return_value="cw"), \
             mock.patch.object(A.cwconvert, "supported", return_value=True), \
             mock.patch.object(cwview, "write_xml", return_value=(["a.ytyp.xml"], [0] * 6)), \
             mock.patch.object(cwview, "show",
                               side_effect=lambda *a: time.sleep(0.3) or "Sent to CodeWalker."):
            self.app.view_in_codewalker()
            self.assertIn("disabled", self.app.view_btn.state())
            end = time.time() + 5
            while "disabled" in self.app.view_btn.state() and time.time() < end:
                self.app.update()
                time.sleep(0.02)
        self.assertEqual(self.app.status["text"], "Sent to CodeWalker.")
        self.assertNotIn("disabled", self.app.view_btn.state())

    def test_edits_update_the_3d_view_once_editing_pauses(self):
        import time
        from mlo_studio import cwview
        self.app._cw_state = "on"  # pretend CodeWalker is in the pane
        with mock.patch.object(self.app, "view_in_codewalker") as view, \
             mock.patch.object(cwview, "send", return_value=True):
            self.app.changed()
            self.app.changed()  # a second edit straight after: still one update
            end = time.time() + self.app.LIVE_DELAY / 1000 + 0.5
            while time.time() < end:
                self.app.update()
                time.sleep(0.02)
        view.assert_called_once_with(quiet=True)

    def test_pick_position_moves_the_interior(self):
        import time
        from mlo_studio import cwview
        answers = [None, None, (215.5, -810.25, 30.75)]
        with mock.patch.object(cwview, "start_pick", return_value=True), \
             mock.patch.object(cwview, "read_pick", side_effect=lambda: answers.pop(0)), \
             mock.patch.object(cwview, "send", return_value=True):
            self.app.pick_position()
            end = time.time() + 3
            while answers and time.time() < end:
                self.app.update()
                time.sleep(0.05)
            self.app.update()
        p = self.p
        self.assertEqual((p.pos_x, p.pos_y, p.pos_z), (215.5, -810.25, 30.75))
        self.assertIsNone(self.app._pick_id)
        self.assertTrue(self.app.dirty)

    def test_pick_position_again_cancels(self):
        from mlo_studio import cwview
        with mock.patch.object(cwview, "start_pick", return_value=True), \
             mock.patch.object(cwview, "read_pick", return_value=None), \
             mock.patch.object(cwview, "cancel_pick") as cancel:
            self.app.pick_position()
            self.assertIsNotNone(self.app._pick_id)
            self.app.pick_position()
        cancel.assert_called_once()
        self.assertIsNone(self.app._pick_id)
        self.assertTrue(self.unchanged())

    def _at(self, view, e):
        sx, sy = view.v2s(view.h(e.x, e.y), e.z)
        return SimpleNamespace(x=round(sx), y=round(sy))

    def test_click_in_front_and_side_views_changes_nothing(self):
        from mlo_studio.model import Entity
        for e in self.p.entities:
            for view in (self.app.front, self.app.side):
                view.fit_view()
                ev = self._at(view, e)
                view.on_down(ev)
                view.on_move(SimpleNamespace(x=ev.x + 1, y=ev.y + 1))  # hand jitter
                view.on_up(ev)
                self.assertIsInstance(self.app.selection, Entity)
        self.assertFalse(self.app.dirty)
        self.assertTrue(self.unchanged())

    def test_drag_in_side_view_moves_y_and_z_only(self):
        view = self.app.side
        view.fit_view()
        ev = self._at(view, self.p.entities[0])
        view.on_down(ev)
        e = self.app.selection  # from the side, props can be in line: the top one
        x, y, z = e.x, e.y, e.z
        step = view.scale  # one metre on screen
        view.on_move(SimpleNamespace(x=ev.x + step, y=ev.y - step))
        view.on_up(SimpleNamespace(x=ev.x + step, y=ev.y - step))
        self.assertEqual(e.x, x)
        self.assertAlmostEqual(e.y, y + 1, places=6)
        self.assertAlmostEqual(e.z, z + 1, places=6)
        self.assertTrue(self.app.dirty)

    def _grab(self, view, obj, side, end):
        self.app.select(obj)
        view.fit_view()
        self.app.update()
        sx, sy = next((x, y) for x, y, s, e in view._handles(obj) if (s, e) == (side, end))
        return round(sx), round(sy)

    def test_resize_room_in_side_view(self):
        view, r = self.app.side, self.p.rooms[0]
        x1, x2, y1, y2, z1, z2 = r.x1, r.x2, r.y1, r.y2, r.z1, r.z2
        sx, sy = self._grab(view, r, 2, 2)  # far edge, ceiling
        step = view.scale  # one metre on screen
        view.on_down(SimpleNamespace(x=sx, y=sy))
        view.on_move(SimpleNamespace(x=sx + step, y=sy - step))
        view.on_up(SimpleNamespace(x=sx + step, y=sy - step))
        self.assertEqual((r.x1, r.x2, r.y1, r.z1), (x1, x2, y1, z1))
        self.assertAlmostEqual(r.y2, y2 + 1, places=6)
        self.assertAlmostEqual(r.z2, z2 + 1, places=6)
        self.assertTrue(self.app.dirty)

    def test_click_on_a_handle_changes_nothing(self):
        view = self.app.front
        sx, sy = self._grab(view, self.p.rooms[0], 1, 1)
        view.on_down(SimpleNamespace(x=sx, y=sy))
        view.on_move(SimpleNamespace(x=sx + 1, y=sy + 1))  # hand jitter
        view.on_up(SimpleNamespace(x=sx + 1, y=sy + 1))
        self.assertFalse(self.app.dirty)
        self.assertTrue(self.unchanged())

    def test_portal_height_from_the_side(self):
        from mlo_studio.model import Portal, LIMBO
        r = self.p.rooms[0]
        pt = Portal(r.x1 + 1, r.y1, r.x1 + 2, r.y1, r.z1, r.z1 + 2.0, r.id, LIMBO)
        self.p.portals.append(pt)
        front, side = self.app.front, self.app.side
        self.assertTrue(front._face_on(pt))
        self.assertFalse(side._face_on(pt))
        # Edge-on (side view): only its height.
        sx, sy = self._grab(side, pt, None, 2)
        step = side.scale / 2
        side.on_down(SimpleNamespace(x=sx, y=sy))
        side.on_move(SimpleNamespace(x=sx + 2 * step, y=sy - step))
        side.on_up(SimpleNamespace(x=sx + 2 * step, y=sy - step))
        # Handles snap to the grid like the top view's (this room's floor isn't on it).
        self.assertAlmostEqual(pt.z2, self.app.canvas.snapv(r.z1 + 2.5), places=6)
        self.assertEqual((pt.x1, pt.x2, pt.y1, pt.y2), (r.x1 + 1, r.x1 + 2, r.y1, r.y1))
        # Face-on (front view): its width too.
        sx, sy = self._grab(front, pt, 2, 1)
        step = front.scale / 2
        front.on_down(SimpleNamespace(x=sx, y=sy))
        front.on_move(SimpleNamespace(x=sx + step, y=sy))
        front.on_up(SimpleNamespace(x=sx + step, y=sy))
        self.assertAlmostEqual(max(pt.x1, pt.x2), self.app.canvas.snapv(r.x1 + 2.5), places=6)
        self.assertAlmostEqual(pt.y2, r.y1, places=6)

    def test_top_view_only_layout(self):
        self.app.layout_var.set("1")
        self.app._apply_layout()
        self.app.update()
        self.assertFalse(self.app.front.winfo_ismapped())
        self.assertFalse(self.app.pane3d.winfo_ismapped())
        self.app.layout_var.set("4")
        self.app._apply_layout()
        self.app.update()
        self.assertTrue(self.app.front.winfo_ismapped())
        self.assertTrue(self.app.pane3d.winfo_ismapped())


if __name__ == "__main__":
    unittest.main()
