"""Walls MLO Studio makes itself.

A project's wall types (Project.walls: name -> meshgen.Wall settings) are
placed like any prop: an entity whose archetype is the wall type's name. From
them this writes, as CodeWalker XML:

  * a model per wall type (<name>.ydr.xml, with its texture as a .dds),
  * <interior>_walls.ytyp.xml defining those models as archetypes,
  * the interior's collision (<interior>.ybn.xml, linked by the MLO's
    physicsDictionary): every wall's boxes where its entity is now, so it
    follows the walls when they move,
  * for the 3D view only, a preview copy of that collision in world space
    (<interior>_preview.ybn.xml). CodeWalker only draws the collision of
    interiors that are already in the game, so it would never show a new
    interior's; this copy it draws as ordinary map collision.
"""
from __future__ import annotations

import math
import os

from . import meshgen
from .model import Project

TEXTURE = "mlos_plaster"
LOD_DIST = 100.0


def wall_types(p: Project) -> dict:
    return {name: meshgen.Wall(**settings) for name, settings in p.walls.items()}


def wall_entities(p: Project):
    """(entity, Wall) for each wall placed in the interior."""
    types = {n.lower(): w for n, w in wall_types(p).items()}
    return [(e, types[e.archetype.lower()]) for e in p.entities if e.archetype.lower() in types]


def collision_name(p: Project) -> str:
    """The interior's collision file: the project's own setting, or for
    generated walls the interior's name (as Rockstar names theirs)."""
    return p.collision or (p.name if wall_entities(p) else "")


def ytyp_name(p: Project) -> str:
    return f"{p.name}_walls"


def _turn(pt, deg, offset):
    a = math.radians(deg)
    x, y, z = pt
    return (offset[0] + x * math.cos(a) - y * math.sin(a),
            offset[1] + x * math.sin(a) + y * math.cos(a), offset[2] + z)


def collision_boxes(p: Project, world: bool = False) -> list:
    """Every placed wall's boxes (4 vertices each), in the interior's space,
    or in the world where the interior is placed."""
    out = []
    for e, wall in wall_entities(p):
        def place(pt, e=e):
            pt = _turn(pt, e.heading, (e.x, e.y, e.z))
            return _turn(pt, p.heading, (p.pos_x, p.pos_y, p.pos_z)) if world else pt
        out += [meshgen.box_corners(b, place) for b in wall.solid_boxes()]
    return out


def write_xml(p: Project, xml_dir: str, preview: bool = False) -> list[str]:
    """Writes the generated files into xml_dir. Returns the XML paths in
    CodeWalker's load order (models, collisions, archetypes); none without
    walls. The textures go next to them, where conversion looks."""
    types = wall_types(p)
    if not types:
        return []
    os.makedirs(xml_dir, exist_ok=True)
    with open(os.path.join(xml_dir, TEXTURE + ".dds"), "wb") as fh:
        fh.write(meshgen.plaster_dds())
    meshes = {name: wall.mesh() for name, wall in types.items()}
    files = [(f"{name}.ydr", meshgen.ydr_xml(name, m, TEXTURE)) for name, m in meshes.items()]
    boxes = collision_boxes(p)
    if boxes:
        files.append((f"{collision_name(p)}.ybn", meshgen.ybn_xml(boxes)))
        if preview:
            files.append((f"{p.name}_preview.ybn", meshgen.ybn_xml(collision_boxes(p, world=True))))
    files.append((f"{ytyp_name(p)}.ytyp", meshgen.archetype_ytyp_xml(
        ytyp_name(p), [(name, m, LOD_DIST) for name, m in meshes.items()])))
    paths = []
    for fn, text in files:
        paths.append(os.path.join(xml_dir, fn + ".xml"))
        with open(paths[-1], "w", encoding="utf-8") as fh:
            fh.write(text)
    return paths
