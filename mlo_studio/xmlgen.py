"""Generate CodeWalker-compatible .ytyp.xml and .ymap.xml files.

FiveM streams the *binary* .ytyp/.ymap, so these XML files are imported
into CodeWalker (RPF Explorer -> Import XML, or the Project window) and
saved as binary. See GUIDE.md.
"""
from __future__ import annotations

import math
import xml.etree.ElementTree as ET
import zlib
from xml.sax.saxutils import escape

from . import walls
from .cwbridge import MLO_SLOT, entity_values, placement_values, portal_values, room_values
from .model import Project, Entity, Room, Portal, UNLISTED, heading_quat


def f(v: float) -> str:
    return f"{v:.6f}"


class _W:
    """Tiny indented XML writer."""

    def __init__(self):
        self.lines = ['<?xml version="1.0" encoding="UTF-8"?>']
        self.depth = 0

    def _pad(self):
        return "  " * self.depth

    def open(self, tag, attrs=""):
        self.lines.append(f"{self._pad()}<{tag}{(' ' + attrs) if attrs else ''}>")
        self.depth += 1

    def close(self, tag):
        self.depth -= 1
        self.lines.append(f"{self._pad()}</{tag}>")

    def empty(self, tag):
        self.lines.append(f"{self._pad()}<{tag}/>")

    def text(self, tag, value):
        if value in (None, ""):
            self.empty(tag)
        else:
            self.lines.append(f"{self._pad()}<{tag}>{escape(str(value))}</{tag}>")

    def val(self, tag, value):
        v = f(value) if isinstance(value, float) else str(value)
        self.lines.append(f'{self._pad()}<{tag} value="{v}"/>')

    def vec(self, tag, x, y, z, w=None):
        s = f'x="{f(x)}" y="{f(y)}" z="{f(z)}"'
        if w is not None:
            s += f' w="{f(w)}"'
        self.lines.append(f"{self._pad()}<{tag} {s}/>")

    def result(self) -> str:
        return "\n".join(self.lines) + "\n"


def stable_guid(seed: str) -> int:
    """Deterministic non-zero 32-bit guid so re-exports don't churn."""
    return zlib.crc32(seed.encode()) or 1


# ---------------------------------------------------------------- ytyp
# Built with ElementTree so imported items can be patched in place: their
# original XML (Project/Room/... .raw) is kept and only fields that changed
# since import (.orig) are rewritten. Index fields that point at other items
# (attachedObjects, locations, portalCount, roomFrom/roomTo) are always
# recomputed, because adding or deleting items shifts them.

def _el(parent, tag, text=None, **attrs):
    e = ET.SubElement(parent, tag, {k: str(v) for k, v in attrs.items()})
    if text not in (None, ""):
        e.text = str(text)
    return e


def _num(v) -> str:
    return f(v) if isinstance(v, float) else str(v)


def _child(el, tag):
    c = el.find(tag)
    return c if c is not None else ET.SubElement(el, tag)


def _set_val(el, tag, v):
    _child(el, tag).set("value", _num(v))


def _set_text(el, tag, text):
    c = _child(el, tag)
    c.text = str(text) if text not in (None, "") else None


def _set_vec(el, tag, *xyzw):
    c = _child(el, tag)
    for k, v in zip("xyzw", xyzw):
        c.set(k, f(v))


def _set_ints(el, tag, values):
    c = _child(el, tag)
    c.attrib.pop("content", None)
    c.text = " ".join(str(int(v)) for v in values) or None


def _set_corners(el, corners):
    c = _child(el, "corners")
    for k in list(c):
        c.remove(k)
    c.text = None
    for x, y, z in corners:
        _el(c, "Item", f"{f(x)}, {f(y)}, {f(z)}, {f(0.0)}")


def _changed(obj, values: dict, keys) -> bool:
    return not obj.raw or any(values[k] != obj.orig.get(k) for k in keys)


def _new_entity_el(e: Entity) -> ET.Element:
    el = ET.Element("Item", {"type": "CEntityDef"})
    _el(el, "archetypeName", e.archetype)
    _el(el, "flags", value=e.flags)
    _el(el, "guid", value=stable_guid(e.id))
    _el(el, "position")
    _el(el, "rotation")
    _el(el, "scaleXY", value=f(1.0))
    _el(el, "scaleZ", value=f(1.0))
    _el(el, "parentIndex", value=-1)
    _el(el, "lodDist")
    _el(el, "childLodDist", value=f(0.0))
    _el(el, "lodLevel", "LODTYPES_DEPTH_ORPHANHD")  # all 14k vanilla MLO entities
    _el(el, "numChildren", value=0)
    _el(el, "priorityLevel", "PRI_REQUIRED")
    _el(el, "extensions")
    _el(el, "ambientOcclusionMultiplier", value=255)
    _el(el, "artificialAmbientOcclusion", value=255)
    _el(el, "tintValue", value=0)
    return el


def _quat_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def _entity_el(e: Entity) -> ET.Element:
    el = ET.fromstring(e.raw) if e.raw else _new_entity_el(e)
    v = entity_values(e)
    if _changed(e, v, ("archetype",)):
        _set_text(el, "archetypeName", e.archetype)
    if _changed(e, v, ("flags",)):
        _set_val(el, "flags", e.flags)
    if _changed(e, v, ("x", "y", "z")):
        _set_vec(el, "position", e.x, e.y, e.z)
    if _changed(e, v, ("heading",)):
        # Entities inside an MLO store the inverse (conjugate) rotation.
        rot = el.find("rotation")
        if e.raw and rot is not None and rot.get("w") is not None:
            # Turn the original about Z by the change, keeping any tilt.
            s = tuple(float(rot.get(k, 0)) for k in "xyzw")
            delta = heading_quat(e.heading - e.orig["heading"])
            x, y, z, w = _quat_mul(delta, (-s[0], -s[1], -s[2], s[3]))
        else:
            x, y, z, w = heading_quat(e.heading)
        _set_vec(el, "rotation", -x, -y, -z, w)
    if _changed(e, v, ("lod_dist",)):
        _set_val(el, "lodDist", float(e.lod_dist))
    return el


def _new_room_el(name) -> ET.Element:
    el = ET.Element("Item")
    _el(el, "name", name)
    _el(el, "bbMin", x=f(0.0), y=f(0.0), z=f(0.0))
    _el(el, "bbMax", x=f(0.0), y=f(0.0), z=f(0.0))
    _el(el, "blend", value=f(1.0))
    _el(el, "timecycleName")
    _el(el, "secondaryTimecycleName")
    _el(el, "flags", value=0)
    _el(el, "portalCount", value=0)
    _el(el, "floorId", value=0)
    _el(el, "exteriorVisibiltyDepth", value=-1)  # (sic) GTA's own spelling
    _el(el, "attachedObjects")
    return el


def _room_el(r: Room) -> ET.Element:
    el = ET.fromstring(r.raw) if r.raw else _new_room_el(r.name)
    v = room_values(r)
    if _changed(r, v, ("name",)):
        _set_text(el, "name", r.name)
    lo, hi = r.bounds()
    if not r.raw or _changed(r, v, ("x1", "y1", "z1", "x2", "y2", "z2")):
        # Compare each corner with what the file holds. For a room shown where
        # its walls are, that differs from what was shown, so both corners of
        # the wrong stored box get rewritten once the room is edited.
        ref = r.file_box or [r.orig.get(k) for k in ("x1", "y1", "z1", "x2", "y2", "z2")]
        if not r.raw or lo != tuple(ref[:3]):
            _set_vec(el, "bbMin", *lo)
        if not r.raw or hi != tuple(ref[3:]):
            _set_vec(el, "bbMax", *hi)
    if _changed(r, v, ("timecycle",)):
        _set_text(el, "timecycleName", r.timecycle)
    if _changed(r, v, ("flags",)):
        _set_val(el, "flags", r.flags)
    if _changed(r, v, ("floor_id",)):
        _set_val(el, "floorId", r.floor_id)
    return el


def _portal_el(p: Project, pt: Portal) -> ET.Element:
    if pt.raw:
        el = ET.fromstring(pt.raw)
    else:
        el = ET.Element("Item")
        for tag in ("roomFrom", "roomTo", "flags", "mirrorPriority", "opacity",
                    "audioOcclusion"):
            _el(el, tag, value=0)
        _el(el, "corners")
        _el(el, "attachedObjects")
    v = portal_values(pt)
    if _changed(pt, v, ("x1", "y1", "x2", "y2", "z1", "z2", "flip")):
        _set_corners(el, p.portal_corners(pt))
    if _changed(pt, v, ("flags",)):
        _set_val(el, "flags", pt.flags)
    return el


def _new_mlo_el(p: Project) -> ET.Element:
    (bx1, by1, bz1), (bx2, by2, bz2) = p.bounds()
    el = ET.Element("Item", {"type": "CMloArchetypeDef"})
    _el(el, "lodDist", value=f(float(p.lod_dist)))
    _el(el, "flags", value=0)
    _el(el, "specialAttribute", value=0)
    _el(el, "bbMin", x=f(bx1), y=f(by1), z=f(bz1))
    _el(el, "bbMax", x=f(bx2), y=f(by2), z=f(bz2))
    _el(el, "bsCentre", x=f((bx1 + bx2) / 2), y=f((by1 + by2) / 2), z=f((bz1 + bz2) / 2))
    _el(el, "bsRadius", value=f(math.dist((bx1, by1, bz1), (bx2, by2, bz2)) / 2))
    _el(el, "hdTextureDist", value=f(float(p.lod_dist)))
    _el(el, "name", p.name)
    for tag in ("textureDictionary", "clipDictionary", "drawableDictionary"):
        _el(el, tag)
    # The interior's collision .ybn, in its own space (as Rockstar's: the 24/7's
    # is v_shop_247.ybn, and one file serves all 9 stores).
    _el(el, "physicsDictionary", walls.collision_name(p))
    _el(el, "assetType", "ASSET_TYPE_ASSETLESS")  # as every vanilla MLO
    _el(el, "assetName", p.name)
    _el(el, "extensions")
    _el(el, "mloFlags", value=0)
    for tag in ("entities", "rooms", "portals", "entitySets", "timeCycleModifiers"):
        _el(el, tag)
    return el


def mlo_entities(p: Project) -> list:
    """The MLO's entities in .ytyp order (not those in entity sets). Walls MLO
    Studio makes are built into room shells (walls.py): the entities placing
    wall types are left out, and the shells come after the real entities.
    CodeWalker numbers them the same way (cwview, the 3D view's selection)."""
    return ([e for e in p.entities if not e.entity_set and walls.wall_of(p, e) is None]
            + walls.shell_entities(p))


def build_mlo_element(p: Project) -> ET.Element:
    if p.mlo_raw:
        mlo = ET.fromstring(p.mlo_raw)
        if p.name != p.mlo_orig.get("name"):
            _set_text(mlo, "name", p.name)
            _set_text(mlo, "assetName", p.name)
        if p.lod_dist != p.mlo_orig.get("lod_dist"):
            _set_val(mlo, "lodDist", float(p.lod_dist))
    else:
        mlo = _new_mlo_el(p)

    base = mlo_entities(p)
    index = {e.id: i for i, e in enumerate(base)}
    on_portal = {eid for pt in p.portals for eid in pt.attached}
    room_lists = {i: [] for i in range(len(p.rooms) + 1)}
    for idx, e in enumerate(base):
        if e.id not in on_portal and e.room != UNLISTED:
            room_lists[p.room_index(p.entity_room_id(e))].append(idx)
    written = [p.portal_rooms(pt) for pt in p.portals]

    def portal_count(ri):
        return sum(1 for rf, rt in written if p.room_index(rf) == ri or p.room_index(rt) == ri)

    ents = _child(mlo, "entities")
    for e in base:
        ents.append(_entity_el(e))

    rooms = _child(mlo, "rooms")
    limbo = ET.fromstring(p.limbo_raw) if p.limbo_raw else _new_room_el("limbo")
    for i, el in enumerate([limbo] + [_room_el(r) for r in p.rooms]):
        _set_val(el, "portalCount", portal_count(i))
        _set_ints(el, "attachedObjects", room_lists[i])
        rooms.append(el)

    portals = _child(mlo, "portals")
    for pt, (rf, rt) in zip(p.portals, written):
        el = _portal_el(p, pt)
        _set_val(el, "roomFrom", p.room_index(rf))
        _set_val(el, "roomTo", p.room_index(rt))
        _set_ints(el, "attachedObjects", [index[i] for i in pt.attached if i in index])
        portals.append(el)

    sets = _child(mlo, "entitySets")
    for s in p.entity_sets:
        el = ET.fromstring(s.raw) if s.raw else ET.Element("Item")
        if not s.raw or s.name != s.orig.get("name"):
            _set_text(el, "name", s.name)
        members = [e for e in p.entities if e.entity_set == s.name]
        _set_ints(el, "locations", [p.room_index(p.entity_room_id(e)) for e in members])
        lst = _child(el, "entities")
        for k in list(lst):
            lst.remove(k)
        lst.text = None
        for e in members:
            lst.append(_entity_el(e))
        sets.append(el)
    return mlo


def ytyp_name(p: Project) -> str:
    """File name (without .ytyp) to write: the source file's name for imports,
    the new MLO name for a copy (so the original file isn't replaced)."""
    if p.is_copy:
        return p.name
    return p.ytyp_name or p.name


def build_ytyp(p: Project) -> str:
    mlo = build_mlo_element(p)
    if p.file_raw:
        root = ET.fromstring(p.file_raw)
        arch = root.find("archetypes")
        slot = arch.find(MLO_SLOT)
        arch.insert(list(arch).index(slot), mlo)
        arch.remove(slot)
        if p.is_copy:
            # The plain archetypes (walls, props) stay, so the copy has what it
            # uses. Other interiors in the file stay with the original file only.
            for it in list(arch):
                if it is not mlo and it.get("type", "").endswith("CMloArchetypeDef"):
                    arch.remove(it)
            if root.find("name") is not None:
                _set_text(root, "name", ytyp_name(p))
    else:
        root = ET.Element("CMapTypes")
        _el(root, "extensions")
        _el(_el(root, "archetypes"), "Item")
        root.find("archetypes").remove(root.find("archetypes/Item"))
        root.find("archetypes").append(mlo)
        _el(root, "name", p.name)
        _el(root, "dependencies")
        _el(root, "compositeEntityTypes")
    ET.indent(root, "  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def _rotate(x, y, deg):
    a = math.radians(deg)
    return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)


def ymap_name(p: Project) -> str:
    """File name (without .ymap): an imported placement keeps its own name."""
    return p.placement_name if p.placement_raw else f"{p.name}_milo_"


def _world_box(p: Project):
    """World-space extents of the rotated interior box."""
    (bx1, by1, bz1), (bx2, by2, bz2) = p.bounds()
    pts = [_rotate(x, y, p.heading) for x in (bx1, bx2) for y in (by1, by2)]
    return (min(x for x, _ in pts) + p.pos_x, min(y for _, y in pts) + p.pos_y, bz1 + p.pos_z,
            max(x for x, _ in pts) + p.pos_x, max(y for _, y in pts) + p.pos_y, bz2 + p.pos_z)


def _patched_placement(p: Project) -> str:
    """The imported placement ymap, with only what changed rewritten: the MLO
    name for a copy, and the position, heading and default sets if edited."""
    root = ET.fromstring(p.placement_raw)
    ents = root.find("entities")
    inst = ents[p.placement_orig["index"]]
    orig, now = p.placement_orig, placement_values(p)
    if p.is_copy:
        _set_text(inst, "archetypeName", p.name)
    if now["pos"] != orig["pos"]:
        _set_vec(inst, "position", p.pos_x, p.pos_y, p.pos_z)
    if now["heading"] != orig["heading"]:
        # Turn the original about Z by the change, keeping any tilt. MLO
        # instances store their rotation as-is (not inverted like entities).
        rot = inst.find("rotation")
        s = tuple(float(rot.get(k, 0)) for k in "xyzw") if rot is not None else (0, 0, 0, 1)
        _set_vec(inst, "rotation", *_quat_mul(heading_quat(p.heading - orig["heading"]), s))
    if now["pos"] != orig["pos"] or now["heading"] != orig["heading"]:
        if len(ents) == 1:
            ex1, ey1, ez1, ex2, ey2, ez2 = _world_box(p)
            lod = _num_attr(inst, "lodDist", p.lod_dist)
            _set_vec(root, "streamingExtentsMin", ex1 - lod, ey1 - lod, ez1 - lod)
            _set_vec(root, "streamingExtentsMax", ex2 + lod, ey2 + lod, ez2 + lod)
            _set_vec(root, "entitiesExtentsMin", ex1, ey1, ez1)
            _set_vec(root, "entitiesExtentsMax", ex2, ey2, ez2)
    if now["defaults"] != orig["defaults"]:
        c = _child(inst, "defaultEntitySets")
        for k in list(c):
            c.remove(k)
        c.text = None
        for n in now["defaults"]:
            _el(c, "Item", n)
    ET.indent(root, "  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def writes_ymap(p: Project) -> bool:
    """Whether a build writes a placement ymap. Not for an unedited import:
    the original file (or the game) already places it, and a second would
    place it twice. A copy replaces the original placement file instead."""
    if not p.imported:
        return True
    if not p.placement_raw:
        return False
    orig = {k: v for k, v in p.placement_orig.items() if k != "index"}
    return p.is_copy or placement_values(p) != orig


def _num_attr(el, tag, default: float) -> float:
    try:
        return float(el.find(tag).get("value"))
    except (AttributeError, TypeError, ValueError):
        return float(default)


def build_ymap(p: Project) -> str:
    if p.placement_raw:
        return _patched_placement(p)
    ex1, ey1, ez1, ex2, ey2, ez2 = _world_box(p)
    lod = p.lod_dist

    # MLO instances store a non-inverted rotation (unlike normal entities).
    qx, qy, qz, qw = heading_quat(p.heading)
    exits = sum(1 for pt in p.portals if pt.touches_exterior())

    w = _W()
    w.open("CMapData")
    w.text("name", ymap_name(p))
    w.empty("parent")
    w.val("flags", 0)
    w.val("contentFlags", 9)  # 1 = HD entities, 8 = interior
    w.vec("streamingExtentsMin", ex1 - lod, ey1 - lod, ez1 - lod)
    w.vec("streamingExtentsMax", ex2 + lod, ey2 + lod, ez2 + lod)
    w.vec("entitiesExtentsMin", ex1, ey1, ez1)
    w.vec("entitiesExtentsMax", ex2, ey2, ez2)
    w.open("entities")
    w.open("Item", 'type="CMloInstanceDef"')
    w.text("archetypeName", p.name)
    w.val("flags", 1572864)
    w.val("guid", stable_guid("mlo:" + p.name))
    w.vec("position", p.pos_x, p.pos_y, p.pos_z)
    w.vec("rotation", qx, qy, qz, qw)
    w.val("scaleXY", 1.0)
    w.val("scaleZ", 1.0)
    w.val("parentIndex", -1)
    w.val("lodDist", float(lod))
    w.val("childLodDist", 0.0)
    w.text("lodLevel", "LODTYPES_DEPTH_ORPHANHD")
    w.val("numChildren", 0)
    w.text("priorityLevel", "PRI_REQUIRED")
    w.empty("extensions")
    w.val("ambientOcclusionMultiplier", 255)
    w.val("artificialAmbientOcclusion", 255)
    w.val("tintValue", 0)
    w.val("groupId", 0)
    w.val("floorId", 0)
    defaults = [s.name for s in p.entity_sets if s.default_on]
    if defaults:
        w.open("defaultEntitySets")
        for n in defaults:
            w.text("Item", n)
        w.close("defaultEntitySets")
    else:
        w.empty("defaultEntitySets")
    w.val("numExitPortals", exits)
    w.val("MLOInstflags", 0)
    w.close("Item")
    w.close("entities")
    for tag in ("containerLods", "boxOccluders", "occludeModels", "physicsDictionaries"):
        w.empty(tag)
    w.open("instancedData")
    w.empty("ImapLink")
    w.empty("PropInstanceList")
    w.empty("GrassInstanceList")
    w.close("instancedData")
    w.empty("timeCycleModifiers")
    w.empty("carGenerators")
    w.open("block")
    w.val("version", 0)
    w.val("flags", 0)
    w.text("name", ymap_name(p))
    w.text("exportedBy", "MLO Studio")
    w.text("owner", "")
    w.text("time", "")
    w.close("block")
    w.close("CMapData")
    return w.result()
