"""Generate CodeWalker-compatible .ytyp.xml and .ymap.xml files.

FiveM streams the *binary* .ytyp/.ymap, so these XML files are imported
into CodeWalker (RPF Explorer -> Import XML, or the Project window) and
saved as binary. See GUIDE.md.
"""
from __future__ import annotations

import math
import zlib
from xml.sax.saxutils import escape

from .model import Project, Entity, LIMBO, heading_quat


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

    def int_array(self, tag, values):
        if not values:
            self.empty(tag)
            return
        self.open(tag, 'content="int_array"')
        for v in values:
            self.lines.append(f"{self._pad()}{int(v)}")
        self.close(tag)

    def vec4_items(self, tag, points):
        # CodeWalker reads portal corners as Vector4 <Item>s, not a vector3_array.
        self.open(tag)
        for x, y, z in points:
            self.lines.append(f"{self._pad()}<Item>{f(x)}, {f(y)}, {f(z)}, {f(0.0)}</Item>")
        self.close(tag)

    def result(self) -> str:
        return "\n".join(self.lines) + "\n"


def stable_guid(seed: str) -> int:
    """Deterministic non-zero 32-bit guid so re-exports don't churn."""
    return zlib.crc32(seed.encode()) or 1


def _entity_def(w: _W, e: Entity, item_type="CEntityDef"):
    # Entities inside an MLO archetype store the inverse (conjugate)
    # rotation, like regular ymap entities.
    qx, qy, qz, qw = heading_quat(e.heading)
    w.open("Item", f'type="{item_type}"')
    w.text("archetypeName", e.archetype)
    w.val("flags", e.flags)
    w.val("guid", stable_guid(e.id))
    w.vec("position", e.x, e.y, e.z)
    w.vec("rotation", -qx, -qy, -qz, qw)
    w.val("scaleXY", 1.0)
    w.val("scaleZ", 1.0)
    w.val("parentIndex", -1)
    w.val("lodDist", float(e.lod_dist))
    w.val("childLodDist", 0.0)
    w.text("lodLevel", "LODTYPES_DEPTH_ORPHANHD")  # all 14k vanilla MLO entities
    w.val("numChildren", 0)
    w.text("priorityLevel", "PRI_REQUIRED")
    w.empty("extensions")
    w.val("ambientOcclusionMultiplier", 255)
    w.val("artificialAmbientOcclusion", 255)
    w.val("tintValue", 0)
    w.close("Item")


def build_ytyp(p: Project) -> str:
    (bx1, by1, bz1), (bx2, by2, bz2) = p.bounds()
    cx, cy, cz = (bx1 + bx2) / 2, (by1 + by2) / 2, (bz1 + bz2) / 2
    radius = math.dist((bx1, by1, bz1), (bx2, by2, bz2)) / 2

    base_entities = [e for e in p.entities if not e.entity_set]
    set_names = [s.name for s in p.entity_sets]

    # Which main-list entity indices live in each room (index 0 = limbo).
    room_entities = {i: [] for i in range(len(p.rooms) + 1)}
    for idx, e in enumerate(base_entities):
        room_entities[p.room_index(p.entity_room_id(e))].append(idx)

    def portal_count(ri: int) -> int:
        return sum(1 for pt in p.portals
                   if p.room_index(pt.room_from) == ri or p.room_index(pt.room_to) == ri)

    w = _W()
    w.open("CMapTypes")
    w.empty("extensions")
    w.open("archetypes")
    w.open("Item", 'type="CMloArchetypeDef"')
    w.val("lodDist", float(p.lod_dist))
    w.val("flags", 0)
    w.val("specialAttribute", 0)
    w.vec("bbMin", bx1, by1, bz1)
    w.vec("bbMax", bx2, by2, bz2)
    w.vec("bsCentre", cx, cy, cz)
    w.val("bsRadius", float(radius))
    w.val("hdTextureDist", float(p.lod_dist))
    w.text("name", p.name)
    w.empty("textureDictionary")
    w.empty("clipDictionary")
    w.empty("drawableDictionary")
    w.empty("physicsDictionary")
    w.text("assetType", "ASSET_TYPE_ASSETLESS")  # as every vanilla MLO
    w.text("assetName", p.name)
    w.empty("extensions")
    w.val("mloFlags", 0)

    # --- entities ---
    if base_entities:
        w.open("entities")
        for e in base_entities:
            _entity_def(w, e)
        w.close("entities")
    else:
        w.empty("entities")

    # --- rooms (limbo first) ---
    w.open("rooms")
    w.open("Item")
    w.text("name", "limbo")
    w.vec("bbMin", 0.0, 0.0, 0.0)
    w.vec("bbMax", 0.0, 0.0, 0.0)
    w.val("blend", 1.0)
    w.empty("timecycleName")
    w.empty("secondaryTimecycleName")
    w.val("flags", 0)
    w.val("portalCount", portal_count(0))
    w.val("floorId", 0)
    w.val("exteriorVisibiltyDepth", -1)
    w.int_array("attachedObjects", room_entities[0])
    w.close("Item")
    for i, r in enumerate(p.rooms, start=1):
        (rx1, ry1, rz1), (rx2, ry2, rz2) = r.bounds()
        w.open("Item")
        w.text("name", r.name)
        w.vec("bbMin", rx1, ry1, rz1)
        w.vec("bbMax", rx2, ry2, rz2)
        w.val("blend", 1.0)
        w.text("timecycleName", r.timecycle)
        w.empty("secondaryTimecycleName")
        w.val("flags", r.flags)
        w.val("portalCount", portal_count(i))
        w.val("floorId", r.floor_id)
        w.val("exteriorVisibiltyDepth", -1)  # (sic) GTA's own spelling
        w.int_array("attachedObjects", room_entities[i])
        w.close("Item")
    w.close("rooms")

    # --- portals ---
    if p.portals:
        w.open("portals")
        for pt in p.portals:
            w.open("Item")
            rf, rt = p.portal_rooms(pt)
            w.val("roomFrom", p.room_index(rf))
            w.val("roomTo", p.room_index(rt))
            w.val("flags", pt.flags)
            w.val("mirrorPriority", 0)
            w.val("opacity", 0)
            w.val("audioOcclusion", 0)
            w.vec4_items("corners", p.portal_corners(pt))
            w.empty("attachedObjects")
            w.close("Item")
        w.close("portals")
    else:
        w.empty("portals")

    # --- entity sets ---
    if set_names:
        w.open("entitySets")
        for s in p.entity_sets:
            members = [e for e in p.entities if e.entity_set == s.name]
            w.open("Item")
            w.text("name", s.name)
            w.int_array("locations", [p.room_index(p.entity_room_id(e)) for e in members])
            if members:
                w.open("entities")
                for e in members:
                    _entity_def(w, e)
                w.close("entities")
            else:
                w.empty("entities")
            w.close("Item")
        w.close("entitySets")
    else:
        w.empty("entitySets")

    w.empty("timeCycleModifiers")
    w.close("Item")
    w.close("archetypes")
    w.text("name", p.name)
    w.empty("dependencies")
    w.empty("compositeEntityTypes")
    w.close("CMapTypes")
    return w.result()


def _rotate(x, y, deg):
    a = math.radians(deg)
    return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)


def ymap_name(p: Project) -> str:
    return f"{p.name}_milo_"


def build_ymap(p: Project) -> str:
    (bx1, by1, bz1), (bx2, by2, bz2) = p.bounds()
    # World-space extents of the rotated interior box.
    pts = [_rotate(x, y, p.heading) for x in (bx1, bx2) for y in (by1, by2)]
    ex1 = min(x for x, _ in pts) + p.pos_x
    ex2 = max(x for x, _ in pts) + p.pos_x
    ey1 = min(y for _, y in pts) + p.pos_y
    ey2 = max(y for _, y in pts) + p.pos_y
    ez1, ez2 = bz1 + p.pos_z, bz2 + p.pos_z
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
