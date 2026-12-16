"""Checks for common MLO mistakes, in the project and in a resource folder."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

from .model import Project, Room, Portal, Entity, LIMBO, UNLISTED, polygon_problem
from . import buildings, walls
from .cwbridge import room_values, portal_values, entity_values

ERROR, WARN, INFO = "error", "warning", "info"
NAME_RE = re.compile(r"^[a-z0-9_]+$")
OVERSIZED_BYTES = 16 * 1024 * 1024  # FiveM warns about assets above ~16 MiB


@dataclass
class Issue:
    severity: str
    message: str
    obj: object = None     # model object to select, if any
    hint: str = ""


def _overlap(a, b) -> float:
    (ax1, ay1, az1), (ax2, ay2, az2) = a.bounds()
    (bx1, by1, bz1), (bx2, by2, bz2) = b.bounds()
    dx = min(ax2, bx2) - max(ax1, bx1)
    dy = min(ay2, by2) - max(ay1, by1)
    dz = min(az2, bz2) - max(az1, bz1)
    return dx * dy * dz if dx > 0 and dy > 0 and dz > 0 else 0.0


def _unedited_import(obj) -> bool:
    """True for an imported room/portal/entity that hasn't been changed."""
    values = {Room: room_values, Portal: portal_values, Entity: entity_values}.get(type(obj))
    return bool(values and getattr(obj, "raw", "") and values(obj) == obj.orig)


def validate_project(p: Project) -> list[Issue]:
    out = _validate(p)
    # Imported interiors (Rockstar's included) often break our beginner rules.
    # Problems on parts you haven't touched were already in the original file,
    # so they shouldn't block a build.
    unedited_portals = p.imported and all(_unedited_import(pt) for pt in p.portals)
    for i in out:
        if i.severity == ERROR and (_unedited_import(i.obj) or
                                    (i.obj is None and "No portal leads outside" in i.message
                                     and unedited_portals)):
            i.severity = WARN
            i.hint = ((i.hint + " ") if i.hint else "") + "It was already like this in the original file."
    return out


def _validate(p: Project) -> list[Issue]:
    out: list[Issue] = []
    add = lambda *a, **k: out.append(Issue(*a, **k))

    # --- names ---
    names = [("Resource name", p.resource_name)]
    if not (p.imported and p.name == p.mlo_orig.get("name")):
        names.insert(0, ("MLO name", p.name))  # an imported name (even hash_...) is kept
    for label, val in names:
        if not val:
            add(ERROR, f"{label} is empty.")
        elif not NAME_RE.match(val):
            add(ERROR, f"{label} '{val}' should only use a-z, 0-9 and _.",
                hint="Upper case, spaces and dashes cause hash/lookup problems.")
    if any(r.make_walls for r in p.rooms) and p.wall_thickness <= 0:
        add(ERROR, "Wall thickness must be above 0 for rooms that build their own walls.",
            hint="Click empty space and set Wall thickness (0.2 m is usual).")
    elif p.wall_thickness > 0:
        on_buildings = {id(o) for b in p.buildings for o, _ in buildings.reaching(p, b)}
        for o in walls.stray_openings(p):
            if id(o) in on_buildings:
                continue  # it cuts the game's building
            add(WARN, "This opening isn't on a wall, so it doesn't cut a hole.", o,
                hint="Draw openings on the edge of a room with 'Build walls, floor and "
                     "ceiling' ticked.")
    if p.is_copy and not p.placement_raw:
        add(WARN, f"This is a copy of '{p.mlo_orig.get('name')}', but it isn't placed anywhere.",
            hint="Import the original's placement with File > Import placement from "
                 "CodeWalker, so the build can point it at the copy.")

    # --- rooms ---
    if not p.rooms:
        add(ERROR, "No rooms yet. Draw at least one room with the Room tool.")
    seen = {}
    for r in p.rooms:
        if r.name.lower() == "limbo":
            add(ERROR, "'limbo' is reserved for room 0 (the outside).", r)
        if r.name in seen:
            add(ERROR, f"Two rooms are named '{r.name}'.", r)
        seen[r.name] = r
        if not r.name or not NAME_RE.match(r.name):
            add(WARN, f"Room name '{r.name}' should be lowercase a-z, 0-9, _.", r)
        if r.width < 0.1 or r.depth < 0.1:
            add(ERROR, f"Room '{r.name}' is too small (under 10 cm across).", r)
        if r.height <= 0.1:
            add(ERROR, f"Room '{r.name}' has no height (ceiling must be above floor).", r)
        if r.outline is not None and polygon_problem(r.corners()):
            add(ERROR, f"Room '{r.name}' has a shape that can't be built: "
                       f"{polygon_problem(r.corners())}.", r,
                hint="Move its corners, or use 'Make it a plain box again'.")
        if not r.timecycle:
            add(WARN, f"Room '{r.name}' has no timecycle.", r,
                hint="Without one the lighting/fog inside can look wrong.")
        touching = [pt for pt in p.portals if r.id in (pt.room_from, pt.room_to)]
        if not touching:
            add(ERROR, f"Room '{r.name}' has no portals - it will be invisible "
                       "unless you are standing in it.", r,
                hint="Connect every room to another room or the outside with a portal.")
    for i, a in enumerate(p.rooms):
        for b in p.rooms[i + 1:]:
            if _overlap(a, b) > 0.01:
                add(WARN, f"Rooms '{a.name}' and '{b.name}' overlap.", b,
                    hint="Overlapping rooms make the game unsure which room you are in "
                         "(flickering props/lighting).")

    # --- portals ---
    if p.rooms and not any(pt.touches_exterior() for pt in p.portals):
        add(ERROR, "No portal leads outside. The interior can't be seen or "
                   "entered properly from the street.",
            hint="Draw a portal across the entrance door, on the outer wall.")
    for i, pt in enumerate(p.portals, 1):
        label = f"Portal {i} ({p.room_label(pt.room_from)} -> {p.room_label(pt.room_to)})"
        if pt.length < 0.05:
            add(ERROR, f"{label} has zero width.", pt)
        if pt.z2 - pt.z1 < 0.05:
            add(ERROR, f"{label} has zero height.", pt)
        if pt.room_from == pt.room_to:
            add(ERROR, f"{label} connects a room to itself.", pt,
                hint="Portals must sit exactly on the wall between two rooms "
                     "(or between a room and the outside).")
        for rid in (pt.room_from, pt.room_to):
            if rid != LIMBO and p.room_by_id(rid) is None:
                add(ERROR, f"{label} points to a deleted room.", pt)
        for rid in (pt.room_from, pt.room_to):
            r = p.room_by_id(rid)
            if r and (pt.z1 < r.z1 - 0.05 or pt.z2 > r.z2 + 0.05):
                add(WARN, f"{label} sticks out above/below room '{r.name}'.", pt)

    # --- entities ---
    if not p.entities:
        add(WARN, "No entities. Add your interior shell model (and props) "
                  "with the Entity tool, or the interior will be empty.")
    set_names = {s.name for s in p.entity_sets}
    for e in p.entities:
        if not e.archetype:
            add(ERROR, "An entity has no archetype (model) name.", e)
        elif not NAME_RE.match(e.archetype):
            add(WARN, f"Entity model '{e.archetype}' should be lowercase a-z, 0-9, _.", e)
        if e.entity_set and e.entity_set not in set_names:
            add(ERROR, f"Entity '{e.archetype}' uses missing entity set '{e.entity_set}'.", e)
        if e.room == UNLISTED or p.entity_portal(e):
            pass  # deliberately in no room (imported doors etc.)
        elif p.entity_room_id(e) == LIMBO:
            add(WARN, f"Entity '{e.archetype}' is not inside any room.", e,
                hint="It goes into limbo and only shows when viewed from outside. "
                     "Check its Z height too.")
    for s in p.entity_sets:
        if not any(e.entity_set == s.name for e in p.entities):
            add(INFO, f"Entity set '{s.name}' has no entities.")
    return out


# ---------------------------------------------------------------- folder scan
def scan_resource(folder: str) -> list[Issue]:
    out: list[Issue] = []
    add = lambda *a, **k: out.append(Issue(*a, **k))
    if not os.path.isdir(folder):
        return [Issue(ERROR, f"Folder not found: {folder}")]

    manifest = os.path.join(folder, "fxmanifest.lua")
    legacy = os.path.join(folder, "__resource.lua")
    mtext = ""
    if os.path.isfile(manifest):
        with open(manifest, encoding="utf-8", errors="replace") as fh:
            mtext = fh.read()
    elif os.path.isfile(legacy):
        add(WARN, "Uses the old __resource.lua. Switch to fxmanifest.lua.")
        with open(legacy, encoding="utf-8", errors="replace") as fh:
            mtext = fh.read()
    else:
        add(ERROR, "No fxmanifest.lua in this folder - FiveM won't load it.")

    if mtext:
        if "fx_version" not in mtext and os.path.isfile(manifest):
            add(ERROR, "fxmanifest.lua is missing fx_version (use 'cerulean').")
        if not re.search(r"game[s]?\s*[\{'\"]", mtext):
            add(ERROR, "fxmanifest.lua is missing game 'gta5'.")

    stream = os.path.join(folder, "stream")
    if not os.path.isdir(stream):
        add(ERROR, "No stream/ folder. Models, collisions, textures, .ytyp and .ymap go there.")
        return out

    files = []
    for dp, _, fns in os.walk(stream):
        for fn in fns:
            files.append(os.path.join(dp, fn))

    by_name = {}
    exts = {}
    for path in files:
        fn = os.path.basename(path)
        base, ext = os.path.splitext(fn)
        ext = ext.lower()
        exts.setdefault(ext, []).append(base.lower())
        key = fn.lower()
        if key in by_name:
            add(ERROR, f"Duplicate file name '{fn}' in stream/ (only one will load).",
                hint=os.path.relpath(path, folder))
        by_name[key] = path
        if fn.lower().endswith(".xml"):
            add(ERROR, f"'{fn}' is an XML file in stream/. Convert it to binary "
                       "with CodeWalker (Import XML) first.")
        if " " in fn or fn != fn.lower():
            add(WARN, f"'{fn}': use lowercase names without spaces.")
        size = os.path.getsize(path)
        if size > OVERSIZED_BYTES:
            mb = size / 1024 / 1024
            add(WARN, f"'{fn}' is {mb:.1f} MiB - oversized assets cause texture "
                      "loss and long load times.",
                hint="Shrink textures (2048px is usually plenty, use DXT compression) "
                     "or split the .ytd.")
        elif size == 0:
            add(ERROR, f"'{fn}' is empty (0 bytes).")

    ydr = set(exts.get(".ydr", []))
    ybn = set(exts.get(".ybn", []))
    ytyp = exts.get(".ytyp", [])
    ymap = exts.get(".ymap", [])

    if ydr and not ybn:
        add(WARN, "There are models (.ydr) but no collision (.ybn) - "
                  "players will fall through the floor.")
    if ytyp and mtext:
        for t in ytyp:
            if not re.search(rf"DLC_ITYP_REQUEST['\"]?\s*['\"][^'\"]*{re.escape(t)}\.ytyp",
                             mtext, re.I):
                add(WARN, f"'{t}.ytyp' is not listed in fxmanifest.lua.",
                    hint=f"Add: data_file 'DLC_ITYP_REQUEST' 'stream/{t}.ytyp'")
    if mtext:
        for ref in re.findall(r"DLC_ITYP_REQUEST['\"]?\s*['\"]([^'\"]+)['\"]", mtext):
            if not os.path.isfile(os.path.join(folder, ref)):
                add(ERROR, f"fxmanifest.lua requests '{ref}' but that file doesn't exist.",
                    hint="Did you convert the XML in xml_source/ with CodeWalker yet?")
    if ymap and mtext and "this_is_a_map" not in mtext:
        add(WARN, "Has .ymap files but fxmanifest.lua lacks this_is_a_map 'yes'.")
    if ytyp and not ymap:
        add(INFO, "There is a .ytyp but no .ymap. That's right if this edits an existing "
                  "interior (its original .ymap or the game places it), otherwise nothing "
                  "places the interior in the world.")
    if not files:
        add(ERROR, "stream/ is empty.")
    if not out:
        add(INFO, f"No problems found ({len(files)} streamed file(s)).")
    return out
