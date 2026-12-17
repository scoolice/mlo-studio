"""Walls MLO Studio makes: the wall shape, its XML, and the project's files."""
import dataclasses
import math
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mlo_studio import cwconvert, meshgen, walls  # noqa: E402
from mlo_studio.model import LIMBO, Opening, Project, Portal, Room, Entity, TextureArea  # noqa: E402
from mlo_studio.packager import build_resource, fxmanifest  # noqa: E402
from mlo_studio.xmlgen import build_ytyp  # noqa: E402


def project(heading=0.0):
    p = Project(name="test_mlo", resource_name="test_mlo", pos_x=100.0, pos_y=200.0, pos_z=30.0,
                heading=heading)
    p.walls["test_wall"] = dataclasses.asdict(meshgen.Wall())
    r = Room("shop", 0, 0, 6, 5, 0, 3.2)
    p.rooms.append(r)
    p.entities.append(Entity("test_wall", 1.0, 0.0, 0.0, room=r.id))
    return p


class WallShape(unittest.TestCase):
    def test_door_leaves_three_boxes(self):
        boxes = meshgen.Wall().solid_boxes()
        self.assertEqual(sorted(boxes), [(0.0, 0.0, 0.0, 1.5, 0.2, 3.0), (1.5, 0.0, 2.1, 2.5, 0.2, 3.0),
                                         (2.5, 0.0, 0.0, 4.0, 0.2, 3.0)])

    def test_slab_with_door_and_window(self):
        # A 6 m wall: a door at 1-2 m and a window at 3.5-4.5 m, 1-2 m up.
        s = meshgen.Slab(6.0, 0.0, 3.0, 0.0, 0.2, [(1, 0, 2, 2.1), (3.5, 1, 4.5, 2)])
        self.assertEqual(s.rects(), [(0.0, 0.0, 1, 3.0), (1, 2.1, 2, 3.0), (2, 0.0, 3.5, 3.0),
                                     (3.5, 0.0, 4.5, 1), (3.5, 2, 4.5, 3.0), (4.5, 0.0, 6.0, 3.0)])
        solid = sum((x2 - x1) * (z2 - z1) for x1, z1, x2, z2 in s.rects())
        self.assertAlmostEqual(solid, 6 * 3 - 1 * 2.1 - 1 * 1)
        # Window: 4 reveal faces (incl. a sill); door: 3 (no sill on the floor).
        reveals = [n for n in s.mesh(ends=False, top=False, front=False, back=False).normals[::4]]
        self.assertEqual(len(reveals), 7)

    def test_holes_are_clipped(self):
        s = meshgen.Slab(4.0, 0.0, 3.0, 0.0, 0.2, [(-1, 0, 1, 2), (3.5, 0, 9, 9)])
        self.assertEqual(s.clipped_holes(), [(0.0, 0.0, 1, 2), (3.5, 0.0, 4.0, 3.0)])
        self.assertEqual(s.rects(), [(0.0, 2, 1, 3.0), (1, 0.0, 3.5, 3.0)])

    def test_no_door_and_door_at_the_end(self):
        self.assertEqual(len(meshgen.Wall(door_x=None).solid_boxes()), 1)
        self.assertEqual(len(meshgen.Wall(door_x=0.0).solid_boxes()), 2)

    def test_bad_door(self):
        for w in (meshgen.Wall(door_x=3.5), meshgen.Wall(door_height=3.0), meshgen.Wall(width=0)):
            with self.assertRaises(ValueError):
                w.check()

    def test_faces_point_out(self):
        # Each triangle's winding gives its normal: counter-clockwise seen
        # from the side the game draws, as in Rockstar's models.
        m = meshgen.Wall().mesh()
        for i in range(0, len(m.indices), 3):
            a, b, c = (m.positions[j] for j in m.indices[i:i + 3])
            u = [b[k] - a[k] for k in range(3)]
            v = [c[k] - b[k] for k in range(3)]
            cross = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            n = m.normals[m.indices[i]]
            self.assertGreater(sum(x * y for x, y in zip(cross, n)), 0, (a, b, c, n))

    def test_no_holes_in_the_door(self):
        # Nothing of the wall is drawn inside the door opening.
        w = meshgen.Wall()
        m = w.mesh()
        for x, y, z in m.positions:
            inside = w.door_x < x < w.door_x + w.door_width and z < w.door_height and 0 < y < w.thickness
            self.assertFalse(inside, (x, y, z))


class Xml(unittest.TestCase):
    def test_parse(self):
        m = meshgen.Wall().mesh()
        ydr = ET.fromstring(meshgen.ydr_xml("w", [(m, "tex", True)]))
        data = ydr.find("DrawableModelsHigh/Item/Geometries/Item/VertexBuffer/Data").text.split()
        self.assertEqual(len(data), len(m.positions) * 12)  # pos, normal, colour, uv
        ybn = ET.fromstring(meshgen.ybn_xml([meshgen.box_corners(b) for b in meshgen.Wall().solid_boxes()]))
        child = ybn.find("Bounds/Children/Item")
        self.assertEqual(len(child.findall("Polygons/Box")), 3)
        self.assertEqual(len(child.find("Vertices").text.strip().splitlines()), 12)
        ET.fromstring(meshgen.archetype_ytyp_xml("w_walls", [("w", m, 100.0, "")]))

    def test_game_textures(self):
        # A geometry per texture; only MLO Studio's own is embedded, and the
        # archetype names the game's dictionary for the rest.
        m = meshgen.Wall().mesh()
        ydr = ET.fromstring(meshgen.ydr_xml("w", [(m, "plaster", True), (m, "v_tiles", False)]))
        self.assertEqual([i.findtext("Name") for i in ydr.findall("ShaderGroup/TextureDictionary/Item")],
                         ["plaster"])
        self.assertEqual([i.findtext("Parameters/Item/Name") for i in ydr.findall("ShaderGroup/Shaders/Item")],
                         ["plaster", "v_tiles"])
        self.assertEqual([g.find("ShaderIndex").get("value")
                          for g in ydr.findall("DrawableModelsHigh/Item/Geometries/Item")], ["0", "1"])
        only_game = ET.fromstring(meshgen.ydr_xml("w", [(m, "v_tiles", False)]))
        self.assertIsNone(only_game.find("ShaderGroup/TextureDictionary"))
        ytyp = ET.fromstring(meshgen.archetype_ytyp_xml("w_walls", [("w", m, 100.0, "v_int_24")]))
        self.assertEqual(ytyp.findtext("archetypes/Item/textureDictionary"), "v_int_24")

    def test_dds_header(self):
        dds = meshgen.plaster_dds(64)
        self.assertEqual(dds[:4], b"DDS ")
        self.assertEqual(len(dds), 128 + 64 * 64 * 4)


class ProjectFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def test_collision_follows_the_wall(self):
        p = project()
        before = walls.collision_boxes(p)
        p.entities[0].x += 2.0
        after = walls.collision_boxes(p)
        for b, a in zip(before, after):
            for pb, pa in zip(b, a):
                self.assertAlmostEqual(pa[0], pb[0] + 2.0)

    def test_turned_wall_and_world_copy(self):
        p = project(heading=90.0)
        p.entities[0].heading = 90.0
        local = walls.collision_boxes(p)[0][0]   # wall corner (0,0,0) at the entity
        self.assertEqual(tuple(round(v, 6) for v in local), (1.0, 0.0, 0.0))
        corner = walls.collision_boxes(p)[0][1]  # (1.5, 0, 3) turned 90 degrees: (0, 1.5, 3) + (1, 0, 0)
        self.assertEqual(tuple(round(v, 6) for v in corner), (1.0, 1.5, 3.0))
        world = walls.collision_boxes(p, world=True)[0][1]  # then the interior turned 90 and moved
        self.assertEqual(tuple(round(v, 6) for v in world), (98.5, 201.0, 33.0))

    def test_files_and_link(self):
        p = project()
        names = [os.path.basename(x) for x in walls.write_xml(p, self.dir, preview=True)]
        # The placed wall is built into the shop's model (its inside face) and
        # the exterior (its outside face, at the room's edge).
        self.assertEqual(names, ["test_mlo_room1.ydr.xml", "test_mlo_exterior.ydr.xml", "test_mlo.ybn.xml",
                                 "test_mlo_preview.ybn.xml", "test_mlo_walls.ytyp.xml"])
        self.assertTrue(os.path.isfile(os.path.join(self.dir, walls.TEXTURE + ".dds")))
        mlo = ET.fromstring(build_ytyp(p)).find("archetypes/Item")
        self.assertEqual(mlo.findtext("physicsDictionary"), "test_mlo")

    def test_without_walls(self):
        p = project()
        p.walls.clear()
        self.assertEqual(walls.write_xml(p, self.dir), [])
        self.assertEqual(ET.fromstring(build_ytyp(p)).find("archetypes/Item").findtext("physicsDictionary") or "", "")

    def test_build_resource(self):
        p = project()
        root, log = build_resource(p, self.dir)
        xml = sorted(os.listdir(os.path.join(root, "xml_source")))
        self.assertIn("test_mlo.ybn.xml", xml)
        self.assertNotIn("test_mlo_preview.ybn.xml", xml)  # the preview is for the 3D view only
        self.assertIn("stream/test_mlo_walls.ytyp", fxmanifest(p))

    def test_saved_project_keeps_walls(self):
        p = project()
        path = os.path.join(self.dir, "w.mlo.json")
        p.save(path)
        self.assertEqual(Project.load(path).walls, p.walls)


def two_rooms():
    """A 6 x 5 m shop and a 4 x 5 m back room east of it, sharing the wall
    at x = 6. A door between them and a front door in the shop's south wall."""
    p = Project(name="test_mlo", resource_name="test_mlo", pos_x=100.0, pos_y=200.0, pos_z=30.0)
    shop = Room("shop", 0, 0, 6, 5, 0, 3, make_walls=True)
    back = Room("back", 6, 0, 10, 5, 0, 3, make_walls=True)
    p.rooms += [shop, back]
    p.openings.append(Opening(6, 2, 6, 3, 0, 2.1))      # between them
    p.openings.append(Opening(2, 0, 3.2, 0, 0, 2.2))    # front door
    p.portals.append(Portal(6, 2, 6, 3, 0, 2.1, shop.id, back.id))
    return p, shop, back


class RoomWalls(unittest.TestCase):
    def pieces(self, p, axis, line):
        out = []
        for piece in walls.room_pieces(p):
            a = piece.place((0, 0, 0))
            b = piece.place((piece.slab.length, 0, 0))
            if axis == "y" and a[0] == b[0] == line or axis == "x" and a[1] == b[1] == line:
                out.append((a, b, piece))
        return out

    def test_shared_wall_is_one_wall_with_the_door(self):
        p, _, _ = two_rooms()
        shared = self.pieces(p, "y", 6)
        self.assertEqual(len(shared), 1)
        a, b, piece = shared[0]
        self.assertEqual((a[:2], b[:2]), ((6, 0), (6, 5)))
        self.assertEqual(piece.slab.clipped_holes(), [(2, 0.0, 3, 2.1)])

    def test_front_door_and_filled_corners(self):
        p, _, _ = two_rooms()
        south = self.pieces(p, "x", 0)
        self.assertEqual(len(south), 1)  # one run along both rooms, its ends sticking out
        a, b, piece = south[0]
        self.assertEqual((a[0], b[0]), (-0.1, 10.1))
        self.assertEqual([tuple(round(v, 6) for v in h) for h in piece.slab.clipped_holes()],
                         [(2.1, 0.0, 3.3, 2.2)])
        # Outside, the walls reach exactly half the thickness past the rooms.
        (lo, hi) = walls.shell_meshes(p)[LIMBO].bounds()
        self.assertEqual((tuple(round(v, 6) for v in lo), tuple(round(v, 6) for v in hi)),
                         ((-0.1, -0.1, 0.0), (10.1, 5.1, 3.0)))

    def test_faces_go_to_the_room_they_face(self):
        p, shop, back = two_rooms()
        meshes = walls.shell_meshes(p)
        self.assertEqual(set(meshes), {shop.id, back.id, LIMBO})
        for key, m in meshes.items():
            for corners, normal, _ in m.quads():
                c = [sum(v[i] for v in corners) / 4 for i in range(3)]
                probe = [c[i] + normal[i] * 0.02 for i in range(3)]
                r = walls._room_at(p, probe)
                if key == LIMBO:
                    self.assertTrue(r is None or normal[2] != 0, (corners, normal))
                else:
                    self.assertIs(r, p.room_by_id(key), (corners, normal))
        # The shop sees its floor (facing up) and ceiling (facing down).
        ups = [n for _, n, _ in meshes[shop.id].quads() if n[2] != 0]
        self.assertEqual(sorted(ups), [(0.0, 0.0, -1.0), (0.0, 0.0, 1.0)])

    def test_entities_in_the_ytyp(self):
        p, shop, back = two_rooms()
        mlo = ET.fromstring(build_ytyp(p)).find("archetypes/Item")
        names = [i.findtext("archetypeName") for i in mlo.findall("entities/Item")]
        self.assertEqual(names, ["test_mlo_room1", "test_mlo_room2", "test_mlo_exterior"])
        rooms = mlo.findall("rooms/Item")
        self.assertEqual([r.findtext("attachedObjects") for r in rooms], ["2", "0", "1"])
        self.assertEqual(mlo.findtext("physicsDictionary"), "test_mlo")
        self.assertEqual(walls.model_names(p), names)

    def test_collision_has_walls_floors_and_ceilings(self):
        p, _, _ = two_rooms()
        boxes = walls.collision_boxes(p)
        floors = [b for b in boxes if max(v[2] for v in b) <= 0 + 1e-9]
        self.assertEqual(len(floors), 2)
        self.assertGreater(len(boxes), 2 * 2 + 4)

    def test_stacked_rooms_have_no_roof_between(self):
        p = Project(name="t")
        low = Room("low", 0, 0, 4, 4, 0, 3, make_walls=True)
        up = Room("up", 0, 0, 4, 4, 3, 6, make_walls=True)
        p.rooms += [low, up]
        # Outside, flat faces only under the bottom room and over the top one:
        # nothing at z = 3, where one room's ceiling is the other's floor.
        heights = {round(c[0][2], 6) for c, n, _ in walls.shell_meshes(p)[LIMBO].quads() if n[2] != 0}
        self.assertEqual(heights, {0.0, 6.0})

    def test_portals_cut_nothing(self):
        p, _, _ = two_rooms()
        p.openings.clear()  # only the portal between the rooms is left
        self.assertEqual([piece.slab.clipped_holes() for piece in walls.room_pieces(p)
                          if piece.slab.clipped_holes()], [])

    def test_deep_doorway_gets_a_frame(self):
        p, _, _ = two_rooms()
        door = p.openings[1]
        door.depth = 0.5  # a roll-up door's housing: deeper than the 0.2 m wall
        _, _, piece = self.pieces(p, "x", 0)[0]
        slab = piece.slab
        # Jambs the full height and a head; no sill (it's on the floor).
        self.assertEqual(len(slab.frame_boxes()), 3)
        for x1, y1, z1, x2, y2, z2 in slab.frame_boxes():
            self.assertEqual((round(y1, 6), round(y2, 6)), (-0.25, 0.25))  # sticks out both sides
        # The wall's hole is the frame's outside: 10 cm more round the sides and top.
        self.assertEqual([tuple(round(v, 6) for v in h) for h in slab.clipped_holes()],
                         [(2.0, 0.0, 3.4, 2.3)])
        # The opening itself stays clear.
        for x1, y1, z1, x2, y2, z2 in slab.solid_boxes():
            clear = x2 <= 2.1 + 1e-9 or x1 >= 3.3 - 1e-9 or z1 >= 2.2 - 1e-9
            self.assertTrue(clear, (x1, z1, x2, z2))

    def test_deep_window_gets_a_sill(self):
        s = meshgen.Slab(4.0, 0.0, 3.0, -0.1, 0.1, frames=[(1, 1, 2, 2, 0.4)])
        self.assertEqual(len(s.frame_boxes()), 4)
        self.assertEqual(s.clipped_holes(), [(0.9, 0.9, 2.1, 2.1)])

    def test_stray_opening_is_reported(self):
        from mlo_studio.validate import validate_project
        p, _, _ = two_rooms()
        stray = Opening(3, 2.5, 4, 2.5)  # in the middle of the shop, on no wall
        p.openings.append(stray)
        self.assertEqual(walls.stray_openings(p), [stray])
        self.assertTrue(any(i.obj is stray for i in validate_project(p)))

    def test_opening_bottom_keeps_its_height(self):
        o = Opening(0, 0, 1, 0, 0.0, 2.0)
        o.bottom = 1.0
        self.assertEqual((o.z1, o.z2), (1.0, 3.0))

    def test_saved_project_keeps_openings(self):
        p, _, _ = two_rooms()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "o.mlo.json")
            p.save(path)
            self.assertEqual(Project.load(path).openings, p.openings)

    def test_no_walls_unless_ticked(self):
        p, shop, back = two_rooms()
        shop.make_walls = back.make_walls = False
        self.assertEqual(walls.shell_meshes(p), {})
        self.assertEqual(walls.shell_entities(p), [])
        self.assertFalse(walls.has_walls(p))


class Textures(unittest.TestCase):
    def test_surfaces_of_a_room(self):
        p, shop, _ = two_rooms()
        shop.floor_tex = {"txd": "V_Int_24", "name": "v_24_floor", "size": 2.0}
        parts = walls.shell_parts(p)[shop.id]
        floor = ("v_int_24", "v_24_floor", 2.0)
        self.assertEqual(set(parts), {walls.PLASTER, floor})
        # The floor alone, at 2 m per repeat: the 6 x 5 m shop is 3 x 2.5 repeats.
        m = parts[floor]
        self.assertEqual(len(m.positions), 4)
        us, vs = zip(*m.uvs)
        self.assertEqual((max(us) - min(us), max(vs) - min(vs)), (3.0, 2.5))

    def test_one_dictionary_per_model(self):
        p, shop, back = two_rooms()
        shop.floor_tex = {"txd": "v_int_24", "name": "floor", "size": 1.0}
        shop.walls_tex = {"txd": "v_int_9", "name": "tiles", "size": 1.0}
        p.exterior_tex = {"txd": "v_int_24", "name": "brick", "size": 1.0}
        models = {m.name: m for m in walls.shell_models(p)}
        self.assertEqual(list(models), ["test_mlo_room1", "test_mlo_room1_2", "test_mlo_room2",
                                        "test_mlo_exterior"])
        # Plaster (the ceiling) goes with the first dictionary.
        self.assertEqual({s[1] for s in models["test_mlo_room1"].parts}, {"floor", walls.TEXTURE})
        self.assertEqual(models["test_mlo_room1_2"].txd, "v_int_9")
        self.assertEqual(models["test_mlo_room2"].txd, "")
        self.assertEqual(models["test_mlo_exterior"].txd, "v_int_24")
        # Both of the shop's models are in the shop.
        ents = walls.shell_entities(p)
        self.assertEqual([e.room for e in ents[:2]], [shop.id, shop.id])
        with tempfile.TemporaryDirectory() as d:
            files = walls.write_xml(p, d)
            ytyp = ET.parse([f for f in files if f.endswith(".ytyp.xml")][0]).getroot()
        self.assertEqual([i.findtext("textureDictionary") or "" for i in ytyp.findall("archetypes/Item")],
                         ["v_int_24", "v_int_9", "", "v_int_24"])

    def test_saved_with_the_room(self):
        p, shop, _ = two_rooms()
        shop.walls_tex = {"txd": "v_int_9", "name": "tiles", "size": 0.5}
        p.exterior_tex = {"txd": "v_int_24", "name": "brick", "size": 1.0}
        q = Project.from_dict(p.to_dict())
        self.assertEqual(q.rooms[0].walls_tex, shop.walls_tex)
        self.assertEqual(q.exterior_tex, p.exterior_tex)


def area_of(m, facing=None):
    """A mesh's surface area in m², only of triangles facing `facing` if given."""
    total = 0.0
    for i in range(0, len(m.indices), 3):
        a, b, c = (m.positions[j] for j in m.indices[i:i + 3])
        if facing is not None and m.normals[m.indices[i]] != facing:
            continue
        u, v = [b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)]
        total += math.hypot(u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]) / 2
    return total


TILES = {"txd": "v_int_24", "name": "tiles", "size": 1.0}
WOOD = {"txd": "v_int_24", "name": "wood", "size": 2.0}
TILES_S = walls.surface(TILES)
WOOD_S = walls.surface(WOOD)


class TextureAreas(unittest.TestCase):
    def test_lower_half_of_the_walls(self):
        p, shop, _ = two_rooms()
        p.texture_areas.append(TextureArea(0, 0, 6, 5, 0, 1.2, ["walls"], TILES))
        parts = walls.shell_parts(p)[shop.id]
        tiles = parts[TILES_S]
        self.assertTrue(all(z <= 1.2 + 1e-9 for _, _, z in tiles.positions))
        self.assertTrue(all(n[2] == 0 for n in tiles.normals))  # walls only: not the floor
        # Above 1.2 m the walls stay plaster; the floor is all plaster.
        plaster = parts[walls.PLASTER]
        self.assertAlmostEqual(area_of(plaster, (0.0, 0.0, 1.0)), 30.0)
        # Total wall area is the same as before, just split.
        plain, plain_shop, _ = two_rooms()
        before = area_of(walls.shell_parts(plain)[plain_shop.id][walls.PLASTER])
        self.assertAlmostEqual(area_of(tiles) + area_of(plaster), before)
        # The UVs carry on across the cut: the tiles' top edge is at v = -1.2.
        self.assertAlmostEqual(min(v for _, v in tiles.uvs), -1.2)
        # The back room and the outside are untouched.
        self.assertNotIn(TILES_S, walls.shell_parts(p)[LIMBO])

    def test_a_corner_of_the_floor(self):
        p, shop, back = two_rooms()
        p.texture_areas.append(TextureArea(0, 0, 2, 2, -1, 1, ["floor"], WOOD))
        parts = walls.shell_parts(p)
        self.assertAlmostEqual(area_of(parts[shop.id][WOOD_S]), 4.0)
        self.assertAlmostEqual(area_of(parts[shop.id][walls.PLASTER], (0.0, 0.0, 1.0)), 26.0)
        us = [u for u, _ in parts[shop.id][WOOD_S].uvs]
        self.assertAlmostEqual(max(us) - min(us), 1.0)  # 2 m at 2 m per repeat
        self.assertNotIn(WOOD_S, parts[back.id])

    def test_outside(self):
        p, shop, _ = two_rooms()
        p.texture_areas.append(TextureArea(-1, -1, 11, 6, 0, 1, ["exterior"], TILES))
        parts = walls.shell_parts(p)
        self.assertIn(TILES_S, parts[LIMBO])
        self.assertNotIn(TILES_S, parts[shop.id])

    def test_last_drawn_wins(self):
        p, shop, _ = two_rooms()
        p.texture_areas.append(TextureArea(0, 0, 6, 5, -1, 1, ["floor"], TILES))
        p.texture_areas.append(TextureArea(0, 0, 3, 5, -1, 1, ["floor"], WOOD))
        parts = walls.shell_parts(p)[shop.id]
        self.assertAlmostEqual(area_of(parts[WOOD_S]), 15.0)
        self.assertAlmostEqual(area_of(parts[TILES_S]), 15.0)

    def test_saved_and_removed(self):
        p, _, _ = two_rooms()
        a = TextureArea(0, 0, 2, 2, 0, 1, ["ceiling"], WOOD, name="patch")
        p.texture_areas.append(a)
        self.assertEqual(Project.from_dict(p.to_dict()).texture_areas, [a])
        p.remove(a)
        self.assertEqual(p.texture_areas, [])

    def test_older_save_had_one_target(self):
        d = {"texture_areas": [{"x1": 0, "y1": 0, "x2": 1, "y2": 1, "target": "floor"}]}
        self.assertEqual(Project.from_dict(d).texture_areas[0].targets, ["floor"])

    def test_walls_and_ceiling_at_once(self):
        p, shop, back = two_rooms()
        p.texture_areas.append(TextureArea(0, 0, 6, 5, 0, 3, ["walls", "ceiling"], TILES))
        parts = walls.shell_parts(p)[shop.id]
        self.assertAlmostEqual(area_of(parts[TILES_S], (0.0, 0.0, -1.0)), 30.0)  # the whole ceiling
        self.assertGreater(area_of(parts[TILES_S], (1.0, 0.0, 0.0)), 0.0)        # and walls
        self.assertAlmostEqual(area_of(parts[walls.PLASTER], (0.0, 0.0, 1.0)), 30.0)  # not the floor

    def test_shaped_room(self):
        p, r = cut_corner()
        p.texture_areas.append(TextureArea(3, 0, 6, 4, -1, 1, ["floor"], WOOD))
        parts = walls.shell_parts(p)[r.id]
        # The east half of the cut-corner floor: 3 x 4 minus the 2 x 2 / 2 cut-off.
        self.assertAlmostEqual(area_of(parts[WOOD_S]), 10.0)


class OneKindOfDoor(unittest.TestCase):
    """Doors and windows are openings, in placed walls as in rooms' walls."""

    def plain(self, heading=0.0):
        p = project()
        p.walls["test_wall"]["door_x"] = None  # a plain wall: 4 m from x=1, y 0..0.2
        p.entities[0].heading = heading
        return p

    def test_opening_cuts_a_placed_wall(self):
        p = self.plain()
        p.openings.append(Opening(2.0, 0.1, 3.0, 0.1, 0.0, 2.2))  # on its middle line
        piece = walls.placed_pieces(p)[0]
        self.assertEqual(piece.slab.clipped_holes(), [(1.0, 0.0, 2.0, 2.2)])
        self.assertEqual(walls.stray_openings(p), [])

    def test_turned_placed_wall(self):
        p = self.plain(heading=90.0)  # the wall now runs north from (1, 0)
        p.openings.append(Opening(0.9, 1.0, 0.9, 2.0, 0.0, 2.0))
        self.assertEqual([tuple(round(v, 6) for v in h) for h in walls.placed_pieces(p)[0].slab.clipped_holes()],
                         [(1.0, 0.0, 2.0, 2.0)])

    def test_leaning_wall(self):
        # Leaned 30 degrees around its length: its top moves to its front (-y).
        p = self.plain()
        e = p.entities[0]
        e.rot_x = 30.0
        (corners, z1, z2, _, box), = walls.footprints(p, e, walls.wall_of(p, e))
        self.assertAlmostEqual(z2, 3 * math.cos(math.radians(30)) + 0.2 * math.sin(math.radians(30)), places=6)
        self.assertAlmostEqual(min(c[1] for c in corners), -3 * math.sin(math.radians(30)), places=6)
        self.assertEqual(len(corners), 4)  # seen from above: still a four-sided shape
        # Its collision leans with it.
        self.assertTrue(any(v[1] < -1.0 for v in walls.collision_boxes(p)[-1]))
        # Its sides are still drawn: none mistaken for a top under the ceiling.
        parts = walls.shell_parts(p)
        self.assertTrue(parts)

    def test_tipped_wall_round_trip(self):
        p = self.plain(heading=40.0)
        e = p.entities[0]
        e.rot_x, e.rot_y = 15.0, -20.0
        place, _ = walls.wall_place(e)
        q = (1.2, 0.1, 2.5)
        back = walls.wall_local(e, place(q))
        for a, b in zip(back, q):
            self.assertAlmostEqual(a, b, places=9)

    def test_opening_on_a_tipped_wall(self):
        # Tipped 10 degrees around its width, the far end rising: an opening
        # drawn on its line still makes a hole, a little higher than drawn.
        p = self.plain()
        p.entities[0].rot_y = -10.0
        p.openings.append(Opening(2.0, 0.1, 3.0, 0.1, 0.0, 2.2))
        holes = walls.placed_pieces(p)[0].slab.clipped_holes()
        self.assertEqual(len(holes), 1)
        self.assertEqual(walls.stray_openings(p), [])

    def test_upright_by_default(self):
        e = Entity("x")
        self.assertEqual((e.rot_x, e.rot_y), (0.0, 0.0))
        q = Project.from_dict(project().to_dict())
        self.assertEqual(q.entities[0].rot_x, 0.0)

    def test_old_wall_type_doors_become_openings(self):
        p = project()  # its wall type has a door from 1.5 to 2.5 m
        self.assertEqual(walls.doors_to_openings(p), 1)
        self.assertIsNone(p.walls["test_wall"]["door_x"])
        o = p.openings[0]
        self.assertEqual((o.x1, o.y1, o.x2, o.y2, o.z1, o.z2), (2.5, 0.1, 3.5, 0.1, 0.0, 2.1))
        # The same hole as before.
        self.assertEqual(walls.placed_pieces(p)[0].slab.clipped_holes(), [(1.5, 0.0, 2.5, 2.1)])
        self.assertEqual(walls.doors_to_openings(p), 0)  # only once

    def test_placed_walls_are_built_in_not_written_out(self):
        p = self.plain()
        mlo = ET.fromstring(build_ytyp(p)).find("archetypes/Item")
        names = [i.findtext("archetypeName") for i in mlo.findall("entities/Item")]
        self.assertNotIn("test_wall", names)
        self.assertEqual(names, ["test_mlo_room1", "test_mlo_exterior"])

    def test_portal_finds_its_opening(self):
        p = self.plain()
        o = Opening(2.0, 0.1, 3.0, 0.1, 0.0, 2.2)
        p.openings += [o, Opening(4.0, 0.1, 4.5, 0.1, 1.0, 2.0)]
        self.assertIs(walls.opening_under(p, Portal(1.9, 0.0, 3.2, 0.0)), o)
        self.assertIsNone(walls.opening_under(p, Portal(2.0, 3.0, 3.0, 3.0)))  # elsewhere


def cut_corner():
    """A 6 x 4 room with its north-east corner cut off at 45 degrees."""
    p = Project(name="test_mlo", resource_name="test_mlo", pos_x=100.0)
    r = Room("shop", 0, 0, 6, 4, 0, 3, make_walls=True)
    r.set_corners([(0, 0), (6, 0), (6, 2), (4, 4), (0, 4)])
    p.rooms.append(r)
    return p, r


class ShapedRooms(unittest.TestCase):
    def test_box_is_the_shapes_bounds(self):
        _, r = cut_corner()
        self.assertTrue(r.shaped)
        self.assertEqual(r.bounds(), ((0, 0, 0), (6, 4, 3)))
        self.assertTrue(r.contains_xy(3, 2))
        self.assertFalse(r.contains_xy(5.5, 3.5))  # in the box, but cut off

    def test_rectangle_outline_is_a_plain_room(self):
        p, r = cut_corner()
        plain = Project.from_dict(p.to_dict())
        plain.rooms[0].outline = None
        r.set_corners([(0, 0), (6, 0), (6, 4), (0, 4)])
        self.assertFalse(r.shaped)
        self.assertEqual(walls.shell_meshes(p)[r.id], walls.shell_meshes(plain)[r.id])
        self.assertEqual(walls.collision_boxes(p), walls.collision_boxes(plain))

    def test_shaped_floor_texture(self):
        p, r = cut_corner()
        r.floor_tex = {"txd": "v_int_24", "name": "v_24_floor", "size": 2.0}
        floor = walls.shell_parts(p)[r.id][("v_int_24", "v_24_floor", 2.0)]
        self.assertTrue(all(n == (0.0, 0.0, 1.0) for n in floor.normals))
        us, vs = zip(*floor.uvs)
        self.assertEqual((max(us) - min(us), max(vs) - min(vs)), (3.0, 2.0))  # 6 x 4 m at 2 m
        self.assertEqual([m.txd for m in walls.shell_models(p)], ["v_int_24", ""])

    def test_moving_and_flipping_the_box_keeps_the_shape(self):
        _, r = cut_corner()
        r.x1, r.x2 = r.x1 + 10, r.x2 + 10
        self.assertIn((14.0, 4.0), [tuple(round(v, 6) for v in c) for c in r.corners()])
        r.x1, r.x2 = r.x2, r.x1  # dragged past itself: mirrored, then tidied
        before = sorted(tuple(round(v, 6) for v in c) for c in r.corners())
        r.normalize()
        self.assertEqual(sorted(tuple(round(v, 6) for v in c) for c in r.corners()), before)
        self.assertLess(r.x1, r.x2)

    def test_cut_off_corner_is_outside(self):
        # The point of shaped rooms: the angled wall's outer face belongs to
        # the outside, even though it's inside the room's box.
        p, r = cut_corner()
        meshes = walls.shell_meshes(p)
        out = (round(0.5 ** 0.5, 3),) * 2 + (0.0,)
        inward = tuple(-v for v in out[:2]) + (0.0,)
        normals = lambda m: {tuple(round(v, 3) for v in n) for n in m.normals}
        self.assertIn(out, normals(meshes[LIMBO]))
        self.assertNotIn(out, normals(meshes[r.id]))
        self.assertIn(inward, normals(meshes[r.id]))

    def test_corners_are_mitred(self):
        p, _ = cut_corner()
        runs = sorted((tuple(round(v, 3) for v in piece.place((0, 0, 0))[:2]),
                       tuple(round(v, 3) for v in piece.place((piece.slab.length, 0, 0))[:2]))
                      for piece in walls.room_pieces(p))
        cut = round(0.1 * (2 ** 0.5 - 1), 3)  # half the thickness x tan(22.5 degrees)
        self.assertIn(((0.0, 0.0), (0.0, 4.0)), runs)  # the square corners as before
        self.assertIn(((6.0, 0.0), (6.0, round(2 - cut, 3))), runs)  # stops short of the joint
        self.assertEqual(len({id(j) for j in walls._joints(p).values()}), 2)
        # Collision: the floor, ceiling and joints are triangles.
        self.assertTrue(walls.collision_triangles(p))

    def test_opening_on_the_angled_wall(self):
        p, _ = cut_corner()
        p.openings.append(Opening(5.5, 2.5, 4.5, 3.5, 0.0, 2.2))
        self.assertEqual(walls.stray_openings(p), [])
        angled = [pc for pc in walls.room_pieces(p) if pc.slab.holes]
        self.assertEqual(len(angled), 1)
        (h1, _, h2, _), = angled[0].slab.holes
        self.assertAlmostEqual(h2 - h1, 2 ** 0.5, places=6)

    def test_saved_and_undone(self):
        p, r = cut_corner()
        q = Project.from_dict(p.to_dict())
        self.assertEqual(q.rooms[0].corners(), r.corners())

    def test_bad_shapes(self):
        from mlo_studio.model import polygon_problem
        self.assertIn("cross", polygon_problem([(0, 0), (2, 2), (2, 0), (0, 2)]))
        self.assertIn("3", polygon_problem([(0, 0), (1, 0)]))
        self.assertIn("on top", polygon_problem([(0, 0), (1, 0), (1, 0.01), (0, 1)]))
        self.assertEqual(polygon_problem(cut_corner()[1].corners()), "")


@unittest.skipUnless(cwconvert.supported() and cwconvert.find_codewalker(), "needs CodeWalker")
class CodeWalkerConverts(unittest.TestCase):
    def test_shaped_room_converts(self):
        p, _ = cut_corner()
        p.openings.append(Opening(5.5, 2.5, 4.5, 3.5, 0.0, 2.2))
        with tempfile.TemporaryDirectory() as d:
            files = walls.write_xml(p, os.path.join(d, "xml"), preview=True)
            names = cwconvert.convert(files, d, cwconvert.find_codewalker())
            self.assertEqual(sorted(names), ["test_mlo.ybn", "test_mlo_exterior.ydr", "test_mlo_preview.ybn",
                                             "test_mlo_room1.ydr", "test_mlo_walls.ytyp"])

    def test_all_files_convert(self):
        with tempfile.TemporaryDirectory() as d:
            files = walls.write_xml(project(), os.path.join(d, "xml"), preview=True)
            names = cwconvert.convert(files, d, cwconvert.find_codewalker())
            self.assertEqual(sorted(names), ["test_mlo.ybn", "test_mlo_exterior.ydr", "test_mlo_preview.ybn",
                                             "test_mlo_room1.ydr", "test_mlo_walls.ytyp"])

    def test_room_walls_convert(self):
        p, _, _ = two_rooms()
        p.openings[1].depth = 0.5  # with a frame
        with tempfile.TemporaryDirectory() as d:
            files = walls.write_xml(p, os.path.join(d, "xml"), preview=True)
            names = cwconvert.convert(files, d, cwconvert.find_codewalker())
            self.assertEqual(sorted(names), ["test_mlo.ybn", "test_mlo_exterior.ydr", "test_mlo_preview.ybn",
                                             "test_mlo_room1.ydr", "test_mlo_room2.ydr", "test_mlo_walls.ytyp"])

    def test_game_textures_convert(self):
        p, shop, back = two_rooms()
        shop.floor_tex = {"txd": "v_int_24", "name": "floor", "size": 1.0}
        shop.walls_tex = {"txd": "v_int_9", "name": "tiles", "size": 1.0}
        back.walls_tex = {"txd": "v_int_9", "name": "tiles", "size": 1.0}  # nothing embedded
        back.floor_tex = back.ceiling_tex = back.walls_tex
        with tempfile.TemporaryDirectory() as d:
            files = walls.write_xml(p, os.path.join(d, "xml"))
            names = cwconvert.convert(files, d, cwconvert.find_codewalker())
            self.assertIn("test_mlo_room1_2.ydr", names)
            self.assertIn("test_mlo_room2.ydr", names)

    def test_texture_areas_convert(self):
        p, _, _ = two_rooms()
        p.texture_areas += [TextureArea(0, 0, 10, 5, 0, 1.2, ["walls"], TILES),
                            TextureArea(1, 1, 4, 3, -1, 1, ["floor"], WOOD)]
        with tempfile.TemporaryDirectory() as d:
            files = walls.write_xml(p, os.path.join(d, "xml"))
            names = cwconvert.convert(files, d, cwconvert.find_codewalker())
            self.assertIn("test_mlo_room1.ydr", names)


if __name__ == "__main__":
    unittest.main()
