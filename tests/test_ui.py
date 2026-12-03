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
