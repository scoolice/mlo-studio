"""Bridge to CodeWalker: import .ytyp.xml / .ymap.xml and parse pasted coords."""
from __future__ import annotations

import copy
import math
import os
import re
import xml.etree.ElementTree as ET

from .model import Project, Room, Portal, Entity, EntitySet, LIMBO, UNLISTED

MLO_SLOT = "MloStudioSlot"  # placeholder for the edited MLO inside Project.file_raw
LISTS = ("entities", "rooms", "portals", "entitySets")

_NUM = re.compile(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?")


# ------------------------------------------------------------------ helpers
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(el, name):
    if el is None:
        return None
    for c in el:
        if _local(c.tag) == name:
            return c
    return None


def _items(el, name):
    c = _child(el, name)
    return [] if c is None else [i for i in c if _local(i.tag) == "Item"]


def _text(el, name, default=""):
    c = _child(el, name)
    return (c.text or "").strip() if c is not None and c.text else default


def _num(el, name, default=0.0, cast=float):
    c = _child(el, name)
    if c is None:
        return default
    v = c.get("value")
    if v is None:
        v = (c.text or "").strip()
    try:
        return cast(float(v)) if cast is int else cast(v)
    except (TypeError, ValueError):
        return default


def _vec(el, name, n=3, default=0.0):
    c = _child(el, name)
    keys = "xyzw"[:n]
    if c is None:
        return tuple([default] * (n - 1) + ([1.0] if n == 4 else [default]))
    out = []
    for k in keys:
        try:
            out.append(float(c.get(k, default if k != "w" else 1.0)))
        except ValueError:
            out.append(default)
    return tuple(out)


def _int_array(el, name):
    c = _child(el, name)
    if c is None or not c.text:
        return []
    return [int(float(t)) for t in re.split(r"[\s,]+", c.text.strip()) if t]


def _corners(el):
    c = _child(el, "corners")
    if c is None:
        return []
    items = [i for i in c if _local(i.tag) == "Item"]
    if items:
        out = []
        for i in items:
            if i.get("x") is not None:
                out.append((float(i.get("x", 0)), float(i.get("y", 0)), float(i.get("z", 0))))
            else:  # CodeWalker's own form: <Item>x, y, z, w</Item>
                nums = [float(t) for t in _NUM.findall(i.text or "")]
                if len(nums) >= 3:
                    out.append(tuple(nums[:3]))
        return out
    nums = [float(t) for t in _NUM.findall(c.text or "")]
    return [tuple(nums[i:i + 3]) for i in range(0, len(nums) - 2, 3)]


def _normal(c):
    (ax, ay, az), (bx, by, bz), (cx, cy, cz) = c[0], c[1], c[2]
    u = (bx - ax, by - ay, bz - az)
    v = (cx - ax, cy - ay, cz - az)
    return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])


def _norm_heading(deg: float) -> float:
    d = math.fmod(deg, 360.0)
    if d <= -180.0:
        d += 360.0
    elif d > 180.0:
        d -= 360.0
    return round(d, 6) + 0.0


def _mlo_defs(path):
    return _mlo_defs_in(ET.parse(path).getroot())


def _mlo_defs_in(root):
    arch = _child(root, "archetypes")
    return [it for it in ([] if arch is None else arch)
            if it.get("type", "").endswith("CMloArchetypeDef")]


def _strip_ws(el):
    for e in el.iter():
        if e.text is not None and not e.text.strip() and len(e):
            e.text = None
        if e.tail is not None and not e.tail.strip():
            e.tail = None
    return el


def raw_xml(el) -> str:
    """Compact original XML of an element (exact attribute/number text kept)."""
    return ET.tostring(_strip_ws(copy.deepcopy(el)), encoding="unicode")


def room_values(r: Room) -> dict:
    return dict(name=r.name, x1=r.x1, y1=r.y1, z1=r.z1, x2=r.x2, y2=r.y2, z2=r.z2,
                timecycle=r.timecycle, flags=r.flags, floor_id=r.floor_id)


def portal_values(p: Portal) -> dict:
    return dict(x1=p.x1, y1=p.y1, x2=p.x2, y2=p.y2, z1=p.z1, z2=p.z2, flip=p.flip,
                flags=p.flags, room_from=p.room_from, room_to=p.room_to)


def entity_values(e: Entity) -> dict:
    return dict(archetype=e.archetype, x=e.x, y=e.y, z=e.z, heading=e.heading,
                lod_dist=e.lod_dist, flags=e.flags, room=e.room, entity_set=e.entity_set)


def xml_canon(el):
    """An element tree as plain data, for comparing files. Whitespace inside
    text is collapsed: CodeWalker wraps long index lists and ignores that."""
    return (el.tag, sorted(el.attrib.items()), " ".join((el.text or "").split()),
            [xml_canon(c) for c in el])


# ------------------------------------------------------------------ public API
def read_mlo_names(path: str) -> list[str]:
    return [_text(d, "name") for d in _mlo_defs(path)]


WALL_TOLERANCE = 0.5  # metres a stored room box may be off before it's redrawn


def _archetype_boxes(root: ET.Element) -> dict:
    """name -> ((x1, y1), (x2, y2)) for plain archetypes in the file with a real size."""
    boxes = {}
    for it in _items(root, "archetypes"):
        if it.get("type") != "CBaseArchetypeDef":
            continue
        (x1, y1, _), (x2, y2, _) = _vec(it, "bbMin"), _vec(it, "bbMax")
        if all(math.isfinite(v) for v in (x1, y1, x2, y2)) and x2 - x1 > 0.5 and y2 - y1 > 0.5:
            boxes[_text(it, "name")] = ((x1, y1), (x2, y2))
    return boxes


def _rooms_from_walls(p: Project, root: ET.Element) -> list[str]:
    """Rockstar's stored room boxes are sometimes metres off (the game doesn't use
    them to find the room). When the models placed in a room that are defined
    in this file (its walls and floor) cover a clearly different area, show the
    room there instead. Returns the names of the rooms that were moved."""
    boxes = _archetype_boxes(root)
    moved = []
    for r in p.rooms:
        pts = []
        for e in p.entities:
            if e.room != r.id or e.entity_set or e.archetype not in boxes:
                continue
            (bx1, by1), (bx2, by2) = boxes[e.archetype]
            a = math.radians(e.heading)
            c, s = math.cos(a), math.sin(a)
            for bx, by in ((bx1, by1), (bx1, by2), (bx2, by1), (bx2, by2)):
                pts.append((e.x + bx * c - by * s, e.y + bx * s + by * c))
        if not pts:
            continue
        wall = (min(x for x, _ in pts), min(y for _, y in pts),
                max(x for x, _ in pts), max(y for _, y in pts))
        if max(abs(a - b) for a, b in zip(wall, (r.x1, r.y1, r.x2, r.y2))) <= WALL_TOLERANCE:
            continue
        r.file_box = [r.x1, r.y1, r.z1, r.x2, r.y2, r.z2]
        r.x1, r.y1, r.x2, r.y2 = (round(v, 3) for v in wall)
        r.orig = room_values(r)
        moved.append(r.name)
    return moved


def import_ytyp(path: str, name: str | None = None):
    root = ET.parse(path).getroot()
    source = xml_canon(root)
    defs = _mlo_defs_in(root)
    if not defs:
        raise ValueError("No MLO archetype (CMloArchetypeDef) found in this file.")
    if name is None:
        d = defs[0]
    else:
        d = next((x for x in defs if _text(x, "name").lower() == name.lower()), None)
        if d is None:
            raise ValueError(f"MLO archetype '{name}' not found in this file.")

    warnings: list[str] = []
    aname = _text(d, "name") or "imported_mlo"
    p = Project(name=aname, resource_name=aname.lower())
    lod = _num(d, "lodDist", 0.0)
    if lod > 0:
        p.lod_dist = lod
    base = os.path.basename(path)
    for ext in (".xml", ".ytyp"):
        if base.lower().endswith(ext):
            base = base[:-len(ext)]
    p.ytyp_name = base

    # rooms
    room_ids = [LIMBO]
    attached: dict[int, int] = {}  # entity index -> room index
    for ri, it in enumerate(_items(d, "rooms")):
        for ei in _int_array(it, "attachedObjects"):
            attached.setdefault(ei, ri)
        if ri == 0:
            p.limbo_raw = raw_xml(it)
            continue
        (x1, y1, z1), (x2, y2, z2) = _vec(it, "bbMin"), _vec(it, "bbMax")
        r = Room(_text(it, "name") or f"room{ri}", x1, y1, x2, y2, z1, z2,
                 _text(it, "timecycleName"), _num(it, "flags", 0, int),
                 _num(it, "floorId", 0, int))
        r.normalize()
        r.raw, r.orig = raw_xml(it), room_values(r)
        p.rooms.append(r)
        room_ids.append(r.id)

    def rid(i):
        return room_ids[i] if 0 <= i < len(room_ids) else LIMBO

    # portals
    flat = 0
    on_portal: dict[int, Portal] = {}  # entity index -> portal
    for n, it in enumerate(_items(d, "portals"), 1):
        cs = _corners(it)
        if len(cs) < 3:
            warnings.append(f"Portal {n} has fewer than 3 corners - skipped.")
            continue
        x1, y1 = cs[0][0], cs[0][1]
        far = max(cs, key=lambda c: math.hypot(c[0] - x1, c[1] - y1))
        x2, y2 = far[0], far[1]
        zs = [c[2] for c in cs]
        pt = Portal(x1, y1, x2, y2, min(zs), max(zs),
                    rid(_num(it, "roomFrom", 0, int)), rid(_num(it, "roomTo", 0, int)),
                    _num(it, "flags", 0, int))
        a = _normal(cs)
        if abs(a[2]) > 0.7 * math.hypot(*a) or max(zs) - min(zs) < 0.01:
            flat += 1  # floor/ceiling opening: its normal points up or down
        else:
            if sum(i * j for i, j in zip(a, _normal(p.portal_corners(pt)))) < 0:
                pt.flip = True
        pt.raw, pt.orig = raw_xml(it), portal_values(pt)
        pt.attached = _int_array(it, "attachedObjects")  # indices for now, ids below
        for ei in pt.attached:
            on_portal.setdefault(ei, pt)
        p.portals.append(pt)
    if flat:
        warnings.append(f"{flat} portal(s) are horizontal (floor/ceiling openings, e.g. "
                        "stairwells). They are kept exactly as they are when you export, "
                        "but MLO Studio shows them as flat lines and can't edit their shape.")

    # entities
    tilted = 0

    def make_entity(it):
        nonlocal tilted
        x, y, z = _vec(it, "position")
        qx, qy, qz, qw = _vec(it, "rotation", 4)
        if abs(qx) > 1e-3 or abs(qy) > 1e-3:
            tilted += 1
        h = _norm_heading(math.degrees(2 * math.atan2(-qz, qw)))
        e = Entity(_text(it, "archetypeName"), x, y, z, h,
                   _num(it, "lodDist", 100.0), _num(it, "flags", 1572864, int))
        e.raw, e.orig = raw_xml(it), entity_values(e)
        return e

    # Rooms are pinned, not "auto": imported room boxes often overlap, and
    # resizing one must not silently move props into another room.
    for ei, it in enumerate(_items(d, "entities")):
        e = make_entity(it)
        e.room = rid(attached[ei]) if ei in attached else UNLISTED
        p.entities.append(e)
    for pt in p.portals:
        pt.attached = [p.entities[i].id for i in pt.attached if 0 <= i < len(p.entities)]

    for it in _items(d, "entitySets"):
        sname = _text(it, "name") or f"set{len(p.entity_sets) + 1}"
        s = EntitySet(sname)
        s.raw, s.orig = raw_xml(it), {"name": sname}
        p.entity_sets.append(s)
        locs = _int_array(it, "locations")
        for i, eit in enumerate(_items(it, "entities")):
            e = make_entity(eit)
            e.entity_set = sname
            e.room = rid(locs[i]) if i < len(locs) else LIMBO
            p.entities.append(e)

    for e in p.entities:  # snapshot again now rooms and sets are assigned
        e.orig = entity_values(e)

    moved = _rooms_from_walls(p, root)
    if moved:
        warnings.append(
            f"The stored box for {', '.join(moved)} didn't match "
            f"{'its' if len(moved) == 1 else 'their'} walls, so "
            f"{'it is' if len(moved) == 1 else 'they are'} shown where the walls are. "
            "The stored box is only rewritten if you edit the room.")

    # The MLO header (lists emptied) and the rest of the file, for lossless export.
    mlo = copy.deepcopy(d)
    for tag in LISTS:
        c = _child(mlo, tag)
        if c is not None:
            for k in list(c):
                c.remove(k)
            c.text = None
    p.mlo_raw = raw_xml(mlo)
    p.mlo_orig = {"name": p.name, "lod_dist": p.lod_dist}
    arch = _child(root, "archetypes")
    idx = list(arch).index(d)
    arch.remove(d)
    slot = ET.Element(MLO_SLOT)
    arch.insert(idx, slot)
    p.file_raw = raw_xml(root)

    if tilted:
        warnings.append(f"{tilted} entit{'y is' if tilted == 1 else 'ies are'} tilted. "
                        "The tilt is kept, but MLO Studio only edits the heading.")

    # Self-check: exporting straight away must give back the same file.
    from .xmlgen import build_ytyp  # here, because xmlgen imports this module
    if xml_canon(ET.fromstring(build_ytyp(p))) != source:
        warnings.insert(0, "MLO Studio couldn't reproduce this file exactly, so exporting "
                           "it may change parts you didn't edit. Keep a copy of the "
                           "original, and check the result in CodeWalker.")
    return p, warnings


def apply_ymap_placement(project: Project, path: str) -> list[str]:
    root = ET.parse(path).getroot()
    insts = [it for it in _items(root, "entities") if it.get("type", "").endswith("CMloInstanceDef")]
    warnings: list[str] = []
    names = {project.name.lower(), project.mlo_orig.get("name", project.name).lower()}
    inst = next((i for i in insts if _text(i, "archetypeName").lower() in names), None)
    if inst is None:
        if len(insts) == 1:
            inst = insts[0]
            warnings.append(f"The ymap places '{_text(inst, 'archetypeName')}', not "
                            f"'{project.name}' - used it anyway.")
        elif not insts:
            raise ValueError("No MLO instance (CMloInstanceDef) found in this ymap.")
        else:
            raise ValueError(f"No MLO instance named '{project.name}' in this ymap.")
    project.pos_x, project.pos_y, project.pos_z = _vec(inst, "position")
    qx, qy, qz, qw = _vec(inst, "rotation", 4)
    project.heading = _norm_heading(math.degrees(2 * math.atan2(qz, qw)))
    if abs(qx) > 1e-3 or abs(qy) > 1e-3:
        warnings.append("The interior is tilted in the ymap. The tilt is kept, but MLO "
                        "Studio only edits the heading.")
    lod = _num(inst, "lodDist", 0.0)
    if lod > 0 and not project.imported:
        # An imported MLO keeps its own lodDist, or exporting would change the .ytyp.
        project.lod_dist = lod
    defaults = {(i.text or "").strip().lower() for i in _items(inst, "defaultEntitySets")}
    for s in project.entity_sets:
        s.default_on = s.name.lower() in defaults
    missing = defaults - {s.name.lower() for s in project.entity_sets}
    if missing:
        warnings.append("Default entity sets not in the project: " + ", ".join(sorted(missing)))

    if project.imported:
        # Kept whole, so a copy of this MLO can replace this file (see xmlgen.build_ymap).
        base = os.path.basename(path)
        for ext in (".xml", ".ymap"):
            if base.lower().endswith(ext):
                base = base[:-len(ext)]
        project.placement_name = base
        project.placement_raw = raw_xml(root)
        project.placement_orig = {"index": list(_child(root, "entities")).index(inst),
                                  **placement_values(project)}
    return warnings


def placement_values(p: Project) -> dict:
    return {"pos": [p.pos_x, p.pos_y, p.pos_z], "heading": p.heading,
            "defaults": sorted(s.name for s in p.entity_sets if s.default_on)}


def parse_coords(text: str):
    if not text:
        return None
    cleaned = re.sub(r"vec(?:tor)?[234]", " ", text, flags=re.I)
    nums = [float(n) for n in _NUM.findall(cleaned)]
    if len(nums) < 3:
        return None
    return tuple(nums[:4])
