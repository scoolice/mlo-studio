"""MLO Studio main window."""
from __future__ import annotations

import dataclasses
import math
import os
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import ttk, filedialog, messagebox, simpledialog

from .model import (Building, BoxArea, BuildingMove, Project, Room, Portal, Opening, Entity, EntitySet,
                    TextureArea,
                    LIMBO, UNLISTED, example_project)
from .canvas import PlanCanvas, move_offset
from .elevation import ElevationCanvas
from .xmlgen import build_ytyp, build_ymap, ymap_name, ytyp_name
from .packager import build_resource, CONVERTED_PREFIX
from . import (buildings, cwconvert, cwview, gamefiles, meshgen, propbrowser, setup_check, texpicker,
               walls)
from .validate import validate_project, scan_resource, ERROR, WARN, INFO, NAME_RE
from .cwbridge import read_mlo_names, import_ytyp, apply_ymap_placement, parse_coords
from .history import History

APP_NAME = "MLO Studio"
TIMECYCLE_EXAMPLES = ["int_GasStation", "int_Hospital_Blue", "INT_garage",
                      "int_motelroom", "int_clotheslow_large", "INT_NO_fogALPHA"]
TOOLS = [("select", "Select / move  (S)"), ("room", "Draw room  (R)"),
         ("portal", "Draw portal  (P)"), ("opening", "Draw opening  (O)"),
         ("area", "Draw texture area  (T)"), ("move", "Move part of a building  (M)"),
         ("entity", "Place entity  (E)")]
TOOL_KEYS = {"s": "select", "r": "room", "p": "portal", "o": "opening", "t": "area", "m": "move",
             "e": "entity"}
AREA_TARGET_LABELS = {"walls": "Walls", "floor": "Floors", "ceiling": "Ceilings",
                      "exterior": "Outside walls", "building": "Game building"}


def area_paints(a) -> str:
    """What a texture area paints, in words: "Walls + ceilings"."""
    names = [AREA_TARGET_LABELS[k] for k in AREA_TARGET_LABELS if k in a.targets]
    return " + ".join([names[0]] + [n.lower() for n in names[1:]]) if names else "Nothing"
SEV_ICON = {ERROR: "✖ error", WARN: "⚠ warning", INFO: "ℹ info"}
# What each of the three 2D squares of the four views can show (the fourth
# is CodeWalker's 3D view). The front and side views can be seen from
# either side.
VIEW_NAMES = {"top": "Top", "front": "Front", "back": "Back", "left": "Left side",
              "right": "Right side"}
DEFAULT_SQUARES = ["top", "front", "right"]  # top left, top right, bottom left
SQUARE_GRID = [  # row, column, padx, pady
    (0, 0, (0, 1), (0, 1)), (0, 1, (1, 0), (0, 1)), (1, 0, (0, 1), (1, 0))]
MENU_GAP = 36  # px: the views' own labels go below their square's menu

HELP_TEXT = {
    "room": "Rooms are boxes the game uses to decide what to draw. Make each one "
            "match a real room in your model. Rooms must not overlap. Tick 'Build "
            "walls, floor and ceiling' and MLO Studio makes them; cut doorways and "
            "windows with the opening tool (O).",
    "portal": "Portals are the openings (doors, windows, archways) between rooms, or "
              "between a room and the outside. The game only draws what you can see "
              "through portals. Draw them exactly on the shared wall.",
    "opening": "An opening is a hole MLO Studio cuts in the walls a room builds: a "
               "doorway, or a window (raise its Bottom Z). Size it to fit your door, then "
               "add a portal over it so the game draws the other side. Deeper than the "
               "wall, it gets a frame that sticks out both sides (e.g. for a garage "
               "door's roller). On one of the game's buildings, it cuts a hole through "
               "everything inside its box: make it deep enough to go through the wall.",
    "area": "A texture area repaints part of the walls, floors or ceilings MLO Studio "
            "builds: whatever of them is inside its box gets its texture. E.g. tiles on "
            "the lower walls: draw it over the room, paint Walls, Top Z 1.2 above the "
            "floor. Select it by its edge; where areas overlap, the later one wins.",
    "move": "A move box moves part of the game's buildings: whatever of their models "
            "and collision is inside the box moves by Move X / Y / Z, as one piece. "
            "Round it, a band Edge blend wide stretches so nothing tears; past that "
            "nothing changes. E.g. a door too low: box the whole door and frame (Bottom Z "
            "/ Top Z in a side view) and Move Z up. Moves happen before openings cut, "
            "so draw those where things end up.",
    "building": "One of the game's own buildings, around your interior. Openings drawn "
                "on its walls cut doorways and windows through it and its collision. "
                "The build then includes cut copies of its files, with the game's names, "
                "so they replace the game's. It can't be moved.",
    "entity": "Entities are the models placed inside the interior: your shell "
              "(walls/floor) and props. The archetype is the model name (file name "
              "without .ydr). Entities in an entity set can be toggled by scripts.",
    "project": "Click empty space to see these settings. Position is where the "
               "interior's origin (0,0,0) goes in the GTA world - get it from "
               "CodeWalker or an in-game coords script.",
}


class PropsPanel(ttk.Frame):
    """Form editor for the selected object (or the project when nothing is selected)."""

    def __init__(self, master, app):
        super().__init__(master, padding=8)
        self.app = app
        self.vars = {}
        self.shown = {}  # text last put in each field, to spot real edits
        self.obj = "unset"

    # field spec: (label, attr, kind, extra)
    def _spec(self, obj):
        p = self.app.project
        if isinstance(obj, Room):
            return "Room", "room", [
                ("Name", "name", "str", None),
                ("Locked", "locked", "bool", None),
                ("West X", "x1", "float", None), ("South Y", "y1", "float", None),
                ("East X", "x2", "float", None), ("North Y", "y2", "float", None),
                ("Floor Z", "z1", "float", None), ("Ceiling Z", "z2", "float", None),
                ("Timecycle", "timecycle", "combo_free", TIMECYCLE_EXAMPLES),
                ("Floor level", "floor_id", "int", None),
                ("Build walls, floor and ceiling", "make_walls", "bool", None),
                ("Walls texture", "walls_tex", "texture", None),
                ("Floor texture", "floor_tex", "texture", None),
                ("Ceiling texture", "ceiling_tex", "texture", None),
                ("Flags (advanced)", "flags", "int", None),
            ]
        if isinstance(obj, Portal):
            rooms = [(p.room_label(LIMBO), LIMBO)] + [(r.name, r.id) for r in p.rooms]
            return "Portal", "portal", [
                ("Locked", "locked", "bool", None),
                ("From room", "room_from", "choice", rooms),
                ("To room", "room_to", "choice", rooms),
                ("Width (m)", "width", "float", None), ("Height (m)", "height", "float", None),
                ("Start X", "x1", "float", None), ("Start Y", "y1", "float", None),
                ("End X", "x2", "float", None), ("End Y", "y2", "float", None),
                ("Bottom Z", "z1", "float", None), ("Top Z", "z2", "float", None),
                ("Flip facing", "flip", "bool", None),
                ("Flags (advanced)", "flags", "int", None),
            ]
        if isinstance(obj, TextureArea):
            return "Texture area", "area", [
                ("Name (optional)", "name", "str", None),
                ("Locked", "locked", "bool", None),
                ("Paints", "targets", "checks", [(l, k) for k, l in AREA_TARGET_LABELS.items()]),
                ("Texture", "tex", "texture", None),
                ("West X", "x1", "float", None), ("South Y", "y1", "float", None),
                ("East X", "x2", "float", None), ("North Y", "y2", "float", None),
                ("Bottom Z", "z1", "float", None), ("Top Z", "z2", "float", None),
            ]
        if isinstance(obj, BuildingMove):
            return "Move box", "move", [
                ("Name (optional)", "name", "str", None),
                ("Locked", "locked", "bool", None),
                ("Move X (m)", "dx", "float", None), ("Move Y (m)", "dy", "float", None),
                ("Move Z (m)", "dz", "float", None),
                ("Edge blend (m)", "blend", "float", None),
                ("West X", "x1", "float", None), ("South Y", "y1", "float", None),
                ("East X", "x2", "float", None), ("North Y", "y2", "float", None),
                ("Bottom Z", "z1", "float", None), ("Top Z", "z2", "float", None),
            ]
        if isinstance(obj, Opening):
            return "Opening", "opening", [
                ("Locked", "locked", "bool", None),
                ("Width (m)", "width", "float", None), ("Height (m)", "height", "float", None),
                ("Depth (m)", "depth", "float", None),
                ("Bottom Z", "bottom", "float", None),
                ("Start X", "x1", "float", None), ("Start Y", "y1", "float", None),
                ("End X", "x2", "float", None), ("End Y", "y2", "float", None),
            ]
        if isinstance(obj, Building):
            return "Game building", "building", [("Name", "name", "str", None)]
        if isinstance(obj, Entity):
            sets = [("(none - always shown)", "")] + [(s.name, s.name) for s in p.entity_sets]
            rooms = ([("(auto - by position)", "auto"), (p.room_label(LIMBO), LIMBO)]
                     + [(r.name, r.id) for r in p.rooms])
            if obj.room == UNLISTED:  # imported doors etc. that belong to no room
                label = "(no room - on a portal)" if p.entity_portal(obj) else "(no room)"
                rooms.insert(0, (label, UNLISTED))
            fields = [
                ("Locked", "locked", "bool", None),
                ("Model (archetype)", "archetype", "archetype", None),
                ("X", "x", "float", None), ("Y", "y", "float", None),
                ("Z", "z", "float", None),
                ("Heading (deg)", "heading", "float", None),
                ("Room", "room", "choice", rooms),
                ("Entity set", "entity_set", "choice", sets),
                ("LOD distance", "lod_dist", "float", None),
                ("Flags (advanced)", "flags", "int", None),
            ]
            if walls.wall_of(p, obj) is not None:  # a wall MLO Studio makes: its type's size
                at = fields.index(("Heading (deg)", "heading", "float", None)) + 1
                fields[at:at] = [("Lean, around its length (deg)", "rot_x", "float", None),
                                 ("Tip, around its width (deg)", "rot_y", "float", None)]
                fields += [("Wall width (m)", "wt_width", "float", None),
                           ("Wall height (m)", "wt_height", "float", None),
                           ("Wall thickness (m)", "wt_thickness", "float", None)]
            return "Entity", "entity", fields
        return "Project", "project", [
            ("MLO name", "name", "str", None),
            ("Resource name", "resource_name", "str", None),
            ("World X", "pos_x", "float", None), ("World Y", "pos_y", "float", None),
            ("World Z", "pos_z", "float", None),
            ("Heading (deg)", "heading", "float", None),
            ("LOD distance", "lod_dist", "float", None),
            ("Assets folder", "assets_folder", "folder", None),
            ("Wall thickness (m)", "wall_thickness", "float", None),
            ("Outside texture", "exterior_tex", "texture", None),
        ]

    def show(self, obj):
        if obj is self.obj:
            self.refresh_values()
            return
        self.obj = obj
        for w in self.winfo_children():
            w.destroy()
        self.vars = {}
        self.shown = {}
        title, help_key, fields = self._spec(obj)
        ttk.Label(self, text=title, font=("Segoe UI", 12, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(self, text=HELP_TEXT[help_key], wraplength=300, foreground="#666",
                  justify="left").grid(row=1, column=0, columnspan=3, sticky="w", pady=(2, 8))
        row = 2
        for label, attr, kind, extra in fields:
            ttk.Label(self, text=label).grid(row=row, column=0, sticky="w", pady=2)
            self._make_field(row, attr, kind, extra)
            row += 1
        self.columnconfigure(1, weight=1)

        if isinstance(obj, Portal):
            ttk.Button(self, text="Auto-detect rooms from position",
                       command=self._redetect).grid(row=row, column=0, columnspan=3,
                                                    sticky="ew", pady=(8, 0))
            ttk.Button(self, text="Fit to the opening here",
                       command=lambda: self.app.fit_portal_to_opening(obj)).grid(
                row=row + 1, column=0, columnspan=3, sticky="ew", pady=(4, 0))
            row += 2
        if isinstance(obj, Room):
            if obj.outline is None:
                ttk.Button(self, text="Change its shape (move its corners)",
                           command=lambda: self.app.shape_room(obj)).grid(
                    row=row, column=0, columnspan=3, sticky="ew", pady=(8, 0))
            else:
                ttk.Label(self, wraplength=300, foreground="#666", justify="left", text=(
                    "Drag a corner to move it. Drag the dot in the middle of a side to add "
                    "a corner there. Double-click a corner to remove it. The game gets the "
                    "box around the shape; walls, floor and ceiling follow the shape.")).grid(
                    row=row, column=0, columnspan=3, sticky="w", pady=(8, 0))
                ttk.Button(self, text="Make it a plain box again",
                           command=lambda: self.app.unshape_room(obj)).grid(
                    row=row + 1, column=0, columnspan=3, sticky="ew", pady=(4, 0))
                row += 1
            row += 1
        if isinstance(obj, Building):
            lines = ["Models (cut where openings reach them):"]
            lines += [f"  {m.archetype}" for m in buildings.cut_models(obj)]
            lines += ["Collision files:"] + [f"  {buildings.file_name(c)}" for c in obj.collisions]
            if not obj.collisions:
                lines.append("  (none found: you'd still bump into the wall)")
            cut = len(buildings.cut_boxes(self.app.project, obj))
            lines.append(f"Openings reaching it: {cut}")
            lines.append(f"Move boxes moving it: {len(buildings.moving(self.app.project, obj))}")
            ttk.Label(self, text="\n".join(lines), foreground="#666", justify="left").grid(
                row=row, column=0, columnspan=3, sticky="w", pady=(8, 0))
            row += 1
        if isinstance(obj, Opening):
            ttk.Button(self, text="Add a portal over this opening",
                       command=lambda: self.app.add_portal_over(obj)).grid(
                row=row, column=0, columnspan=3, sticky="ew", pady=(8, 0))
            row += 1
        if isinstance(obj, Entity):
            self.room_info = ttk.Label(self, foreground="#666")
            self.room_info.grid(row=row, column=0, columnspan=3, sticky="w", pady=(6, 0))
            row += 1
            if walls.wall_of(self.app.project, obj) is not None:
                same = sum(1 for e in self.app.project.entities
                           if e.archetype.lower() == obj.archetype.lower())
                note = ("Doors and windows are openings: draw them on the wall with the "
                        "opening tool (O). The wall's size belongs to its wall type, "
                        f"'{obj.archetype}'" + (f", shared by {same} placed walls: changing "
                                                "them changes all of them." if same > 1 else "."))
                ttk.Label(self, text=note, wraplength=300, foreground="#666", justify="left").grid(
                    row=row, column=0, columnspan=3, sticky="w", pady=(6, 0))
                ttk.Button(self, text="Make this wall its own type",
                           command=lambda: self.app.split_wall_type(obj)).grid(
                    row=row + 1, column=0, columnspan=3, sticky="ew", pady=(4, 0))
                row += 2
        if obj is None:
            ttk.Button(self, text="Pick position in the 3D view",
                       command=self.app.pick_position).grid(row=row, column=0, columnspan=3,
                                                            sticky="ew", pady=(8, 0))
            row += 1
            pos = ttk.Frame(self)
            pos.grid(row=row, column=0, columnspan=3, sticky="ew", pady=(4, 0))
            ttk.Button(pos, text="Paste position from CodeWalker",
                       command=self.app.paste_position).pack(side="left", fill="x", expand=True)
            ttk.Button(pos, text="Copy position",
                       command=self.app.copy_position).pack(side="left", padx=(4, 0))
            row += 1
            self._entity_sets_editor(row)
            self._walls_editor(row + 5)
        if obj is not None:
            ttk.Button(self, text="Delete  (Del)", command=self.app.delete_selected).grid(
                row=row + 1, column=0, columnspan=3, sticky="ew", pady=(14, 0))
        self.refresh_values()

    def _make_field(self, row, attr, kind, extra):
        if kind == "bool":
            v = tk.BooleanVar()
            ttk.Checkbutton(self, variable=v, command=lambda: self._apply(attr, kind)).grid(
                row=row, column=1, sticky="w")
        elif kind == "choice":
            v = tk.StringVar()
            cb = ttk.Combobox(self, textvariable=v, values=[l for l, _ in extra], state="readonly")
            cb.grid(row=row, column=1, columnspan=2, sticky="ew")
            cb.bind("<<ComboboxSelected>>", lambda e: self._apply(attr, kind, extra))
        elif kind == "combo_free":
            v = tk.StringVar()
            cb = ttk.Combobox(self, textvariable=v, values=extra)
            cb.grid(row=row, column=1, columnspan=2, sticky="ew")
            cb.bind("<<ComboboxSelected>>", lambda e: self._apply(attr, kind))
            cb.bind("<Return>", lambda e: self._apply(attr, kind))
            cb.bind("<FocusOut>", lambda e: self._apply(attr, kind))
        elif kind == "checks":  # some of a few things (a list of their keys)
            v = {}
            box = ttk.Frame(self)
            box.grid(row=row, column=1, columnspan=2, sticky="w")
            for i, (label, key) in enumerate(extra):
                v[key] = tk.BooleanVar()
                ttk.Checkbutton(box, text=label, variable=v[key],
                                command=lambda: self._apply(attr, kind, extra)).grid(
                    row=i // 2, column=i % 2, sticky="w", padx=(0, 8))
        elif kind == "texture":  # a game texture, chosen in the picker
            v = tk.StringVar()
            ttk.Label(self, textvariable=v, wraplength=180).grid(row=row, column=1, sticky="w")
            ttk.Button(self, text="...", width=3,
                       command=lambda: self._choose_texture(attr)).grid(row=row, column=2)
        else:
            v = tk.StringVar()
            ent = ttk.Entry(self, textvariable=v)
            ent.grid(row=row, column=1, sticky="ew", columnspan=1 if kind in ("folder", "archetype") else 2)
            if kind == "archetype":  # typed, or chosen from the game's props
                ttk.Button(self, text="...", width=3,
                           command=lambda: self.app.browse_props(change=self._target())).grid(
                    row=row, column=2)
            ent.bind("<Return>", lambda e: self._apply(attr, kind))
            ent.bind("<FocusOut>", lambda e: self._apply(attr, kind))
            if kind == "folder":
                ttk.Button(self, text="...", width=3,
                           command=lambda: self._browse(attr)).grid(row=row, column=2)
        self.vars[attr] = (v, kind, extra)

    def _target(self):
        return self.app.project if self.obj is None else self.obj

    # A placed wall's "wt_..." fields are its wall type's settings
    # (Project.walls), shared by every wall of that type.
    def _get(self, t, attr):
        if not attr.startswith("wt_"):
            return getattr(t, attr)
        return self.app.project.walls[self._wall_type(t)][attr[3:]]

    def _set(self, t, attr, value) -> bool:
        """Sets a field; False if the value isn't allowed (nothing changed)."""
        if not attr.startswith("wt_"):
            setattr(t, attr, value)
            return True
        name = self._wall_type(t)
        new = dict(self.app.project.walls[name], **{attr[3:]: value})
        try:
            meshgen.Wall(**new).check()
        except ValueError as ex:
            self.app.set_status(f"Not changed: {ex}")
            return False
        self.app.project.walls[name] = new
        return True

    def _wall_type(self, e):
        return next(n for n in self.app.project.walls if n.lower() == e.archetype.lower())

    def refresh_values(self):
        t = self._target()
        for attr, (v, kind, extra) in self.vars.items():
            val = self._get(t, attr)
            if kind == "texture":
                v.set(texpicker.describe(val))
                continue
            if kind == "checks":
                for key, var in v.items():
                    var.set(key in val)
                continue
            if val is None:  # e.g. a wall's door position, just after the door went
                v.set("")
                continue
            if kind == "choice":
                lab = next((l for l, k in extra if k == val), "")
                v.set(lab)
            elif kind == "bool":
                v.set(bool(val))
            elif kind == "float":
                # Full precision: a rounded display would edit the value on focus-out.
                short = f"{val:g}"
                v.set(short if float(short) == val else repr(float(val)))
            else:
                v.set(str(val))
            self.shown[attr] = v.get()
        if isinstance(self.obj, Entity) and hasattr(self, "room_info"):
            p = self.app.project
            self.room_info.config(text="Ends up in room: "
                                  + p.room_label(p.entity_room_id(self.obj)))

    def _apply(self, attr, kind, extra=None):
        t = self._target()
        v = self.vars[attr][0]
        if kind == "texture":
            return  # changed only through the picker
        if kind == "checks":
            new = [k for _, k in extra if v[k].get()]
            if not new:
                self.app.set_status("Not changed: tick at least one thing for it to paint.")
                self.refresh_values()
            elif new != self._get(t, attr):
                self._set(t, attr, new)
                self.app.changed()
                self.refresh_values()
            return
        if kind not in ("bool", "choice") and v.get() == self.shown.get(attr):
            return  # nothing typed: leaving a field must not change anything
        try:
            if kind == "float":
                new = float(v.get().replace(",", "."))
            elif kind == "int":
                new = int(v.get())
            elif kind == "bool":
                new = bool(v.get())
            elif kind == "choice":
                new = next(k for l, k in extra if l == v.get())
            else:
                new = v.get().strip()
        except (ValueError, StopIteration):
            self.refresh_values()
            return
        if self._get(t, attr) == new:
            return
        if not self._set(t, attr, new):
            self.refresh_values()
            return
        if isinstance(t, (Room, BoxArea)):
            t.normalize()
        if isinstance(t, Entity) and attr == "archetype":
            self.app.last_archetype = new
        if isinstance(t, Portal) and attr in ("x1", "y1", "x2", "y2", "z1", "z2", "width", "height"):
            self.app.project.portal_moved(t)
        self.app.changed()
        self.refresh_values()

    def _browse(self, attr):
        d = filedialog.askdirectory(title="Folder with your .ydr / .ybn / .ytd files")
        if d:
            self.vars[attr][0].set(d)
            self._apply(attr, "folder")

    def _choose_texture(self, attr):
        t = self._target()
        if isinstance(t, TextureArea):
            n = self.app.project.texture_areas.index(t) + 1
            where = f"texture area T{n} ({area_paints(t).lower()})"
        else:
            what = {"walls_tex": "walls", "floor_tex": "floor", "ceiling_tex": "ceiling",
                    "exterior_tex": "outside walls"}[attr]
            where = f"{t.name}'s {what}" if isinstance(t, Room) else f"the {what}"
        got = texpicker.choose(self.app, getattr(t, attr), title=f"Texture for {where}")
        if got is None or got[0] == getattr(t, attr):
            return
        setattr(t, attr, got[0])
        self.app.changed()
        self.refresh_values()

    def _redetect(self):
        self.app.project.detect_portal_rooms(self.obj)
        self.app.changed()
        self.refresh_values()

    # --- entity sets (project view) ---
    def _entity_sets_editor(self, row):
        ttk.Separator(self).grid(row=row, column=0, columnspan=3, sticky="ew", pady=10)
        ttk.Label(self, text="Entity sets", font=("Segoe UI", 10, "bold")).grid(
            row=row + 1, column=0, columnspan=3, sticky="w")
        ttk.Label(self, wraplength=300, foreground="#666", justify="left",
                  text="Groups of props scripts can switch on/off (e.g. 'upgrade_1'). "
                       "Ticked sets are on by default.").grid(
            row=row + 2, column=0, columnspan=3, sticky="w")
        box = ttk.Frame(self)
        box.grid(row=row + 3, column=0, columnspan=3, sticky="ew")
        for s in self.app.project.entity_sets:
            f = ttk.Frame(box)
            f.pack(fill="x")
            var = tk.BooleanVar(value=s.default_on)
            ttk.Checkbutton(f, text=s.name, variable=var,
                            command=lambda s=s, var=var: self._toggle_set(s, var)).pack(side="left")
            ttk.Button(f, text="remove", width=7,
                       command=lambda s=s: self._remove_set(s)).pack(side="right")
        add = ttk.Frame(self)
        add.grid(row=row + 4, column=0, columnspan=3, sticky="ew", pady=4)
        nv = tk.StringVar()
        ttk.Entry(add, textvariable=nv).pack(side="left", fill="x", expand=True)
        ttk.Button(add, text="Add set", command=lambda: self._add_set(nv.get())).pack(side="left")

    def _walls_editor(self, row):
        ttk.Separator(self).grid(row=row, column=0, columnspan=3, sticky="ew", pady=10)
        ttk.Label(self, text="Walls", font=("Segoe UI", 10, "bold")).grid(
            row=row + 1, column=0, columnspan=3, sticky="w")
        ttk.Label(self, wraplength=300, foreground="#666", justify="left",
                  text="Walls MLO Studio makes for you, with a doorway if you like: their "
                       "model and collision are built with the interior. Make a wall type, "
                       "then Place it like a prop and turn it with its Heading.").grid(
            row=row + 2, column=0, columnspan=3, sticky="w")
        box = ttk.Frame(self)
        box.grid(row=row + 3, column=0, columnspan=3, sticky="ew")
        for name, s in self.app.project.walls.items():
            f = ttk.Frame(box)
            f.pack(fill="x", pady=1)
            ttk.Label(f, text=f"{name}  ({s['width']:g} x {s['height']:g} m)").pack(side="left")
            ttk.Button(f, text="remove", width=7,
                       command=lambda n=name: self.app.remove_wall_type(n)).pack(side="right")
            ttk.Button(f, text="edit", width=5,
                       command=lambda n=name: self.app.edit_wall_type(n)).pack(side="right")
            ttk.Button(f, text="place", width=6,
                       command=lambda n=name: self.app.place_wall(n)).pack(side="right")
        ttk.Button(self, text="Add wall type...", command=lambda: self.app.edit_wall_type(None)).grid(
            row=row + 4, column=0, columnspan=3, sticky="ew", pady=4)

    def _toggle_set(self, s, var):
        s.default_on = var.get()
        self.app.changed()

    def _add_set(self, name):
        name = name.strip()
        if name and name not in {s.name for s in self.app.project.entity_sets}:
            self.app.project.entity_sets.append(EntitySet(name))
            self.app.changed()
            self.obj = "unset"
            self.show(None)

    def _remove_set(self, s):
        p = self.app.project
        p.entity_sets.remove(s)
        for e in p.entities:
            if e.entity_set == s.name:
                e.entity_set = ""
        self.app.changed()
        self.obj = "unset"
        self.show(None)


class App(tk.Tk):
    def __init__(self, path: str | None = None):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("1360x820")
        self.minsize(1000, 600)
        try:
            ttk.Style().theme_use("vista")
        except tk.TclError:
            pass
        self.project = Project()
        self.history = History(self.project)  # undo / redo
        self.path = None
        self.dirty = False
        self.selection = None
        self.last_archetype = ""
        self.scan_issues = []
        self._issue_objs = {}
        self.settings = cwconvert.load_settings()
        self._pick_id = None  # set while waiting for a click in the 3D view
        self._building_id = None  # set while waiting for a building selected in the 3D view

        self._build_menu()
        self._build_layout()
        self._bind_keys()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        if self.four_views():
            try:
                self.state("zoomed")  # four views need the room
            except tk.TclError:
                pass
            self.after(400, self.fit_views)  # again, now the views have their full size
        self._watch_id = self.after(500, self._watch_3d)
        self._sel_poll_id = self.after(self.SELECTION_POLL, self._poll_3d_selection)
        self.after(300, self._auto_start_3d)

        if path:
            self.open_path(path)
            self.after(50, self._startup_check)
        else:
            self.after(50, self._first_run)

    # ------------------------------------------------------------ layout
    def _build_menu(self):
        m = tk.Menu(self)
        fm = tk.Menu(m, tearoff=0)
        fm.add_command(label="New", accelerator="Ctrl+N", command=self.new_project)
        fm.add_command(label="Open...", accelerator="Ctrl+O", command=self.open_dialog)
        fm.add_command(label="Open example project", command=self.open_example)
        fm.add_separator()
        fm.add_command(label="Import MLO from CodeWalker (.ytyp.xml)...", command=self.import_cw)
        fm.add_command(label="Import placement from CodeWalker (.ymap.xml)...",
                       command=self.import_cw_placement)
        fm.add_command(label="Make a copy for this location...", command=self.make_copy)
        fm.add_separator()
        fm.add_command(label="Save", accelerator="Ctrl+S", command=self.save)
        fm.add_command(label="Save as...", command=self.save_as)
        fm.add_separator()
        fm.add_command(label="Exit", command=self.on_close)
        m.add_cascade(label="File", menu=fm)

        edm = tk.Menu(m, tearoff=0)
        edm.add_command(label="Undo", accelerator="Ctrl+Z", command=self.undo)
        edm.add_command(label="Redo", accelerator="Ctrl+Y", command=self.redo)
        edm.add_separator()
        edm.add_command(label="Lock all rooms", command=lambda: self.lock_rooms(True))
        edm.add_command(label="Unlock everything", command=lambda: self.lock_rooms(False))
        edm.add_separator()
        edm.add_command(label="Delete", accelerator="Del", command=self.delete_selected)
        m.add_cascade(label="Edit", menu=edm)

        em = tk.Menu(m, tearoff=0)
        em.add_command(label="Build FiveM resource folder...", accelerator="Ctrl+B",
                       command=self.export_resource)
        em.add_separator()
        em.add_command(label="Export .ytyp.xml only...", command=lambda: self.export_xml("ytyp"))
        em.add_command(label="Export .ymap.xml only...", command=lambda: self.export_xml("ymap"))
        m.add_cascade(label="Export", menu=em)

        mm = tk.Menu(m, tearoff=0)
        mm.add_command(label="Load map image (PNG)...", command=self.load_underlay)
        mm.add_command(label="Calibrate map (2 reference points)...",
                       command=self.start_calibration)
        mm.add_command(label="Map position / scale...", command=self.underlay_settings)
        self.ul_visible_var = tk.BooleanVar(value=True)
        mm.add_checkbutton(label="Show map", variable=self.ul_visible_var,
                           command=self._toggle_underlay)
        mm.add_command(label="Remove map", command=self.remove_underlay)
        mm.add_separator()
        mm.add_command(label="How do I get a map image?", command=self.show_map_help)
        m.add_cascade(label="Map", menu=mm)

        vm = tk.Menu(m, tearoff=0)
        self.layout_var = tk.StringVar(value=self.settings.get("layout", "4"))
        vm.add_radiobutton(label="Four views (top, front, side, 3D)", value="4",
                           variable=self.layout_var, command=self._layout_changed)
        vm.add_radiobutton(label="Top view only", value="1",
                           variable=self.layout_var, command=self._layout_changed)
        vm.add_separator()
        vm.add_command(label="Show this interior in 3D", accelerator="F5",
                       command=self.view_in_codewalker)
        vm.add_command(label="Restart the 3D view", command=self.start_3d_view)
        self.start_3d_var = tk.BooleanVar(value=self.settings.get("start_3d", True))
        vm.add_checkbutton(label="Start the 3D view when MLO Studio opens",
                           variable=self.start_3d_var, command=self._start_3d_changed)
        self.live_3d_var = tk.BooleanVar(value=self.settings.get("live_3d", True))
        vm.add_checkbutton(label="Update the 3D view as I edit",
                           variable=self.live_3d_var, command=self._live_3d_changed)
        self.lock_3d_var = tk.BooleanVar(value=self.settings.get("lock_3d", False))
        vm.add_checkbutton(label="Lock the 3D view on the interior (show all rooms and portals)",
                           variable=self.lock_3d_var, command=self._lock_3d_changed)
        vm.add_separator()
        vm.add_command(label="Fit view", accelerator="F", command=self.fit_views)
        m.add_cascade(label="View", menu=vm)

        tm = tk.Menu(m, tearoff=0)
        tm.add_command(label="View in CodeWalker", accelerator="F5", command=self.view_in_codewalker)
        tm.add_command(label="Pick position in the 3D view", command=self.pick_position)
        tm.add_command(label="Add the game's building (select it in the 3D view)",
                       command=self.pick_building)
        tm.add_command(label="Browse the game's props...", accelerator="B",
                       command=self.browse_props)
        tm.add_separator()
        tm.add_command(label="Check resource folder...", command=self.scan_folder)
        tm.add_separator()
        self.auto_convert_var = tk.BooleanVar(value=self.settings.get("auto_convert", True))
        tm.add_checkbutton(label="Convert XML with CodeWalker when building",
                           variable=self.auto_convert_var, command=self._auto_convert_changed)
        tm.add_command(label="Set CodeWalker folder...", command=self.set_codewalker_folder)
        tm.add_command(label="Setup check...", command=self.show_setup_check)
        tm.add_separator()
        tm.add_command(label="Show project problems", command=lambda: self.tabs.select(self.problems_tab))
        tm.add_command(label="Fit view", accelerator="F", command=self.fit_views)
        m.add_cascade(label="Tools", menu=tm)

        hm = tk.Menu(m, tearoff=0)
        hm.add_command(label="Beginner guide", accelerator="F1", command=self.show_guide)
        hm.add_command(label="Controls", command=self.show_controls)
        m.add_cascade(label="Help", menu=hm)
        self.config(menu=m)

    def _build_layout(self):
        bar = ttk.Frame(self, padding=(6, 4))
        bar.pack(side="top", fill="x")
        ttk.Button(bar, text="Undo", width=6, command=self.undo).pack(side="left", padx=(0, 2))
        ttk.Button(bar, text="Redo", width=6, command=self.redo).pack(side="left", padx=(0, 2))
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=8)
        self.tool_var = tk.StringVar(value="select")
        for key, label in TOOLS:
            ttk.Radiobutton(bar, text=label, value=key, variable=self.tool_var,
                            style="Toolbutton", command=self._tool_changed).pack(side="left", padx=2)
        ttk.Button(bar, text="Props...  (B)", command=self.browse_props).pack(side="left", padx=2)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=8)
        ttk.Label(bar, text="Snap").pack(side="left")
        self.snap_var = tk.StringVar(value="0.25 m")
        cb = ttk.Combobox(bar, textvariable=self.snap_var, width=7, state="readonly",
                          values=["off", "0.05 m", "0.1 m", "0.25 m", "0.5 m", "1 m"])
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", self._snap_changed)
        ttk.Label(bar, text="Level").pack(side="left", padx=(10, 0))
        self.level_var = tk.StringVar(value="all")
        self.level_cb = ttk.Combobox(bar, textvariable=self.level_var, width=6, state="readonly",
                                     values=["all", "0", "1", "2", "3", "-1"])
        self.level_cb.pack(side="left", padx=4)
        self.level_cb.bind("<<ComboboxSelected>>", self._level_changed)
        ttk.Button(bar, text="Fit view", command=self.fit_views).pack(side="left", padx=8)
        self.view_btn = ttk.Button(bar, text="View in CodeWalker", command=self.view_in_codewalker)
        self.view_btn.pack(side="left", padx=2)
        self.world_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="World view (map)", variable=self.world_var,
                        command=self._world_changed).pack(side="left", padx=4)
        ttk.Button(bar, text="Build resource", command=self.export_resource).pack(side="right")
        self.problem_btn = ttk.Button(bar, text="Problems: 0",
                                      command=lambda: self.tabs.select(self.problems_tab))
        self.problem_btn.pack(side="right", padx=6)

        pw = ttk.PanedWindow(self, orient="horizontal")
        pw.pack(fill="both", expand=True)
        # Four views like Hammer: top, front, side, and CodeWalker as the 3D view.
        self.views = tk.Frame(pw, bg="#111214")
        for i in range(2):
            self.views.rowconfigure(i, weight=1, uniform="v")
            self.views.columnconfigure(i, weight=1, uniform="v")
        self.canvas = PlanCanvas(self.views, self)
        # Each square has its own front/side view, used when it doesn't show
        # the top view (there's one top view: tools, snap and level live there).
        self.elevations = [ElevationCanvas(self.views, self, v) for v in ("back", "front", "right")]
        self.front, self.side = self.elevations[1], self.elevations[2]
        saved = self.settings.get("views")
        ok = (isinstance(saved, list) and len(saved) == 3 and len(set(saved)) == 3
              and all(v in VIEW_NAMES for v in saved))
        self.squares = list(saved) if ok else list(DEFAULT_SQUARES)
        for view, elevation in zip(self.squares, self.elevations):
            if view != "top":
                elevation.set_view(view)
        self.view_menus = []
        for i in range(3):
            var = tk.StringVar(value=VIEW_NAMES[self.squares[i]])
            menu = ttk.Combobox(self.views, textvariable=var, values=list(VIEW_NAMES.values()),
                                state="readonly", width=10)
            menu.bind("<<ComboboxSelected>>", lambda _e, i=i: self._view_chosen(i))
            self.view_menus.append((menu, var))
        self._build_3d_pane(self.views)
        pw.add(self.views, weight=3)

        # Sidebar: our tabs, and below them CodeWalker's own tools panel.
        self.sidebar = ttk.PanedWindow(pw, orient="vertical")
        pw.add(self.sidebar, weight=1)
        self.tabs = ttk.Notebook(self.sidebar, width=360)
        self.sidebar.add(self.tabs, weight=1)
        self.tools_box = ttk.LabelFrame(self.sidebar, text="CodeWalker tools")
        # CodeWalker's panel goes inside tools_host: no Tk children of its own.
        self.tools_host = tk.Frame(self.tools_box)
        self.tools_host.pack(fill="both", expand=True)
        self._apply_layout()
        props_host = ttk.Frame(self.tabs)
        self.props = PropsPanel(props_host, self)
        self.props.pack(fill="both", expand=True)
        self.tabs.add(props_host, text="Properties")

        self.outline = ttk.Treeview(self.tabs, show="tree", selectmode="browse")
        self.outline.bind("<<TreeviewSelect>>", self._outline_selected)
        self.tabs.add(self.outline, text="Outline")

        self.problems_tab = ttk.Frame(self.tabs)
        self.problems = ttk.Treeview(self.problems_tab, columns=("sev",), show="tree headings",
                                     selectmode="browse")
        self.problems.heading("#0", text="Problem")
        self.problems.heading("sev", text="Severity")
        self.problems.column("#0", width=260)
        self.problems.column("sev", width=80, stretch=False)
        self.problems.tag_configure(ERROR, foreground="#c0392b")
        self.problems.tag_configure(WARN, foreground="#b9770e")
        self.problems.tag_configure(INFO, foreground="#2471a3")
        self.problems.pack(fill="both", expand=True)
        self.problems.bind("<<TreeviewSelect>>", self._problem_selected)
        self.hint = ttk.Label(self.problems_tab, wraplength=340, justify="left", padding=6)
        self.hint.pack(fill="x")
        self.tabs.add(self.problems_tab, text="Problems")

        self.status = ttk.Label(self, anchor="w", padding=(6, 2))
        self.status.pack(side="bottom", fill="x")

    def _bind_keys(self):
        self.bind_all("<Control-z>", lambda e: None if self._typing() else self.undo())
        self.bind_all("<Control-y>", lambda e: None if self._typing() else self.redo())
        self.bind_all("<Control-Z>", lambda e: None if self._typing() else self.redo())  # Ctrl+Shift+Z
        self.bind_all("<Control-s>", lambda e: self.save())
        self.bind_all("<Control-o>", lambda e: self.open_dialog())
        self.bind_all("<Control-n>", lambda e: self.new_project())
        self.bind_all("<Control-b>", lambda e: self.export_resource())
        self.bind_all("<F1>", lambda e: self.show_guide())
        self.bind_all("<F5>", lambda e: self.view_in_codewalker())
        self.bind_all("<Key>", self._on_key)
        # After a click in the 3D pane the keyboard belongs to CodeWalker
        # (another program). Coming back over MLO Studio, or clicking in it,
        # takes the keys back. Inside the 3D pane CodeWalker keeps them, so
        # moving around with WASD still works.
        self.bind_all("<Enter>", lambda e: self._take_keys_back(e, hovering=True), add="+")
        self.bind_all("<ButtonPress>", self._take_keys_back, add="+")

    def _take_keys_back(self, ev, hovering=False):
        """Gives the keyboard back to MLO Studio if CodeWalker's pane has it."""
        try:
            if self.tk.call("focus"):
                return  # MLO Studio has the keys already
            widget = str(ev.widget)
            if not cwview.window_in_front(self.tk.getint(self.tk.call("winfo", "id", widget))):
                return  # another program is in front: hovering must not pull MLO Studio forward
            if hovering and not cwview.pointer_over_own_window():
                return  # not really over MLO Studio
            # The widget MLO Studio would give the keys to (a box just
            # clicked into asks for them), or else the window itself.
            top = self.tk.call("winfo", "toplevel", widget)
            self.tk.call("focus", "-force", self.tk.call("focus", "-lastfor", top) or top)
        except (tk.TclError, ValueError, OSError):
            pass  # a widget that has just gone: nothing to do

    def _typing(self):
        w = self.focus_get()
        return isinstance(w, (ttk.Entry, tk.Entry, ttk.Combobox, tk.Text))

    def _on_key(self, ev):
        if self._typing() or ev.state & 0x4:
            return
        k = ev.keysym.lower()
        if k in TOOL_KEYS:
            self.tool_var.set(TOOL_KEYS[k])
            self._tool_changed()
        elif k == "b":
            self.browse_props()
        elif k == "delete":
            self.delete_selected()
        elif k == "escape" and self.canvas.calib_points is not None:
            self.canvas.calib_points = None
            self.redraw_views()
            self.set_status("Map calibration cancelled.")
        elif k == "escape":
            self.select(None)
            self.tool_var.set("select")
            self._tool_changed()
        elif k == "f":
            self.fit_views()

    # ------------------------------------------------------------ state
    def set_status(self, text):
        self.status.config(text=text)

    def _tool_changed(self):
        self.canvas.tool = self.tool_var.get()
        self.canvas.config(cursor="arrow" if self.canvas.tool == "select" else "crosshair")

    def _snap_changed(self, _=None):
        v = self.snap_var.get()
        self.canvas.snap = 0 if v == "off" else float(v.split()[0])

    def _level_changed(self, _=None):
        v = self.level_var.get()
        self.canvas.level = None if v == "all" else int(v)
        self.redraw_views()

    def select(self, obj, to_3d=True):
        """to_3d False: the 3D view chose it, so don't send it back there."""
        self.selection = obj
        self.props.show(obj)
        self.tabs.select(0)
        self.redraw_views()
        if to_3d:
            self._send_selection()

    SELECTION_POLL = 250  # ms between looks for selections made in the 3D view

    def _poll_3d_selection(self):
        """Selects in MLO Studio what the user selected in the 3D view
        (the add-on's watch command)."""
        try:
            if self._cw_state == "on":
                got = cwview.read_selected()
                if got is not None:
                    obj = cwview.selected_object(self.project, *got)
                    if obj is not self.selection:
                        self.select(obj, to_3d=False)
        finally:
            self._sel_poll_id = self.after(self.SELECTION_POLL, self._poll_3d_selection)

    def changed(self):
        self.history.record(self.project)  # a step to undo
        self.dirty = True
        self._update_title()
        self.refresh()
        self._schedule_live_update()

    # ------------------------------------------------------------ undo
    def undo(self):
        self._go_back(self.history.undo(), "Nothing to undo.", "Undone.")

    def redo(self):
        self._go_back(self.history.redo(), "Nothing to redo.", "Redone.")

    def _go_back(self, project, nothing, done):
        """Shows a project from the history, keeping what was selected."""
        if project is None:
            self.set_status(nothing)
            return
        sel_id = getattr(self.selection, "id", None)
        self.project = project
        self.selection = None
        if sel_id is not None:
            for obj in (project.rooms + project.portals + project.openings + project.texture_areas
                        + project.building_moves + project.entities + project.buildings):
                if obj.id == sel_id:
                    self.selection = obj
        self.props.obj = "unset"
        self.select(self.selection)
        self.dirty = self.history.dirty
        self._update_title()
        self.refresh()
        self._schedule_live_update()
        self.set_status(done)

    def lock_rooms(self, lock=True):
        """Locks every room (or unlocks everything)."""
        p = self.project
        for obj in p.rooms if lock else p.rooms + p.portals + p.openings + p.texture_areas + p.building_moves + p.entities:
            obj.locked = lock
        if lock and isinstance(self.selection, Room):
            self.selection = None
        self.props.obj = "unset"
        self.select(self.selection)
        self.changed()
        self.set_status("Rooms locked: they can't be dragged or resized. Click one and untick "
                        "Locked to move it again." if lock else "Everything unlocked.")

    def refresh(self):
        self.redraw_views()
        self.props.refresh_values()
        self._refresh_outline()
        self._refresh_problems()

    def _update_title(self):
        name = os.path.basename(self.path) if self.path else "untitled"
        self.title(f"{'*' if self.dirty else ''}{name} - {self.project.name} - {APP_NAME}")

    def delete_selected(self):
        if self.selection is None:
            return
        self.project.remove(self.selection)
        self.select(None)
        self.changed()

    # ------------------------------------------------------------ outline / problems
    def _refresh_outline(self):
        t = self.outline
        t.delete(*t.get_children())
        self._outline_objs = {}
        p = self.project
        groups = [("Rooms", p.rooms, lambda r: f"{r.name}   ({r.width:g} x {r.depth:g} m)"),
                  ("Portals", p.portals, None),
                  ("Openings", p.openings, lambda o: f"{o.width:.2f} x {o.height:.2f} m, "
                                                     f"{o.depth:.2f} m deep"),
                  ("Texture areas", p.texture_areas,
                   lambda a: f"{area_paints(a)}: {texpicker.describe(a.tex)}"),
                  ("Building moves", p.building_moves,
                   lambda m: (f"{m.name}: " if m.name else "") + move_offset(m)),
                  ("Entities", p.entities,
                   lambda e: e.archetype + (f"   [{e.entity_set}]" if e.entity_set else "")),
                  ("Game buildings", p.buildings, lambda b: b.name)]
        for title, items, fmt in groups:
            g = t.insert("", "end", text=f"{title} ({len(items)})", open=True)
            for i, obj in enumerate(items, 1):
                if fmt is None:
                    text = f"P{i}: {p.room_label(obj.room_from)} ↔ {p.room_label(obj.room_to)}"
                else:
                    text = fmt(obj)
                if obj.locked and not isinstance(obj, Building):
                    text = "[locked]  " + text
                iid = t.insert(g, "end", text=text)
                self._outline_objs[iid] = obj

    def _outline_selected(self, _=None):
        sel = self.outline.selection()
        if sel and sel[0] in self._outline_objs:
            obj = self._outline_objs[sel[0]]
            if obj is not self.selection:
                self.selection = obj
                self.props.show(obj)
                self.redraw_views()

    def _refresh_problems(self):
        issues = validate_project(self.project)
        t = self.problems
        t.delete(*t.get_children())
        self._issue_objs = {}
        order = {ERROR: 0, WARN: 1, INFO: 2}
        g = t.insert("", "end", text="Project", open=True)
        for iss in sorted(issues, key=lambda i: order[i.severity]):
            iid = t.insert(g, "end", text=iss.message, values=(SEV_ICON[iss.severity],),
                           tags=(iss.severity,))
            self._issue_objs[iid] = iss
        if not issues:
            t.insert(g, "end", text="No problems found ✔")
        if self.scan_issues:
            folder, s_issues = self.scan_issues
            g2 = t.insert("", "end", text=f"Folder: {folder}", open=True)
            for iss in sorted(s_issues, key=lambda i: order[i.severity]):
                iid = t.insert(g2, "end", text=iss.message, values=(SEV_ICON[iss.severity],),
                               tags=(iss.severity,))
                self._issue_objs[iid] = iss
        errors = sum(1 for i in issues if i.severity == ERROR)
        warns = sum(1 for i in issues if i.severity == WARN)
        self.problem_btn.config(text=f"Problems: {errors} errors, {warns} warnings")

    def _problem_selected(self, _=None):
        sel = self.problems.selection()
        iss = self._issue_objs.get(sel[0]) if sel else None
        if not iss:
            self.hint.config(text="")
            return
        self.hint.config(text=(iss.hint or iss.message))
        if iss.obj is not None and iss.obj is not self.selection:
            self.selection = iss.obj
            self.props.show(iss.obj)
            self.redraw_views()

    # ------------------------------------------------------------ files
    def _confirm_discard(self):
        if not self.dirty:
            return True
        r = messagebox.askyesnocancel(APP_NAME, "Save changes to the current project?")
        if r is None:
            return False
        if r:
            return self.save()
        return True

    def _set_project(self, project, path=None):
        converted = walls.doors_to_openings(project)  # wall types' own doors, from before openings
        self.project = project
        self.history.reset(project, saved=not converted)  # undo starts here
        self.path = path
        self.dirty = bool(converted)
        self.selection = None
        self.scan_issues = []
        self.props.obj = "unset"
        self.canvas.calib_points = None
        self.ul_visible_var.set(project.underlay_visible)
        self.world_var.set(bool(project.underlay_path))
        self.canvas.world_view = self.world_var.get()
        self.select(None)
        self.refresh()
        self._update_title()
        self.after(30, self.fit_views)
        if self._cw_state == "on":  # the 3D view is up: show this one there too
            self.after(200, lambda: self.view_in_codewalker(quiet=True))
        if converted:
            self.set_status(f"The doors of your wall types are now {converted} opening(s) in the "
                            "same places: select one to change it. Save to keep this.")

    def show_setup_check(self):
        self.wait_window(SetupDialog(self))

    def _startup_check(self):
        """Show the setup check when something required is missing."""
        if not self.settings.get("setup_check_on_start", True):
            return
        if not all(c.ok for c in setup_check.run_checks(self.settings) if c.required):
            self.show_setup_check()

    def _first_run(self):
        self._startup_check()
        if messagebox.askyesno(APP_NAME, "Welcome to MLO Studio!\n\nOpen the example "
                               "project (a small two-room shop) to see how an MLO "
                               "fits together?\n\nYou can open the beginner guide any "
                               "time with F1."):
            self.open_example()
        else:
            self._set_project(Project())

    def new_project(self):
        if self._confirm_discard():
            self._set_project(Project())

    def open_example(self):
        if self._confirm_discard():
            self._set_project(example_project())

    def open_dialog(self):
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(title="Open MLO project",
                                          filetypes=[("MLO Studio project", "*.mlo.json"),
                                                     ("JSON", "*.json"), ("All files", "*.*")])
        if path:
            self.open_path(path)

    def open_path(self, path):
        try:
            self._set_project(Project.load(path), path)
        except Exception as ex:  # noqa: BLE001 - show any load failure to the user
            messagebox.showerror(APP_NAME, f"Couldn't open {path}:\n{ex}")
            self._set_project(Project())

    def save(self):
        if not self.path:
            return self.save_as()
        try:
            self.project.save(self.path)
        except OSError as ex:
            messagebox.showerror(APP_NAME, f"Couldn't save:\n{ex}")
            return False
        self.history.mark_saved()
        self.dirty = False
        self._update_title()
        self.set_status(f"Saved {self.path}")
        return True

    def save_as(self):
        path = filedialog.asksaveasfilename(title="Save MLO project",
                                            defaultextension=".mlo.json",
                                            initialfile=f"{self.project.name}.mlo.json",
                                            filetypes=[("MLO Studio project", "*.mlo.json")])
        if not path:
            return False
        self.path = path
        return self.save()

    def on_close(self):
        if self._confirm_discard():
            self._close_3d_view()
            self.destroy()

    # ------------------------------------------------------------ export
    def _blocking_errors(self):
        errs = [i for i in validate_project(self.project) if i.severity == ERROR]
        if not errs:
            return False
        msg = "\n".join(f"• {i.message}" for i in errs[:8])
        more = f"\n...and {len(errs) - 8} more" if len(errs) > 8 else ""
        return not messagebox.askyesno(
            APP_NAME, f"The project has {len(errs)} error(s):\n\n{msg}{more}\n\n"
                      "The interior probably won't work in game. Export anyway?",
            icon="warning")

    def export_xml(self, kind):
        if self._blocking_errors():
            return
        p = self.project
        name = f"{ytyp_name(p)}.ytyp.xml" if kind == "ytyp" else f"{ymap_name(p)}.ymap.xml"
        path = filedialog.asksaveasfilename(title=f"Export {kind}", initialfile=name,
                                            defaultextension=".xml",
                                            filetypes=[("CodeWalker XML", "*.xml")])
        if not path:
            return
        text = build_ytyp(p) if kind == "ytyp" else build_ymap(p)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        self.set_status(f"Exported {path}")

    def export_resource(self):
        if self._blocking_errors():
            return
        out = filedialog.askdirectory(title="Where should the resource folder be created? "
                                            "(e.g. your server's resources folder)")
        if not out:
            return
        cw = self._codewalker_for_build()
        self.set_status("Building resource..." + (" (converting with CodeWalker)" if cw else ""))
        self.update_idletasks()
        try:
            root, log = build_resource(self.project, out, cw)
        except OSError as ex:
            messagebox.showerror(APP_NAME, f"Build failed:\n{ex}")
            return
        self.scan_issues = (root, scan_resource(root))
        self._refresh_problems()
        self.set_status(f"Built {root}")
        if any(l.startswith(CONVERTED_PREFIX) for l in log):
            tail = ("\n\nThe .ytyp and .ymap are already converted. Add your models to "
                    "stream/ and it's ready to test. NEXT_STEPS.txt has the rest.")
        elif not cw and cwconvert.supported():
            tail = ("\n\nOne manual step is left: convert the two XML files with CodeWalker "
                    "(see NEXT_STEPS.txt). Tip: Tools > Set CodeWalker folder... lets MLO "
                    "Studio do this for you.")
        else:
            tail = ("\n\nOne manual step is left: convert the two XML files with "
                    "CodeWalker. Open NEXT_STEPS.txt in the folder for how.")
        messagebox.showinfo(APP_NAME, f"Created {root}\n\n"
                            + "\n".join(f"• {l}" for l in log) + tail)

    # ------------------------------------------------------------ views
    def four_views(self):
        return self.layout_var.get() == "4"

    def shown_elevations(self):
        """The front/side views on screen now."""
        if not self.four_views():
            return []
        return [e for view, e in zip(self.squares, self.elevations) if view != "top"]

    def _square_widget(self, i):
        return self.canvas if self.squares[i] == "top" else self.elevations[i]

    def redraw_views(self):
        self.canvas.redraw()
        for e in self.shown_elevations():
            e.redraw()

    def fit_views(self):
        self.canvas.fit_view()
        for e in self.shown_elevations():
            e.fit_view()
        if self.four_views() and self._cw_state == "on" and self.project.rooms:
            # and point the 3D camera at it
            cwview.send(["frame", *(f"{v:.3f}" for v in cwview.frame(self.project))])

    def _view_chosen(self, i):
        """A square's menu: show that view there. A view another square
        already shows swaps places with this square's."""
        menu, var = self.view_menus[i]
        view = next(k for k, name in VIEW_NAMES.items() if name == var.get())
        old = self.squares[i]
        if view != old:
            for j in range(3):
                if self.squares[j] == view:
                    self.squares[j] = old
            self.squares[i] = view
            for j, (sq, elevation) in enumerate(zip(self.squares, self.elevations)):
                self.view_menus[j][1].set(VIEW_NAMES[sq])
                if sq != "top" and sq != elevation.view:
                    elevation.set_view(sq)
            self.settings["views"] = list(self.squares)
            self._save_settings()
            self._apply_layout()
            self.after(50, self._fit_new_views)
        menu.selection_clear()
        self._square_widget(i).focus_set()  # the menu mustn't keep the keys (Delete, tools)

    def _fit_new_views(self):
        for e in self.shown_elevations():
            if not e._fitted:
                e.fit_view()
        self.redraw_views()

    def _apply_layout(self):
        for w in [self.canvas] + self.elevations:
            w.grid_remove()
        if self.four_views():
            for i, (row, col, padx, pady) in enumerate(SQUARE_GRID):
                w = self._square_widget(i)
                w.grid(row=row, column=col, rowspan=1, columnspan=1, sticky="nsew",
                       padx=padx, pady=pady)
                w.label_top = MENU_GAP
                menu = self.view_menus[i][0]
                menu.place(in_=w, relx=1, x=-8, y=6, anchor="ne")
                menu.lift()
            self.pane3d.grid(row=1, column=1, sticky="nsew", padx=(1, 0), pady=(1, 0))
            if str(self.tools_box) not in self.sidebar.panes():
                self.sidebar.add(self.tools_box, weight=1)
        else:
            self.pane3d.grid_remove()
            for menu, _ in self.view_menus:
                menu.place_forget()
            if str(self.tools_box) in self.sidebar.panes():
                self.sidebar.forget(self.tools_box)
            self.canvas.label_top = 10
            self.canvas.grid(row=0, column=0, rowspan=2, columnspan=2, sticky="nsew",
                             padx=0, pady=0)

    def _layout_changed(self):
        self.settings["layout"] = self.layout_var.get()
        self._save_settings()
        self._apply_layout()
        self.after(50, self.fit_views)
        if self.four_views():
            self._auto_start_3d()

    # ------------------------------------------------------------ 3D view (CodeWalker in the 4th pane)
    def _build_3d_pane(self, parent):
        self.pane3d = tk.Frame(parent, bg="black")
        # CodeWalker's window goes inside cw_host, so cw_host must have no Tk
        # children of its own: the message sits beside it, on top.
        self.cw_host = tk.Frame(self.pane3d, bg="black")
        self.cw_host.place(relwidth=1, relheight=1)
        self.cw_msg = tk.Frame(self.pane3d, bg="#16171a")
        self.cw_msg_text = tk.Label(self.cw_msg, bg="#16171a", fg="#c8ccd4", justify="center",
                                    font=("Segoe UI", 10), wraplength=380)
        self.cw_msg_text.pack(padx=16, pady=(12, 6))
        self.cw_msg_btn = ttk.Button(self.cw_msg, text="Start 3D view", command=self.start_3d_view)
        self._cw_state = "off"   # off / starting / on
        self._cw_result = []
        self._live_id = None     # pending live update of the 3D view
        self._cw_since = 0.0
        self._cw_message("3D view\n\nCodeWalker shows your interior here. "
                         "Start it, then press F5 to show your changes.", button=True)

    def _cw_message(self, text, button=False):
        self.cw_msg_text.config(text=text)
        if button:
            self.cw_msg_btn.pack(pady=(0, 12))
        else:
            self.cw_msg_btn.pack_forget()
        self.cw_msg.place(relx=0.5, rely=0.5, anchor="center")
        self.cw_msg.lift()

    def _cw_starting(self):
        self._cw_state = "starting"
        self._cw_since = time.monotonic()
        self._cw_message("Starting CodeWalker...\n\nLoading GTA V's world can take a minute.")

    def _auto_start_3d(self):
        if (self.start_3d_var.get() and self.four_views() and self._cw_state == "off"
                and cwconvert.supported() and setup_check.find_codewalker(self.settings)):
            self.start_3d_view()

    def _live_3d_changed(self):
        self.settings["live_3d"] = self.live_3d_var.get()
        self._save_settings()

    def _lock_3d_changed(self):
        self.settings["lock_3d"] = self.lock_3d_var.get()
        self._save_settings()
        self._send_lock()
        if not self.lock_3d_var.get():
            self._send_selection()  # back to following MLO Studio's selection

    def _send_lock(self):
        """The lock keeps the whole interior selected in the 3D view, so every
        room's and portal's outline shows while things are moved."""
        if self._cw_state == "on":
            cwview.send(["lock", "1" if self.lock_3d_var.get() else "0"])

    LIVE_DELAY = 500  # ms after the last edit before the 3D view updates

    def _schedule_live_update(self):
        """After an edit, send the project to the 3D view once editing pauses."""
        if not (self._cw_state == "on" and self.live_3d_var.get()):
            return
        if self._live_id:
            self.after_cancel(self._live_id)
        self._live_id = self.after(self.LIVE_DELAY, self._live_update)

    def _live_update(self):
        self._live_id = None
        if str(self.view_btn["state"]) == "disabled":  # still sending the last one
            self._live_id = self.after(300, self._live_update)
            return
        self.view_in_codewalker(quiet=True)

    def _send_selection(self):
        """Highlight the selection in the 3D view (CodeWalker draws the box of
        a selected room or portal)."""
        if self._cw_state == "on":
            cwview.send(cwview.selection_fields(self.project, self.selection))

    def _start_3d_changed(self):
        self.settings["start_3d"] = self.start_3d_var.get()
        self._save_settings()

    def start_3d_view(self):
        if self._cw_state != "off":
            return
        if not self.four_views():
            self.layout_var.set("4")
            self._layout_changed()
            return  # that starts it
        if not cwconvert.supported():
            self._cw_message("The 3D view needs Windows and CodeWalker.")
            return
        cw = setup_check.find_codewalker(self.settings)
        if not cw:
            self._cw_message("The 3D view uses CodeWalker, which isn't set up yet.\n\n"
                             "Use Tools > Setup check... to set it up, then press Start.",
                             button=True)
            return
        self._cw_starting()
        host = self.cw_host.winfo_id()
        result = self._cw_result = []

        def work():  # may build the add-on first: keep it off the UI thread
            try:
                cwview.open_3d_view(cw, host)
            except cwview.ViewError as ex:
                result.append(str(ex))
            except Exception as ex:  # noqa: BLE001 - shown to the user
                result.append(f"Something went wrong: {ex}")

        threading.Thread(target=work, daemon=True).start()

    def _watch_3d(self):
        """Twice a second: notice CodeWalker arriving in the pane, or going."""
        try:
            if self._cw_result:
                err = self._cw_result.pop()
                self._cw_state = "off"
                self._cw_message("The 3D view couldn't start.\n\n" + err, button=True)
            child = cwview.embedded_window(self.cw_host.winfo_id())
            if child and self._cw_state != "on":
                self._cw_state = "on"
                self.cw_msg.place_forget()
                cwview.send(["tools", str(self.tools_host.winfo_id())])  # its tools panel: sidebar
                self._send_lock()
                cwview.start_watch()  # selections made in the 3D view come back
                # Show the open interior straight away (it appears once the
                # world has loaded). Quietly: a project that can't be shown
                # yet just leaves the status-bar note.
                self.after(100, lambda: self.view_in_codewalker(quiet=True))
            elif not child and self._cw_state == "on":
                self._cw_state = "off"
                self._cw_message("CodeWalker was closed.", button=True)
            elif self._cw_state == "starting" and time.monotonic() - self._cw_since > 180:
                self._cw_state = "off"
                self._cw_message("CodeWalker didn't start. Its log is in "
                                 "%TEMP%\\MLO Studio\\codewalker_addon.log.", button=True)
        finally:
            self._watch_id = self.after(500, self._watch_3d)

    def destroy(self):
        self.after_cancel(self._watch_id)
        super().destroy()

    def _close_3d_view(self):
        """Ask CodeWalker to close before its pane goes, so it shuts down
        properly instead of having its window pulled away."""
        host = self.cw_host.winfo_id()
        if not cwview.embedded_window(host) or not cwview.quit_codewalker():
            return
        self.set_status("Closing CodeWalker...")
        end = time.monotonic() + 5
        while cwview.embedded_window(host) and time.monotonic() < end:
            self.update()
            time.sleep(0.05)

    # ------------------------------------------------------------ View in CodeWalker
    def view_in_codewalker(self, quiet=False):
        """F5. quiet: started by MLO Studio itself, so problems go to the
        status bar instead of a message box."""
        if str(self.view_btn["state"]) == "disabled":
            return  # already working on it

        def tell(msg, error=False):
            if quiet:  # where the user is looking: over the 3D view
                self.set_status(msg.replace("\n", " "))
                if self._cw_state == "on":
                    cwview.say(msg)
            elif error:
                messagebox.showerror(APP_NAME, msg)
            else:
                messagebox.showinfo(APP_NAME, msg)

        if not cwconvert.supported():
            tell("Viewing in CodeWalker only works on Windows.")
            return
        cw = setup_check.find_codewalker(self.settings)
        if not cw:
            tell("CodeWalker wasn't found. Use Tools > Setup check... "
                 "to install it, or Tools > Set CodeWalker folder...")
            return
        try:
            xml_files, frame = cwview.write_xml(self.project)
            imported = self.project.imported  # read here: the worker mustn't touch the project
            snapshot = Project.from_dict(self.project.to_dict()) if self.project.buildings else None
            assets = cwview.asset_files(self.project)
        except cwview.ViewError as ex:
            tell(str(ex))
            return
        except OSError as ex:
            tell(f"Couldn't write the files for CodeWalker:\n{ex}", error=True)
            return
        # In four-view mode, a CodeWalker started from here opens in the 3D pane.
        embed = None
        if self.four_views() and cwview.embedded_window(self.cw_host.winfo_id()) == 0:
            embed = self.cw_host.winfo_id()
            if self._cw_state == "off":
                self._cw_starting()
        self.view_btn.state(["disabled"])
        self.set_status("Converting the interior for CodeWalker...")

        # The worker only stores its result; Tk calls must stay on this thread,
        # so _view_poll picks it up.
        result = []

        def work():
            try:
                cut, problem = cwview.building_xml(snapshot, cw) if snapshot else ([], "")
                msg = cwview.show(cut + xml_files, frame, cw, assets, embed,
                                  own_room_boxes=not imported)
                result.append((msg + (f" The building wasn't cut: {problem}" if problem else ""), None))
            except cwview.ViewError as ex:
                result.append((None, str(ex)))
            except Exception as ex:  # noqa: BLE001 - shown to the user, not swallowed
                result.append((None, f"Something went wrong: {ex}"))

        threading.Thread(target=work, daemon=True).start()
        self._view_poll(result, quiet)

    def _view_poll(self, result, quiet=False):
        if not result:
            self.after(200, lambda: self._view_poll(result, quiet))
            return
        msg, err = result[0]
        self.view_btn.state(["!disabled"])
        if err:
            self.set_status("Couldn't show it in CodeWalker." + (" " + err if quiet else ""))
            if not quiet:
                messagebox.showerror(APP_NAME, err)
        else:
            self.set_status(msg)
            self._send_selection()  # loading replaced the old selection: show it again

    # ------------------------------------------------------------ CodeWalker conversion
    def _codewalker_for_build(self):
        """Folder to convert with. Finds and remembers CodeWalker on first use."""
        if not (self.auto_convert_var.get() and cwconvert.supported()):
            return None
        folder = cwconvert.configured_folder(self.settings)
        if folder is None and not self.settings.get("codewalker_folder"):
            folder = cwconvert.find_codewalker()
            if folder:
                self.settings["codewalker_folder"] = folder
                self._save_settings()
        return folder

    def _save_settings(self):
        try:
            cwconvert.save_settings(self.settings)
        except OSError as ex:
            self.set_status(f"Couldn't save settings: {ex}")

    def _auto_convert_changed(self):
        self.settings["auto_convert"] = self.auto_convert_var.get()
        self._save_settings()

    def set_codewalker_folder(self):
        if not cwconvert.supported():
            messagebox.showinfo(APP_NAME, "Automatic conversion only works on Windows.")
            return
        current = self.settings.get("codewalker_folder", "")
        folder = filedialog.askdirectory(
            title="Pick your CodeWalker folder (the one with CodeWalker.exe)",
            initialdir=current if os.path.isdir(current) else None)
        if not folder:
            return
        if not cwconvert.is_codewalker_folder(folder):
            messagebox.showerror(APP_NAME, f"{cwconvert.DLL} isn't in that folder.\n\n"
                                           "Pick the folder where CodeWalker.exe is.")
            return
        self.settings["codewalker_folder"] = os.path.normpath(folder)
        self.settings["auto_convert"] = True
        self.auto_convert_var.set(True)
        self._save_settings()
        self.set_status(f"Builds will convert XML with CodeWalker from {folder}")

    def scan_folder(self):
        folder = filedialog.askdirectory(title="Pick a FiveM resource folder to check "
                                               "(the one containing fxmanifest.lua)")
        if not folder:
            return
        self.scan_issues = (folder, scan_resource(folder))
        self._refresh_problems()
        self.tabs.select(self.problems_tab)

    # ------------------------------------------------------------ world view / map
    def _world_changed(self):
        self.canvas.world_view = self.world_var.get()
        self.canvas.fit_view()

    def _toggle_underlay(self):
        self.project.underlay_visible = self.ul_visible_var.get()
        self.changed()

    def load_underlay(self):
        path = filedialog.askopenfilename(
            title="Top-down map screenshot (north up)",
            filetypes=[("Images", "*.png *.gif"), ("All files", "*.*")])
        if not path:
            return
        try:
            img = tk.PhotoImage(file=path)
        except tk.TclError as ex:
            messagebox.showerror(APP_NAME, f"Couldn't load that image:\n{ex}\n\n"
                                 "Use a PNG (Win+Shift+S screenshots save as PNG).")
            return
        p = self.project
        # Rough first placement: centred on the interior, 0.1 m per pixel.
        p.underlay_path = path
        p.underlay_mpp = 0.1
        p.underlay_x = p.pos_x - img.width() * p.underlay_mpp / 2
        p.underlay_y = p.pos_y + img.height() * p.underlay_mpp / 2
        p.underlay_visible = True
        self.ul_visible_var.set(True)
        self.world_var.set(True)
        self.canvas.world_view = True
        self.changed()
        self.canvas.fit_view()
        if messagebox.askyesno(APP_NAME, "Map loaded. Calibrate it now?\n\n"
                               "You'll click two spots on the image and type their real "
                               "GTA world coordinates (e.g. from objects selected in "
                               "CodeWalker), so the map lines up exactly."):
            self.start_calibration()

    def start_calibration(self):
        if not self.project.underlay_path or self.canvas.underlay_image() is None:
            messagebox.showinfo(APP_NAME, "Load a map image first (Map > Load map image).")
            return
        self.world_var.set(True)
        self.canvas.world_view = True
        self.project.underlay_visible = True
        self.ul_visible_var.set(True)
        self.canvas.calib_points = []
        self.canvas.fit_view()

    def calibration_click(self, u, v):
        n = len(self.canvas.calib_points) + 1
        xy = CoordDialog.ask(self, f"Reference point {n} of 2",
                             "Type the real GTA world X and Y of the spot you just clicked.\n"
                             "Tip: in CodeWalker, select an object at that spot (a lamp "
                             "post, a building corner) and copy its Position.\n"
                             "Pick two points far apart for best accuracy.")
        if xy is None:
            self.canvas.calib_points = None
            self.redraw_views()
            return
        self.canvas.calib_points.append((u, v, xy[0], xy[1]))
        if len(self.canvas.calib_points) < 2:
            self.redraw_views()
            return
        (u1, v1, X1, Y1), (u2, v2, X2, Y2) = self.canvas.calib_points
        self.canvas.calib_points = None
        dpx = math.hypot(u2 - u1, v2 - v1)
        dw = math.hypot(X2 - X1, Y2 - Y1)
        if dpx < 5 or dw < 0.5:
            messagebox.showerror(APP_NAME, "The two points are too close together. "
                                 "Try again with points further apart.")
            self.redraw_views()
            return
        mpp = dw / dpx
        # Image is assumed north-up: image (du, -dv) should point the same way as (dX, dY).
        ang = math.degrees(math.atan2(Y2 - Y1, X2 - X1) - math.atan2(-(v2 - v1), u2 - u1))
        ang = (ang + 180) % 360 - 180
        p = self.project
        p.underlay_mpp = mpp
        p.underlay_x = X1 - u1 * mpp
        p.underlay_y = Y1 + v1 * mpp
        self.changed()
        self.canvas.fit_view()
        msg = f"Map calibrated: {mpp:.4f} m per pixel."
        if abs(ang) > 3:
            msg += (f"\n\nWarning: the image looks rotated by about {ang:.0f}°. "
                    "The map must be a north-up screenshot. Retake it with north at "
                    "the top, or check the coordinates you typed.")
        messagebox.showinfo(APP_NAME, msg)

    def underlay_settings(self):
        p = self.project
        vals = CoordDialog.ask(self, "Map position / scale",
                               "World X / Y of the image's top-left pixel, and metres per "
                               "pixel. (Calibrating sets these for you.)",
                               fields=[("Top-left X", p.underlay_x), ("Top-left Y", p.underlay_y),
                                       ("Metres per pixel", p.underlay_mpp)])
        if vals is None:
            return
        if vals[2] <= 0:
            messagebox.showerror(APP_NAME, "Metres per pixel must be above 0.")
            return
        p.underlay_x, p.underlay_y, p.underlay_mpp = vals
        self.changed()
        self.canvas.fit_view()

    def remove_underlay(self):
        self.project.underlay_path = ""
        self.changed()

    def show_map_help(self):
        self._text_window("Getting a map image", MAP_HELP)

    # ------------------------------------------------------------ CodeWalker bridge
    def paste_position(self):
        try:
            text = self.clipboard_get()
        except tk.TclError:
            text = ""
        nums = parse_coords(text)
        if not nums:
            messagebox.showinfo(APP_NAME, "The clipboard doesn't contain coordinates.\n\n"
                                "Copy a position like '215.3, -810.2, 30.7' (from CodeWalker "
                                "or an in-game coords script) and try again. A 4th number "
                                "is used as the heading.")
            return
        p = self.project
        p.pos_x, p.pos_y, p.pos_z = nums[:3]
        if len(nums) >= 4:
            p.heading = nums[3]
        self.changed()
        if self.canvas.world_view:
            self.canvas.fit_view()
        self.set_status(f"Interior moved to {p.pos_x:.2f}, {p.pos_y:.2f}, {p.pos_z:.2f}"
                        + (f", heading {p.heading:g}" if len(nums) >= 4 else ""))

    # ------------------------------------------------------------ walls MLO Studio makes
    def edit_wall_type(self, name):
        """Adds a wall type (name None) or edits one; renaming renames the
        walls already placed."""
        p = self.project
        if name is None:
            n = 1
            while f"{p.name}_wall{n}" in p.walls:
                n += 1
            start, settings = f"{p.name}_wall{n}", dataclasses.asdict(meshgen.Wall(door_x=None))
        else:
            start, settings = name, p.walls[name]
        result = WallDialog.ask(self, start, settings, taken={k.lower() for k in p.walls} - {start.lower()})
        if result is None:
            return
        new, settings = result
        if name is not None and new != name:
            del p.walls[name]
            for e in p.entities:
                if e.archetype.lower() == name.lower():
                    e.archetype = new
        p.walls[new] = settings
        self.props.obj = "unset"
        self.select(self.selection)
        self.changed()
        if name is None:
            self.place_wall(new)

    # ------------------------------------------------------------ openings and portals
    # Not linked: these copy one onto the other once; afterwards each moves on its own.
    def shape_room(self, r):
        """Lets the room's corners be moved (the top view shows them)."""
        r.set_corners(r.corners())
        self._reshow_props()
        self.changed()
        self.set_status("Drag the room's corners in the top view, or the dot in the middle "
                        "of a side to add a corner.")

    def unshape_room(self, r):
        r.outline = None
        self._reshow_props()
        self.changed()

    def _reshow_props(self):
        self.props.obj = "unset"  # rebuild it: its buttons change
        self.props.show(self.selection)

    def fit_portal_to_opening(self, pt):
        """Snaps a portal to the opening it sits on (the nearest one along
        the same stretch of wall)."""
        o = walls.opening_under(self.project, pt)
        if o is None:
            self.set_status("There's no opening under this portal: move it onto one first.")
            return
        pt.x1, pt.y1, pt.x2, pt.y2, pt.z1, pt.z2 = o.x1, o.y1, o.x2, o.y2, o.bottom, o.bottom + o.height
        self.project.portal_moved(pt)
        self.props.obj = "unset"
        self.select(pt)
        self.changed()
        self.set_status(f"The portal now covers the opening ({o.width:.2f} x {o.height:.2f} m).")

    def add_portal_over(self, o):
        pt = Portal(o.x1, o.y1, o.x2, o.y2, o.bottom, o.bottom + o.height)
        self.project.detect_portal_rooms(pt)
        self.project.portals.append(pt)
        self.select(pt)
        self.changed()
        self.set_status("Added a portal over the opening. Check its rooms under From room / To room.")

    def split_wall_type(self, e):
        """Gives one placed wall a copy of its wall type, so changing its size
        or door leaves the other walls alone."""
        p = self.project
        name = next(n for n in p.walls if n.lower() == e.archetype.lower())
        n = 2
        while f"{name}_{n}" in p.walls:
            n += 1
        p.walls[f"{name}_{n}"] = dict(p.walls[name])
        e.archetype = f"{name}_{n}"
        self.props.obj = "unset"
        self.select(e)
        self.changed()
        self.set_status(f"This wall now has its own type, '{name}_{n}'.")

    def browse_props(self, change=None):
        """The prop browser (propbrowser.py). The chosen prop is placed with
        the next click, or, with `change` (an entity), replaces its model."""
        name = propbrowser.choose(self, change.archetype if change is not None else self.last_archetype,
                                  title="Change the model" if change is not None else "The game's props")
        if not name:
            return
        self.last_archetype = name
        if change is not None:
            if change.archetype != name:
                change.archetype = name
                self.changed()
                self.props.refresh_values()
            return
        self.tool_var.set("entity")
        self._tool_changed()
        self.set_status(f"Click in the top view to place {name}. It stands on the floor; clicked "
                        "near a wall, it backs onto it, facing into the room.")

    def place_wall(self, name):
        self.last_archetype = name
        self.tool_var.set("entity")
        self._tool_changed()
        self.set_status(f"Click in the top view to place '{name}'. Its start is where you click; "
                        "set its Heading to turn it.")

    def remove_wall_type(self, name):
        p = self.project
        placed = [e for e in p.entities if e.archetype.lower() == name.lower()]
        if placed and not messagebox.askyesno(
                APP_NAME, f"{len(placed)} wall(s) of type '{name}' are placed. "
                          "Remove them too?", icon="warning"):
            return
        for e in placed:
            p.remove(e)
        del p.walls[name]
        if self.selection in placed:
            self.selection = None
        self.props.obj = "unset"
        self.select(self.selection)
        self.changed()

    PICK_TIMEOUT = 120  # seconds to wait for the click

    def pick_position(self):
        """Moves the interior to the point you click in CodeWalker's 3D view."""
        if self._pick_id is not None:  # picking again cancels
            self.after_cancel(self._pick_id)
            self._pick_id = None
            cwview.cancel_pick()
            self.set_status("Stopped waiting for a click in the 3D view.")
            return
        if not cwview.start_pick():
            messagebox.showinfo(APP_NAME, "The 3D view isn't running.\n\nUse View > Four views, "
                                "or View > Restart the 3D view, wait for CodeWalker to load, "
                                "and try again.")
            return
        self.set_status("Click the spot for your interior in the 3D view (on the ground or a "
                        "building). Fly there first with WASD. Pick again to cancel.")
        self._pick_poll(time.monotonic() + self.PICK_TIMEOUT)

    def _pick_poll(self, deadline):
        xyz = cwview.read_pick()
        if xyz is None:
            if time.monotonic() < deadline:
                self._pick_id = self.after(200, lambda: self._pick_poll(deadline))
            else:
                self._pick_id = None
                cwview.cancel_pick()
                self.set_status("Stopped waiting for a click in the 3D view.")
            return
        self._pick_id = None
        p = self.project
        p.pos_x, p.pos_y, p.pos_z = (round(v, 3) for v in xyz)
        self.props.obj = "unset"  # show the new numbers if the project settings are open
        self.select(self.selection)
        self.changed()
        if self.canvas.world_view:
            self.canvas.fit_view()
        self.set_status(f"Interior moved to {p.pos_x:.2f}, {p.pos_y:.2f}, {p.pos_z:.2f}. "
                        "Set its heading in the project settings to turn it.")

    def pick_building(self):
        """Adds the game's building the user selects in CodeWalker's 3D view,
        so openings can cut doorways into it (buildings.py)."""
        if self._building_id is not None:  # again cancels
            self.after_cancel(self._building_id)
            self._building_id = None
            cwview.cancel_pick_building()
            self.set_status("Stopped waiting for a building in the 3D view.")
            return
        if not cwview.start_pick_building():
            messagebox.showinfo(APP_NAME, "The 3D view isn't running.\n\nUse View > Four views, "
                                "or View > Restart the 3D view, wait for CodeWalker to load, "
                                "and try again.")
            return
        self.set_status("Right-click the building in the 3D view to select it. "
                        "Use the same menu item again to cancel.")
        self._building_poll(time.monotonic() + self.PICK_TIMEOUT)

    def _building_poll(self, deadline):
        text = cwview.read_pick_building()
        if text is None:
            if time.monotonic() < deadline:
                self._building_id = self.after(200, lambda: self._building_poll(deadline))
            else:
                self._building_id = None
                cwview.cancel_pick_building()
                self.set_status("Stopped waiting for a building in the 3D view.")
            return
        self._building_id = None
        try:
            b = buildings.parse_pick(text)
        except buildings.PickError as ex:
            messagebox.showinfo(APP_NAME, str(ex))
            return
        p = self.project
        if any(x.models[0].ydr.lower() == b.models[0].ydr.lower() and x.models[0].pos == b.models[0].pos
               for x in p.buildings):
            self.set_status(f"{b.name} is already in this project.")
            return
        p.buildings.append(b)
        self.select(b)
        self.changed()
        parts = len(b.models) - 1
        self.set_status(f"Added {b.name}" + (f" and {parts} model(s) on it" if parts else "")
                        + f", with {len(b.collisions)} collision file(s). Reading its model...")
        self._read_building(b)

    def _read_building(self, b):
        """Reads the building's files from the game (slow the first time), so
        the views can draw its walls."""
        cw = setup_check.find_codewalker(self.settings)
        if not cw:
            return
        paths = buildings.game_paths(b)
        result = []

        def work():
            try:
                gamefiles.export(paths, cw)
                result.append("")
            except gamefiles.GameFileError as ex:
                result.append(str(ex))
            except Exception as ex:  # noqa: BLE001 - shown to the user
                result.append(f"Something went wrong: {ex}")

        def poll():
            if not result:
                self.after(300, poll)
                return
            if result[0]:
                self.set_status(f"Couldn't read {b.name}: {result[0]}")
            else:
                self.set_status(f"{b.name} is ready. Draw an opening (O) on its wall to cut a "
                                "doorway or window; give it enough depth to go through the wall.")
                self.redraw_views()

        threading.Thread(target=work, daemon=True).start()
        poll()

    def copy_position(self):
        p = self.project
        self.clipboard_clear()
        self.clipboard_append(f"{p.pos_x:.3f}, {p.pos_y:.3f}, {p.pos_z:.3f}")
        self.set_status("Copied interior position to the clipboard.")

    def import_cw(self):
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(
            title="CodeWalker .ytyp.xml containing an MLO",
            filetypes=[("CodeWalker ytyp XML", "*.ytyp.xml"), ("XML", "*.xml"),
                       ("All files", "*.*")])
        if not path:
            return
        try:
            names = read_mlo_names(path)
            if not names:
                raise ValueError("No MLO archetype (CMloArchetypeDef) in this file.")
            name = names[0]
            if len(names) > 1:
                name = ChoiceDialog.ask(self, "Which interior?", names)
                if name is None:
                    return
            project, warns = import_ytyp(path, name)
        except Exception as ex:  # noqa: BLE001 - surface any parse problem
            messagebox.showerror(APP_NAME, f"Couldn't import {os.path.basename(path)}:\n{ex}")
            return
        if messagebox.askyesno(APP_NAME, f"Imported '{project.name}'.\n\nAlso import where "
                               "it's placed in the world from a .ymap.xml?"):
            ypath = filedialog.askopenfilename(
                title="CodeWalker .ymap.xml that places this interior",
                filetypes=[("CodeWalker ymap XML", "*.ymap.xml"), ("XML", "*.xml")])
            if ypath:
                try:
                    warns += apply_ymap_placement(project, ypath)
                except Exception as ex:  # noqa: BLE001
                    warns.append(f"Placement not imported: {ex}")
        self._set_project(project)
        self.dirty = True
        self.history.saved = None  # imported, never saved
        self._update_title()
        if warns:
            messagebox.showwarning(APP_NAME, "Imported with notes:\n\n"
                                   + "\n".join(f"• {w}" for w in warns[:12]))

    def import_cw_placement(self):
        path = filedialog.askopenfilename(
            title="CodeWalker .ymap.xml that places this interior",
            filetypes=[("CodeWalker ymap XML", "*.ymap.xml"), ("XML", "*.xml")])
        if not path:
            return
        try:
            warns = apply_ymap_placement(self.project, path)
        except Exception as ex:  # noqa: BLE001
            messagebox.showerror(APP_NAME, f"Couldn't import placement:\n{ex}")
            return
        self.props.obj = "unset"
        self.select(None)
        self.changed()
        if self.canvas.world_view:
            self.canvas.fit_view()
        if warns:
            messagebox.showwarning(APP_NAME, "\n".join(f"• {w}" for w in warns[:12]))

    def make_copy(self):
        p = self.project
        if not p.imported:
            messagebox.showinfo(APP_NAME, "This is for interiors you imported (File > Import "
                                "MLO from CodeWalker). Your own interiors are already yours.")
            return
        orig = p.mlo_orig.get("name", "")
        name = simpledialog.askstring(
            APP_NAME,
            f"Rockstar often uses one interior in several places: editing '{orig}' "
            "changes all of them.\n\nA copy gets its own name and its own .ytyp file, and "
            "replaces the original only where this placement puts it. The original file "
            "isn't changed.\n\nName for the copy (a-z, 0-9 and _):",
            initialvalue=p.name if p.is_copy else f"{orig.lower()}_copy", parent=self)
        if name is None:
            return
        name = name.strip().lower()
        if not NAME_RE.match(name) or name == orig.lower():
            messagebox.showerror(APP_NAME, "Use a new name made of a-z, 0-9 and _ only.")
            return
        p.name = p.resource_name = name
        self.props.obj = "unset"
        self.select(None)
        self.changed()
        if not p.placement_raw and messagebox.askyesno(
                APP_NAME, "The copy needs the original's placement file (.ymap.xml), so the "
                          "build can point it at the copy instead of the original.\n\n"
                          "Import it now?"):
            self.import_cw_placement()
        self.set_status(f"'{name}' is a copy of '{orig}'. Building writes {ytyp_name(p)}.ytyp"
                        + (f" and {ymap_name(p)}.ymap." if p.placement_raw else "."))

    # ------------------------------------------------------------ help
    def _text_window(self, title, text):
        win = tk.Toplevel(self)
        win.title(title)
        win.geometry("760x640")
        txt = tk.Text(win, wrap="word", font=("Segoe UI", 10), padx=14, pady=10)
        sb = ttk.Scrollbar(win, command=txt.yview)
        txt.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        txt.pack(fill="both", expand=True)
        txt.tag_configure("h1", font=("Segoe UI", 16, "bold"), spacing3=6)
        txt.tag_configure("h2", font=("Segoe UI", 12, "bold"), spacing1=10, spacing3=4)
        txt.tag_configure("code", font=("Consolas", 10), background="#f0f0f0")
        in_code = False
        for line in text.splitlines():
            if line.startswith("```"):
                in_code = not in_code
                continue
            if in_code:
                txt.insert("end", line + "\n", "code")
            elif line.startswith("# "):
                txt.insert("end", line[2:] + "\n", "h1")
            elif line.startswith("## "):
                txt.insert("end", line[3:] + "\n", "h2")
            else:
                txt.insert("end", line.replace("**", "").replace("`", "") + "\n")
        txt.config(state="disabled")

    def show_guide(self):
        path = os.path.join(os.path.dirname(__file__), "GUIDE.md")
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            text = "GUIDE.md not found."
        self._text_window("MLO Studio - Beginner guide", text)

    def show_controls(self):
        self._text_window("Controls", CONTROLS)


class CoordDialog(tk.Toplevel):
    """Small modal form for numbers, with a 'paste from clipboard' button."""

    def __init__(self, parent, title, text, fields):
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        self.resizable(False, False)
        self.result = None
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=text, wraplength=380, justify="left").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.vars = []
        for i, (label, val) in enumerate(fields, start=1):
            ttk.Label(f, text=label).grid(row=i, column=0, sticky="w", pady=2)
            v = tk.StringVar(value="" if val == "" else f"{val:g}")
            e = ttk.Entry(f, textvariable=v, width=22)
            e.grid(row=i, column=1, sticky="ew", pady=2)
            if i == 1:
                e.focus_set()
            self.vars.append(v)
        b = ttk.Frame(f)
        b.grid(row=len(fields) + 1, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Button(b, text="Paste from clipboard", command=self._paste).pack(side="left")
        ttk.Button(b, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(b, text="OK", command=self._ok).pack(side="right", padx=4)
        self.bind("<Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self.destroy())
        self.grab_set()

    def _paste(self):
        try:
            nums = parse_coords(self.clipboard_get()) or ()
        except tk.TclError:
            nums = ()
        for v, n in zip(self.vars, nums):
            v.set(f"{n:g}")

    def _ok(self):
        try:
            self.result = tuple(float(v.get().replace(",", ".")) for v in self.vars)
        except ValueError:
            messagebox.showerror(APP_NAME, "Please enter numbers.", parent=self)
            return
        self.destroy()

    @classmethod
    def ask(cls, parent, title, text, fields=None):
        d = cls(parent, title, text, fields or [("World X", ""), ("World Y", "")])
        parent.wait_window(d)
        return d.result


class WallDialog(tk.Toplevel):
    """A wall type's name and size. Doors and windows are openings, drawn on
    the placed walls."""

    FIELDS = [("Width (m)", "width"), ("Height (m)", "height"), ("Thickness (m)", "thickness")]

    def __init__(self, parent, name, settings, taken):
        super().__init__(parent)
        self.title("Wall type")
        self.transient(parent)
        self.resizable(False, False)
        self.result, self.taken = None, taken
        self.settings = settings
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Name (a-z, 0-9 and _)").grid(row=0, column=0, sticky="w", pady=2)
        self.name = tk.StringVar(value=name)
        e = ttk.Entry(f, textvariable=self.name, width=24)
        e.grid(row=0, column=1, sticky="ew", pady=2)
        e.focus_set()
        self.vars = {}
        for i, (label, key) in enumerate(self.FIELDS, start=1):
            ttk.Label(f, text=label).grid(row=i, column=0, sticky="w", pady=2)
            v = tk.StringVar(value=f"{settings[key]:g}")
            self.vars[key] = (v, ttk.Entry(f, textvariable=v, width=24))
            self.vars[key][1].grid(row=i, column=1, sticky="ew", pady=2)
        ttk.Label(f, text="Doors and windows: draw an opening on the wall (O).", foreground="#666").grid(
            row=len(self.FIELDS) + 1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        b = ttk.Frame(f)
        b.grid(row=len(self.FIELDS) + 2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Button(b, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(b, text="OK", command=self._ok).pack(side="right", padx=4)
        self.bind("<Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self.destroy())
        self.grab_set()

    def _ok(self):
        name = self.name.get().strip().lower()
        if not NAME_RE.match(name):
            messagebox.showerror(APP_NAME, "Use a name made of a-z, 0-9 and _ only.", parent=self)
            return
        if name in self.taken:
            messagebox.showerror(APP_NAME, f"There's already a wall type called '{name}'.", parent=self)
            return
        try:
            nums = {k: float(v.get().replace(",", ".")) for k, (v, _) in self.vars.items()}
        except ValueError:
            messagebox.showerror(APP_NAME, "Please enter numbers.", parent=self)
            return
        nums = dict(self.settings, **nums, door_x=None)
        try:
            meshgen.Wall(**nums).check()
        except ValueError as ex:
            messagebox.showerror(APP_NAME, str(ex), parent=self)
            return
        self.result = (name, nums)
        self.destroy()

    @classmethod
    def ask(cls, parent, name, settings, taken):
        d = cls(parent, name, settings, taken)
        parent.wait_window(d)
        return d.result


class SetupDialog(tk.Toplevel):
    """What MLO Studio needs on this PC, with buttons to fix what's missing."""

    MARKS = {True: ("✔", "#1a7f37"), False: ("✖", "#c62828"), None: ("!", "#9a6700")}

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Setup check")
        self.transient(app)
        self.resizable(False, False)
        ttk.Label(self, text="What MLO Studio needs on this PC",
                  font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=14, pady=(12, 4))
        self.rows = ttk.Frame(self)
        self.rows.pack(fill="x", padx=14)
        self.actions = ttk.Frame(self)
        self.actions.pack(fill="x", padx=14, pady=(8, 0))
        bottom = ttk.Frame(self)
        bottom.pack(fill="x", padx=14, pady=12)
        self.on_start = tk.BooleanVar(value=app.settings.get("setup_check_on_start", True))
        ttk.Checkbutton(bottom, text="Check when MLO Studio starts", variable=self.on_start,
                        command=self._on_start_changed).pack(side="left")
        ttk.Button(bottom, text="Close", command=self.destroy).pack(side="right")
        self.refresh()
        self.grab_set()

    def refresh(self):
        for w in list(self.rows.children.values()) + list(self.actions.children.values()):
            w.destroy()
        checks = setup_check.run_checks(self.app.settings)
        for r, c in enumerate(checks):
            mark, colour = self.MARKS[c.ok if c.ok or c.required else None]
            tk.Label(self.rows, text=mark, fg=colour, font=("Segoe UI", 12, "bold")).grid(
                row=r, column=0, sticky="nw", padx=(0, 8))
            ttk.Label(self.rows, text=c.name, font=("Segoe UI", 10, "bold")).grid(
                row=r, column=1, sticky="nw", padx=(0, 12))
            ttk.Label(self.rows, text=c.detail, wraplength=420).grid(
                row=r, column=2, sticky="nw", pady=2)
        by_name = {c.name: c for c in checks}
        if not by_name["CodeWalker"].ok:
            ttk.Label(self.actions, wraplength=560, text=(
                "Get CodeWalker: join CodeWalker's Discord, open the #releases channel and "
                "download the newest CodeWalker 3.0 zip (dev48 is the one tested). Then "
                "install it here. Don't unzip it yourself.")).pack(anchor="w", pady=(0, 6))
            row = ttk.Frame(self.actions)
            row.pack(anchor="w")
            ttk.Button(row, text="1. Open CodeWalker's Discord",
                       command=lambda: webbrowser.open(setup_check.CODEWALKER_DISCORD)).pack(
                side="left", padx=(0, 6))
            ttk.Button(row, text="2. Install from the zip...",
                       command=self.install_zip).pack(side="left", padx=(0, 6))
            ttk.Button(row, text="I already have it...",
                       command=self.pick_folder).pack(side="left")
        elif not by_name["GTA V (Legacy)"].ok or "pick this folder" in by_name["GTA V (Legacy)"].detail:
            ttk.Label(self.actions, wraplength=560, text=(
                "Open CodeWalker once and choose your GTA V folder when it asks. "
                "Then press Check again.")).pack(anchor="w", pady=(0, 6))
            row = ttk.Frame(self.actions)
            row.pack(anchor="w")
            ttk.Button(row, text="Open CodeWalker", command=self.open_codewalker).pack(
                side="left", padx=(0, 6))
            ttk.Button(row, text="Check again", command=self.refresh).pack(side="left")

    def install_zip(self):
        path = filedialog.askopenfilename(parent=self, title="The CodeWalker zip you downloaded",
                                          filetypes=[("Zip files", "*.zip")])
        if not path:
            return
        self.config(cursor="watch")
        self.update_idletasks()
        try:
            folder = setup_check.install_codewalker_zip(path)
        except setup_check.InstallError as ex:
            messagebox.showerror(APP_NAME, str(ex), parent=self)
            return
        finally:
            self.config(cursor="")
        self._use(folder)
        messagebox.showinfo(APP_NAME, f"CodeWalker is installed in\n{folder}", parent=self)

    def pick_folder(self):
        folder = filedialog.askdirectory(parent=self, title="Your CodeWalker folder "
                                                            "(the one with CodeWalker.exe)")
        if not folder:
            return
        if not cwconvert.is_codewalker_folder(folder):
            messagebox.showerror(APP_NAME, f"{cwconvert.DLL} isn't in that folder.\n\n"
                                           "Pick the folder where CodeWalker.exe is.", parent=self)
            return
        self._use(os.path.normpath(folder))

    def _use(self, folder):
        self.app.settings["codewalker_folder"] = folder
        self.app.settings["auto_convert"] = True
        self.app.auto_convert_var.set(True)
        self.app._save_settings()
        self.refresh()

    def open_codewalker(self):
        folder = setup_check.find_codewalker(self.app.settings)
        try:
            os.startfile(os.path.join(folder, "CodeWalker.exe"))
        except (OSError, TypeError, AttributeError) as ex:
            messagebox.showerror(APP_NAME, f"Couldn't open CodeWalker:\n{ex}", parent=self)

    def _on_start_changed(self):
        self.app.settings["setup_check_on_start"] = self.on_start.get()
        self.app._save_settings()


class ChoiceDialog(tk.Toplevel):
    def __init__(self, parent, title, options):
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        self.result = None
        lb = tk.Listbox(self, height=min(12, len(options)), width=40)
        for o in options:
            lb.insert("end", o)
        lb.selection_set(0)
        lb.pack(fill="both", expand=True, padx=10, pady=10)
        ttk.Button(self, text="Import", command=lambda: self._ok(lb, options)).pack(pady=(0, 10))
        lb.bind("<Double-1>", lambda e: self._ok(lb, options))
        self.grab_set()

    def _ok(self, lb, options):
        sel = lb.curselection()
        self.result = options[sel[0]] if sel else None
        self.destroy()

    @classmethod
    def ask(cls, parent, title, options):
        d = cls(parent, title, options)
        parent.wait_window(d)
        return d.result


MAP_HELP = """# Getting a map image
The map underlay is a top-down picture of the place where your interior goes. You draw your rooms right on top of it, lined up with the real street and buildings.

## 1. Take a top-down screenshot
In CodeWalker, fly above your build site and look straight down. Keep north at the top of the screen; the image must be north-up. Hide the UI if you can, then press Win+Shift+S and save the screenshot as a PNG.

Higher zoom means more detail. A view covering about 100-300 m is a good size.

## 2. Load it
Map > Load map image. "World view (map)" switches on: the planner now shows real GTA world coordinates, with your interior placed at its world position and rotated by its heading.

## 3. Calibrate (2 points)
Map > Calibrate map. Click a spot on the image, then type that spot's real world X and Y. Do the same for a second spot far from the first.

To find a spot's coordinates: in CodeWalker, click an object sitting exactly at that spot (a lamp post, a building corner, a bin) and copy its Position. The "Paste from clipboard" button reads coordinates straight from the clipboard.

If MLO Studio says the image looks rotated, retake the screenshot with north at the top.

## 4. Place the interior
Copy a position in CodeWalker and click "Paste position from CodeWalker" in the project settings (click empty space to see them). A 4th number, such as vector4(x, y, z, heading), is used as the heading.

## Round trip with CodeWalker
- Export > Build FiveM resource, then import the XML into a CodeWalker project to check the interior in 3D on the real map.
- If you change rooms or portals in CodeWalker, export the .ytyp as XML (RPF Explorer > Export XML) and use File > Import MLO from CodeWalker to bring the changes back.
"""


CONTROLS = """# Controls
## Tools
S - Select / move. Drag objects; drag the yellow corner handles of a selected room to resize; drag the ends of a selected portal.
R - Draw room: drag a rectangle.
P - Draw portal: drag a line across a doorway, on the wall between two rooms (or on an outer wall for an entrance). The rooms on each side are detected automatically.
E - Place entity: click to place a model. It uses the last model name you typed.

## View
Mouse wheel - zoom.   Right or middle drag - pan.   F - fit view.
Level box - show only rooms with that floor level (for multi-storey interiors).

## Editing
Delete - delete selection.   Esc - deselect, back to Select.
Click empty space to edit project settings (name, world position, entity sets).
Type exact numbers in the Properties panel and press Enter.

## Files
Ctrl+S save   Ctrl+O open   Ctrl+N new   Ctrl+B build FiveM resource   F1 guide
"""


def main(argv=None):
    import sys
    argv = sys.argv[1:] if argv is None else argv
    App(argv[0] if argv else None).mainloop()
