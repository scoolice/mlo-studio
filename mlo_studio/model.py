"""Project data model for an MLO interior.

Coordinates are MLO-local metres (the same space you model in Blender,
with the interior's origin at 0,0,0). X = east, Y = north, Z = up.
Rooms are axis-aligned boxes, which is exactly how GTA stores room
bounds in a .ytyp, so what you draw here is what the game gets. A room can
also have a shape (Room.outline, MLO Studio only): its walls, floor and
ceiling follow the shape, and the game gets the box around it.
"""
from __future__ import annotations

import json
import math
import uuid
from dataclasses import dataclass, field, asdict

LIMBO = ""  # room id used for "outside / limbo" (room index 0 in the ytyp)
UNLISTED = "unlisted"  # entity in no room's list (only seen in imported files)

# Imported objects keep their original CodeWalker XML in `raw` and the values of
# their editable fields at import time in `orig`. Export rewrites only the
# fields that changed since import, so anything MLO Studio doesn't model
# (extensions, tilt, scale, guids, exact float text...) survives unchanged.

PROJECT_VERSION = 1


def new_id() -> str:
    return uuid.uuid4().hex[:8]


def polygon_area(pts) -> float:
    """Signed area: positive when the corners go counter-clockwise."""
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1])) / 2


def in_polygon(x: float, y: float, pts, eps: float = 1e-6) -> bool:
    """True inside the polygon or within eps of its edges."""
    inside = False
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / L2))
        if math.hypot(x - (x1 + t * dx), y - (y1 + t * dy)) <= eps:
            return True
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * dx / dy:
            inside = not inside
    return inside


def polygon_problem(pts) -> str:
    """Why a room shape can't be built, or "" if it's fine."""
    n = len(pts)
    if n < 3:
        return "it needs at least 3 corners"
    for i in range(n):
        if math.dist(pts[i], pts[(i + 1) % n]) < 0.05:
            return "two corners are on top of each other"
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        for j in range(i + 2, n):
            if (j + 1) % n == i:
                continue  # neighbouring edges share a corner
            c, d = pts[j], pts[(j + 1) % n]
            if cross(a, b, c) * cross(a, b, d) < 0 and cross(c, d, a) * cross(c, d, b) < 0:
                return "its sides cross each other"
    if abs(polygon_area(pts)) < 0.01:
        return "it has no floor area"
    return ""


@dataclass
class Room:
    name: str
    x1: float
    y1: float
    x2: float
    y2: float
    z1: float = 0.0          # floor
    z2: float = 3.0          # ceiling
    timecycle: str = "int_GasStation"
    flags: int = 0
    floor_id: int = 0
    id: str = field(default_factory=new_id)
    raw: str = ""
    orig: dict = field(default_factory=dict)
    make_walls: bool = False  # MLO Studio builds its walls, floor and ceiling (walls.py)
    # Their textures: {"txd": a game texture dictionary, "name": a texture in
    # it, "size": metres per repeat}, or None for MLO Studio's plaster.
    walls_tex: dict | None = None
    floor_tex: dict | None = None
    ceiling_tex: dict | None = None
    locked: bool = False      # can't be clicked or dragged in the views (only in MLO Studio)
    # The box stored in the imported file, [x1, y1, z1, x2, y2, z2], when it
    # disagreed with the room's walls and the room is shown where its walls are.
    file_box: list | None = None
    # A shaped room (MLO Studio only): its corners as fractions of its box,
    # [u, v] with u from x1 to x2 and v from y1 to y2. Moving or resizing
    # the box moves or stretches the shape with it, so they always agree.
    # None for a plain box. The game still gets the box (`bounds`).
    outline: list | None = None

    def normalize(self) -> None:
        if self.x1 > self.x2:
            self.x1, self.x2 = self.x2, self.x1
            if self.outline:
                self.outline = [[1.0 - u, v] for u, v in self.outline]
        if self.y1 > self.y2:
            self.y1, self.y2 = self.y2, self.y1
            if self.outline:
                self.outline = [[u, 1.0 - v] for u, v in self.outline]
        if self.z1 > self.z2:
            self.z1, self.z2 = self.z2, self.z1

    def corners(self) -> list:
        """The room's floor outline as (x, y) corners, counter-clockwise seen
        from above. A plain room's 4 start at (x1, y1)."""
        if not self.outline:
            (x1, y1, _), (x2, y2, _) = self.bounds()
            return [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
        pts = [(self.x1 + u * (self.x2 - self.x1), self.y1 + v * (self.y2 - self.y1))
               for u, v in self.outline]
        return pts if polygon_area(pts) >= 0 else pts[::-1]

    def set_corners(self, pts) -> None:
        """Makes the room this shape: its box becomes the shape's bounds."""
        xs, ys = [x for x, _ in pts], [y for _, y in pts]
        self.x1, self.x2, self.y1, self.y2 = min(xs), max(xs), min(ys), max(ys)
        w, d = (self.x2 - self.x1) or 1.0, (self.y2 - self.y1) or 1.0
        self.outline = [[(x - self.x1) / w, (y - self.y1) / d] for x, y in pts]

    @property
    def shaped(self) -> bool:
        """True if the room isn't just its box (a shape that isn't a plain
        rectangle)."""
        if not self.outline:
            return False
        box = {(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)}
        return len(self.outline) != 4 or {(round(u, 6), round(v, 6)) for u, v in self.outline} != box

    @property
    def width(self) -> float:
        return abs(self.x2 - self.x1)

    @property
    def depth(self) -> float:
        return abs(self.y2 - self.y1)

    @property
    def height(self) -> float:
        return self.z2 - self.z1

    def contains_xy(self, x: float, y: float, eps: float = 1e-6) -> bool:
        if not (min(self.x1, self.x2) - eps <= x <= max(self.x1, self.x2) + eps
                and min(self.y1, self.y2) - eps <= y <= max(self.y1, self.y2) + eps):
            return False
        return not self.shaped or in_polygon(x, y, self.corners(), eps)

    def contains(self, x: float, y: float, z: float, eps: float = 0.05) -> bool:
        return self.contains_xy(x, y, eps) and self.z1 - eps <= z <= self.z2 + eps

    def bounds(self):
        return ((min(self.x1, self.x2), min(self.y1, self.y2), self.z1),
                (max(self.x1, self.x2), max(self.y1, self.y2), self.z2))


class _Upright:
    """A flat upright rectangle drawn as a line in the top view, from
    (x1, y1) to (x2, y2), from z1 up to z2: portals and openings."""

    @property
    def length(self) -> float:
        return math.hypot(self.x2 - self.x1, self.y2 - self.y1)

    @property
    def width(self) -> float:
        return self.length

    @width.setter
    def width(self, w: float) -> None:
        """Resizes it around its middle (along X if it has no length)."""
        if w <= 0:
            return
        L = self.length
        dx, dy = ((self.x2 - self.x1) / L, (self.y2 - self.y1) / L) if L > 1e-9 else (1.0, 0.0)
        cx, cy = (self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2
        self.x1, self.y1 = cx - dx * w / 2, cy - dy * w / 2
        self.x2, self.y2 = cx + dx * w / 2, cy + dy * w / 2

    @property
    def height(self) -> float:
        return abs(self.z2 - self.z1)

    @height.setter
    def height(self, h: float) -> None:
        """Keeps the bottom where it is (a door stays on the floor)."""
        if h > 0:
            self.z1, self.z2 = min(self.z1, self.z2), min(self.z1, self.z2) + h

    @property
    def bottom(self) -> float:
        return min(self.z1, self.z2)

    @bottom.setter
    def bottom(self, z: float) -> None:
        """Moves it up or down, keeping its height (a window's sill)."""
        self.z1, self.z2 = z, z + self.height


@dataclass
class Portal(_Upright):
    x1: float
    y1: float
    x2: float
    y2: float
    z1: float = 0.0          # bottom of the opening
    z2: float = 2.2          # top of the opening
    room_from: str = LIMBO   # room id, "" = outside/limbo
    room_to: str = LIMBO
    flags: int = 0
    flip: bool = False       # reverse the automatic facing (see Project.portal_corners)
    attached: list = field(default_factory=list)  # entity ids (doors...), in file order
    id: str = field(default_factory=new_id)
    raw: str = ""
    orig: dict = field(default_factory=dict)
    locked: bool = False     # can't be clicked or dragged in the views (only in MLO Studio)

    def left_normal(self):
        """Unit XY normal on the left of the line x1,y1 -> x2,y2."""
        L = self.length
        return (-(self.y2 - self.y1) / L, (self.x2 - self.x1) / L) if L > 1e-9 else (0.0, 0.0)

    def drawn_corners(self):
        """Quad in drawn order; its normal points along left_normal()."""
        return [(self.x1, self.y1, self.z2), (self.x2, self.y2, self.z2),
                (self.x2, self.y2, self.z1), (self.x1, self.y1, self.z1)]

    def touches_exterior(self) -> bool:
        return self.room_from == LIMBO or self.room_to == LIMBO


def _reverse_quad(c):
    return [c[1], c[0], c[3], c[2]]


@dataclass
class Opening(_Upright):
    """A hole MLO Studio cuts in the walls rooms build (Room.make_walls): a
    doorway, or a window with its bottom (z1) off the floor. It sits on a
    wall, from (x1, y1) to (x2, y2). Separate from portals: a portal covers
    an opening so the game draws what's on the other side. `depth` deeper
    than the wall gives the opening a boxed frame sticking out both sides
    (e.g. for a roll-up garage door); shallower counts as the wall's."""
    x1: float
    y1: float
    x2: float
    y2: float
    z1: float = 0.0
    z2: float = 2.2
    depth: float = 0.2
    id: str = field(default_factory=new_id)
    locked: bool = False


AREA_TARGETS = ("walls", "floor", "ceiling", "exterior", "building")  # building: the game's (buildings.py)


@dataclass
class BoxArea:
    """An upright box in MLO-local space, drawn and resized like a room
    without walls: what TextureArea and BuildingMove have in common."""
    x1: float
    y1: float
    x2: float
    y2: float
    z1: float = 0.0
    z2: float = 3.0


    def normalize(self) -> None:
        if self.x1 > self.x2:
            self.x1, self.x2 = self.x2, self.x1
        if self.y1 > self.y2:
            self.y1, self.y2 = self.y2, self.y1
        if self.z1 > self.z2:
            self.z1, self.z2 = self.z2, self.z1

    @property
    def width(self) -> float:
        return abs(self.x2 - self.x1)

    @property
    def depth(self) -> float:
        return abs(self.y2 - self.y1)

    def bounds(self):
        return ((min(self.x1, self.x2), min(self.y1, self.y2), min(self.z1, self.z2)),
                (max(self.x1, self.x2), max(self.y1, self.y2), max(self.z1, self.z2)))

    def contains_xy(self, x: float, y: float, eps: float = 1e-6) -> bool:
        (x1, y1, _), (x2, y2, _) = self.bounds()
        return x1 - eps <= x <= x2 + eps and y1 - eps <= y <= y2 + eps


@dataclass
class TextureArea(BoxArea):
    """A box that repaints part of the surfaces MLO Studio builds (walls.py)
    with its own texture: whatever of its targets (rooms' walls, floors or
    ceilings, the outside walls: any of them) lies inside the box. Drawn
    last, wins."""
    targets: list = field(default_factory=lambda: ["walls"])  # some of AREA_TARGETS
    tex: dict | None = None         # as Room.walls_tex
    name: str = ""
    id: str = field(default_factory=new_id)
    locked: bool = False


@dataclass
class BuildingMove(BoxArea):
    """A box that moves part of the game's buildings (buildings.py): what
    of their models and collisions is inside it moves by (dx, dy, dz)
    metres, in MLO-local directions, as one piece (faces are cut at the
    box). In a band `blend` metres wide round it, faces stretch so nothing
    tears; beyond that nothing changes. Boxes add up."""
    dx: float = 0.0
    dy: float = 0.0
    dz: float = 0.0
    blend: float = 0.25             # metres round the box where faces stretch to meet
    name: str = ""
    id: str = field(default_factory=new_id)
    locked: bool = False


def _area_dict(x: dict) -> dict:
    """A saved texture area; the first ones (Dec 17) had one `target`."""
    x = dict(x)
    if "target" in x:
        x.setdefault("targets", [x.pop("target")])
    return x


@dataclass
class GameModel:
    """One of the game's own map models, as placed in the world (see
    buildings.py). Only where its files are is kept, never their contents."""
    archetype: str
    ydr: str                    # its model file, a path in the game's archives
    ymap: str = ""              # the placement file that puts it there
    pos: list = field(default_factory=lambda: [0.0, 0.0, 0.0])        # world
    rot: list = field(default_factory=lambda: [0.0, 0.0, 0.0, 1.0])   # world orientation (x, y, z, w)
    scale: list = field(default_factory=lambda: [1.0, 1.0, 1.0])
    bb_min: list = field(default_factory=lambda: [0.0, 0.0, 0.0])     # the model's own box
    bb_max: list = field(default_factory=lambda: [0.0, 0.0, 0.0])


@dataclass
class Building:
    """A building of the game's map that the interior sits in. Openings that
    reach its walls cut doorways and windows through its models (the main
    one and the ones on it, e.g. lit windows and grime) and its collision.
    The build then streams those files, cut, in place of the game's."""
    name: str
    models: list = field(default_factory=list)       # GameModel, the main one first
    collisions: list = field(default_factory=list)   # .ybn files overlapping it (game paths)
    id: str = field(default_factory=new_id)
    locked: bool = True   # it's the game's: it can't move


@dataclass
class Entity:
    archetype: str
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    heading: float = 0.0       # degrees, rotation around Z
    # Placed walls only (walls.py), degrees, about the wall's base corner:
    # around its own length (leans it over), then across it (tips one end
    # up), then the heading.
    rot_x: float = 0.0
    rot_y: float = 0.0
    lod_dist: float = 100.0
    flags: int = 1572864
    entity_set: str = ""       # name of entity set, "" = always present
    room: str = "auto"         # "auto", LIMBO, UNLISTED or a room id (unused when
                               # the entity is in a Portal.attached list)
    id: str = field(default_factory=new_id)
    raw: str = ""
    orig: dict = field(default_factory=dict)
    locked: bool = False       # can't be clicked or dragged in the views (only in MLO Studio)


@dataclass
class EntitySet:
    name: str
    default_on: bool = False
    raw: str = ""
    orig: dict = field(default_factory=dict)


@dataclass
class Project:
    name: str = "my_first_mlo"           # MLO archetype name
    resource_name: str = "my_first_mlo"  # FiveM resource folder name
    pos_x: float = 0.0                   # world placement of the interior
    pos_y: float = 0.0
    pos_z: float = 0.0
    heading: float = 0.0
    lod_dist: float = 200.0
    assets_folder: str = ""              # folder with your .ydr/.ybn/.ytd
    collision: str = ""                  # the interior's collision .ybn (no extension), "" = none
    walls: dict = field(default_factory=dict)  # wall types MLO Studio makes: name -> meshgen.Wall settings
    wall_thickness: float = 0.2          # walls of rooms with make_walls, centred on their edges
    exterior_tex: dict | None = None     # their texture outside, as Room.walls_tex
    # Map underlay: a north-up top-down image placed in WORLD coordinates.
    underlay_path: str = ""
    underlay_x: float = 0.0              # world X of the image's top-left pixel
    underlay_y: float = 0.0              # world Y of the image's top-left pixel
    underlay_mpp: float = 0.1            # metres per image pixel
    underlay_visible: bool = True
    rooms: list = field(default_factory=list)
    portals: list = field(default_factory=list)
    openings: list = field(default_factory=list)  # holes in the walls rooms build, and in buildings (Opening)
    buildings: list = field(default_factory=list)  # the game's buildings openings cut (Building)
    texture_areas: list = field(default_factory=list)  # parts of surfaces with their own texture (TextureArea)
    building_moves: list = field(default_factory=list)  # parts of the game's buildings moved (BuildingMove)
    entities: list = field(default_factory=list)
    entity_sets: list = field(default_factory=list)
    # Set when imported from an existing .ytyp (see the note at the top).
    ytyp_name: str = ""                  # output .ytyp file name, "" = MLO name
    mlo_raw: str = ""                    # the CMloArchetypeDef, its item lists emptied
    mlo_orig: dict = field(default_factory=dict)
    limbo_raw: str = ""                  # room 0 as imported
    file_raw: str = ""                   # the whole CMapTypes, MLO replaced by a slot
    # The placement .ymap imported for an imported MLO, so a copy can replace it.
    placement_raw: str = ""              # the whole CMapData as imported
    placement_name: str = ""             # its file name, without .ymap
    placement_orig: dict = field(default_factory=dict)  # index of the instance, values

    @property
    def imported(self) -> bool:
        return bool(self.mlo_raw)

    @property
    def is_copy(self) -> bool:
        """An imported MLO under a new name: it goes in its own .ytyp, and the
        original file (still used by the other places that load it) is left alone."""
        return self.imported and self.name.lower() != self.mlo_orig.get("name", "").lower()

    # ---- lookups -------------------------------------------------------
    def room_by_id(self, rid: str):
        for r in self.rooms:
            if r.id == rid:
                return r
        return None

    def room_index(self, rid: str) -> int:
        """ytyp room index: 0 = limbo, rooms follow in list order."""
        if rid == LIMBO:
            return 0
        for i, r in enumerate(self.rooms):
            if r.id == rid:
                return i + 1
        return 0

    def room_label(self, rid: str) -> str:
        if rid == LIMBO:
            return "(outside / limbo)"
        r = self.room_by_id(rid)
        return r.name if r else "(missing room)"

    def room_at(self, x: float, y: float, z: float | None = None):
        """Smallest room containing the point (z ignored when None)."""
        hits = [r for r in self.rooms
                if (r.contains_xy(x, y) if z is None else r.contains(x, y, z))]
        if not hits:
            return None
        return min(hits, key=lambda r: r.width * r.depth)

    def entity_portal(self, e: Entity):
        """The portal this entity is attached to (doors), or None."""
        return next((pt for pt in self.portals if e.id in pt.attached), None)

    def entity_room_id(self, e: Entity) -> str:
        if e.room == UNLISTED or self.entity_portal(e):
            return LIMBO
        if e.room != "auto":
            return e.room if (e.room == LIMBO or self.room_by_id(e.room)) else LIMBO
        r = self.room_at(e.x, e.y, e.z)
        return r.id if r else LIMBO

    def detect_portal_rooms(self, p: Portal) -> None:
        """Set room_from/room_to by probing either side of the portal line."""
        L = p.length
        if L < 1e-6:
            return
        mx, my = (p.x1 + p.x2) / 2, (p.y1 + p.y2) / 2
        nx, ny = -(p.y2 - p.y1) / L, (p.x2 - p.x1) / L
        zc = (p.z1 + p.z2) / 2
        d = 0.15
        a = self.room_at(mx + nx * d, my + ny * d, zc) or self.room_at(mx + nx * d, my + ny * d)
        b = self.room_at(mx - nx * d, my - ny * d, zc) or self.room_at(mx - nx * d, my - ny * d)
        ida = a.id if a else LIMBO
        idb = b.id if b else LIMBO
        # Convention: an exterior portal goes from the interior room to limbo.
        if ida == LIMBO and idb != LIMBO:
            ida, idb = idb, ida
        p.room_from, p.room_to = ida, idb

    def _side_of(self, p: Portal, rid: str) -> int:
        """+1 if room rid is on the portal's left, -1 if on its right, 0 if unknown."""
        r = self.room_by_id(rid)
        if r is None:
            return 0
        nx, ny = p.left_normal()
        mx, my = (p.x1 + p.x2) / 2, (p.y1 + p.y2) / 2
        zc = (p.z1 + p.z2) / 2
        left = r.contains(mx + nx * 0.15, my + ny * 0.15, zc)
        right = r.contains(mx - nx * 0.15, my - ny * 0.15, zc)
        if left != right:
            return 1 if left else -1
        (ax, ay, _), (bx, by, _) = r.bounds()
        d = ((ax + bx) / 2 - mx) * nx + ((ay + by) / 2 - my) * ny
        return 0 if abs(d) < 1e-6 else (1 if d > 0 else -1)

    def portal_rooms(self, p: Portal):
        """(from, to) as written to the ytyp. Every vanilla exterior portal goes
        from the room to limbo, so a limbo -> room portal is written reversed."""
        if p.room_from == LIMBO and p.room_to != LIMBO:
            return p.room_to, p.room_from
        return p.room_from, p.room_to

    def portal_corners(self, p: Portal):
        """Quad as written to the ytyp, wound so its normal points from the
        written roomFrom towards roomTo, as about 9 in 10 of Rockstar's exterior
        portals are. The drawn direction doesn't matter; `flip` reverses it."""
        rf, rt = self.portal_rooms(p)
        side = self._side_of(p, rf) or -self._side_of(p, rt)
        c = p.drawn_corners()
        if side > 0:  # room_from is on the left, where the drawn normal points
            c = _reverse_quad(c)
        return _reverse_quad(c) if p.flip else c

    def portal_moved(self, p: Portal) -> None:
        """After a portal's line was edited: re-detect its rooms, except on
        imported portals. Their original links are kept, because imported room
        boxes often overlap and detection would pick the wrong rooms. The
        "Auto-detect" button calls detect_portal_rooms to force it."""
        if not p.raw:
            self.detect_portal_rooms(p)

    def unique_room_name(self, base: str = "room") -> str:
        names = {r.name for r in self.rooms}
        i = 1
        while f"{base}{i}" in names:
            i += 1
        return f"{base}{i}"

    def remove(self, obj) -> None:
        for lst in (self.rooms, self.portals, self.openings, self.entities, self.buildings,
                    self.texture_areas, self.building_moves):
            if obj in lst:
                lst.remove(obj)
        if isinstance(obj, Room):
            for p in self.portals:
                if p.room_from == obj.id:
                    p.room_from = LIMBO
                if p.room_to == obj.id:
                    p.room_to = LIMBO
            for e in self.entities:
                if e.room == obj.id:
                    e.room = "auto"
        if isinstance(obj, Portal):
            for e in self.entities:  # its doors would otherwise be in no room at all
                if e.id in obj.attached and e.room == UNLISTED:
                    e.room = "auto"
        if isinstance(obj, Entity):
            for pt in self.portals:
                if obj.id in pt.attached:
                    pt.attached.remove(obj.id)

    def bounds(self):
        """Union of all room bounds (MLO space)."""
        if not self.rooms:
            return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)
        mins = [r.bounds()[0] for r in self.rooms]
        maxs = [r.bounds()[1] for r in self.rooms]
        return (tuple(min(v[i] for v in mins) for i in range(3)),
                tuple(max(v[i] for v in maxs) for i in range(3)))

    # ---- persistence ---------------------------------------------------
    def to_dict(self) -> dict:
        d = asdict(self)
        d["version"] = PROJECT_VERSION
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Project":
        d = dict(d)
        d.pop("version", None)
        p = cls(**{k: v for k, v in d.items()
                   if k not in ("rooms", "portals", "openings", "entities", "entity_sets", "buildings",
                                "texture_areas", "building_moves")})
        p.rooms = [Room(**r) for r in d.get("rooms", [])]
        p.portals = [Portal(**x) for x in d.get("portals", [])]
        p.openings = [Opening(**x) for x in d.get("openings", [])]
        p.entities = [Entity(**x) for x in d.get("entities", [])]
        p.entity_sets = [EntitySet(**x) for x in d.get("entity_sets", [])]
        p.buildings = [Building(**{**b, "models": [GameModel(**m) for m in b.get("models", [])]})
                       for b in d.get("buildings", [])]
        p.texture_areas = [TextureArea(**_area_dict(x)) for x in d.get("texture_areas", [])]
        p.building_moves = [BuildingMove(**x) for x in d.get("building_moves", [])]
        return p

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2)

    @classmethod
    def load(cls, path: str) -> "Project":
        with open(path, "r", encoding="utf-8") as f:
            return cls.from_dict(json.load(f))


def heading_quat(deg: float):
    """Quaternion (x, y, z, w) for a rotation of `deg` around Z."""
    h = math.radians(deg) / 2
    return (0.0, 0.0, math.sin(h), math.cos(h))


def example_project() -> Project:
    """A small two-room shop to learn from."""
    p = Project(name="example_shop", resource_name="example_shop",
                pos_x=200.0, pos_y=-800.0, pos_z=30.0)
    shop = Room("shop", -4, -3, 4, 3, 0, 3.5, "int_GasStation")
    back = Room("backroom", 4, -3, 8, 3, 0, 3.0, "int_GasStation")
    p.rooms += [shop, back]
    p.portals.append(Portal(-1, -3, 1, -3, 0, 2.4, shop.id, LIMBO))   # front door
    p.portals.append(Portal(4, -0.5, 4, 0.5, 0, 2.2, shop.id, back.id))  # inner door
    p.entities.append(Entity("example_shop_shell", 0, 0, 0))
    p.entities.append(Entity("prop_till_01", 0, 1.5, 1.0, heading=180))
    p.entities.append(Entity("prop_boxpile_07d", 6, 2, 0, entity_set="stock_full"))
    p.entity_sets.append(EntitySet("stock_full", default_on=True))
    return p
