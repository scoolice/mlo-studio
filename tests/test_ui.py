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
                               side_effect=lambda *a, **k: time.sleep(0.3) or "Sent to CodeWalker."):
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

    def test_portal_width_and_height_fields(self):
        from mlo_studio.model import Portal, LIMBO
        r = self.p.rooms[0]
        pt = Portal(r.x1 + 1, r.y1, r.x1 + 2, r.y1, r.z1, r.z1 + 2.0, r.id, LIMBO)
        self.p.portals.append(pt)
        self.app.select(pt)
        self.app.update()
        props = self.app.props
        props.vars["width"][0].set("1.4")
        props._apply("width", "float")
        props.vars["height"][0].set("2.3")
        props._apply("height", "float")
        self.assertAlmostEqual(pt.x1, r.x1 + 0.8, places=6)  # widened around its middle
        self.assertAlmostEqual(pt.x2, r.x1 + 2.2, places=6)
        self.assertEqual((pt.y1, pt.y2), (r.y1, r.y1))
        self.assertAlmostEqual(pt.z1, r.z1, places=9)        # still on the floor
        self.assertAlmostEqual(pt.z2, r.z1 + 2.3, places=6)
        props.vars["width"][0].set("0")                        # ignored, not a 0 m door
        props._apply("width", "float")
        self.assertAlmostEqual(pt.width, 1.4, places=6)

    def test_draw_opening_and_switch_to_the_portal_on_it(self):
        from mlo_studio.model import Opening, Portal, LIMBO
        c, r = self.app.canvas, self.p.rooms[0]
        c.fit_view()
        self.app.update()
        self.app.tool_var.set("opening")
        self.app._tool_changed()
        a, b = c.w2s(r.x1 + 1, r.y1), c.w2s(r.x1 + 2.5, r.y1)
        c.on_down(SimpleNamespace(x=a[0], y=a[1]))
        c.on_move(SimpleNamespace(x=b[0], y=b[1]))
        c.on_up(SimpleNamespace(x=b[0], y=b[1]))
        o = self.p.openings[-1]
        self.assertIsInstance(self.app.selection, Opening)
        self.assertAlmostEqual(o.width, 1.5, places=6)
        # A portal right on it: clicking the selected one again switches to the other.
        pt = Portal(o.x1, o.y1, o.x2, o.y2, o.z1, o.z2, r.id, LIMBO)
        self.p.portals.append(pt)
        self.app.tool_var.set("select")
        self.app._tool_changed()
        m = c.w2s((o.x1 + o.x2) / 2, o.y1)
        for expect in (pt, o):  # opening selected -> click -> portal -> click -> opening
            click = SimpleNamespace(x=round(m[0]), y=round(m[1]))
            c.on_down(click)
            c.on_up(click)
            self.assertIs(self.app.selection, expect)

    def test_wall_size_fields_and_own_type(self):
        from mlo_studio.model import Entity
        p, props = self.p, self.app.props
        p.walls["shop_wall"] = {"width": 4.0, "height": 3.0, "thickness": 0.2, "door_x": None,
                                "door_width": 1.0, "door_height": 2.1}
        a, b = Entity("shop_wall", 0, 0, 0), Entity("shop_wall", 5, 0, 0)
        p.entities += [a, b]
        self.app.select(a)
        self.app.update()
        self.assertNotIn("wt_door_x", props.vars)  # doors are openings now

        def type_in(attr, text):
            props.vars[attr][0].set(text)
            props._apply(attr, props.vars[attr][1])
            self.app.update()

        type_in("wt_width", "-1")  # refused, nothing changes
        self.assertEqual(p.walls["shop_wall"]["width"], 4.0)
        self.app.split_wall_type(a)  # its own type: changing it leaves the other wall alone
        self.app.update()
        type_in("wt_height", "4")
        self.assertEqual((p.walls[a.archetype]["height"], p.walls["shop_wall"]["height"]), (4.0, 3.0))
        self.assertEqual(b.archetype, "shop_wall")

    def test_portal_and_opening_buttons(self):
        from mlo_studio.model import Opening, Portal
        r = self.p.rooms[0]
        o = Opening(r.x1 + 1, r.y1, r.x1 + 2.2, r.y1, r.z1, r.z1 + 2.4)
        self.p.openings.append(o)
        self.app.add_portal_over(o)
        pt = self.app.selection
        self.assertIsInstance(pt, Portal)
        self.assertEqual((pt.x1, pt.x2, pt.z1, pt.z2), (o.x1, o.x2, o.z1, o.z2))
        o.width = 1.6  # not linked: the portal stays as it was ...
        self.assertAlmostEqual(pt.width, 1.2)
        self.app.fit_portal_to_opening(pt)  # ... until it's fitted again
        self.assertAlmostEqual(pt.width, 1.6)
        self.assertEqual((pt.x1, pt.x2), (o.x1, o.x2))

    def test_locked_room_selects_but_doesnt_move(self):
        c, r = self.app.canvas, self.p.rooms[0]
        c.fit_view()
        self.app.update()
        spot = c.w2s((r.x1 + r.x2) / 2 + 0.37, (r.y1 + r.y2) / 2 + 0.41)  # open floor
        self.app.lock_rooms(True)
        self.assertTrue(all(room.locked for room in self.p.rooms))
        before = (r.x1, r.y1, r.x2, r.y2)
        c.on_down(SimpleNamespace(x=spot[0], y=spot[1]))
        self.assertIs(self.app.selection, r)  # a click still selects it, to unlock it
        c.on_move(SimpleNamespace(x=spot[0] + 60, y=spot[1] + 60))
        c.on_up(SimpleNamespace(x=spot[0] + 60, y=spot[1] + 60))
        self.assertEqual((r.x1, r.y1, r.x2, r.y2), before)  # but a drag doesn't move it
        self.assertEqual(c._room_corner_at(r, *c.w2s(r.x1, r.y1)) is not None, True)
        corner = c.w2s(r.x1, r.y1)  # nor its corner handles
        c.on_down(SimpleNamespace(x=corner[0], y=corner[1]))
        c.on_move(SimpleNamespace(x=corner[0] - 40, y=corner[1] + 40))
        c.on_up(SimpleNamespace(x=corner[0] - 40, y=corner[1] + 40))
        self.assertEqual((r.x1, r.y1, r.x2, r.y2), before)
        self.app.lock_rooms(False)
        self.assertFalse(any(room.locked for room in self.p.rooms))

    def test_undo_a_drag_keeps_the_selection(self):
        c = self.app.canvas
        c.fit_view()
        self.app.update()
        e = next(x for x in self.p.entities if not x.entity_set)
        x0, y0 = e.x, e.y
        sx, sy = c.w2s(e.x, e.y)
        c.on_down(SimpleNamespace(x=sx, y=sy))
        c.on_move(SimpleNamespace(x=sx + 2 * c.scale, y=sy))
        c.on_up(SimpleNamespace(x=sx + 2 * c.scale, y=sy))
        self.assertNotEqual(e.x, x0)
        self.app.undo()
        moved_back = next(x for x in self.app.project.entities if x.id == e.id)
        self.assertEqual((moved_back.x, moved_back.y), (x0, y0))
        self.assertIs(self.app.selection, moved_back)
        # Back exactly to the imported file (undo keeps the original XML too).
        self.assertEqual(xml_canon(ET.fromstring(build_ytyp(self.app.project))), self.source)
        self.app.redo()
        self.assertNotEqual(next(x for x in self.app.project.entities if x.id == e.id).x, x0)

    def test_selection_made_in_the_3d_view(self):
        from mlo_studio import cwview
        e = next(x for x in self.p.entities if not x.entity_set)
        n = cwview.mlo_entities(self.p).index(e)
        self.app._cw_state = "on"  # pretend CodeWalker is in the pane
        with mock.patch.object(cwview, "read_selected", side_effect=[("entity", n), None]), \
             mock.patch.object(cwview, "send", return_value=True) as send:
            self.app._poll_3d_selection()
            self.assertIs(self.app.selection, e)
            send.assert_not_called()  # it came from the 3D view: nothing sent back
            self.app._poll_3d_selection()  # nothing new: stays selected
            self.assertIs(self.app.selection, e)

    def test_wall_types(self):
        from mlo_studio import app as A
        settings = {"width": 4.0, "height": 3.0, "thickness": 0.2, "door_x": 1.5,
                    "door_width": 1.0, "door_height": 2.1}
        with mock.patch.object(A.WallDialog, "ask", return_value=("shop_wall", settings)):
            self.app.edit_wall_type(None)
        self.assertEqual(self.p.walls, {"shop_wall": settings})
        self.assertEqual((self.app.tool_var.get(), self.app.last_archetype), ("entity", "shop_wall"))
        # Place it with a click in the top view.
        c = self.app.canvas
        r = self.p.rooms[0]
        sx, sy = c.w2s(r.x1 + 0.5, r.y1 + 0.5)
        c.on_down(SimpleNamespace(x=sx, y=sy))
        c.on_up(SimpleNamespace(x=sx, y=sy))
        wall = self.p.entities[-1]
        self.assertEqual(wall.archetype, "shop_wall")
        # Clicking the middle of the wall (not its start) selects it, from above and the front.
        self.app.tool_var.set("select")
        self.app._tool_changed()
        self.app.select(None)
        self.assertIs(c.hit(*c.w2s(wall.x + 3.5, wall.y + 0.1)), wall)
        self.app.front.fit_view()
        self.assertIs(self.app.front.hit(*self.app.front.v2s(wall.x + 3.5, wall.z + 2.5)), wall)
        # Renaming the type renames the placed wall; removing it removes it (after asking).
        with mock.patch.object(A.WallDialog, "ask", return_value=("back_wall", settings)):
            self.app.edit_wall_type("shop_wall")
        self.assertEqual((list(self.p.walls), wall.archetype), (["back_wall"], "back_wall"))
        with mock.patch.object(A.messagebox, "askyesno", return_value=True):
            self.app.remove_wall_type("back_wall")
        self.assertEqual(self.p.walls, {})
        self.assertNotIn(wall, self.p.entities)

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

    def choose(self, square, name):
        menu, var = self.app.view_menus[square]
        var.set(name)
        self.app._view_chosen(square)
        self.app.update()

    def test_view_menus_swap_hide_and_remember(self):
        from mlo_studio.app import DEFAULT_SQUARES
        app = self.app
        self.assertEqual(app.squares, DEFAULT_SQUARES)
        self.choose(1, "Top")  # top already in square 0: the two swap
        self.assertEqual(app.squares, ["front", "top", "right"])
        self.assertEqual(app.view_menus[0][1].get(), "Front")
        self.assertEqual(app.canvas.grid_info()["column"], 1)
        self.assertIs(app.elevations[0].view, "front")
        self.choose(1, "Back")  # no top view at all
        self.assertEqual(app.squares, ["front", "back", "right"])
        self.assertFalse(app.canvas.winfo_ismapped())
        self.assertEqual(len(app.shown_elevations()), 3)
        self.assertEqual(app.settings["views"], ["front", "back", "right"])
        self.assertIsNot(app.focus_get(), app.view_menus[1][0])  # the keys go back to the view
        self.app.layout_var.set("1")  # one view: always the top view
        self.app._apply_layout()
        self.app.update()
        self.assertTrue(app.canvas.winfo_ismapped())
        self.assertFalse(app.view_menus[0][0].winfo_ismapped())

    def test_mirrored_views_drag_and_resize_the_right_way(self):
        self.choose(2, "Left side")  # the side view, seen from the west: +Y runs left
        view, r = self.app.side, self.p.rooms[0]
        self.assertEqual(view.view, "left")
        view.fit_view()
        ev = self._at(view, self.p.entities[0])
        view.on_down(ev)
        e = self.app.selection
        y = e.y
        step = view.scale
        view.on_move(SimpleNamespace(x=ev.x + step, y=ev.y))
        view.on_up(SimpleNamespace(x=ev.x + step, y=ev.y))
        self.assertAlmostEqual(e.y, y - 1, places=6)  # right on screen is -Y here
        y1, y2 = r.y1, r.y2
        sx, sy = self._grab(view, r, 2, 1)  # the edge on the screen's right: the low Y one
        view.on_down(SimpleNamespace(x=sx, y=sy))
        view.on_move(SimpleNamespace(x=sx + step, y=sy))
        view.on_up(SimpleNamespace(x=sx + step, y=sy))
        self.assertAlmostEqual(r.y1, y1 - 1, places=6)
        self.assertEqual(r.y2, y2)

    def test_room_texture(self):
        from mlo_studio import app as A
        from mlo_studio.model import Project, Room
        p = Project(name="tex_test")
        r = Room("shop", 0, 0, 6, 5, make_walls=True)
        p.rooms.append(r)
        self.app._set_project(p)
        self.app.select(r)
        self.app.update()
        props = self.app.props
        self.assertEqual(props.vars["floor_tex"][0].get(), "MLO Studio plaster")
        tiles = {"txd": "v_int_24", "name": "v_24_floor", "size": 2.0}
        with mock.patch.object(A.texpicker, "choose", return_value=(tiles,)):
            props._choose_texture("floor_tex")
        self.assertEqual(r.floor_tex, tiles)
        self.assertEqual(props.vars["floor_tex"][0].get(), "v_24_floor (v_int_24), every 2 m")
        with mock.patch.object(A.texpicker, "choose", return_value=None):  # cancelled
            props._choose_texture("floor_tex")
        self.assertEqual(r.floor_tex, tiles)
        self.app.undo()
        self.assertIsNone(self.app.project.rooms[0].floor_tex)

    def test_texture_area(self):
        from mlo_studio import app as A
        from mlo_studio.model import Project, Room, TextureArea
        p = Project(name="area_test")
        r = Room("shop", 0, 0, 6, 5, 0, 3, make_walls=True)
        p.rooms.append(r)
        self.app._set_project(p)
        c = self.app.canvas
        c.fit_view()
        self.app.update()
        # Draw one over the whole room with the T tool: as high as the room.
        self.app.tool_var.set("area")
        self.app._tool_changed()
        c.on_down(SimpleNamespace(x=c.w2s(0, 0)[0], y=c.w2s(0, 0)[1]))
        c.on_move(SimpleNamespace(x=c.w2s(6, 5)[0], y=c.w2s(6, 5)[1]))
        c.on_up(SimpleNamespace(x=c.w2s(6, 5)[0], y=c.w2s(6, 5)[1]))
        self.assertEqual(len(self.p_areas()), 1)
        a = self.p_areas()[0]
        self.assertIsInstance(a, TextureArea)
        self.assertEqual((a.x1, a.y1, a.x2, a.y2, a.z1, a.z2, a.targets), (0, 0, 6, 5, 0, 3, ["walls"]))
        self.assertIs(self.app.selection, a)
        # Its panel: what it paints (any of them), its texture, its height.
        props = self.app.props
        boxes, _, extra = props.vars["targets"]
        self.assertTrue(boxes["walls"].get())
        boxes["ceiling"].set(True)
        props._apply("targets", "checks", extra)
        self.assertEqual(a.targets, ["walls", "ceiling"])
        boxes["walls"].set(False)
        boxes["ceiling"].set(False)
        props._apply("targets", "checks", extra)  # nothing ticked: not allowed
        self.assertEqual(a.targets, ["walls", "ceiling"])
        self.assertTrue(boxes["walls"].get())
        boxes["walls"].set(False)
        boxes["floor"].set(True)
        props._apply("targets", "checks", extra)
        self.assertEqual(a.targets, ["floor", "ceiling"])
        boxes["ceiling"].set(False)
        props._apply("targets", "checks", extra)
        self.assertEqual(a.targets, ["floor"])
        props.vars["z2"][0].set("1.2")
        props._apply("z2", "float")
        self.assertEqual(a.z2, 1.2)
        tiles = {"txd": "v_int_24", "name": "tiles", "size": 1.0}
        with mock.patch.object(A.texpicker, "choose", return_value=(tiles,)):
            props._choose_texture("tex")
        self.assertEqual(a.tex, tiles)
        # Selected by its edge; inside it, the room is still what a click picks.
        self.app.tool_var.set("select")
        self.app._tool_changed()
        self.app.select(None)
        self.assertIs(c.hit(*c.w2s(3, 0)), a)
        self.assertIs(c.hit(*c.w2s(3, 2.5)), r)
        # Its top dragged down in the front view.
        self.app.select(a)
        f = self.app.front
        f.fit_view()
        self.app.update()
        top = [h for h in f._handles(a) if h[3] == 2][0]
        f.on_down(SimpleNamespace(x=top[0], y=top[1]))
        to = f.v2s(f.h(0, 0), 1.0)
        f.on_move(SimpleNamespace(x=top[0], y=to[1]))
        f.on_up(SimpleNamespace(x=top[0], y=to[1]))
        self.assertAlmostEqual(a.z2, 1.0)
        # Deleted, then back with undo.
        self.app.delete_selected()
        self.assertEqual(self.p_areas(), [])
        self.app.undo()
        self.assertEqual(len(self.p_areas()), 1)
        self.assertEqual(self.p_areas()[0].tex, tiles)

    def p_areas(self):
        return self.app.project.texture_areas

    def test_building_move(self):
        from mlo_studio.model import BuildingMove, Project, Room
        p = Project(name="move_test")
        r = Room("shop", 0, 0, 6, 5, 0, 3, make_walls=True)
        p.rooms.append(r)
        self.app._set_project(p)
        c = self.app.canvas
        c.fit_view()
        self.app.update()
        # Drawn with the M key's tool: as high as the room, moving nothing yet.
        self.app._on_key(SimpleNamespace(keysym="m", widget=self.app, state=0))
        self.assertEqual(self.app.tool_var.get(), "move")
        c.on_down(SimpleNamespace(x=c.w2s(1, -0.5)[0], y=c.w2s(1, -0.5)[1]))
        c.on_move(SimpleNamespace(x=c.w2s(2, 0.5)[0], y=c.w2s(2, 0.5)[1]))
        c.on_up(SimpleNamespace(x=c.w2s(2, 0.5)[0], y=c.w2s(2, 0.5)[1]))
        m, = self.app.project.building_moves
        self.assertIsInstance(m, BuildingMove)
        self.assertEqual((m.x1, m.y1, m.x2, m.y2, m.dz), (1, -0.5, 2, 0.5, 0))
        self.assertIs(self.app.selection, m)
        props = self.app.props
        props.vars["dz"][0].set("0.13")
        props._apply("dz", "float")
        self.assertEqual(m.dz, 0.13)
        props.vars["z1"][0].set("2.5")
        props._apply("z1", "float")
        self.assertEqual(m.z1, 2.5)
        # Selected by its edge; listed; deleted and back with undo.
        self.app.select(None)
        self.assertIs(c.hit(*c.w2s(1.5, -0.5)), m)
        self.assertIn("up 0.13 m", [self.app.outline.item(i, "text")
                                    for i in self.app._outline_objs])
        self.app.select(m)
        self.app.delete_selected()
        self.assertEqual(self.app.project.building_moves, [])
        self.app.undo()
        self.assertEqual(self.app.project.building_moves[0].dz, 0.13)


@unittest.skipUnless(HAVE_TK, "no display")
class TexturePickerUi(unittest.TestCase):
    """The picker, from previews the add-on made earlier (no CodeWalker)."""

    def setUp(self):
        from mlo_studio import cwview
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = tmp.name
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        with open(cwview.ytds_file(self.cache), "w", encoding="utf-8") as fh:
            fh.write("v_int_24\tx64i.rpf\\levels\\gta5\\interiors\\v_int_24.ytd\n"
                     "vehshare\tx64e.rpf\\levels\\gta5\\vehicles.rpf\\vehshare.ytd\n")
        folder = cwview.previews_folder("v_int_24", self.cache)
        os.makedirs(folder)
        tk.PhotoImage(master=self.root, width=8, height=8).write(os.path.join(folder, "0.png"), format="png")
        with open(os.path.join(folder, "index.txt"), "w", encoding="utf-8") as fh:
            fh.write("v_24_floor\t512\t512\t0.png\nv_24_wall\t256\t256\t\n")
        self.send = mock.patch("mlo_studio.cwview.send", return_value=False)
        self.send.start()
        self.addCleanup(self.send.stop)

    def picker(self, current=None):
        from mlo_studio import texpicker
        d = texpicker.TexturePicker(self.root, current, cache=self.cache)
        self.root.update()
        return d

    def test_choose(self):
        d = self.picker()
        self.assertEqual(d.shown_ytds, ["v_int_24"])  # interiors only
        d.interiors.set(False)
        d.search.set("veh")
        self.assertEqual(d.shown_ytds, ["vehshare"])
        d.search.set("")
        d._open("v_int_24")
        self.assertEqual([t[0] for t in d.textures], ["v_24_floor", "v_24_wall"])
        self.assertEqual(len(d.images), 1)  # one has no preview
        d._choose("v_24_wall")
        d.size.set("0,5")
        d._ok()
        self.assertEqual(d.result, ({"txd": "v_int_24", "name": "v_24_wall", "size": 0.5,
                                     "ytd": "x64i.rpf\\levels\\gta5\\interiors\\v_int_24.ytd"},))

    def test_opens_on_the_current_choice(self):
        d = self.picker({"txd": "v_int_24", "name": "v_24_floor", "size": 3.0})
        self.assertEqual((d.txd, d.chosen, d.size.get()), ("v_int_24", ("v_int_24", "v_24_floor"), "3"))
        d._plaster()
        self.assertEqual(d.result, ({"size": 3.0},))

    def test_without_the_3d_view(self):
        d = self.picker()
        d._open("vehshare")  # no previews yet, and nothing to ask
        self.assertIn("open it", d.status.cget("text"))
        d.destroy()


@unittest.skipUnless(HAVE_TK, "no display")
class ShapedRoomInUi(unittest.TestCase):
    def setUp(self):
        from mlo_studio import app as A
        from mlo_studio.model import Project, Room
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"APPDATA": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        for name in ("_first_run", "_auto_start_3d"):
            m = mock.patch.object(A.App, name, lambda self: None)
            m.start()
            self.addCleanup(m.stop)
        self.app = A.App()
        self.addCleanup(self.app.destroy)
        p = Project(name="shop", resource_name="shop")
        p.rooms.append(Room("main", 0, 0, 6, 4, 0, 3, make_walls=True))
        self.app._set_project(p)
        self.app.update()
        self.c = self.app.canvas
        self.c.fit_view()
        self.room = self.app.project.rooms[0]
        self.app.select(self.room)
        self.app.shape_room(self.room)
        self.app.update()

    def drag(self, start, end):
        a, b = self.c.w2s(*start), self.c.w2s(*end)
        self.c.on_down(SimpleNamespace(x=a[0], y=a[1]))
        self.c.on_move(SimpleNamespace(x=b[0], y=b[1]))
        self.c.on_up(SimpleNamespace(x=b[0], y=b[1]))

    def corners(self):
        return [tuple(round(v, 3) for v in c) for c in self.app.project.rooms[0].corners()]

    def test_cut_a_corner_then_undo(self):
        self.assertEqual(self.corners(), [(0, 0), (6, 0), (6, 4), (0, 4)])
        self.drag((6, 2), (6, 2.5))       # the dot in the middle of the east side: a new corner
        self.drag((6, 4), (4, 4))         # the north-east corner moves west: a cut corner
        self.assertEqual(self.corners(), [(0, 0), (6, 0), (6, 2.5), (4, 4), (0, 4)])
        self.assertFalse(self.room.contains_xy(5.5, 3.8))
        self.app.undo()
        self.assertEqual(self.corners(), [(0, 0), (6, 0), (6, 2.5), (6, 4), (0, 4)])

    def test_crossing_shape_is_put_back(self):
        self.drag((6, 4), (3, -2))  # past the south side: the sides would cross
        self.assertEqual(self.corners(), [(0, 0), (6, 0), (6, 4), (0, 4)])
        self.assertIn("cross", self.app.status["text"])

    def test_double_click_removes_a_corner(self):
        x, y = self.c.w2s(6, 4)
        self.c.on_double(SimpleNamespace(x=x, y=y))
        self.assertEqual(self.corners(), [(0, 0), (6, 0), (0, 4)])
        x, y = self.c.w2s(6, 0)
        self.c.on_double(SimpleNamespace(x=x, y=y))  # 3 must stay
        self.assertEqual(len(self.corners()), 3)

    def test_plain_box_again(self):
        self.drag((6, 4), (4, 4))
        self.app.unshape_room(self.app.project.rooms[0])
        self.assertIsNone(self.app.project.rooms[0].outline)
        self.assertEqual(self.app.project.rooms[0].bounds(), ((0, 0, 0), (6, 4, 3)))


@unittest.skipUnless(HAVE_TK, "no display")
class KeysBackFromThe3DView(unittest.TestCase):
    """After a click in CodeWalker's pane (another program) the keyboard is
    CodeWalker's; coming back to MLO Studio must take it back."""

    class FakeTk:
        def __init__(self, focus):
            self.focus, self.calls = focus, []

        def call(self, *args):
            self.calls.append(args)
            if args == ("focus",):
                return self.focus
            if args[:2] == ("winfo", "id"):
                return "0x1234"
            if args[:2] == ("winfo", "toplevel"):
                return "."
            if args[:2] == ("focus", "-lastfor"):
                return ".props.box"
            return ""

        getint = staticmethod(lambda v: int(v, 0))

    def run_take(self, focus="", in_front=True, pointer_ours=True, hovering=False):
        from mlo_studio import app as A
        fake = SimpleNamespace(tk=self.FakeTk(focus))
        with mock.patch.object(A.cwview, "window_in_front", return_value=in_front), \
                mock.patch.object(A.cwview, "pointer_over_own_window", return_value=pointer_ours):
            A.App._take_keys_back(fake, SimpleNamespace(widget=".props.button"), hovering=hovering)
        return ("focus", "-force", ".props.box") in fake.tk.calls

    def test_click_takes_the_keys_back(self):
        self.assertTrue(self.run_take())

    def test_hover_over_mlo_studio_takes_them_back(self):
        self.assertTrue(self.run_take(hovering=True))

    def test_left_alone_when_mlo_studio_has_them(self):
        self.assertFalse(self.run_take(focus=".canvas"))

    def test_never_pulls_mlo_studio_in_front_of_another_program(self):
        self.assertFalse(self.run_take(in_front=False, hovering=True))

    def test_hover_not_really_over_mlo_studio(self):
        self.assertFalse(self.run_take(pointer_ours=False, hovering=True))


if __name__ == "__main__":
    unittest.main()
