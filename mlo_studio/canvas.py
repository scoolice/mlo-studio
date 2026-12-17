"""Top-down room / portal / entity planner canvas."""
from __future__ import annotations

import math
import tkinter as tk

from . import buildings, cwview, propbrowser, walls
from .model import (Building, BoxArea, BuildingMove, Room, Portal, Opening, Entity, TextureArea, LIMBO,
                    polygon_problem)

ROOM_COLORS = ["#4b7bec", "#20bf6b", "#a55eea", "#fd9644", "#2bcbba",
               "#eb3b5a", "#f7b731", "#778ca3"]
BG = "#1e1f22"
GRID_MINOR = "#2a2c31"
GRID_MAJOR = "#3a3d44"
AXIS = "#5c6370"
SEL = "#ffd32a"
PORTAL_EXT = "#ff9f43"
PORTAL_INT = "#54a0ff"
WALL_FILL = "#8a8f98"   # walls MLO Studio makes
WALL_EDGE = "#c8ccd4"
OPENING = "#c56cf0"     # holes in those walls (doorways, windows)
BUILDING = "#b39b74"    # the game's buildings (their walls, from above)
AREA = "#7bed9f"        # texture areas (parts of surfaces with their own texture)
AREA_SHORT = {"walls": "walls", "floor": "floor", "ceiling": "ceiling", "exterior": "outside",
              "building": "building"}
MOVE = "#ffa502"        # move boxes (parts of the game's buildings moved)


def move_offset(m) -> str:
    """A move box's offset, short: "up 0.13 m", "x +0.2, z -0.1 m"."""
    parts = [(k, v) for k, v in (("x", m.dx), ("y", m.dy), ("z", m.dz)) if abs(v) > 1e-9]
    if not parts:
        return "not moving"
    if len(parts) == 1 and parts[0][0] == "z":
        return f"{'up' if parts[0][1] > 0 else 'down'} {abs(parts[0][1]):g} m"
    return ", ".join(f"{k} {v:+g}" for k, v in parts) + " m"


def box_areas(p) -> list:
    """(box, label, colour) for the texture areas and move boxes, drawn in
    this order (later on top)."""
    out = [(a, f"T{n} " + (" + ".join(AREA_SHORT.get(t, t) for t in a.targets) or "nothing"), AREA)
           for n, a in enumerate(p.texture_areas, 1)]
    out += [(m, f"M{n} {move_offset(m)}", MOVE) for n, m in enumerate(p.building_moves, 1)]
    return out


class PlanCanvas(tk.Canvas):
    HANDLE = 7  # px

    def __init__(self, master, app):
        super().__init__(master, bg=BG, highlightthickness=0, cursor="crosshair")
        self.app = app
        self.label_top = 10  # px: where the "↑ +Y" label goes (below a view menu)
        self.scale = 28.0       # pixels per metre
        self.ox = 450.0         # screen position of world origin
        self.oy = 330.0
        self.tool = "select"
        self.snap = 0.25
        self.level = None       # None = show all floors, else floor_id
        self._drag = None
        self._pan = None
        # World view: draw the interior rotated/placed in GTA world space,
        # with the map underlay image underneath.
        self.world_view = False
        self._ul_src = None      # (path, PhotoImage)
        self._ul_cache = None    # (key, PhotoImage, u1, v1, u2, v2)
        self.calib_points = None  # list while calibrating the underlay
        self.bind("<ButtonPress-1>", self.on_down)
        self.bind("<B1-Motion>", self.on_move)
        self.bind("<ButtonRelease-1>", self.on_up)
        self.bind("<Double-Button-1>", self.on_double)
        self.bind("<Motion>", self.on_hover)
        for n in ("2", "3"):
            self.bind(f"<ButtonPress-{n}>", self._pan_start)
            self.bind(f"<B{n}-Motion>", self._pan_move)
        self.bind("<MouseWheel>", self.on_wheel)
        self.bind("<Configure>", lambda e: self.redraw())

    # ---------------------------------------------------------- transforms
    @property
    def project(self):
        return self.app.project

    # Naming: "w" in w2s/s2w means the interior's LOCAL coordinates (what the
    # model stores). Display coordinates are local (local view) or GTA world
    # coordinates (world view).
    def _rot(self):
        a = math.radians(self.project.heading)
        return math.cos(a), math.sin(a)

    def l2d(self, x, y):
        """local -> display coordinates."""
        if not self.world_view:
            return x, y
        p = self.project
        c, s = self._rot()
        return p.pos_x + x * c - y * s, p.pos_y + x * s + y * c

    def d2l(self, X, Y):
        """display -> local coordinates."""
        if not self.world_view:
            return X, Y
        p = self.project
        c, s = self._rot()
        dx, dy = X - p.pos_x, Y - p.pos_y
        return dx * c + dy * s, -dx * s + dy * c

    def d2s(self, X, Y):
        return self.ox + X * self.scale, self.oy - Y * self.scale

    def s2d(self, sx, sy):
        return (sx - self.ox) / self.scale, (self.oy - sy) / self.scale

    def w2s(self, x, y):
        return self.d2s(*self.l2d(x, y))

    def s2w(self, sx, sy):
        return self.d2l(*self.s2d(sx, sy))

    # ---------------------------------------------------------- underlay
    UL_STEPS = [1 / 8, 1 / 6, 1 / 4, 1 / 3, 1 / 2, 1, 2, 3, 4, 6, 8, 12, 16]

    def underlay_on(self):
        p = self.project
        return bool(self.world_view and p.underlay_visible and p.underlay_path
                     and self.underlay_image() is not None)

    def underlay_image(self):
        path = self.project.underlay_path
        if not path:
            return None
        if self._ul_src and self._ul_src[0] == path:
            return self._ul_src[1]
        try:
            img = tk.PhotoImage(file=path)
        except tk.TclError:
            self._ul_src = (path, None)
            return None
        self._ul_src = (path, img)
        self._ul_cache = None
        return img

    def _snap_scale(self, scale, direction=0):
        """With an underlay, only allow scales where 1 image px = integer
        screen px (or 1/integer), so Tk can draw it crisply and exactly."""
        mpp = self.project.underlay_mpp
        ks = self.UL_STEPS
        k = scale * mpp
        i = min(range(len(ks)), key=lambda j: abs(math.log(ks[j] / k)))
        i = max(0, min(len(ks) - 1, i + direction))
        return ks[i] / mpp

    def _draw_underlay(self):
        if not self.underlay_on():
            return
        p = self.project
        img = self.underlay_image()
        W, H = img.width(), img.height()
        k = self.scale * p.underlay_mpp           # screen px per image px
        sx0, sy0 = self.d2s(p.underlay_x, p.underlay_y)
        sw, sh = self.winfo_width(), self.winfo_height()
        # visible image-pixel rectangle
        u1 = max(0, math.floor(-sx0 / k))
        v1 = max(0, math.floor(-sy0 / k))
        u2 = min(W, math.ceil((sw - sx0) / k))
        v2 = min(H, math.ceil((sh - sy0) / k))
        if u2 <= u1 or v2 <= v1:
            return
        if k >= 1:
            zoom, sub = max(1, round(k)), 1
        else:
            zoom, sub = 1, max(1, round(1 / k))
        c = self._ul_cache
        if not (c and c[0] == (zoom, sub, id(img)) and c[2] <= u1 and c[3] <= v1
                and c[4] >= u2 and c[5] >= v2):
            # Render a region with a margin so small pans reuse it.
            mu, mv = (u2 - u1) // 3 + 1, (v2 - v1) // 3 + 1
            cu1, cv1 = max(0, u1 - mu), max(0, v1 - mv)
            cu1 -= cu1 % sub
            cv1 -= cv1 % sub
            cu2, cv2 = min(W, u2 + mu), min(H, v2 + mv)
            dst = tk.PhotoImage()
            args = ["-from", cu1, cv1, cu2, cv2]
            if zoom > 1:
                args += ["-zoom", zoom, zoom]
            if sub > 1:
                args += ["-subsample", sub, sub]
            self.tk.call(dst, "copy", img, *args)
            c = self._ul_cache = ((zoom, sub, id(img)), dst, cu1, cv1, cu2, cv2)
        self.create_image(sx0 + c[2] * k, sy0 + c[3] * k, image=c[1], anchor="nw")

    def image_px(self, X, Y):
        """world -> underlay image pixel."""
        p = self.project
        return (X - p.underlay_x) / p.underlay_mpp, (p.underlay_y - Y) / p.underlay_mpp

    def snapv(self, v):
        return round(v / self.snap) * self.snap if self.snap else v

    def visible_rooms(self):
        if self.level is None:
            return list(self.project.rooms)
        return [r for r in self.project.rooms if r.floor_id == self.level]

    def snap_point(self, x, y, edges=True):
        """Snap to grid, then to nearby room walls so rooms share walls exactly."""
        x, y = self.snapv(x), self.snapv(y)
        if edges:
            tol = max(0.3, 8 / self.scale)
            for r in self.visible_rooms():
                (rx1, ry1, _), (rx2, ry2, _) = r.bounds()
                if ry1 - tol <= y <= ry2 + tol:
                    for ex in (rx1, rx2):
                        if abs(x - ex) < tol:
                            x = ex
                if rx1 - tol <= x <= rx2 + tol:
                    for ey in (ry1, ry2):
                        if abs(y - ey) < tol:
                            y = ey
        return x, y

    def fit_view(self):
        p = self.project
        w, h = max(self.winfo_width(), 200), max(self.winfo_height(), 200)
        pts = []
        for r in p.rooms:
            (x1, y1, _), (x2, y2, _) = r.bounds()
            pts += [self.l2d(x, y) for x in (x1, x2) for y in (y1, y2)]
        if not pts and self.underlay_on():
            img = self.underlay_image()
            pts = [(p.underlay_x, p.underlay_y),
                   (p.underlay_x + img.width() * p.underlay_mpp,
                    p.underlay_y - img.height() * p.underlay_mpp)]
        if not pts:
            pts = [self.l2d(-10, -10), self.l2d(10, 10)]
        x1, x2 = min(q[0] for q in pts), max(q[0] for q in pts)
        y1, y2 = min(q[1] for q in pts), max(q[1] for q in pts)
        self.scale = max(3.0, min(120.0, 0.8 * min(w / max(x2 - x1, 1), h / max(y2 - y1, 1))))
        if self.underlay_on():
            self.scale = self._snap_scale(self.scale)
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        self.ox = w / 2 - cx * self.scale
        self.oy = h / 2 + cy * self.scale
        self.redraw()

    # ---------------------------------------------------------- drawing
    def redraw(self):
        self.delete("all")
        ul = self.underlay_on()
        self._draw_underlay()
        self._draw_grid(light=ul)
        p = self.project
        sel = self.app.selection
        vis = set(id(r) for r in self.visible_rooms())

        for b in p.buildings:  # the game's, under everything of the interior
            col = SEL if b is sel else BUILDING
            outline = [self.w2s(x, y) for x, y in self._building_outline(b)]
            self.create_polygon(*[v for pt in outline for v in pt], fill="", outline=col,
                                dash=(4, 4), width=2 if b is sel else 1)
            for (x1, y1), (x2, y2) in buildings.wall_lines(p, b) or []:
                self.create_line(*self.w2s(x1, y1), *self.w2s(x2, y2), fill=col,
                                 width=2 if b is sel else 1)
            if outline:
                top = min(outline, key=lambda pt: (pt[1], pt[0]))
                self.create_text(top[0] + 4, top[1] - 4, text=b.name, fill=col, anchor="sw",
                                 font=("Segoe UI", 9, "bold"))

        for i, r in enumerate(p.rooms):
            if id(r) not in vis:
                continue
            col = ROOM_COLORS[i % len(ROOM_COLORS)]
            (x1, y1, _), (x2, y2, _) = r.bounds()
            flat = [c for x, y in r.corners() for c in self.w2s(x, y)]
            # With a map underneath, rooms are outlines so the map stays visible.
            self.create_polygon(*flat, fill="" if ul else _blend(col, BG, 0.22),
                                outline=SEL if r is sel else col,
                                width=3 if r is sel else 2)
            lx, ly = self.w2s(x1, y2)  # the box's top-left
            self.create_text(lx + 6, ly + 4, text=r.name + ("  (locked)" if r.locked else ""),
                             fill="white", anchor="nw", font=("Segoe UI", 10, "bold"))
            self.create_text(lx + 6, ly + 21, fill="#c8ccd4", anchor="nw",
                             font=("Segoe UI", 8),
                             text=f"{r.width:g} x {r.depth:g} m  |  z {r.z1:g}-{r.z2:g}")
            if r is sel and not r.locked:
                self._draw_room_handles(r)

        # The walls rooms make for themselves: the parts on the floor, so doorways show.
        for corners, _, _, on_floor in walls.room_wall_parts(p):
            if on_floor:
                self.create_polygon(*[v for c in corners for v in self.w2s(*c)],
                                    fill=WALL_FILL, outline="")
        if isinstance(sel, Room) and sel.make_walls and id(sel) in vis:  # its outline over them
            self.create_polygon(*[c for x, y in sel.corners() for c in self.w2s(x, y)],
                                fill="", outline=SEL, width=3)
            if not sel.locked:
                self._draw_room_handles(sel)

        for a, label, col in box_areas(p):  # texture areas, move boxes
            (x1, y1, _), (x2, y2, _) = a.bounds()
            pts = [self.w2s(x, y) for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2))]
            self.create_polygon(*[c for q in pts for c in q], fill="", outline=SEL if a is sel else col,
                                dash=(3, 3), width=2 if a is sel else 1)
            lx, ly = self.w2s(x1, y1)  # the box's bottom-left
            self.create_text(lx + 4, ly - 3, anchor="sw", fill=SEL if a is sel else col,
                             font=("Segoe UI", 8, "bold"),
                             text=label + (" (locked)" if a.locked else ""))
            if a is sel and not a.locked:
                h = self.HANDLE / 2
                for hx, hy in pts:
                    self.create_rectangle(hx - h, hy - h, hx + h, hy + h, fill=SEL, outline="")

        for n, o in enumerate(p.openings, 1):  # holes in the walls (doorways, windows)
            a, b = self.w2s(o.x1, o.y1), self.w2s(o.x2, o.y2)
            self.create_line(*a, *b, fill=SEL if o is sel else OPENING, width=4, dash=(6, 3))
            mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            self.create_text(mx, my + 12, text=f"O{n}", fill=OPENING, font=("Segoe UI", 8, "bold"))
            if o is sel and not o.locked:
                for hx, hy in (a, b):
                    self.create_oval(hx - 5, hy - 5, hx + 5, hy + 5, fill=SEL, outline="")

        for n, pt in enumerate(p.portals, 1):
            if not self._portal_visible(pt, vis):
                continue
            a = self.w2s(pt.x1, pt.y1)
            b = self.w2s(pt.x2, pt.y2)
            col = PORTAL_EXT if pt.touches_exterior() else PORTAL_INT
            self.create_line(*a, *b, fill=SEL if pt is sel else col, width=6,
                             capstyle="round")
            mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            self.create_text(mx, my - 12, text=f"P{n}", fill=col, font=("Segoe UI", 8, "bold"))
            if pt is sel and not pt.locked:
                for hx, hy in (a, b):
                    self.create_oval(hx - 5, hy - 5, hx + 5, hy + 5, fill=SEL, outline="")

        for e in p.entities:
            if self.level is not None:
                r = p.room_by_id(p.entity_room_id(e))
                if r is not None and r.floor_id != self.level:
                    continue
            wall = walls.wall_of(p, e)
            if wall is not None:  # drawn as itself: the parts on the floor filled, so doors show
                parts = walls.footprints(p, e, wall)
                outline = [self.w2s(*c) for c in _hull([c for cs, *_ in parts for c in cs])]
                for cs, _, _, on_floor, _ in parts:
                    if on_floor:
                        self.create_polygon(*[v for c in cs for v in self.w2s(*c)],
                                            fill=WALL_FILL, outline="")
                self.create_polygon(*[v for pt in outline for v in pt], fill="",
                                    outline=SEL if e is sel else WALL_EDGE, width=2 if e is sel else 1)
            sx, sy = self.w2s(e.x, e.y)
            col = "#7bed9f" if e.entity_set else "#dfe4ea"
            rad = 6
            self.create_oval(sx - rad, sy - rad, sx + rad, sy + rad, fill=col,
                             outline=SEL if e is sel else "#2f3542", width=3 if e is sel else 1)
            h = math.radians(e.heading)
            # GTA heading 0 = facing +Y, increasing counter-clockwise.
            dx, dy = -math.sin(h), math.cos(h)
            tx, ty = self.w2s(e.x + dx, e.y + dy)
            L = math.hypot(tx - sx, ty - sy) or 1
            self.create_line(sx, sy, sx + (tx - sx) / L * 14, sy + (ty - sy) / L * 14,
                             fill=col, width=2)
            if self.scale >= 18:
                self.create_text(sx + 9, sy + 9, text=e.archetype, anchor="nw",
                                 fill="#a4b0be", font=("Segoe UI", 8))

        self._draw_temp()
        self._draw_legend()

    def _draw_room_handles(self, r):
        """Squares on the corners; on a shaped room, also a dot in the middle
        of each side (drag it to add a corner)."""
        h = self.HANDLE / 2
        for hx, hy in (self.w2s(x, y) for x, y in r.corners()):
            self.create_rectangle(hx - h, hy - h, hx + h, hy + h, fill=SEL, outline="")
        if r.outline is not None:
            for hx, hy in self._midpoints(r):
                self.create_oval(hx - h + 1, hy - h + 1, hx + h - 1, hy + h - 1,
                                 fill=BG, outline=SEL, width=2)

    def _midpoints(self, r):
        pts = r.corners()
        return [self.w2s((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(pts, pts[1:] + pts[:1])]

    def _shape_handle_at(self, r, sx, sy):
        """("corner", i) or ("side", i) under the pointer, for a shaped room."""
        for kind, pts in (("corner", [self.w2s(x, y) for x, y in r.corners()]),
                          ("side", self._midpoints(r))):
            for i, (hx, hy) in enumerate(pts):
                if abs(hx - sx) <= self.HANDLE and abs(hy - sy) <= self.HANDLE:
                    return kind, i
        return None

    def _portal_visible(self, pt, vis_ids):
        if self.level is None:
            return True
        for rid in (pt.room_from, pt.room_to):
            r = self.project.room_by_id(rid)
            if r is not None and id(r) in vis_ids:
                return True
        return False

    def _draw_grid(self, light=False):
        """Grid in the interior's local metres (rotated in world view)."""
        w, h = self.winfo_width(), self.winfo_height()
        pts = [self.s2w(sx, sy) for sx in (0, w) for sy in (0, h)]
        x0, x1 = min(q[0] for q in pts), max(q[0] for q in pts)
        y0, y1 = min(q[1] for q in pts), max(q[1] for q in pts)
        step = 1 if self.scale >= 10 and not light else 5
        while (x1 - x0) / step + (y1 - y0) / step > 600:
            step *= 5
        for gx in range(math.floor(x0 / step) * step, math.ceil(x1) + 1, step):
            if light and gx != 0:
                continue
            col = AXIS if gx == 0 else (GRID_MAJOR if gx % 5 == 0 else GRID_MINOR)
            self.create_line(*self.w2s(gx, y0), *self.w2s(gx, y1), fill=col,
                             dash=(2, 4) if light else ())
        for gy in range(math.floor(y0 / step) * step, math.ceil(y1) + 1, step):
            if light and gy != 0:
                continue
            col = AXIS if gy == 0 else (GRID_MAJOR if gy % 5 == 0 else GRID_MINOR)
            self.create_line(*self.w2s(x0, gy), *self.w2s(x1, gy), fill=col,
                             dash=(2, 4) if light else ())
        ox, oy = self.w2s(0, 0)
        self.create_text(ox + 4, oy + 4, text="0,0", anchor="nw", fill=AXIS, font=("Segoe UI", 8))
        label = "N ↑  world view" if self.world_view else "↑ +Y (local)"
        self.create_text(w - 10, self.label_top, text=label, anchor="ne",
                         fill="#8b929e", font=("Segoe UI", 10, "bold"))
        if self.calib_points is not None:
            n = len(self.calib_points) + 1
            self.create_text(w / 2, 14, fill=SEL, font=("Segoe UI", 11, "bold"),
                             text=f"Calibrating map: click reference point {n} of 2 "
                                  "on the image (Esc to cancel)")

    def _draw_legend(self):
        h = self.winfo_height()
        items = [(PORTAL_EXT, "portal to outside"), (PORTAL_INT, "portal between rooms"),
                 ("#dfe4ea", "entity"), ("#7bed9f", "entity in entity set")]
        y = h - 12 - 16 * (len(items) - 1)
        for col, label in items:
            self.create_rectangle(10, y - 4, 22, y + 4, fill=col, outline="")
            self.create_text(28, y, text=label, anchor="w", fill="#8b929e", font=("Segoe UI", 8))
            y += 16

    def _draw_temp(self):
        d = self._drag
        if not d or "cur" not in d:
            return
        (x0, y0), (x1, y1) = d["start"], d["cur"]
        if d["kind"] in ("newroom", "newarea", "newmove"):
            pts = [self.w2s(x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
            self.create_polygon(*[c for q in pts for c in q], fill="", outline=SEL,
                                dash=(4, 3), width=2)
            a, b = pts[0], pts[2]
            self.create_text((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, fill=SEL,
                             text=f"{abs(x1 - x0):g} x {abs(y1 - y0):g} m")
        elif d["kind"] in ("newportal", "newopening"):
            a, b = self.w2s(x0, y0), self.w2s(x1, y1)
            self.create_line(*a, *b, fill=SEL, width=5, dash=(6, 3))
            self.create_text((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - 12, fill=SEL,
                             text=f"{math.hypot(x1 - x0, y1 - y0):g} m")

    # ---------------------------------------------------------- hit testing
    def hit(self, sx, sy):
        """What a click picks (locked things too: locking only stops them moving)."""
        wx, wy = self.s2w(sx, sy)
        p = self.project
        tol = 8 / self.scale
        for e in reversed(p.entities):
            if math.hypot(e.x - wx, e.y - wy) <= tol:
                return e
        for e in reversed(p.entities):  # anywhere on a wall MLO Studio makes
            wall = walls.wall_of(p, e)
            if wall is not None and any(_in_quad(wx, wy, cs) for cs, *_ in walls.footprints(p, e, wall)):
                return e
        lines = self._line_hits(wx, wy, tol)
        if lines:  # the selected one if it's here (so it can be dragged), else the nearest
            return self.app.selection if self.app.selection in lines else lines[0]
        # Texture areas and move boxes by their edges: inside, they're
        # usually over a whole room.
        for a, _, _ in reversed(box_areas(p)):
            (x1, y1, _), (x2, y2, _) = a.bounds()
            edges = ((x1, y1, x2, y1), (x2, y1, x2, y2), (x2, y2, x1, y2), (x1, y2, x1, y1))
            if any(_seg_dist(wx, wy, *e) <= tol for e in edges):
                return a
        rooms = [r for r in self.visible_rooms() if r.contains_xy(wx, wy)]
        if rooms:
            return min(rooms, key=lambda r: r.width * r.depth)
        for b in reversed(p.buildings):  # last: they're big and behind everything
            if _in_hull(wx, wy, self._building_outline(b)):
                return b
        return None

    def _building_outline(self, b):
        """The main model's box, seen from above (MLO-local)."""
        return _hull([(x, y) for x, y, _ in buildings.model_local_corners(self.project, b.models[0])])

    def _line_hits(self, wx, wy, tol):
        """Portals and openings near a point, nearest first. A portal usually
        sits right on its opening: clicking again cycles between them."""
        hits = [(_seg_dist(wx, wy, o.x1, o.y1, o.x2, o.y2), n, o)
                for n, o in enumerate(self.project.portals + self.project.openings)]
        return [o for d, _, o in sorted(hits, key=lambda h: (h[0], h[1])) if d <= tol]

    def _room_corner_at(self, r, sx, sy):
        (x1, y1, _), (x2, y2, _) = r.bounds()
        corners = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
        for i, (cx, cy) in enumerate(corners):
            hx, hy = self.w2s(cx, cy)
            if abs(hx - sx) <= self.HANDLE and abs(hy - sy) <= self.HANDLE:
                return i
        return None

    # ---------------------------------------------------------- mouse
    DRAG_START = 4  # pixels the mouse must move before a drag changes anything

    def on_down(self, ev):
        self.focus_force()  # take the keys back from CodeWalker's pane
        self._press = (ev.x, ev.y)
        wx, wy = self.s2w(ev.x, ev.y)
        p = self.project
        sel = self.app.selection

        if self.calib_points is not None:
            u, v = self.image_px(*self.s2d(ev.x, ev.y))
            self.app.calibration_click(u, v)
            return

        if self.tool == "select":
            if isinstance(sel, Room) and not sel.locked and sel.outline is not None:
                at = self._shape_handle_at(sel, ev.x, ev.y)
                if at is not None:
                    pts = sel.corners()
                    kind, i = at
                    if kind == "side":  # a new corner in the middle of that side, dragged from there
                        a, b = pts[i], pts[(i + 1) % len(pts)]
                        pts.insert(i + 1, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
                        i += 1
                    self._drag = {"kind": "corner", "obj": sel, "i": i, "pts": pts,
                                  "orig": sel.corners(), "orig_box": _coords(sel), "added": kind == "side"}
                    return
            if (isinstance(sel, Room) and sel.outline is None or isinstance(sel, BoxArea)) \
                    and not sel.locked:
                c = self._room_corner_at(sel, ev.x, ev.y)
                if c is not None:
                    sel.normalize()
                    self._drag = {"kind": "resize", "obj": sel, "corner": c}
                    return
            if isinstance(sel, (Portal, Opening)) and not sel.locked:
                for end, (px, py) in ((1, (sel.x1, sel.y1)), (2, (sel.x2, sel.y2))):
                    hx, hy = self.w2s(px, py)
                    if math.hypot(hx - ev.x, hy - ev.y) <= self.HANDLE:
                        self._drag = {"kind": "pend", "obj": sel, "end": end}
                        return
            obj = self.hit(ev.x, ev.y)
            again = obj is not None and obj is sel  # a second click may switch (see on_up)
            self.app.select(obj)
            if obj is not None:
                # Locked: selected (to see or unlock it) but not moved.
                self._drag = {"kind": "move", "obj": obj, "start": (wx, wy), "locked": obj.locked,
                              "orig": _coords(obj), "moved": False, "again": again}
            return

        sx, sy = self.snap_point(wx, wy)
        if self.tool == "room":
            self._drag = {"kind": "newroom", "start": (sx, sy), "cur": (sx, sy)}
        elif self.tool in ("area", "move"):
            self._drag = {"kind": "new" + self.tool, "start": (sx, sy), "cur": (sx, sy)}
        elif self.tool in ("portal", "opening"):
            self._drag = {"kind": "new" + self.tool, "start": (sx, sy), "cur": (sx, sy)}
        elif self.tool == "entity":
            sx, sy = self.snap_point(wx, wy, edges=False)
            r = p.room_at(sx, sy)
            e = Entity(self.app.last_archetype or "my_prop", sx, sy, r.z1 if r else 0.0)
            if walls.wall_of(p, e) is None:  # a prop: on the floor, backed onto a wall if near one
                prop = cwview.find_prop(e.archetype)
                e.z = propbrowser.floor_z(e.z, prop)
                snapped = propbrowser.snap_to_wall(p, wx, wy, prop)
                if snapped:
                    e.x, e.y, e.heading = snapped
            p.entities.append(e)
            self.app.select(e)
            self.app.changed()
            self._drag = {"kind": "move", "obj": e, "start": (wx, wy),
                          "orig": _coords(e), "moved": False}

    def on_move(self, ev):
        d = self._drag
        if not d:
            return
        wx, wy = self.s2w(ev.x, ev.y)
        kind = d["kind"]
        if kind in ("move", "resize", "pend", "corner") and not d.get("active"):
            # A click with a little hand jitter must not snap things to the grid.
            if math.hypot(ev.x - self._press[0], ev.y - self._press[1]) < self.DRAG_START:
                return
            d["active"] = True
        if kind in ("newroom", "newportal", "newopening", "newarea", "newmove"):
            d["cur"] = self.snap_point(wx, wy)
        elif kind == "move" and isinstance(d["obj"], Building):
            self.app.set_status("That's the game's building: it can't be moved.")
            return
        elif kind == "move" and d.get("locked"):
            self.app.set_status("It's locked: untick Locked in its properties to move it.")
            return
        elif kind == "move":
            obj = d["obj"]
            dx = self.snapv(wx - d["start"][0])
            dy = self.snapv(wy - d["start"][1])
            o = d["orig"]
            if isinstance(obj, Entity):
                obj.x, obj.y = self.snapv(o[0] + dx), self.snapv(o[1] + dy)
            else:
                obj.x1, obj.y1, obj.x2, obj.y2 = o[0] + dx, o[1] + dy, o[2] + dx, o[3] + dy
            d["moved"] = d["moved"] or dx != 0 or dy != 0
        elif kind == "resize":
            r = d["obj"]
            x, y = self.snap_point(wx, wy)
            c = d["corner"]
            if c in (0, 3):
                r.x1 = x
            else:
                r.x2 = x
            if c in (0, 1):
                r.y1 = y
            else:
                r.y2 = y
        elif kind == "corner":
            d["pts"][d["i"]] = self.snap_point(wx, wy)
            d["obj"].set_corners(d["pts"])
        elif kind == "pend":
            pt = d["obj"]
            x, y = self.snap_point(wx, wy)
            if d["end"] == 1:
                pt.x1, pt.y1 = x, y
            else:
                pt.x2, pt.y2 = x, y
        self.app.redraw_views()
        self.app.props.refresh_values()

    def on_up(self, ev):
        d, self._drag = self._drag, None
        if not d:
            return
        p = self.project
        kind = d["kind"]
        if kind == "newroom":
            (x0, y0), (x1, y1) = d["start"], d["cur"]
            if abs(x1 - x0) >= 0.2 and abs(y1 - y0) >= 0.2:
                z1, z2, fl = self._default_heights()
                r = Room(p.unique_room_name(), x0, y0, x1, y1, z1, z2, floor_id=fl)
                last = p.rooms[-1] if p.rooms else None
                if last:
                    r.timecycle = last.timecycle
                r.normalize()
                p.rooms.append(r)
                self.app.select(r)
                self.app.changed()
        elif kind == "newarea":
            (x0, y0), (x1, y1) = d["start"], d["cur"]
            if abs(x1 - x0) >= 0.2 and abs(y1 - y0) >= 0.2:
                # As high as the room it's drawn in: then it paints that
                # room's whole walls (or its floor, or ceiling) where drawn.
                mid = p.room_at((x0 + x1) / 2, (y0 + y1) / 2)
                z1, z2 = (mid.z1, mid.z2) if mid else self._default_heights()[:2]
                a = TextureArea(x0, y0, x1, y1, z1, z2)
                a.normalize()
                p.texture_areas.append(a)
                self.app.select(a)
                self.app.changed()
                self.app.set_status("Texture area added. Choose what it paints and its texture on "
                                    "the right; set Bottom Z / Top Z for part of a wall's height.")
        elif kind == "newmove":
            (x0, y0), (x1, y1) = d["start"], d["cur"]
            if abs(x1 - x0) >= 0.05 and abs(y1 - y0) >= 0.05:
                mid = p.room_at((x0 + x1) / 2, (y0 + y1) / 2)
                z1, z2 = (mid.z1, mid.z2) if mid else self._default_heights()[:2]
                m = BuildingMove(x0, y0, x1, y1, z1, z2)
                m.normalize()
                p.building_moves.append(m)
                self.app.select(m)
                self.app.changed()
                self.app.set_status("Move box added. Set Bottom Z / Top Z round the part to move "
                                    "(in a side view, or on the right), then how far to move it.")
        elif kind == "newportal":
            (x0, y0), (x1, y1) = d["start"], d["cur"]
            if math.hypot(x1 - x0, y1 - y0) >= 0.2:
                mid = p.room_at((x0 + x1) / 2, (y0 + y1) / 2)
                base = mid.z1 if mid else self._default_heights()[0]
                pt = Portal(x0, y0, x1, y1, base, base + 2.2)
                p.detect_portal_rooms(pt)
                p.portals.append(pt)
                self.app.select(pt)
                self.app.changed()
        elif kind == "newopening":
            (x0, y0), (x1, y1) = d["start"], d["cur"]
            if math.hypot(x1 - x0, y1 - y0) >= 0.2:
                mid = p.room_at((x0 + x1) / 2, (y0 + y1) / 2)
                base = mid.z1 if mid else self._default_heights()[0]
                o = Opening(x0, y0, x1, y1, base, base + 2.2, depth=p.wall_thickness)
                p.openings.append(o)
                self.app.select(o)
                self.app.changed()
        elif kind == "corner" and d.get("active"):
            r = d["obj"]
            problem = polygon_problem(r.corners())
            if problem:  # put it back
                r.x1, r.y1, r.x2, r.y2 = d["orig_box"]
                r.set_corners(d["orig"])
                self.app.set_status(f"Can't make that shape: {problem}.")
            else:
                self.app.changed()
        elif kind == "resize" and d.get("active"):
            d["obj"].normalize()
            self.app.changed()
        elif kind == "pend" and d.get("active"):
            if isinstance(d["obj"], Portal):
                p.portal_moved(d["obj"])
            self.app.changed()
        elif kind == "move" and d["moved"]:
            if isinstance(d["obj"], Portal):
                p.portal_moved(d["obj"])
            self.app.changed()
        elif kind == "move" and d.get("again") and not d.get("active"):
            # A second plain click on a portal or opening: the next one there.
            here = self._line_hits(*d["start"], 8 / self.scale)
            if d["obj"] in here and len(here) > 1:
                nxt = here[(here.index(d["obj"]) + 1) % len(here)]
                self.app.select(nxt)
                self.app.set_status(f"Selected the {type(nxt).__name__.lower()} here "
                                    "(click again for the other).")
        self.app.redraw_views()

    def on_double(self, ev):
        """Double-clicking a shaped room's corner removes it (3 must stay)."""
        sel = self.app.selection
        if self.tool != "select" or not isinstance(sel, Room) or sel.locked or sel.outline is None:
            return
        at = self._shape_handle_at(sel, ev.x, ev.y)
        if not at or at[0] != "corner":
            return
        pts = sel.corners()
        if len(pts) <= 3:
            self.app.set_status("A room needs at least 3 corners.")
            return
        del pts[at[1]]
        problem = polygon_problem(pts)
        if problem:
            self.app.set_status(f"Can't remove that corner: {problem}.")
            return
        self._drag = None
        sel.set_corners(pts)
        self.app.changed()
        self.app.redraw_views()

    def _default_heights(self):
        rooms = self.visible_rooms()
        if rooms:
            r = rooms[-1]
            return r.z1, r.z2, r.floor_id
        lvl = self.level or 0
        return lvl * 4.0, lvl * 4.0 + 3.0, lvl

    def on_hover(self, ev):
        wx, wy = self.s2w(ev.x, ev.y)
        r = self.project.room_at(wx, wy)
        text = f"local x {wx:7.2f}  y {wy:7.2f}"
        if self.world_view:
            X, Y = self.s2d(ev.x, ev.y)
            text += f"     world x {X:9.2f}  y {Y:9.2f}"
        self.app.set_status(text + "     " + (f"room: {r.name}" if r else "outside"))

    def on_wheel(self, ev):
        if self.underlay_on():
            new = self._snap_scale(self.scale, 1 if ev.delta > 0 else -1)
        else:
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


def _blend(fg: str, bg: str, a: float) -> str:
    """Mix colour fg into bg with opacity a (Tk has no alpha fills)."""
    f = [int(fg[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(bg[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(b[i] + (f[i] - b[i]) * a):02x}" for i in range(3))


def _coords(obj):
    if isinstance(obj, Building):
        return ()
    if isinstance(obj, Entity):
        return (obj.x, obj.y)
    return (obj.x1, obj.y1, obj.x2, obj.y2)


def _seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _in_quad(px, py, corners) -> bool:
    """Inside a convex quad (corners in order, either direction)?"""
    sides = []
    for (ax, ay), (bx, by) in zip(corners, corners[1:] + corners[:1]):
        sides.append((bx - ax) * (py - ay) - (by - ay) * (px - ax) >= 0)
    return all(sides) or not any(sides)


def _in_hull(px, py, hull) -> bool:
    """Inside a convex polygon (counter-clockwise, e.g. from _hull)?"""
    if len(hull) < 3:
        return False
    return all((bx - ax) * (py - ay) - (by - ay) * (px - ax) >= 0
               for (ax, ay), (bx, by) in zip(hull, hull[1:] + hull[:1]))


def _hull(pts):
    """Convex hull, counter-clockwise (a placed wall's outline)."""
    pts = sorted(set(pts))
    if len(pts) < 3:
        return pts

    def half(seq):
        out = []
        for p in seq:
            while len(out) >= 2 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                     - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 0:
                out.pop()
            out.append(p)
        return out
    return half(pts)[:-1] + half(reversed(pts))[:-1]
