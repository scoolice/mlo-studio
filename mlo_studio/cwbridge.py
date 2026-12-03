"""Bridge to CodeWalker: import .ytyp.xml / .ymap.xml and parse pasted coords."""
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET

from .model import Project, Room, Portal, Entity, EntitySet, LIMBO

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
    root = ET.parse(path).getroot()
    arch = _child(root, "archetypes")
    out = []
    for it in ([] if arch is None else arch):
        t = it.get("type", "")
        if t.endswith("CMloArchetypeDef"):
            out.append(it)
    return out


# ------------------------------------------------------------------ public API
def read_mlo_names(path: str) -> list[str]:
    return [_text(d, "name") for d in _mlo_defs(path)]


def import_ytyp(path: str, name: str | None = None):
    defs = _mlo_defs(path)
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
    p = Project(name=aname, resource_name=aname)
    lod = _num(d, "lodDist", 0.0)
    if lod > 0:
        p.lod_dist = lod

    # rooms
    room_ids = [LIMBO]
    attached: dict[int, int] = {}  # entity index -> room index
    for ri, it in enumerate(_items(d, "rooms")):
        for ei in _int_array(it, "attachedObjects"):
            attached.setdefault(ei, ri)
        if ri == 0:
            continue
        (x1, y1, z1), (x2, y2, z2) = _vec(it, "bbMin"), _vec(it, "bbMax")
        r = Room(_text(it, "name") or f"room{ri}", x1, y1, x2, y2, z1, z2,
                 _text(it, "timecycleName"), _num(it, "flags", 0, int),
                 _num(it, "floorId", 0, int))
        r.normalize()
        p.rooms.append(r)
        room_ids.append(r.id)

    def rid(i):
        return room_ids[i] if 0 <= i < len(room_ids) else LIMBO

    # portals
    flat = 0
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
        p.portals.append(pt)
    if flat:
        warnings.append(f"{flat} portal(s) are horizontal (floor/ceiling openings, e.g. "
                        "stairwells). MLO Studio only edits wall portals, so they import "
                        "as flat lines with zero height. Redraw them as wall portals, "
                        "or keep editing this interior in CodeWalker.")

    # entities
    tilted = 0

    def make_entity(it):
        nonlocal tilted
        x, y, z = _vec(it, "position")
        qx, qy, qz, qw = _vec(it, "rotation", 4)
        if abs(qx) > 1e-3 or abs(qy) > 1e-3:
            tilted += 1
        h = _norm_heading(math.degrees(2 * math.atan2(-qz, qw)))
        return Entity(_text(it, "archetypeName"), x, y, z, h,
                      _num(it, "lodDist", 100.0), _num(it, "flags", 1572864, int))

    def set_room(e, ridx):
        if ridx is None:
            return
        want = rid(ridx)
        e.room = "auto"
        if p.entity_room_id(e) != want:
            e.room = want

    for ei, it in enumerate(_items(d, "entities")):
        e = make_entity(it)
        p.entities.append(e)
        set_room(e, attached.get(ei))

    for it in _items(d, "entitySets"):
        sname = _text(it, "name") or f"set{len(p.entity_sets) + 1}"
        p.entity_sets.append(EntitySet(sname))
        locs = _int_array(it, "locations")
        for i, eit in enumerate(_items(it, "entities")):
            e = make_entity(eit)
            e.entity_set = sname
            p.entities.append(e)
            set_room(e, locs[i] if i < len(locs) else None)

    if tilted:
        warnings.append(f"{tilted} entit{'y is' if tilted == 1 else 'ies are'} tilted; "
                        "only the heading (Z rotation) was kept.")
    return p, warnings


def apply_ymap_placement(project: Project, path: str) -> list[str]:
    root = ET.parse(path).getroot()
    insts = [it for it in _items(root, "entities") if it.get("type", "").endswith("CMloInstanceDef")]
    warnings: list[str] = []
    inst = next((i for i in insts
                 if _text(i, "archetypeName").lower() == project.name.lower()), None)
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
        warnings.append("The interior is tilted in the ymap; only its heading was kept.")
    lod = _num(inst, "lodDist", 0.0)
    if lod > 0:
        project.lod_dist = lod
    defaults = {(i.text or "").strip().lower() for i in _items(inst, "defaultEntitySets")}
    for s in project.entity_sets:
        s.default_on = s.name.lower() in defaults
    missing = defaults - {s.name.lower() for s in project.entity_sets}
    if missing:
        warnings.append("Default entity sets not in the project: " + ", ".join(sorted(missing)))
    return warnings


def parse_coords(text: str):
    if not text:
        return None
    cleaned = re.sub(r"vec(?:tor)?[234]", " ", text, flags=re.I)
    nums = [float(n) for n in _NUM.findall(cleaned)]
    if len(nums) < 3:
        return None
    return tuple(nums[:4])
