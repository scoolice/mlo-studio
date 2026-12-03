"""Editing existing MLOs must not lose data: an imported .ytyp exported without
edits must be identical, and edits must only change what was edited.

The fixture is hand-written in CodeWalker's XML format and covers what real
Rockstar interiors contain. Set MLO_STUDIO_VANILLA_DIR to a folder of
CodeWalker .ytyp.xml exports to also check those (no game files are committed).
"""
import glob
import math
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mlo_studio import cwconvert  # noqa: E402
from mlo_studio.cwbridge import apply_ymap_placement, import_ytyp, read_mlo_names  # noqa: E402
from mlo_studio.model import Project, Room, Entity, UNLISTED  # noqa: E402
from mlo_studio.packager import build_resource  # noqa: E402
from mlo_studio.xmlgen import build_ytyp, build_ymap, writes_ymap, ymap_name, ytyp_name  # noqa: E402
from mlo_studio.validate import validate_project, ERROR  # noqa: E402

FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<CMapTypes>
 <extensions />
 <archetypes>
  <Item type="CBaseArchetypeDef">
   <lodDist value="100" />
   <flags value="536870912" />
   <name>shop_prop_a</name>
   <assetType>ASSET_TYPE_DRAWABLE</assetType>
   <extensions />
  </Item>
  <Item type="CMloArchetypeDef">
   <lodDist value="121" />
   <flags value="0" />
   <specialAttribute value="0" />
   <bbMin x="0" y="0" z="0" />
   <bbMax x="0" y="0" z="0" />
   <bsCentre x="0" y="0" z="0" />
   <bsRadius value="0" />
   <hdTextureDist value="5" />
   <name>hash_08EFAAB9</name>
   <textureDictionary />
   <clipDictionary />
   <drawableDictionary />
   <physicsDictionary>hash_08EFAAB9</physicsDictionary>
   <assetType>ASSET_TYPE_ASSETLESS</assetType>
   <assetName>hash_08EFAAB9</assetName>
   <extensions />
   <mloFlags value="1024" />
   <entities>
    <Item type="CEntityDef">
     <archetypeName>tilted_lamp</archetypeName>
     <flags value="18350114" />
     <guid value="2559883245" />
     <position x="-1.619621" y="-2.0254946" z="0.019779" />
     <rotation x="-0.0166924169" y="-0.0402990592" z="-0.923000204" w="0.382319203" />
     <scaleXY value="1" />
     <scaleZ value="1.25" />
     <parentIndex value="-1" />
     <lodDist value="-1" />
     <childLodDist value="0" />
     <lodLevel>LODTYPES_DEPTH_ORPHANHD</lodLevel>
     <numChildren value="0" />
     <priorityLevel>PRI_REQUIRED</priorityLevel>
     <extensions>
      <Item type="CExtensionDefLightEffect">
       <name>tilted_lamp</name>
       <offsetPosition x="0" y="0" z="0.5" />
      </Item>
     </extensions>
     <ambientOcclusionMultiplier value="255" />
     <artificialAmbientOcclusion value="255" />
     <tintValue value="0" />
    </Item>
    <Item type="CEntityDef">
     <archetypeName>door_left</archetypeName>
     <flags value="1572864" />
     <guid value="11" />
     <position x="2.5" y="-3" z="0" />
     <rotation x="0" y="0" z="0" w="1" />
     <scaleXY value="1" />
     <scaleZ value="1" />
     <parentIndex value="-1" />
     <lodDist value="-1" />
     <childLodDist value="0" />
     <lodLevel>LODTYPES_DEPTH_ORPHANHD</lodLevel>
     <numChildren value="0" />
     <priorityLevel>PRI_REQUIRED</priorityLevel>
     <extensions />
     <ambientOcclusionMultiplier value="255" />
     <artificialAmbientOcclusion value="255" />
     <tintValue value="0" />
    </Item>
    <Item type="CEntityDef">
     <archetypeName>door_right</archetypeName>
     <flags value="1572864" />
     <guid value="12" />
     <position x="3.5" y="-3" z="0" />
     <rotation x="0" y="0" z="1" w="0" />
     <scaleXY value="1" />
     <scaleZ value="1" />
     <parentIndex value="-1" />
     <lodDist value="-1" />
     <childLodDist value="0" />
     <lodLevel>LODTYPES_DEPTH_ORPHANHD</lodLevel>
     <numChildren value="0" />
     <priorityLevel>PRI_OPTIONAL_LOW</priorityLevel>
     <extensions />
     <ambientOcclusionMultiplier value="200" />
     <artificialAmbientOcclusion value="255" />
     <tintValue value="3" />
    </Item>
    <Item type="CEntityDef">
     <archetypeName>unlisted_thing</archetypeName>
     <flags value="0" />
     <guid value="13" />
     <position x="0" y="0" z="1" />
     <rotation x="0" y="0" z="0" w="1" />
     <scaleXY value="1" />
     <scaleZ value="1" />
     <parentIndex value="-1" />
     <lodDist value="20" />
     <childLodDist value="0" />
     <lodLevel>LODTYPES_DEPTH_ORPHANHD</lodLevel>
     <numChildren value="0" />
     <priorityLevel>PRI_REQUIRED</priorityLevel>
     <extensions />
     <ambientOcclusionMultiplier value="255" />
     <artificialAmbientOcclusion value="255" />
     <tintValue value="0" />
    </Item>
    <Item type="CEntityDef">
     <archetypeName>counter</archetypeName>
     <flags value="1572864" />
     <guid value="14" />
     <position x="6.123456789" y="1.5" z="0" />
     <rotation x="0" y="0" z="0.70710677" w="0.70710677" />
     <scaleXY value="1" />
     <scaleZ value="1" />
     <parentIndex value="-1" />
     <lodDist value="60" />
     <childLodDist value="0" />
     <lodLevel>LODTYPES_DEPTH_ORPHANHD</lodLevel>
     <numChildren value="0" />
     <priorityLevel>PRI_REQUIRED</priorityLevel>
     <extensions />
     <ambientOcclusionMultiplier value="255" />
     <artificialAmbientOcclusion value="255" />
     <tintValue value="0" />
    </Item>
   </entities>
   <rooms>
    <Item>
     <name>limbo</name>
     <bbMin x="3.40282347E+38" y="3.40282347E+38" z="3.40282347E+38" />
     <bbMax x="-3.40282347E+38" y="-3.40282347E+38" z="-3.40282347E+38" />
     <blend value="1" />
     <timecycleName />
     <secondaryTimecycleName />
     <flags value="0" />
     <portalCount value="1" />
     <floorId value="0" />
     <exteriorVisibiltyDepth value="-1" />
     <attachedObjects />
    </Item>
    <Item>
     <name>V_Shop_Main</name>
     <bbMin x="-4.00000048" y="-3" z="-0.140964031" />
     <bbMax x="4" y="3" z="3.5" />
     <blend value="1" />
     <timecycleName>int_GasStation</timecycleName>
     <secondaryTimecycleName>hash_1234ABCD</secondaryTimecycleName>
     <flags value="96" />
     <portalCount value="3" />
     <floorId value="0" />
     <exteriorVisibiltyDepth value="2" />
     <attachedObjects>0</attachedObjects>
    </Item>
    <Item>
     <name>V_Shop_Back</name>
     <bbMin x="4" y="-3" z="0" />
     <bbMax x="8" y="3" z="3" />
     <blend value="0.5" />
     <timecycleName>int_motelroom</timecycleName>
     <secondaryTimecycleName />
     <flags value="111" />
     <portalCount value="2" />
     <floorId value="0" />
     <exteriorVisibiltyDepth value="-1" />
     <attachedObjects>4</attachedObjects>
    </Item>
   </rooms>
   <portals>
    <Item>
     <roomFrom value="1" />
     <roomTo value="0" />
     <flags value="64" />
     <mirrorPriority value="0" />
     <opacity value="0" />
     <audioOcclusion value="0" />
     <corners>
      <Item>3.99708152, -3, -0.140964031, NaN</Item>
      <Item>3.99708152, -3, 2.439238, NaN</Item>
      <Item>2.41834664, -3, 2.439238, NaN</Item>
      <Item>2.41834664, -3, -0.140964031, NaN</Item>
     </corners>
     <attachedObjects>2 1</attachedObjects>
    </Item>
    <Item>
     <roomFrom value="1" />
     <roomTo value="2" />
     <flags value="8256" />
     <mirrorPriority value="2" />
     <opacity value="50" />
     <audioOcclusion value="12345" />
     <corners>
      <Item>4, -0.5, 2.2, NaN</Item>
      <Item>4, 0.5, 2.2, NaN</Item>
      <Item>4, 0.5, 0, NaN</Item>
      <Item>4, -0.5, 0, NaN</Item>
     </corners>
     <attachedObjects />
    </Item>
    <Item>
     <roomFrom value="1" />
     <roomTo value="2" />
     <flags value="0" />
     <mirrorPriority value="0" />
     <opacity value="0" />
     <audioOcclusion value="0" />
     <corners>
      <Item>5, 1, 3, NaN</Item>
      <Item>6, 1, 3, NaN</Item>
      <Item>6, 2, 3, NaN</Item>
      <Item>5, 2, 3, NaN</Item>
     </corners>
     <attachedObjects />
    </Item>
   </portals>
   <entitySets>
    <Item>
     <name>hash_91BC1438</name>
     <locations>2</locations>
     <entities>
      <Item type="CEntityDef">
       <archetypeName>set_box</archetypeName>
       <flags value="1572864" />
       <guid value="21" />
       <position x="6" y="-2" z="0" />
       <rotation x="0" y="0" z="0" w="1" />
       <scaleXY value="0.8" />
       <scaleZ value="1" />
       <parentIndex value="-1" />
       <lodDist value="30" />
       <childLodDist value="0" />
       <lodLevel>LODTYPES_DEPTH_ORPHANHD</lodLevel>
       <numChildren value="0" />
       <priorityLevel>PRI_REQUIRED</priorityLevel>
       <extensions />
       <ambientOcclusionMultiplier value="255" />
       <artificialAmbientOcclusion value="255" />
       <tintValue value="0" />
      </Item>
     </entities>
    </Item>
   </entitySets>
   <timeCycleModifiers>
    <Item>
     <name>int_tunnel</name>
     <sphere x="1" y="2" z="3" w="4" />
     <percentage value="100" />
     <range value="5" />
     <startHour value="0" />
     <endHour value="24" />
    </Item>
   </timeCycleModifiers>
  </Item>
  <Item type="CBaseArchetypeDef">
   <lodDist value="35" />
   <flags value="0" />
   <name>shop_prop_b</name>
   <assetType>ASSET_TYPE_DRAWABLE</assetType>
   <extensions />
  </Item>
  <Item type="CMloArchetypeDef">
   <lodDist value="50" />
   <name>second_mlo</name>
   <entities />
   <rooms />
   <portals />
   <entitySets />
  </Item>
 </archetypes>
 <name>v_int_test</name>
 <dependencies>
  <Item>some_dependency</Item>
 </dependencies>
 <compositeEntityTypes />
</CMapTypes>
"""


def canon(el):
    """Element tree as plain data. Whitespace inside text is collapsed, because
    CodeWalker wraps long index lists and ignores the wrapping."""
    return (el.tag, sorted(el.attrib.items()), " ".join((el.text or "").split()),
            [canon(c) for c in el])


def mlo(root, name="hash_08EFAAB9"):
    return next(i for i in root.findall("archetypes/Item") if i.findtext("name") == name)


class FixtureCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "v_int_test.ytyp.xml")
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write(FIXTURE)
        self.orig = ET.fromstring(FIXTURE)
        self.p, self.warnings = import_ytyp(self.path)

    def export(self, p=None):
        return ET.fromstring(build_ytyp(p or self.p))

    def ent(self, name):
        return next(e for e in self.p.entities if e.archetype == name)

    def items(self, root, path):
        return mlo(root).findall(path)



class Lossless(FixtureCase):
    # --- unedited ------------------------------------------------------
    def test_unedited_export_is_identical(self):
        self.assertEqual(canon(self.export()), canon(self.orig))

    def test_identical_after_saving_project(self):
        path = os.path.join(self.tmp.name, "x.mlo.json")
        self.p.save(path)
        self.assertEqual(canon(self.export(Project.load(path))), canon(self.orig))

    def test_import_model(self):
        p = self.p
        self.assertEqual(p.ytyp_name, "v_int_test")
        self.assertEqual(p.resource_name, "hash_08efaab9")
        door = p.portals[0]
        self.assertEqual([p.entities[[e.id for e in p.entities].index(i)].archetype
                          for i in door.attached], ["door_right", "door_left"])
        self.assertIs(p.entity_portal(self.ent("door_left")), door)
        self.assertEqual(self.ent("unlisted_thing").room, UNLISTED)
        self.assertEqual(self.ent("counter").room, p.rooms[1].id)  # pinned, not "auto"
        self.assertTrue(any("horizontal" in w for w in self.warnings))
        self.assertTrue(any("tilted" in w for w in self.warnings))

    # --- edits ----------------------------------------------------------
    def test_delete_entity_shifts_indices_only(self):
        self.p.remove(self.ent("tilted_lamp"))
        out = self.export()
        rooms = self.items(out, "rooms/Item")
        self.assertEqual(rooms[1].findtext("attachedObjects") or "", "")
        self.assertEqual(rooms[2].findtext("attachedObjects"), "3")
        self.assertEqual(self.items(out, "portals/Item")[0].findtext("attachedObjects"), "1 0")
        before = [canon(e) for e in self.items(self.orig, "entities/Item")[1:]]
        self.assertEqual([canon(e) for e in self.items(out, "entities/Item")], before)

    def test_move_room_changes_only_its_bounds(self):
        self.p.rooms[1].x2 = 9.0
        out = self.export()
        a, b = self.items(self.orig, "rooms/Item"), self.items(out, "rooms/Item")
        self.assertEqual(b[2].find("bbMax").get("x"), "9.000000")
        self.assertEqual(b[2].find("bbMin").attrib, a[2].find("bbMin").attrib)
        self.assertEqual(canon(b[0]), canon(a[0]))
        self.assertEqual(canon(b[1]), canon(a[1]))
        for tag in ("blend", "flags", "timecycleName"):
            self.assertEqual(canon(b[2].find(tag)), canon(a[2].find(tag)))

    def test_heading_change_keeps_tilt(self):
        e = self.ent("tilted_lamp")
        e.heading += 90.0
        rot = self.items(self.export(), "entities/Item")[0].find("rotation")
        q = [float(rot.get(k)) for k in "xyzw"]
        self.assertAlmostEqual(sum(v * v for v in q), 1.0, places=5)
        # Tilt is the angle between the rotated up-axis and Z: unchanged by turning about Z.
        def up_z(x, y, z, w):
            return 1 - 2 * (x * x + y * y)
        s = (-0.0166924169, -0.0402990592, -0.923000204, 0.382319203)
        self.assertAlmostEqual(up_z(*q), up_z(*s), places=5)
        # Re-importing reads the new heading back.
        path = os.path.join(self.tmp.name, "h.ytyp.xml")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(build_ytyp(self.p))
        p2, _ = import_ytyp(path)
        h = next(x for x in p2.entities if x.archetype == "tilted_lamp").heading
        d = (h - e.heading) % 360
        self.assertLess(min(d, 360 - d), 1e-3)

    def test_move_entity_keeps_other_fields(self):
        self.ent("door_right").x = 3.0
        a = self.items(self.orig, "entities/Item")[2]
        b = self.items(self.export(), "entities/Item")[2]
        self.assertEqual(b.find("position").attrib,
                         {"x": "3.000000", "y": "-3.000000", "z": "0.000000"})
        for tag in ("rotation", "priorityLevel", "ambientOcclusionMultiplier", "tintValue",
                    "guid"):
            self.assertEqual(canon(b.find(tag)), canon(a.find(tag)))

    def test_portal_edit_rewrites_only_corners(self):
        self.p.portals[1].z2 = 2.5
        a = self.items(self.orig, "portals/Item")[1]
        b = self.items(self.export(), "portals/Item")[1]
        self.assertNotEqual(canon(b.find("corners")), canon(a.find("corners")))
        for tag in ("flags", "mirrorPriority", "opacity", "audioOcclusion", "roomFrom",
                    "roomTo"):
            self.assertEqual(canon(b.find(tag)), canon(a.find(tag)))
        # The untouched stairwell portal keeps its exact corners.
        self.assertEqual(canon(self.items(self.export(), "portals/Item")[2]),
                         canon(self.items(self.orig, "portals/Item")[2]))

    def test_add_room_and_entity(self):
        r = Room("new_room", 8, -3, 10, 3, 0, 3)
        self.p.rooms.append(r)
        self.p.entities.append(Entity("new_prop", 9, 0, 0, room=r.id))
        out = self.export()
        rooms = self.items(out, "rooms/Item")
        self.assertEqual(rooms[3].findtext("name"), "new_room")
        self.assertEqual(rooms[3].findtext("attachedObjects"), "5")
        self.assertEqual(self.items(out, "entities/Item")[5].findtext("archetypeName"),
                         "new_prop")
        self.assertEqual(canon(rooms[1]), canon(self.items(self.orig, "rooms/Item")[1]))

    def test_no_self_check_warning(self):
        self.assertFalse(any("couldn't reproduce" in w for w in self.warnings), self.warnings)

    def test_self_check_warns_when_not_reproducible(self):
        # The counter listed in both rooms: MLO Studio keeps one room per prop.
        path = os.path.join(self.tmp.name, "odd.ytyp.xml")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(FIXTURE.replace("<attachedObjects>0</attachedObjects>",
                                     "<attachedObjects>0 4</attachedObjects>"))
        _, w = import_ytyp(path)
        self.assertIn("couldn't reproduce", w[0])

    def test_deleting_portal_frees_its_doors(self):
        door = self.ent("door_left")
        self.p.remove(self.p.portals[0])
        self.assertEqual(door.room, "auto")
        self.assertEqual(self.p.entity_room_id(door), self.p.rooms[0].id)

    def test_portal_geometry_edit_keeps_imported_links(self):
        pt = self.p.portals[1]
        links = (pt.room_from, pt.room_to)
        pt.z2 = 2.0
        self.p.portal_moved(pt)
        self.assertEqual((pt.room_from, pt.room_to), links)

    def test_rename_mlo_and_rest_of_file_kept(self):
        self.p.name = "my_shop"
        out = self.export()
        m = mlo(out, "my_shop")
        self.assertEqual(m.findtext("assetName"), "my_shop")
        self.assertEqual(m.findtext("physicsDictionary"), "hash_08EFAAB9")
        # A renamed MLO is a copy: the other interior stays in the original file only.
        names = [i.findtext("name") for i in out.findall("archetypes/Item")]
        self.assertEqual(names, ["shop_prop_a", "my_shop", "shop_prop_b"])
        self.assertEqual(out.findtext("dependencies/Item"), "some_dependency")


PLACEMENT = """<?xml version="1.0" encoding="UTF-8"?>
<CMapData>
 <name>hw1_02_interior_v_int_test_milo_</name>
 <parent>hw1_02_strm_0</parent>
 <flags value="0" />
 <contentFlags value="9" />
 <streamingExtentsMin x="70.5" y="-80.25" z="-280" />
 <streamingExtentsMax x="690.5" y="530.25" z="340" />
 <entitiesExtentsMin x="370.5" y="219.75" z="20" />
 <entitiesExtentsMax x="390.5" y="230.25" z="40" />
 <entities>
  <Item type="CMloInstanceDef">
   <archetypeName>hash_08EFAAB9</archetypeName>
   <flags value="1572865" />
   <guid value="3197612817" />
   <position x="376.1398" y="329.2645" z="102.5663" />
   <rotation x="0" y="0" z="-0.1229" w="0.9924" />
   <scaleXY value="1" />
   <scaleZ value="1" />
   <parentIndex value="-1" />
   <lodDist value="300" />
   <childLodDist value="0" />
   <lodLevel>LODTYPES_DEPTH_HD</lodLevel>
   <numChildren value="0" />
   <priorityLevel>PRI_REQUIRED</priorityLevel>
   <extensions />
   <ambientOcclusionMultiplier value="255" />
   <artificialAmbientOcclusion value="255" />
   <tintValue value="0" />
   <groupId value="0" />
   <floorId value="0" />
   <defaultEntitySets />
   <numExitPortals value="1" />
   <MLOInstflags value="2" />
  </Item>
 </entities>
 <containerLods />
 <boxOccluders />
 <occludeModels />
 <physicsDictionaries />
 <instancedData>
  <ImapLink />
  <PropInstanceList />
  <GrassInstanceList />
 </instancedData>
 <timeCycleModifiers />
 <carGenerators />
 <block>
  <version value="0" />
  <flags value="0" />
  <name>hw1_02_interior_v_int_test_milo_</name>
  <exportedBy>rockstar</exportedBy>
  <owner />
  <time>01 March 2013 10:00</time>
 </block>
</CMapData>
"""


class Placement(FixtureCase):
    """A copy of an imported MLO gets its own .ytyp, and the original placement
    ymap (same file name, so it replaces the original) is pointed at the copy."""

    def setUp(self):
        super().setUp()
        self.ypath = os.path.join(self.tmp.name, "hw1_02_interior_v_int_test_milo_.ymap.xml")
        with open(self.ypath, "w", encoding="utf-8") as fh:
            fh.write(PLACEMENT)
        self.yorig = ET.fromstring(PLACEMENT)
        self.assertEqual(apply_ymap_placement(self.p, self.ypath), [])

    def ymap(self, p=None):
        return ET.fromstring(build_ymap(p or self.p))

    def inst(self, root):
        return root.find("entities/Item")

    def test_unedited(self):
        self.assertEqual(canon(self.ymap()), canon(self.yorig))
        self.assertEqual(ymap_name(self.p), "hw1_02_interior_v_int_test_milo_")
        self.assertFalse(writes_ymap(self.p))
        self.assertFalse(self.p.is_copy)

    def test_placement_lod_does_not_edit_ytyp(self):
        self.assertEqual(self.p.lod_dist, 121.0)
        self.assertEqual(canon(self.export()), canon(self.orig))

    def test_copy(self):
        self.p.name = "v_int_test_vinewood"
        self.assertTrue(self.p.is_copy)
        self.assertEqual(ytyp_name(self.p), "v_int_test_vinewood")
        out = self.export()
        self.assertEqual(out.findtext("name"), "v_int_test_vinewood")
        names = [i.findtext("name") for i in out.findall("archetypes/Item")]
        self.assertEqual(names, ["shop_prop_a", "v_int_test_vinewood", "shop_prop_b"])
        # Only the MLO name changes in the placement file.
        y = self.ymap()
        self.assertEqual(self.inst(y).findtext("archetypeName"), "v_int_test_vinewood")
        self.inst(y).find("archetypeName").text = "hash_08EFAAB9"
        self.assertEqual(canon(y), canon(self.yorig))
        self.assertTrue(writes_ymap(self.p))

    def test_rename_case_only_is_not_a_copy(self):
        self.p.name = "HASH_08efaab9"
        self.assertFalse(self.p.is_copy)

    def test_move(self):
        self.p.pos_x += 10.0
        y = self.ymap()
        self.assertEqual(self.inst(y).find("position").get("x"), f"{386.1398:.6f}")
        self.assertNotEqual(canon(y.find("entitiesExtentsMin")),
                            canon(self.yorig.find("entitiesExtentsMin")))
        for tag in ("rotation", "guid", "lodDist", "lodLevel", "MLOInstflags"):
            self.assertEqual(canon(self.inst(y).find(tag)), canon(self.inst(self.yorig).find(tag)))
        self.assertTrue(writes_ymap(self.p))

    def test_turn_reads_back(self):
        self.p.heading += 90.0
        q = [float(self.inst(self.ymap()).find("rotation").get(k)) for k in "xyzw"]
        h = math.degrees(2 * math.atan2(q[2], q[3]))
        d = (h - self.p.heading) % 360
        self.assertLess(min(d, 360 - d), 1e-3)

    def test_default_sets(self):
        self.p.entity_sets[0].default_on = True
        self.assertEqual([i.text for i in self.inst(self.ymap()).findall("defaultEntitySets/Item")],
                         ["hash_91BC1438"])

    def test_saved_project_keeps_placement(self):
        path = os.path.join(self.tmp.name, "x.mlo.json")
        self.p.save(path)
        p2 = Project.load(path)
        self.assertEqual(canon(self.ymap(p2)), canon(self.yorig))
        self.assertFalse(writes_ymap(p2))

    def test_build_copy(self):
        self.p.name = self.p.resource_name = "v_int_test_vinewood"
        root, log = build_resource(self.p, self.tmp.name)
        xml_dir = os.path.join(root, "xml_source")
        self.assertEqual(sorted(os.listdir(xml_dir)),
                         ["hw1_02_interior_v_int_test_milo_.ymap.xml",
                          "v_int_test_vinewood.ytyp.xml"])
        with open(os.path.join(root, "NEXT_STEPS.txt"), encoding="utf-8") as fh:
            self.assertIn("copy of 'hash_08EFAAB9'", fh.read())

    def test_placement_imported_after_copying(self):
        p, _ = import_ytyp(self.path)
        p.name = "v_int_test_vinewood"
        self.assertEqual(apply_ymap_placement(p, self.ypath), [])
        self.assertEqual(self.inst(self.ymap(p)).findtext("archetypeName"), "v_int_test_vinewood")

    def test_copy_without_placement_warns(self):
        p, _ = import_ytyp(self.path)
        p.name = p.resource_name = "v_int_test_vinewood"
        self.assertTrue(any("isn't placed anywhere" in i.message for i in validate_project(p)))
        root, log = build_resource(p, self.tmp.name)
        self.assertEqual(os.listdir(os.path.join(root, "xml_source")),
                         ["v_int_test_vinewood.ytyp.xml"])
        self.assertTrue(any(l.startswith("WARNING: no placement") for l in log))


class RoomsFromWalls(unittest.TestCase):
    """Rockstar's stored room boxes are often metres off. A room whose walls
    (models defined in the same file) cover a different area is shown there."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        xml = FIXTURE.replace(
            "<name>shop_prop_a</name>",
            '<bbMin x="-1" y="-1" z="0" />\n   <bbMax x="1" y="1" z="3" />\n'
            "   <name>shop_prop_a</name>").replace(
            "<archetypeName>counter</archetypeName>",
            "<archetypeName>shop_prop_a</archetypeName>")
        self.path = os.path.join(self.tmp.name, "v_int_walls.ytyp.xml")
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write(xml)
        self.orig = ET.fromstring(xml)
        self.p, self.warnings = import_ytyp(self.path)
        self.back = self.p.rooms[1]

    def test_room_shown_at_its_walls(self):
        b = self.back
        self.assertEqual((b.x1, b.y1, b.x2, b.y2), (5.123, 0.5, 7.123, 2.5))
        self.assertEqual(b.file_box, [4.0, -3.0, 0.0, 8.0, 3.0, 3.0])
        self.assertIsNone(self.p.rooms[0].file_box)  # no walls in the file: unchanged
        self.assertTrue(any("V_Shop_Back" in w and "walls" in w for w in self.warnings))
        self.assertFalse(any("couldn't reproduce" in w for w in self.warnings))

    def test_unedited_export_is_identical(self):
        self.assertEqual(canon(ET.fromstring(build_ytyp(self.p))), canon(self.orig))
        path = os.path.join(self.tmp.name, "x.mlo.json")
        self.p.save(path)
        self.assertEqual(canon(ET.fromstring(build_ytyp(Project.load(path)))), canon(self.orig))

    def test_editing_room_writes_the_shown_box(self):
        self.back.x2 = 7.5
        rooms = mlo(ET.fromstring(build_ytyp(self.p))).findall("rooms/Item")
        self.assertEqual(rooms[2].find("bbMin").attrib,
                         {"x": "5.123000", "y": "0.500000", "z": "0.000000"})
        self.assertEqual(rooms[2].find("bbMax").get("x"), "7.500000")
        orig = mlo(self.orig).findall("rooms/Item")
        self.assertEqual(canon(rooms[1]), canon(orig[1]))


class ImportedValidation(FixtureCase):
    def errors(self):
        return [i.message for i in validate_project(self.p) if i.severity == ERROR]

    def test_original_quirks_do_not_block(self):
        # Hash name, stairwell portal with zero height... were already in the file.
        self.assertEqual(self.errors(), [])
        msgs = [i.message for i in validate_project(self.p)]
        self.assertFalse(any("unlisted_thing" in m or "door_left" in m for m in msgs), msgs)

    def test_relinked_portal_is_not_treated_as_original(self):
        pt = self.p.portals[1]
        pt.room_to = pt.room_from
        self.assertTrue(any("connects a room to itself" in m for m in self.errors()))

    def test_edited_problem_blocks_again(self):
        self.p.portals[1].x2 = self.p.portals[1].x1
        self.p.portals[1].y2 = self.p.portals[1].y1
        self.assertTrue(any("zero width" in m for m in self.errors()))


class LosslessCodeWalker(unittest.TestCase):
    """CodeWalker turns the original and our export into identical binaries."""

    @unittest.skipUnless(cwconvert.supported() and cwconvert.find_codewalker(),
                         "CodeWalker not installed")
    def test_same_binary(self):
        cw = cwconvert.find_codewalker()
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a"), os.path.join(d, "b")
            os.makedirs(a)
            os.makedirs(b)
            src = os.path.join(a, "v_int_test.ytyp.xml")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(FIXTURE)
            p, _ = import_ytyp(src)
            ours = os.path.join(b, "v_int_test.ytyp.xml")
            with open(ours, "w", encoding="utf-8") as fh:
                fh.write(build_ytyp(p))
            cwconvert.convert([src], a, cw)
            cwconvert.convert([ours], b, cw)
            with open(os.path.join(a, "v_int_test.ytyp"), "rb") as fa, \
                    open(os.path.join(b, "v_int_test.ytyp"), "rb") as fb:
                self.assertEqual(fa.read(), fb.read())


VANILLA = os.environ.get("MLO_STUDIO_VANILLA_DIR", "")


@unittest.skipUnless(VANILLA and os.path.isdir(VANILLA), "MLO_STUDIO_VANILLA_DIR not set")
class LosslessVanilla(unittest.TestCase):
    def test_every_mlo_round_trips(self):
        files = sorted(glob.glob(os.path.join(VANILLA, "*.ytyp.xml")))
        self.assertTrue(files)
        bad = []
        for path in files:
            orig = canon(ET.parse(path).getroot())
            for name in read_mlo_names(path):
                p, _ = import_ytyp(path, name)
                if canon(ET.fromstring(build_ytyp(p))) != orig:
                    bad.append(f"{os.path.basename(path)}:{name}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
