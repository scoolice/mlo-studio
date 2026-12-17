"""Front and side views: the interior seen from the side, with height (Z) up.

Like the top view they work in the interior's local metres. The front view
looks along +Y (X to the right), the side view looks along -X (Y to the
right). Click to select, drag to move (sideways and up/down), wheel to zoom,
right or middle drag to pan. A selected room or portal shows handles: drag
one to resize it sideways and in height.
"""
from __future__ import annotations

import math
import tkinter as tk

from . import buildings, walls
from .canvas import (AXIS, BG, BUILDING, GRID_MAJOR, GRID_MINOR, OPENING, PORTAL_EXT, PORTAL_INT,
                     ROOM_COLORS, SEL, WALL_EDGE, WALL_FILL, _blend, _in_hull, box_areas)
from .model import BoxArea, Entity, Opening, Portal, Room

# Seen from: its sideways axis, which way that axis runs across the screen
# (-1: mirrored, as seen from the other side), and the axes' label.
VIEWS = {
    "front": ("x", 1, "X →   Z ↑"),     # from the south, looking north
    "back": ("x", -1, "← X   Z ↑"),     # from the north, looking south
    "right": ("y", 1, "Y →   Z ↑"),     # from the east, looking west
    "left": ("y", -1, "← Y   Z ↑"),     # from the west, looking east
}


class ElevationCanvas(tk.Canvas):
    DRAG_START = 4  # pixels the mouse must move before a drag changes anything
    HANDLE = 7      # px, as the top view's

    def __init__(self, master, app, view: str):
        super().__init__(master, bg=BG, highlightthickness=0, cursor="arrow")
        self.app = app
        self.set_view(view)
        self.label_top = 10  # px: where the axes' label goes (below a view menu)
        self.scale = 28.0
        self.ox = 200.0
        self.oy = 200.0
        self._drag = None
        self._pan = None
        self._fitted = False
        self.bind("<ButtonPress-1>", self.on_down)
        self.bind("<B1-Motion>", self.on_move)
        self.bind("<ButtonRelease-1>", self.on_up)
        self.bind("<Motion>", self.on_hover)
        for n in ("2", "3"):
            self.bind(f"<ButtonPress-{n}>", self._pan_start)
            self.bind(f"<B{n}-Motion>", self._pan_move)
        self.bind("<MouseWheel>", self.on_wheel)
        self.bind("<Configure>", self._on_configure)

    def set_view(self, view: str):
        """Which side it looks from: a key of VIEWS."""
        self.view = view
        self.axis, self.sign, self.label = VIEWS[view]
        self._fitted = False

    @property
    def project(self):
        return self.app.project

    # ---------------------------------------------------------- transforms
    def h(self, x, y):
        """local (x, y) -> this view's sideways coordinate."""
        return self.sign * (x if self.axis == "x" else y)

    def v2s(self, h, z):
        return self.ox + h * self.scale, self.oy - z * self.scale

    def s2v(self, sx, sy):
        return (sx - self.ox) / self.scale, (self.oy - sy) / self.scale

    def _span(self, obj):
        """(h1, h2, z1, z2) of a room or portal in this view."""
        a, b = self.h(obj.x1, obj.y1), self.h(obj.x2, obj.y2)
        return min(a, b), max(a, b), min(obj.z1, obj.z2), max(obj.z1, obj.z2)

    def _rooms(self):
        return self.app.canvas.visible_rooms()

    def _entities(self):
        p, level = self.project, self.app.canvas.level
        if level is None:
            return list(p.entities)
        out = []
        for e in p.entities:
            r = p.room_by_id(p.entity_room_id(e))
            if r is None or r.floor_id == level:
                out.append(e)
        return out

    def _portals(self):
        vis = set(r.id for r in self._rooms())
        if self.app.canvas.level is None:
            return list(self.project.portals)
        return [pt for pt in self.project.portals if pt.room_from in vis or pt.room_to in vis]

    # ---------------------------------------------------------- view
    def _on_configure(self, _ev):
        if not self._fitted and self.winfo_width() > 50:
            self.fit_view()
        else:
            self.redraw()

    def fit_view(self):
        w, h = max(self.winfo_width(), 100), max(self.winfo_height(), 100)
        spans = [self._span(r) for r in self.project.rooms]
        spans += [(self.h(e.x, e.y),) * 2 + (e.z, e.z) for e in self.project.entities]
        if spans:
            h1, h2 = min(s[0] for s in spans), max(s[1] for s in spans)
            z1, z2 = min(s[2] for s in spans), max(s[3] for s in spans)
        else:
            h1, h2, z1, z2 = -10, 10, 0, 4
        self.scale = max(3.0, min(120.0, 0.8 * min(w / max(h2 - h1, 1), h / max(z2 - z1, 1))))
        self.ox = w / 2 - (h1 + h2) / 2 * self.scale
        self.oy = h / 2 + (z1 + z2) / 2 * self.scale
        self._fitted = True
        self.redraw()

    # ---------------------------------------------------------- drawing
    def redraw(self):
        self.delete("all")
        self._draw_grid()
        p = self.project
        sel = self.app.selection
        rooms = self._rooms()
        colour = {r.id: ROOM_COLORS[i % len(ROOM_COLORS)] for i, r in enumerate(p.rooms)}

        for bld in p.buildings:  # the game's, behind everything: each model's box
            for m in bld.models[:1]:
                pts = buildings.model_local_corners(p, m)
                hs = [self.h(x, y) for x, y, _ in pts]
                zs = [z for _, _, z in pts]
                a, b = self.v2s(min(hs), max(zs)), self.v2s(max(hs), min(zs))
                self.create_rectangle(*a, *b, outline=SEL if bld is sel else BUILDING, dash=(4, 4))
                self.create_text(a[0] + 4, a[1] - 3, text=bld.name, anchor="sw",
                                 fill=SEL if bld is sel else BUILDING, font=("Segoe UI", 8))
            self._draw_building_edges(bld)

        # Rooms overlap a lot from the side: all fills first, then outlines.
        boxes = []
        for r in rooms:
            h1, h2, z1, z2 = self._span(r)
            boxes.append((r, self.v2s(h1, z2), self.v2s(h2, z1)))
        for r, a, b in boxes:
            self.create_rectangle(*a, *b, fill=_blend(colour[r.id], BG, 0.10), outline="")
        for r, a, b in boxes:
            self.create_rectangle(*a, *b, fill="", outline=SEL if r is sel else colour[r.id],
                                  width=3 if r is sel else 1)
            if self.scale >= 14:
                self.create_text(a[0] + 4, a[1] + 3, text=r.name, anchor="nw",
                                 fill="white" if r is sel else "#c8ccd4", font=("Segoe UI", 8))

        # Walls MLO Studio makes, before the portals so they don't hide them.
        for corners, z1, z2, _ in walls.room_wall_parts(p):  # the walls rooms make
            hs = [self.h(x, y) for x, y in corners]
            self.create_rectangle(*self.v2s(min(hs), z2), *self.v2s(max(hs), z1),
                                  fill=_blend(WALL_FILL, BG, 0.5), outline="")
        for e in self._entities():  # wall types, seen from this side
            for shape in self._wall_shapes(e):
                self.create_polygon(*[v for h, z in shape for v in self.v2s(h, z)], fill=WALL_FILL,
                                    outline=SEL if e is sel else WALL_EDGE)

        for ar, label, col in box_areas(p):  # texture areas, move boxes
            h1, h2, z1, z2 = self._span(ar)
            a, b = self.v2s(h1, z2), self.v2s(h2, z1)
            col = SEL if ar is sel else col
            self.create_rectangle(*a, *b, outline=col, width=2 if ar is sel else 1, dash=(3, 3))
            if self.scale >= 14:
                self.create_text(a[0] + 4, b[1] - 3, text=label.split()[0], anchor="sw", fill=col,
                                 font=("Segoe UI", 8, "bold"))

        for o in self.project.openings:  # holes in the walls (doorways, windows)
            h1, h2, z1, z2 = self._span(o)
            a, b = self.v2s(h1, z2), self.v2s(h2, z1)
            col = SEL if o is sel else OPENING
            if b[0] - a[0] < 3:  # seen edge-on
                mx = (a[0] + b[0]) / 2
                self.create_line(mx, a[1], mx, b[1], fill=col, width=3, dash=(6, 3))
            else:
                self.create_rectangle(*a, *b, outline=col, width=2, dash=(2, 3))

        for pt in self._portals():
            h1, h2, z1, z2 = self._span(pt)
            a, b = self.v2s(h1, z2), self.v2s(h2, z1)
            col = SEL if pt is sel else (PORTAL_EXT if pt.touches_exterior() else PORTAL_INT)
            if b[0] - a[0] < 3:  # seen edge-on
                mx = (a[0] + b[0]) / 2
                self.create_line(mx, a[1], mx, b[1], fill=col, width=4, capstyle="round")
            else:
                self.create_rectangle(*a, *b, outline=col, width=2, dash=(5, 3))

        for sx, sy, _, _ in self._handles(sel):
            r = self.HANDLE / 2
            self.create_rectangle(sx - r, sy - r, sx + r, sy + r, fill=SEL, outline="")

        for e in self._entities():
            sx, sy = self.v2s(self.h(e.x, e.y), e.z)
            col = "#7bed9f" if e.entity_set else "#dfe4ea"
            rad = 5
            self.create_oval(sx - rad, sy - rad, sx + rad, sy + rad, fill=col,
                             outline=SEL if e is sel else "#2f3542", width=3 if e is sel else 1)
            if e is sel:  # from the side, props line up: names of all would be a blur
                self.create_text(sx + 8, sy - 8, text=e.archetype, anchor="sw",
                                 fill=SEL, font=("Segoe UI", 9, "bold"))

    def _draw_grid(self):
        w, ht = self.winfo_width(), self.winfo_height()
        h0, z1 = self.s2v(0, ht)
        h1, z0 = self.s2v(w, 0)
        h0, h1 = min(h0, h1), max(h0, h1)
        z0, z1 = min(z0, z1), max(z0, z1)
        step = 1 if self.scale >= 10 else 5
        while (h1 - h0) / step + (z1 - z0) / step > 600:
            step *= 5
        for g in range(math.floor(h0 / step) * step, math.ceil(h1) + 1, step):
            col = AXIS if g == 0 else (GRID_MAJOR if g % 5 == 0 else GRID_MINOR)
            self.create_line(*self.v2s(g, z0), *self.v2s(g, z1), fill=col)
        for g in range(math.floor(z0 / step) * step, math.ceil(z1) + 1, step):
            col = AXIS if g == 0 else (GRID_MAJOR if g % 5 == 0 else GRID_MINOR)
            self.create_line(*self.v2s(h0, g), *self.v2s(h1, g), fill=col)
        self.create_text(w - 10, self.label_top, text=self.label, anchor="ne", fill="#8b929e",
                         font=("Segoe UI", 10, "bold"))

    def _wall_shapes(self, e):
        """A placed wall's solid parts as seen in this view: each the outline
        [(h, z)...] (counter-clockwise) of its box, which is a rectangle
        unless the wall is turned over. [] for an ordinary prop."""
        wall = walls.wall_of(self.project, e)
        if wall is None:
            return []
        return [walls.convex_hull([(self.h(x, y), z) for x, y, z in box])
                for *_, box in walls.footprints(self.project, e, wall)]

    # ---------------------------------------------------------- resize handles
    def _face_on(self, pt) -> bool:
        """True if this view sees the portal's face: it runs along the view's
        sideways axis, so its width can be dragged here too."""
        along = abs(pt.x2 - pt.x1) if self.axis == "x" else abs(pt.y2 - pt.y1)
        across = abs(pt.y2 - pt.y1) if self.axis == "x" else abs(pt.x2 - pt.x1)
        return along > 1e-6 and across < 1e-6

    def _handles(self, obj):
        """The selected room's or portal's handles: (sx, sy, side, end), where
        side is which sideways edge it moves (1 low, 2 high, None) and end
        which height (1 bottom, 2 top). None for something locked."""
        if getattr(obj, "locked", False):
            return []
        if (isinstance(obj, Room) and obj in self._rooms()
                or isinstance(obj, BoxArea) and any(obj is a for a, _, _ in box_areas(self.project))):
            h1, h2, z1, z2 = self._span(obj)
            corners = [(h1, z1, 1, 1), (h2, z1, 2, 1), (h2, z2, 2, 2), (h1, z2, 1, 2)]
        elif (isinstance(obj, Portal) and obj in self._portals()
              or isinstance(obj, Opening) and obj in self.project.openings):
            h1, h2, z1, z2 = self._span(obj)
            if self._face_on(obj):
                corners = [(h1, z1, 1, 1), (h2, z1, 2, 1), (h2, z2, 2, 2), (h1, z2, 1, 2)]
            else:  # edge-on: only its height
                corners = [((h1 + h2) / 2, z1, None, 1), ((h1 + h2) / 2, z2, None, 2)]
        else:
            return []
        return [(*self.v2s(h, z), side, end) for h, z, side, end in corners]

    def _handle_at(self, sx, sy):
        for hx, hy, side, end in self._handles(self.app.selection):
            if abs(hx - sx) <= self.HANDLE and abs(hy - sy) <= self.HANDLE:
                return side, end
        return None

    def _resize(self, obj, side, end, hv, zv):
        if end == 1:
            obj.z1 = zv
        else:
            obj.z2 = zv
        if side is None:
            return
        a = "x" if self.axis == "x" else "y"
        value = self.sign * hv  # back to the local coordinate
        if isinstance(obj, (Room, BoxArea)):  # normalized when the drag started: 1 is the low edge
            # Seen mirrored, the edge on the screen's left is the high one.
            setattr(obj, f"{a}{side if self.sign > 0 else 3 - side}", value)
        else:  # the portal's end on that side of the screen
            h1, h2 = self.sign * getattr(obj, f"{a}1"), self.sign * getattr(obj, f"{a}2")
            low = 1 if h1 <= h2 else 2
            setattr(obj, f"{a}{low if side == 1 else 3 - low}", value)

    def _slice(self):
        """The depth (along the view) the selection covers, a little wider:
        the building's edges there are drawn bright, the rest faint, as the
        building's front and back overlap from the side. None: all alike."""
        obj = self.app.selection
        d = "y" if self.axis == "x" else "x"
        if isinstance(obj, BoxArea):
            lo, hi = sorted((getattr(obj, d + "1"), getattr(obj, d + "2")))
            return lo - 0.3, hi + 0.3
        if isinstance(obj, Opening):
            lo, hi = sorted((getattr(obj, d + "1"), getattr(obj, d + "2")))
            return lo - obj.depth / 2 - 0.3, hi + obj.depth / 2 + 0.3
        return None

    def _draw_building_edges(self, bld):
        """The game's building as its edges (buildings.model_edges): what's
        in the selection's depth bright, the rest faint."""
        edges = buildings.model_edges(self.project, bld)
        if not edges:
            return
        cut = self._slice()
        faint = _blend(BUILDING, BG, 0.22 if cut else 0.55)
        bright = []
        for a, b in edges:
            if cut:
                da, db = (a[1], b[1]) if self.axis == "x" else (a[0], b[0])
                if cut[0] <= min(da, db) and max(da, db) <= cut[1]:
                    bright.append((a, b))
                    continue
            p1, p2 = self.v2s(self.h(a[0], a[1]), a[2]), self.v2s(self.h(b[0], b[1]), b[2])
            if abs(p1[0] - p2[0]) + abs(p1[1] - p2[1]) >= 1:
                self.create_line(*p1, *p2, fill=faint)
        for a, b in bright:  # on top
            p1, p2 = self.v2s(self.h(a[0], a[1]), a[2]), self.v2s(self.h(b[0], b[1]), b[2])
            if abs(p1[0] - p2[0]) + abs(p1[1] - p2[1]) >= 1:
                self.create_line(*p1, *p2, fill=BUILDING)

    # ---------------------------------------------------------- hit testing
    def hit(self, sx, sy):
        hv, zv = self.s2v(sx, sy)
        tol = 7 / self.scale
        for e in reversed(self._entities()):
            if math.hypot(self.h(e.x, e.y) - hv, e.z - zv) <= tol:
                return e
        for e in reversed(self._entities()):
            if any(_in_hull(hv, zv, shape) for shape in self._wall_shapes(e)):
                return e
        here = []
        for pt in self._portals() + self.project.openings:
            h1, h2, z1, z2 = self._span(pt)
            if h1 - tol <= hv <= h2 + tol and z1 - tol <= zv <= z2 + tol:
                here.append(pt)
        if here:  # a portal often covers an opening: keep the selected one (to drag it)
            return self.app.selection if self.app.selection in here else here[0]
        for ar, _, _ in reversed(box_areas(self.project)):  # by their edges, as in the top view
            h1, h2, z1, z2 = self._span(ar)
            near_side = (abs(hv - h1) <= tol or abs(hv - h2) <= tol) and z1 - tol <= zv <= z2 + tol
            near_end = (abs(zv - z1) <= tol or abs(zv - z2) <= tol) and h1 - tol <= hv <= h2 + tol
            if near_side or near_end:
                return ar
        hits = []
        for r in self._rooms():
            h1, h2, z1, z2 = self._span(r)
            if h1 <= hv <= h2 and z1 <= zv <= z2:
                hits.append(((h2 - h1) * (z2 - z1), r))
        return min(hits, key=lambda t: t[0])[1] if hits else None

    # ---------------------------------------------------------- mouse
    def on_down(self, ev):
        self.focus_force()  # take the keys back from CodeWalker's pane
        self._press = (ev.x, ev.y)
        handle = self._handle_at(ev.x, ev.y)
        if handle:
            obj = self.app.selection
            if isinstance(obj, (Room, BoxArea)):
                obj.normalize()
            self._drag = {"obj": obj, "handle": handle, "orig": _state(obj), "moved": False}
            return
        obj = self.hit(ev.x, ev.y)
        self.app.select(obj)
        if obj is not None and obj.locked:  # selected, to see or unlock it, but not moved
            self.app.set_status("It's locked: untick Locked in its properties to move it.")
        elif obj is not None:
            self._drag = {"obj": obj, "start": self.s2v(ev.x, ev.y), "orig": _state(obj),
                          "moved": False}

    def on_move(self, ev):
        d = self._drag
        if not d:
            return
        if not d.get("active"):
            # A click with a little hand jitter must not move anything.
            if math.hypot(ev.x - self._press[0], ev.y - self._press[1]) < self.DRAG_START:
                return
            d["active"] = True
        snap = self.app.canvas.snapv
        hv, zv = self.s2v(ev.x, ev.y)
        obj, o = d["obj"], d["orig"]
        if "handle" in d:
            self._resize(obj, *d["handle"], snap(hv), snap(zv))
            d["moved"] = d["moved"] or _state(obj) != o
            self.app.redraw_views()
            self.app.props.refresh_values()
            return
        dh, dz = snap(hv - d["start"][0]), snap(zv - d["start"][1])
        dx, dy = (self.sign * dh, 0.0) if self.axis == "x" else (0.0, self.sign * dh)
        if isinstance(obj, Entity):
            obj.x, obj.y, obj.z = o[0] + dx, o[1] + dy, o[2] + dz
        else:
            obj.x1, obj.y1, obj.x2, obj.y2 = o[0] + dx, o[1] + dy, o[2] + dx, o[3] + dy
            obj.z1, obj.z2 = o[4] + dz, o[5] + dz
        d["moved"] = d["moved"] or dh != 0 or dz != 0
        self.app.redraw_views()
        self.app.props.refresh_values()

    def on_up(self, _ev):
        d, self._drag = self._drag, None
        if not d or not d["moved"]:
            return
        obj = d["obj"]
        if isinstance(obj, (Room, BoxArea)):
            obj.normalize()  # dragged past the opposite edge: still a proper box
        if isinstance(obj, (Portal, Opening)) and obj.z1 > obj.z2:
            obj.z1, obj.z2 = obj.z2, obj.z1
        if isinstance(obj, Portal):
            self.project.portal_moved(obj)
        self.app.changed()

    def on_hover(self, ev):
        hv, zv = self.s2v(ev.x, ev.y)
        self.app.set_status(f"local {self.axis} {self.sign * hv:7.2f}  z {zv:7.2f}")
        self.config(cursor="sizing" if self._handle_at(ev.x, ev.y) else "arrow")

    def on_wheel(self, ev):
        factor = 1.15 if ev.delta > 0 else 1 / 1.15
        new = max(3.0, min(200.0, self.scale * factor))
        f = new / self.scale
        self.ox = ev.x - (ev.x - self.ox) * f
        self.oy = ev.y - (ev.y - self.oy) * f
        self.scale = new
        self.redraw()

    def _pan_start(self, ev):
        self._pan = (ev.x, ev.y, self.ox, self.oy)

    def _pan_move(self, ev):
        if self._pan:
            x, y, ox, oy = self._pan
            self.ox, self.oy = ox + ev.x - x, oy + ev.y - y
            self.redraw()


def _state(obj):
    if isinstance(obj, Entity):
        return (obj.x, obj.y, obj.z)
    return (obj.x1, obj.y1, obj.x2, obj.y2, obj.z1, obj.z2)
