"""Front and side views: the interior seen from the side, with height (Z) up.

Like the top view they work in the interior's local metres. The front view
looks along +Y (X to the right), the side view looks along -X (Y to the
right). Click to select, drag to move (sideways and up/down), wheel to zoom,
right or middle drag to pan.
"""
from __future__ import annotations

import math
import tkinter as tk

from .canvas import (AXIS, BG, GRID_MAJOR, GRID_MINOR, PORTAL_EXT, PORTAL_INT, ROOM_COLORS,
                     SEL, _blend)
from .model import Entity, Portal

VIEWS = {
    "front": ("x", "Front  (X →  Z ↑)"),
    "side": ("y", "Side  (Y →  Z ↑)"),
}


class ElevationCanvas(tk.Canvas):
    DRAG_START = 4  # pixels the mouse must move before a drag changes anything

    def __init__(self, master, app, view: str):
        super().__init__(master, bg=BG, highlightthickness=0, cursor="arrow")
        self.app = app
        self.axis, self.label = VIEWS[view]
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

    @property
    def project(self):
        return self.app.project

    # ---------------------------------------------------------- transforms
    def h(self, x, y):
        """local (x, y) -> this view's sideways coordinate."""
        return x if self.axis == "x" else y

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

        for pt in self._portals():
            h1, h2, z1, z2 = self._span(pt)
            a, b = self.v2s(h1, z2), self.v2s(h2, z1)
            col = SEL if pt is sel else (PORTAL_EXT if pt.touches_exterior() else PORTAL_INT)
            if b[0] - a[0] < 3:  # seen edge-on
                mx = (a[0] + b[0]) / 2
                self.create_line(mx, a[1], mx, b[1], fill=col, width=4, capstyle="round")
            else:
                self.create_rectangle(*a, *b, outline=col, width=2, dash=(5, 3))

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
        self.create_text(w - 10, 10, text=self.label, anchor="ne", fill="#8b929e",
                         font=("Segoe UI", 10, "bold"))

    # ---------------------------------------------------------- hit testing
    def hit(self, sx, sy):
        hv, zv = self.s2v(sx, sy)
        tol = 7 / self.scale
        for e in reversed(self._entities()):
            if math.hypot(self.h(e.x, e.y) - hv, e.z - zv) <= tol:
                return e
        for pt in self._portals():
            h1, h2, z1, z2 = self._span(pt)
            if h1 - tol <= hv <= h2 + tol and z1 - tol <= zv <= z2 + tol:
                return pt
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
        obj = self.hit(ev.x, ev.y)
        self.app.select(obj)
        if obj is not None:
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
        dh, dz = snap(hv - d["start"][0]), snap(zv - d["start"][1])
        obj, o = d["obj"], d["orig"]
        dx, dy = (dh, 0.0) if self.axis == "x" else (0.0, dh)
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
        if isinstance(d["obj"], Portal):
            self.project.portal_moved(d["obj"])
        self.app.changed()

    def on_hover(self, ev):
        hv, zv = self.s2v(ev.x, ev.y)
        self.app.set_status(f"local {self.axis} {hv:7.2f}  z {zv:7.2f}")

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
