"""The prop browser: find one of the game's props by name, see it, and
place it.

The game's archetypes (every prop and building part it defines) come from
the CodeWalker add-on (cwview.request_props), so the 3D view must be running
the first time; the list is kept for next time. A preview is drawn here from
the prop's most detailed model, which the add-on sends on request
(cwview.request_mesh).

Placing (canvas.py, the entity tool) uses the prop's size from the list:
it stands on the floor, and clicked near one of the room's walls it backs
onto it, facing into the room (snap_to_wall).
"""
from __future__ import annotations

import math
import tkinter as tk
from tkinter import ttk

from . import cwview

POLL = 200          # ms between looks for the add-on's answer
WAIT = 60_000       # ms before giving up on it
SHOWN = 3000        # most names in the list at once
DRAWN = 6000        # most triangles drawn in a preview
SNAP = 0.6          # metres from a wall's face that a placed prop backs onto it


def is_prop(g: cwview.GameProp) -> bool:
    """A movable prop rather than part of a building: what "Props only" keeps."""
    return "prop" in g.name or "\\props\\" in g.where.lower() or "/props/" in g.where.lower()


def describe(g: cwview.GameProp) -> str:
    w, d, h = g.size
    return f"{w:.2f} x {d:.2f} x {h:.2f} m" + ("  (some hours only)" if g.timed else "")


# ------------------------------------------------------------ placing
def snap_to_wall(p, x: float, y: float, prop: cwview.GameProp | None, reach: float = SNAP):
    """(x, y, heading) putting a prop's back against the nearest wall of the
    room it's in, facing into the room (a prop's front is its +Y), or None
    if no wall's face is within `reach`. Only rooms MLO Studio walls."""
    r = p.room_at(x, y)
    if r is None or not r.make_walls:
        return None
    half = p.wall_thickness / 2
    pts = r.corners()
    best = None
    for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
        dx, dy = bx - ax, by - ay
        L = math.hypot(dx, dy)
        if L < 1e-6:
            continue
        ux, uy = dx / L, dy / L
        nx, ny = -uy, ux  # a normal; turned to point into the room below
        mx, my = (ax + bx) / 2, (ay + by) / 2
        if not r.contains_xy(mx + nx * 0.05, my + ny * 0.05):
            nx, ny = -nx, -ny
        t = (x - ax) * ux + (y - ay) * uy
        if t < 0 or t > L:
            continue
        face = (x - ax) * nx + (y - ay) * ny - half  # from the wall's inside face
        if face < -half or face > reach:
            continue
        if best is None or face < best[0]:
            best = (face, ax + ux * t, ay + uy * t, nx, ny)
    if best is None:
        return None
    _, fx, fy, nx, ny = best
    back = -prop.bb_min[1] if prop else 0.0  # from the prop's origin to its back
    out = half + max(back, 0.0)
    heading = math.degrees(math.atan2(-nx, ny))  # turns its +Y to face (nx, ny)
    return fx + nx * out, fy + ny * out, round(heading, 6) % 360


def floor_z(floor: float, prop: cwview.GameProp | None) -> float:
    """Where a prop's origin goes for it to stand on a floor at `floor`."""
    return floor - (prop.bb_min[2] if prop else 0.0)


# ------------------------------------------------------------ the preview
def project(verts, yaw: float, pitch: float):
    """Each corner as (screen x, screen y up, depth: larger is farther), seen
    from `yaw` degrees round and `pitch` degrees above."""
    cy, sy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    cp, sp = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))
    out = []
    for x, y, z in verts:
        x1, y1 = x * cy - y * sy, x * sy + y * cy
        out.append((x1, y1 * sp + z * cp, y1 * cp - z * sp))
    return out


def shaded(verts, tris, yaw: float, pitch: float, limit: int = DRAWN):
    """The triangles to draw, farthest first: [(three (x, y up) points,
    brightness 0..1)]. The largest `limit` of them if there are more."""
    pts = project(verts, yaw, pitch)
    faces = []
    for a, b, c in tris:
        pa, pb, pc = pts[a], pts[b], pts[c]
        area = abs((pb[0] - pa[0]) * (pc[1] - pa[1]) - (pc[0] - pa[0]) * (pb[1] - pa[1]))
        if area < 1e-12:
            continue
        va, vb, vc = verts[a], verts[b], verts[c]
        e1 = (vb[0] - va[0], vb[1] - va[1], vb[2] - va[2])
        e2 = (vc[0] - va[0], vc[1] - va[1], vc[2] - va[2])
        n = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
        L = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2) or 1.0
        # Light from above, a little from the viewer's left; both sides lit.
        light = (-0.4 * math.cos(math.radians(yaw)), -0.4 * math.sin(math.radians(yaw)), 0.8)
        lit = abs(n[0] * light[0] + n[1] * light[1] + n[2] * light[2]) / L
        faces.append((pa[2] + pb[2] + pc[2], area, (pa[:2], pb[:2], pc[:2]), 0.3 + 0.7 * min(lit, 1.0)))
    if len(faces) > limit:
        faces = sorted(faces, key=lambda f: -f[1])[:limit]
    faces.sort(key=lambda f: -f[0])
    return [(f[2], f[3]) for f in faces]


def _shade(level: float) -> str:
    r, g, b = (int(c * level) for c in (196, 202, 214))
    return f"#{r:02x}{g:02x}{b:02x}"


# ------------------------------------------------------------ the dialog
class PropBrowser(tk.Toplevel):
    def __init__(self, parent, current: str = "", title: str = "The game's props", cache=None):
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        self.geometry("900x600")
        self.minsize(640, 420)
        self.cache = cache
        self.result = None          # the chosen prop's name, once OK'd
        self.props = []             # [GameProp] by name
        self.shown = []             # those in the list now
        self.chosen = current.lower() if current else ""
        self.mesh = None            # (verts, tris) of the chosen one
        self.yaw, self.pitch = 35.0, 25.0
        self._drag = None
        self._waiting = None

        top = ttk.Frame(self, padding=(8, 8, 8, 0))
        top.pack(fill="x")
        ttk.Label(top, text="Find:").pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self._filter())
        e = ttk.Entry(top, textvariable=self.search, width=32)
        e.pack(side="left", padx=4)
        e.focus_set()
        self.only_props = tk.BooleanVar(value=True)
        ttk.Checkbutton(top, text="Props only", variable=self.only_props,
                        command=self._filter).pack(side="left", padx=8)
        ttk.Button(top, text="Reload list", command=self._reload).pack(side="right")

        mid = ttk.PanedWindow(self, orient="horizontal")
        mid.pack(fill="both", expand=True, padx=8, pady=8)
        left = ttk.Frame(mid)
        self.list = tk.Listbox(left, exportselection=False, width=36, activestyle="none")
        sb = ttk.Scrollbar(left, command=self.list.yview)
        self.list.config(yscrollcommand=sb.set)
        self.list.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.list.bind("<<ListboxSelect>>", lambda e: self._pick_selected())
        self.list.bind("<Double-Button-1>", lambda e: self._ok())
        mid.add(left, weight=1)
        right = ttk.Frame(mid)
        self.view = tk.Canvas(right, background="#2b2b2b", highlightthickness=0)
        self.view.pack(fill="both", expand=True)
        self.view.bind("<Configure>", lambda e: self._draw())
        self.view.bind("<ButtonPress-1>", self._turn_start)
        self.view.bind("<B1-Motion>", self._turn)
        self.view.bind("<ButtonRelease-1>", lambda e: setattr(self, "_drag", None))
        self.details = ttk.Label(right, foreground="#666", justify="left")
        self.details.pack(fill="x", pady=(6, 0))
        mid.add(right, weight=2)

        bottom = ttk.Frame(self, padding=(8, 0, 8, 8))
        bottom.pack(fill="x")
        self.status = ttk.Label(bottom, foreground="#666")
        self.status.pack(side="left", fill="x", expand=True)
        ttk.Button(bottom, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(bottom, text="Place it", command=self._ok).pack(side="right", padx=4)
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self._ok())
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        self._load()
        self.grab_set()

    # ---- the list
    def _load(self):
        found = cwview.read_props(self.cache)
        if found is not None:
            self._listed(found)
            return
        if not cwview.request_props(self.cache):
            self._say("The 3D view lists the game's props: open it (View menu), wait for the "
                      "world to load, then Reload list.")
            return
        self._say("Asking the 3D view for the game's props (the first time takes a moment)...")
        self._wait(self._load_done)

    def _load_done(self):
        found = cwview.read_props(self.cache)
        if found is None:
            return False
        self._listed(found)
        return True

    def _listed(self, found):
        self.props = found
        self._filter()
        if self.chosen:
            self._pick(self.chosen)
        else:
            self._say(f"{sum(1 for g in found if is_prop(g))} props, {len(found)} models in all. "
                      "Type part of a name (e.g. chair, plant, fridge).")

    def _reload(self):
        self.props = []
        self._filter()
        if not cwview.request_props(self.cache):
            self._say("The 3D view isn't running: open it (View menu) first.")
            return
        self._say("Asking the 3D view for the game's props...")
        self._wait(self._load_done)

    def _filter(self):
        words = self.search.get().strip().lower().split()
        only = self.only_props.get()
        hits = [g for g in self.props
                if all(w in g.name for w in words) and (not only or is_prop(g))]
        self.shown = hits[:SHOWN]
        self.list.delete(0, "end")
        if self.shown:
            self.list.insert("end", *[g.name for g in self.shown])
        if len(hits) > SHOWN:
            self._say(f"{len(hits)} match: the first {SHOWN} shown. Type more of the name.")
        self._mark()

    def _mark(self):
        names = [g.name for g in self.shown]
        if self.chosen in names:
            i = names.index(self.chosen)
            self.list.selection_clear(0, "end")
            self.list.selection_set(i)
            self.list.see(i)

    def _pick_selected(self):
        sel = self.list.curselection()
        if sel:
            self._pick(self.shown[sel[0]].name)

    # ---- one prop
    def _pick(self, name):
        self.chosen = name
        self._mark()
        g = cwview.find_prop(name, self.cache)
        self.details.config(text=(f"{name}\n{describe(g)}\n{g.where}" if g else name))
        self.mesh = None
        self._draw()
        if self._show_mesh():
            return
        if not cwview.request_mesh(name, self.cache):
            self._say("The 3D view draws the previews: open it (View menu) first.")
            return
        self._say(f"Loading {name}...")
        self._wait(self._show_mesh, again=lambda: cwview.request_mesh(name, self.cache))

    def _show_mesh(self):
        found = cwview.read_mesh(self.chosen, self.cache)
        if found is None:
            return False
        if found == "missing":
            self._say(f"The game has no prop called {self.chosen}.")
            return True
        self.mesh = found
        self._say(f"{self.chosen}: drag the picture to turn it. Place it puts it in the "
                  "interior: click where it goes.")
        self._draw()
        return True

    def _draw(self):
        c = self.view
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if not self.mesh or not self.mesh[1]:
            c.create_text(w / 2, h / 2, text="(preview)" if self.chosen else "", fill="#777")
            return
        faces = shaded(*self.mesh, self.yaw, self.pitch)
        if not faces:
            return
        xs = [q[0] for f, _ in faces for q in f]
        ys = [q[1] for f, _ in faces for q in f]
        span = max(max(xs) - min(xs), max(ys) - min(ys)) or 1.0
        s = 0.85 * min(w, h) / span
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        for f, level in faces:
            pts = [v for x, y in f for v in (w / 2 + (x - cx) * s, h / 2 - (y - cy) * s)]
            c.create_polygon(*pts, fill=_shade(level), outline="")

    def _turn_start(self, ev):
        self._drag = (ev.x, ev.y, self.yaw, self.pitch)

    def _turn(self, ev):
        if not self._drag:
            return
        x0, y0, yaw, pitch = self._drag
        self.yaw = yaw - (ev.x - x0) * 0.6
        self.pitch = max(-89.0, min(89.0, pitch + (ev.y - y0) * 0.4))
        self._draw()

    # ---- waiting for the add-on
    def _wait(self, check, again=None):
        """Calls check every POLL ms until it's True. again: asks once more
        now and then (CodeWalker loads models in the background, and writes
        nothing until it has)."""
        self._stop_waiting()
        start = self.tk.call("clock", "milliseconds")

        def tick():
            if not self.winfo_exists():
                return
            if check():
                self._waiting = None
                return
            now = self.tk.call("clock", "milliseconds")
            if now - start > WAIT:
                self._waiting = None
                self._say("The 3D view didn't answer. Is the world still loading? Try again "
                          "once it has.")
                return
            if again and (now - start) // POLL % 5 == 4:
                again()
            self._waiting = self.after(POLL, tick)
        self._waiting = self.after(POLL, tick)

    def _stop_waiting(self):
        if self._waiting:
            self.after_cancel(self._waiting)
            self._waiting = None

    def _say(self, text):
        self.status.config(text=text)

    def _ok(self):
        if not self.chosen:
            self._say("Pick a prop first.")
            return
        self.result = self.chosen
        self.destroy()

    def destroy(self):
        self._stop_waiting()
        super().destroy()


def choose(parent, current: str = "", title: str = "The game's props", cache=None):
    """Shows the browser. Returns the chosen prop's name, or None."""
    d = PropBrowser(parent, current, title, cache)
    parent.wait_window(d)
    return d.result
