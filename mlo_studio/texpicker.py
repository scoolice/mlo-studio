"""The texture picker: choose a game texture for a surface MLO Studio builds
(a room's walls, floor or ceiling, or the outside).

The game's textures live in texture dictionaries (.ytd). The CodeWalker
add-on lists them and makes previews (cwview.request_ytds,
request_textures), so the 3D view must be running the first time; both are
kept for next time. Nothing of the game's is copied into the interior: its
models only name the texture and its dictionary (see walls.py).
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import cwview, walls

APP_NAME = "MLO Studio"
POLL = 200        # ms between looks for the add-on's answer
WAIT = 60_000     # ms before giving up on it
CELL = 112        # px per preview in the grid, name included
NAME_ROWS = 2     # lines of a texture's name under its preview


def describe(tex) -> str:
    """A surface's texture in words, for the properties panel."""
    txd, name, size = walls.surface(tex)
    every = "" if size == 1.0 else f", every {size:g} m"
    if not txd:
        return "MLO Studio plaster" + every
    return f"{name} ({txd}){every or ', every 1 m'}"


def interior_ytd(name: str, where: str) -> bool:
    """Likely an interior's textures: what the 'Interiors only' box keeps."""
    return "interior" in where.lower() or name.startswith(("v_", "int_"))


class TexturePicker(tk.Toplevel):
    def __init__(self, parent, current, title="Choose a texture", cache=None):
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        self.geometry("900x600")
        self.minsize(640, 400)
        self.cache = cache
        self.result = None        # (the choice,) once OK'd: a dict, or None for plaster
        self.ytds = []            # [(name, where)]
        self.shown_ytds = []      # those in the list box now
        self.textures = []        # [(name, w, h, png)] of the open dictionary
        self.images = []          # PhotoImages, kept alive
        self.txd = ""             # the open dictionary
        self.chosen = None        # (txd, texture)
        self._waiting = None      # (what, give up at ms, after id)
        txd, name, size = walls.surface(current)
        if txd:
            self.chosen = (txd, name)

        top = ttk.Frame(self, padding=(8, 8, 8, 0))
        top.pack(fill="x")
        ttk.Label(top, text="Find texture file:").pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self._filter())
        e = ttk.Entry(top, textvariable=self.search, width=28)
        e.pack(side="left", padx=4)
        e.focus_set()
        self.interiors = tk.BooleanVar(value=True)
        ttk.Checkbutton(top, text="Interiors only", variable=self.interiors,
                        command=self._filter).pack(side="left", padx=8)
        ttk.Button(top, text="Reload list", command=self._reload).pack(side="right")

        mid = ttk.PanedWindow(self, orient="horizontal")
        mid.pack(fill="both", expand=True, padx=8, pady=8)
        left = ttk.Frame(mid)
        self.list = tk.Listbox(left, exportselection=False, width=30, activestyle="none")
        sb = ttk.Scrollbar(left, command=self.list.yview)
        self.list.config(yscrollcommand=sb.set)
        self.list.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.list.bind("<<ListboxSelect>>", lambda e: self._open_selected())
        mid.add(left, weight=1)
        right = ttk.Frame(mid)
        self.grid_canvas = tk.Canvas(right, background="#2b2b2b", highlightthickness=0)
        gsb = ttk.Scrollbar(right, command=self.grid_canvas.yview)
        self.grid_canvas.config(yscrollcommand=gsb.set)
        self.grid_canvas.pack(side="left", fill="both", expand=True)
        gsb.pack(side="left", fill="y")
        self.grid_canvas.bind("<Configure>", lambda e: self._draw_grid())
        self.grid_canvas.bind("<MouseWheel>", lambda e: self.grid_canvas.yview_scroll(
            -1 if e.delta > 0 else 1, "units"))
        mid.add(right, weight=3)

        bottom = ttk.Frame(self, padding=(8, 0, 8, 8))
        bottom.pack(fill="x")
        self.status = ttk.Label(bottom, foreground="#666")
        self.status.pack(side="top", fill="x", pady=(0, 6))
        ttk.Label(bottom, text="Repeats every").pack(side="left")
        self.size = tk.StringVar(value=f"{size:g}")
        ttk.Entry(bottom, textvariable=self.size, width=6).pack(side="left", padx=4)
        ttk.Label(bottom, text="m").pack(side="left")
        ttk.Button(bottom, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(bottom, text="OK", command=self._ok).pack(side="right", padx=4)
        ttk.Button(bottom, text="Use MLO Studio plaster", command=self._plaster).pack(side="right", padx=12)
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self._ok())
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        self._load_ytds()
        self.grab_set()

    # ---- the list of dictionaries
    def _load_ytds(self):
        found = cwview.read_ytds(self.cache)
        if found is not None:
            self.ytds = found
            self._filter()
            if self.chosen:
                self._open(self.chosen[0])
            return
        if not cwview.request_ytds(self.cache):
            self._say("The 3D view lists the game's textures: open it (View menu), wait for "
                      "the world to load, then Reload list.")
            return
        self._say("Asking the 3D view for the game's texture files...")
        self._wait("ytds", self._load_ytds_done)

    def _load_ytds_done(self):
        found = cwview.read_ytds(self.cache)
        if found is None:
            return False
        self.ytds = found
        self._say(f"{len(found)} texture files. Pick one to see its textures.")
        self._filter()
        if self.chosen:
            self._open(self.chosen[0])
        return True

    def _reload(self):
        self.ytds = []
        self._filter()
        if not cwview.request_ytds(self.cache):
            self._say("The 3D view isn't running: open it (View menu) first.")
            return
        self._say("Asking the 3D view for the game's texture files...")
        self._wait("ytds", self._load_ytds_done)

    def _filter(self):
        q = self.search.get().strip().lower()
        only = self.interiors.get()
        self.shown_ytds = [n for n, where in self.ytds
                           if q in n and (not only or interior_ytd(n, where))]
        self.list.delete(0, "end")
        if self.shown_ytds:
            self.list.insert("end", *self.shown_ytds)
        if self.txd in self.shown_ytds:
            i = self.shown_ytds.index(self.txd)
            self.list.selection_set(i)
            self.list.see(i)

    def _open_selected(self):
        sel = self.list.curselection()
        if sel:
            self._open(self.shown_ytds[sel[0]])

    # ---- one dictionary's textures
    def _open(self, txd):
        self.txd = txd
        self.textures = []
        self._draw_grid()
        if txd in self.shown_ytds:
            i = self.shown_ytds.index(txd)
            self.list.selection_clear(0, "end")
            self.list.selection_set(i)
            self.list.see(i)
        if self._show_textures():
            return
        if not cwview.request_textures(txd, self.cache):
            self._say("The 3D view makes the previews: open it (View menu) first.")
            return
        self._say(f"Loading {txd}...")
        self._wait("textures", self._show_textures)

    def _show_textures(self):
        found = cwview.read_textures(self.txd, self.cache)
        if found is None:
            return False
        self.textures = found
        self._say(f"{self.txd}: {len(found)} textures." if found
                  else f"{self.txd} has no textures the 3D view could read.")
        self._draw_grid()
        return True

    def _draw_grid(self):
        c = self.grid_canvas
        c.delete("all")
        self.images = []
        cols = max(1, c.winfo_width() // CELL)
        for i, (name, w, h, png) in enumerate(self.textures):
            x, y = (i % cols) * CELL + CELL // 2, (i // cols) * (CELL + 14 * NAME_ROWS) + 8
            tag = f"t{i}"
            if self.chosen == (self.txd, name):
                c.create_rectangle(x - CELL // 2 + 2, y - 4, x + CELL // 2 - 2, y + CELL - 4 + 14 * NAME_ROWS,
                                   outline="#4a9eff", width=2)
            img = self._image(png)
            if img is not None:
                self.images.append(img)
                c.create_image(x, y + 48, image=img, tags=tag)
            else:
                c.create_rectangle(x - 40, y + 8, x + 40, y + 88, outline="#666", tags=tag)
            c.create_text(x, y + 100, text=name, fill="#ddd", width=CELL - 8, anchor="n",
                          font=("Segoe UI", 8), tags=tag)
            c.tag_bind(tag, "<Button-1>", lambda e, n=name: self._choose(n))
            c.tag_bind(tag, "<Double-Button-1>", lambda e, n=name: (self._choose(n), self._ok()))
        rows = (len(self.textures) + cols - 1) // cols
        c.config(scrollregion=(0, 0, cols * CELL, rows * (CELL + 14 * NAME_ROWS) + 8))

    @staticmethod
    def _image(png):
        if not png:
            return None
        try:
            return tk.PhotoImage(file=png)
        except tk.TclError:
            return None

    def _choose(self, name):
        self.chosen = (self.txd, name)
        size = next(((w, h) for n, w, h, _ in self.textures if n == name), None)
        self._say(f"{name} from {self.txd}" + (f"  ({size[0]} x {size[1]})" if size else ""))
        self._draw_grid()

    # ---- waiting for the add-on
    def _wait(self, what, check):
        self._stop_waiting()
        give_up = self.tk.call("clock", "milliseconds") + WAIT

        def tick():
            if not self.winfo_exists():
                return
            if check():
                self._waiting = None
                return
            if self.tk.call("clock", "milliseconds") > give_up:
                self._waiting = None
                self._say("The 3D view didn't answer. Is the world still loading? Try again "
                          "once it has.")
                return
            self._waiting = (what, self.after(POLL, tick))
        self._waiting = (what, self.after(POLL, tick))

    def _stop_waiting(self):
        if self._waiting:
            self.after_cancel(self._waiting[1])
            self._waiting = None

    def _say(self, text):
        self.status.config(text=text)

    # ---- the answer
    def _size(self):
        try:
            v = float(self.size.get().replace(",", "."))
        except ValueError:
            v = 0
        if v <= 0:
            self._say("'Repeats every' must be a number of metres above 0.")
            return None
        return v

    def _ok(self):
        size = self._size()
        if size is None:
            return
        if not self.chosen:
            self._say("Click a texture first (or Use MLO Studio plaster).")
            return
        # Where its dictionary is in the game's files: painting the game's own
        # building copies the texture in (buildings.paint_model_xml).
        where = dict(self.ytds).get(self.chosen[0], "")
        self.result = ({"txd": self.chosen[0], "name": self.chosen[1], "size": size,
                        **({"ytd": where} if where else {})},)
        self.destroy()

    def _plaster(self):
        size = self._size()
        if size is None:
            return
        self.result = (None if size == 1.0 else {"size": size},)
        self.destroy()

    def destroy(self):
        self._stop_waiting()
        super().destroy()


def choose(parent, current, title="Choose a texture", cache=None):
    """Shows the picker. Returns (the new choice,) or None if cancelled."""
    d = TexturePicker(parent, current, title, cache)
    parent.wait_window(d)
    return d.result
