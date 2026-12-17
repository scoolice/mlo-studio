"""View in CodeWalker: show the current interior in the user's CodeWalker.

MLO Studio's CodeWalker add-on (codewalker_addon/) runs CodeWalker and listens
on a named pipe. Viewing builds the interior's .ytyp/.ymap, converts them to
binary with CodeWalker (its Project Window only opens binary files), and
either sends them to the running add-on or starts it with them.
"""
from __future__ import annotations

import math
import os
import subprocess
import tempfile
from dataclasses import dataclass

from . import buildings, cwconvert, gamefiles, walls
from .model import Project
from .xmlgen import build_ytyp, build_ymap, mlo_entities, ymap_name, ytyp_name

PIPE = r"\\.\pipe\MloStudio.CodeWalker"
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON_DIR = os.path.join(REPO, "codewalker_addon")
ADDON_EXE = os.path.join(ADDON_DIR, "bin", "Release", "net48", "MloStudio.CodeWalker.exe")
NO_WINDOW = 0x08000000      # CREATE_NO_WINDOW
DETACHED = 0x00000008       # DETACHED_PROCESS: keeps running after MLO Studio closes


class ViewError(Exception):
    """A problem the user can fix; the message says how."""


def view_folder() -> str:
    return os.path.join(tempfile.gettempdir(), "MLO Studio", "view")


def check_project(p: Project) -> None:
    if not p.rooms:
        raise ViewError("Add at least one room first.")
    if p.imported and not p.placement_raw:
        raise ViewError(
            "CodeWalker needs to know where this interior is placed.\n\n"
            "Use File > Import placement from CodeWalker (.ymap.xml)... and pick the "
            "interior's placement file (for the Vinewood 24/7 that's "
            "hw1_02_interior_v_shop_247_milo_.ymap.xml).")
    if not p.imported and (p.pos_x, p.pos_y, p.pos_z) == (0.0, 0.0, 0.0):
        raise ViewError(
            "This interior has no world position yet.\n\n"
            "Use Tools > Pick position in the 3D view and click the spot in "
            "CodeWalker, or click empty space in the planner and set World X, Y and Z.")


def frame(p: Project) -> tuple[float, float, float, float, float, float]:
    """World centre of the interior and its half-size, for the camera."""
    (x1, y1, z1), (x2, y2, z2) = p.bounds()
    cx, cy, cz = (x1 + x2) / 2, (y1 + y2) / 2, (z1 + z2) / 2
    a = math.radians(p.heading)
    wx = p.pos_x + cx * math.cos(a) - cy * math.sin(a)
    wy = p.pos_y + cx * math.sin(a) + cy * math.cos(a)
    return (wx, wy, p.pos_z + cz,
            max((x2 - x1) / 2, 1.0), max((y2 - y1) / 2, 1.0), max((z2 - z1) / 2, 1.0))


def write_xml(p: Project, out_dir: str | None = None) -> tuple[list[str], list[float]]:
    """Writes the interior's .ytyp.xml and .ymap.xml (quick: call it on the UI
    thread, so later edits can't change it half-way). Returns the XML paths,
    .ytyp first, and the camera frame. The .ymap keeps the placement's own
    file name, so in CodeWalker it replaces the game's copy instead of adding
    a second one. Walls MLO Studio makes go first (see walls.py), with the
    preview copy of their collision."""
    check_project(p)
    xml_dir = os.path.join(out_dir or view_folder(), "xml")
    os.makedirs(xml_dir, exist_ok=True)
    files = walls.write_xml(p, xml_dir, preview=True)
    for name, text in ((f"{ytyp_name(p)}.ytyp", build_ytyp(p)), (f"{ymap_name(p)}.ymap", build_ymap(p))):
        path = os.path.join(xml_dir, name + ".xml")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        files.append(path)
    return files, list(frame(p))


def building_xml(snapshot: Project, codewalker: str) -> tuple[list[str], str]:
    """The cut copies of the game's buildings (buildings.py) for the 3D view,
    next to the interior's XML: (XML paths, a problem to show or ""). Only
    models: CodeWalker shows the game's collision anyway. Slow the first time
    (it reads the game's files): call it off the UI thread, with a copy of
    the project."""
    if not snapshot.buildings:
        return [], ""
    try:
        paths, _notes = buildings.write_xml(snapshot, os.path.join(view_folder(), "xml"),
                                            codewalker, collisions=False)
    except gamefiles.GameFileError as ex:
        return [], str(ex)
    return paths, ""


def convert(xml_files: list[str], codewalker: str) -> list[str]:
    """XML -> binary next to the xml folder (CodeWalker's Project Window only
    opens binary files). Returns the binary paths in the same order."""
    out_dir = os.path.dirname(os.path.dirname(xml_files[0]))
    try:
        written = cwconvert.convert(xml_files, out_dir, codewalker)
    except cwconvert.ConvertError as ex:
        raise ViewError(f"CodeWalker couldn't convert the interior:\n{ex}") from ex
    return [os.path.join(out_dir, n) for n in written]


# Load order for CodeWalker's Project Window: textures and models before the
# archetypes that use them, archetypes before the placement that uses them.
ASSET_ORDER = (".ytd", ".ydr", ".ydd", ".yft", ".ybn", ".ytyp")


def asset_files(p: Project) -> list[str]:
    """Binary files from the project's Assets folder, so CodeWalker can show a
    new interior's own models (they aren't in the game). Ordered for loading.
    Skips files with a name we build (ours replaces them)."""
    folder = p.assets_folder
    if not folder or not os.path.isdir(folder):
        return []
    ours = {f"{ytyp_name(p)}.ytyp".lower(), f"{ymap_name(p)}.ymap".lower()}
    names = walls.model_names(p)
    if names:
        ours |= {f"{n}.ydr".lower() for n in names}
        ours |= {f"{walls.ytyp_name(p)}.ytyp".lower(), f"{p.name}_preview.ybn".lower()}
        if walls.has_walls(p):
            ours.add(f"{walls.collision_name(p)}.ybn".lower())
    found = []
    for root, _dirs, names in os.walk(folder):
        for n in names:
            ext = os.path.splitext(n)[1].lower()
            if ext in ASSET_ORDER and n.lower() not in ours:
                found.append(os.path.join(root, n))
    return sorted(found, key=lambda f: (ASSET_ORDER.index(os.path.splitext(f)[1].lower()),
                                        os.path.basename(f).lower()))


def command(frame_: list[float], files: list[str]) -> list[str]:
    """The add-on's 'view' command as fields (see codewalker_addon/Bridge.cs)."""
    return ["view", *(f"{v:.3f}" for v in frame_), *files]


def send(fields: list[str]) -> bool:
    """Sends a command to the running add-on. False if it isn't running."""
    try:
        with open(PIPE, "w", encoding="utf-8") as fh:
            fh.write("\t".join(fields) + "\n")
        return True
    except OSError:
        return False


def addon_is_current(exe: str = ADDON_EXE, src_dir: str = ADDON_DIR) -> bool:
    """True if the built add-on is newer than all its source files. Build output
    isn't in git, so after a pull on another PC the exe can be out of date."""
    if not os.path.isfile(exe):
        return False
    built = os.path.getmtime(exe)
    for name in os.listdir(src_dir):
        if name.endswith((".cs", ".csproj")) and os.path.getmtime(os.path.join(src_dir, name)) > built:
            return False
    return True


def addon_exe(codewalker: str, dotnet: str = "dotnet") -> str:
    """The add-on, (re)built first if needed (needs the .NET SDK)."""
    if addon_is_current():
        return ADDON_EXE
    try:
        r = subprocess.run(
            [dotnet, "build", ADDON_DIR, "-c", "Release", "-nologo", "-v", "q",
             f"-p:CodeWalkerDir={codewalker}"],
            capture_output=True, text=True, timeout=600, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as ex:
        raise ViewError("The CodeWalker add-on needs building, which needs the .NET SDK 8 "
                        "or newer. See Tools > Setup check....") from ex
    if r.returncode != 0 or not os.path.isfile(ADDON_EXE):
        lines = [l for l in (r.stdout + r.stderr).splitlines() if "error" in l.lower()]
        raise ViewError("Building the CodeWalker add-on failed. If CodeWalker is open, "
                        "close it and try again.\n\n" + "\n".join(lines[:5]))
    return ADDON_EXE


def start(exe: str, codewalker: str, fields: list[str] | None = None,
          embed: int | None = None) -> None:
    """Starts the add-on. `embed` is a window handle to show CodeWalker inside
    (MLO Studio's 3D pane). If it's already running, it gets the commands."""
    args = [exe, "--codewalker", codewalker]
    if embed:
        args += ["--embed", str(embed)]
    if fields:
        args += [f"--{fields[0]}", *fields[1:]]
    subprocess.Popen(args, cwd=os.path.dirname(exe), close_fds=True,
                     creationflags=DETACHED | NO_WINDOW)


def show(xml_files: list[str], frame_: list[float], codewalker: str,
         assets: list[str] | None = None, embed: int | None = None,
         own_room_boxes: bool = True) -> str:
    """Converts and shows in CodeWalker, after any asset files (see
    asset_files). Returns a status message. Slow (conversion, maybe a first
    build of the add-on): call it off the UI thread. own_room_boxes: outline
    rooms with their own boxes (MLO Studio's interiors), not boxes CodeWalker
    works out from their props (imported ones, whose stored boxes are often
    wrong)."""
    fields = command(frame_, (assets or []) + convert(xml_files, codewalker))
    if send(["roomboxes", "1" if own_room_boxes else "0"]) and send(fields):
        return "Sent to CodeWalker."
    start(addon_exe(codewalker), codewalker, fields, embed)
    return "Starting CodeWalker... the interior shows once the world has loaded."


def open_3d_view(codewalker: str, host: int) -> None:
    """Shows CodeWalker inside the window `host`, starting it if needed.
    Slow the first time (may build the add-on): call it off the UI thread."""
    if not send(["embed", str(host)]):
        start(addon_exe(codewalker), codewalker, embed=host)


def selection_fields(p: Project, obj) -> list[str]:
    """The `select` command for what's selected in MLO Studio: its position
    in the .ytyp (rooms start at 1, after limbo; entities as mlo_entities)."""
    for kind, items, first in (("room", p.rooms, 1), ("portal", p.portals, 0),
                               ("entity", mlo_entities(p), 0)):
        for i, item in enumerate(items):
            if item is obj:
                return ["select", kind, str(i + first)]
    return ["select", "none"]


def selected_object(p: Project, kind: str, n: int):
    """The other way: what the user selected in the 3D view (as the add-on
    reports it) as one of the project's objects. A room's generated shell
    gives the room; the exterior, or anything else, None."""
    if kind == "entity":
        ents = mlo_entities(p)
        if 0 <= n < len(ents):
            e = ents[n]
            if e.id.startswith("shell:"):
                return p.room_by_id(e.room)
            return e
    if kind == "room" and 1 <= n <= len(p.rooms):
        return p.rooms[n - 1]
    return None


def selected_file() -> str:
    return os.path.join(view_folder(), "selected.txt")


def start_watch(path: str | None = None) -> bool:
    """Asks the add-on to report the user's selections in the 3D view to
    `path` (see read_selected). False if it isn't running."""
    path = path or selected_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        os.remove(path)
    return send(["watch", path])


def read_selected(path: str | None = None):
    """(kind, n) once the user has selected something new in the 3D view
    ("none" with n None for nothing), else None. Each report is read once."""
    path = path or selected_file()
    try:
        with open(path, encoding="utf-8") as fh:
            fields = fh.read().split()
        os.remove(path)
    except OSError:
        return None
    if len(fields) == 2 and fields[0] in ("entity", "room") and fields[1].isdigit():
        return fields[0], int(fields[1])
    return "none", None


def say(text: str) -> bool:
    """Shows a note over CodeWalker's view (one line)."""
    return send(["say", " ".join(text.split())])


def pick_file() -> str:
    return os.path.join(view_folder(), "picked.txt")


def start_pick(path: str | None = None) -> bool:
    """Asks the add-on for the world point of the next click in the 3D view;
    it writes it to `path` (see read_pick). False if it isn't running."""
    path = path or pick_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        os.remove(path)  # an old answer must not look like this one's
    return send(["pick", path])


def cancel_pick() -> bool:
    return send(["pick"])


def read_pick(path: str | None = None) -> tuple[float, float, float] | None:
    """The picked point once the add-on has written it (then the file goes)."""
    path = path or pick_file()
    try:
        with open(path, encoding="utf-8") as fh:
            nums = [float(v) for v in fh.read().split()]
        os.remove(path)
    except (OSError, ValueError):
        return None
    return tuple(nums[:3]) if len(nums) >= 3 else None


def building_file() -> str:
    return os.path.join(view_folder(), "building.txt")


def start_pick_building(path: str | None = None) -> bool:
    """Asks the add-on to describe the next map building the user selects
    in the 3D view (see read_pick_building). False if it isn't running."""
    path = path or building_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        os.remove(path)
    return send(["pickbuilding", path])


def cancel_pick_building() -> bool:
    return send(["pickbuilding"])


def read_pick_building(path: str | None = None) -> str | None:
    """The add-on's description (buildings.parse_pick reads it), once written."""
    path = path or building_file()
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        os.remove(path)
    except OSError:
        return None
    return text


def quit_codewalker() -> bool:
    return send(["quit"])


# ------------------------------------------------------------ game textures
# For the texture picker: the add-on lists the game's texture dictionaries
# (.ytd) and makes previews of one's textures. Both are kept, in a folder
# that lasts between runs (the game's textures don't change).
def texture_cache() -> str:
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    return os.path.join(base, "MLO Studio", "textures")


def ytds_file(cache: str | None = None) -> str:
    return os.path.join(cache or texture_cache(), "ytds.txt")


def request_ytds(cache: str | None = None) -> bool:
    """Asks the add-on for the list (see read_ytds). False if it isn't running."""
    path = ytds_file(cache)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        os.remove(path)
    return send(["ytds", path])


def read_ytds(cache: str | None = None) -> list[tuple[str, str]] | None:
    """[(name, path in the game's archives)] by name, or None until listed.
    Leaves out the high-detail copies ("name+hidr"...), which the game
    swaps in for their dictionary by itself."""
    try:
        with open(ytds_file(cache), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return None
    out = {}
    for line in lines:
        name, _, where = line.partition("\t")
        if name and "+" not in name:
            out.setdefault(name.lower(), where)
    return sorted(out.items())


def previews_folder(txd: str, cache: str | None = None) -> str:
    return os.path.join(cache or texture_cache(), "previews", txd.lower())


def request_textures(txd: str, cache: str | None = None) -> bool:
    """Asks the add-on for previews of a dictionary's textures (see
    read_textures). False if it isn't running."""
    return send(["textures", txd.lower(), previews_folder(txd, cache)])


def read_textures(txd: str, cache: str | None = None) -> list[tuple[str, int, int, str]] | None:
    """[(texture, width, height, preview .png path or "")], or None until the
    previews are made."""
    folder = previews_folder(txd, cache)
    try:
        with open(os.path.join(folder, "index.txt"), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return None
    out = []
    for line in lines:
        f = line.split("\t")
        if len(f) == 4 and f[1].isdigit() and f[2].isdigit():
            out.append((f[0], int(f[1]), int(f[2]), os.path.join(folder, f[3]) if f[3] else ""))
    return out


# ------------------------------------------------------------ the game's props
# The prop browser (propbrowser.py) asks the add-on for every archetype the
# game defines, and for one's model to draw a preview. Kept in the same
# cache as the textures.
@dataclass
class GameProp:
    name: str
    where: str          # its .ytyp in the game's archives
    bb_min: tuple
    bb_max: tuple
    timed: bool = False  # shown at some hours only

    @property
    def size(self) -> tuple:
        return tuple(b - a for a, b in zip(self.bb_min, self.bb_max))


def props_file(cache: str | None = None) -> str:
    return os.path.join(cache or texture_cache(), "props.txt")


def request_props(cache: str | None = None) -> bool:
    """Asks the add-on for the list (see read_props). False if it isn't running."""
    path = props_file(cache)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        os.remove(path)
    return send(["props", path])


_props_read: dict = {}


def read_props(cache: str | None = None) -> list[GameProp] | None:
    """Every archetype the game defines (but whole interiors), by name; None
    until listed. Read once per file version."""
    path = props_file(cache)
    try:
        stamp = os.path.getmtime(path)
    except OSError:
        return None
    if _props_read.get(path, (None,))[0] != stamp:
        out = {}
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                f = line.rstrip("\n").split("\t")
                if len(f) < 4 or not f[0]:
                    continue
                try:
                    lo = tuple(float(v) for v in f[2].split())
                    hi = tuple(float(v) for v in f[3].split())
                except ValueError:
                    continue
                if len(lo) == 3 and len(hi) == 3:
                    out.setdefault(f[0].lower(), GameProp(f[0].lower(), f[1], lo, hi,
                                                          len(f) > 4 and f[4] == "time"))
        _props_read[path] = (stamp, sorted(out.values(), key=lambda g: g.name), out)
    return _props_read[path][1]


def find_prop(name: str, cache: str | None = None) -> GameProp | None:
    """A prop's entry in the list (its size), if the list has been made."""
    if read_props(cache) is None:
        return None
    return _props_read[props_file(cache)][2].get(name.lower())


def mesh_file(name: str, cache: str | None = None) -> str:
    return os.path.join(cache or texture_cache(), "meshes", name.lower() + ".txt")


def request_mesh(name: str, cache: str | None = None) -> bool:
    """Asks the add-on for a prop's model (see read_mesh). False if it isn't
    running. CodeWalker may still be loading it: ask again until it's there."""
    path = mesh_file(name, cache)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return send(["propmesh", name.lower(), path])


def read_mesh(name: str, cache: str | None = None):
    """(corners, triangles) of a prop's most detailed model, "missing" if the
    game has no such prop, or None until the add-on has written it."""
    try:
        with open(mesh_file(name, cache), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return None
    if lines[:1] == ["missing"]:
        return "missing"
    verts, tris = [], []
    for line in lines:
        f = line.split()
        if len(f) == 4 and f[0] == "v":
            verts.append((float(f[1]), float(f[2]), float(f[3])))
        elif len(f) == 4 and f[0] == "f":
            a, b, c = int(f[1]), int(f[2]), int(f[3])
            if max(a, b, c) < len(verts):
                tris.append((a, b, c))
    return verts, tris


def embedded_window(host: int) -> int:
    """The window shown inside `host` (CodeWalker, once it's there), or 0."""
    if os.name != "nt" or not host:
        return 0
    import ctypes
    user32 = ctypes.windll.user32
    user32.GetWindow.restype = ctypes.c_void_p
    user32.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    return user32.GetWindow(host, 5) or 0  # GW_CHILD


def _user32():
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    return user32


def window_in_front(window: int) -> bool:
    """True if the top-level window holding `window` is the one in front
    (the one Windows sends the keys to)."""
    if os.name != "nt" or not window:
        return False
    user32 = _user32()
    top = user32.GetAncestor(window, 2)  # GA_ROOT
    return bool(top) and top == user32.GetForegroundWindow()


def pointer_over_own_window() -> bool:
    """True if the mouse pointer is over a window of this program (not
    CodeWalker's 3D view or tools panel, which belong to the add-on)."""
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes
    user32 = _user32()
    point = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(point)):
        return False
    window = user32.WindowFromPoint(point)
    if not window:
        return False
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
    return pid.value == os.getpid()
