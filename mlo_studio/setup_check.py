"""What MLO Studio needs on this PC, and installing CodeWalker from its zip.

CodeWalker has no open-source licence, so MLO Studio never ships it. The user
downloads the zip from CodeWalker's Discord (#releases) and MLO Studio unzips
it next to the MLO Studio folder, where it and the tools in tools/ look first.
"""
from __future__ import annotations

import glob
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass

from . import cwconvert

CODEWALKER_DISCORD = "https://discord.gg/BxfKHkk"
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALL_PARENT = os.path.dirname(APP_DIR)  # next to the MLO Studio folder


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    required: bool = True


# ------------------------------------------------------------------ CodeWalker
def find_codewalker(settings: dict) -> str | None:
    """Same order as tools/cwenv.ps1: setting, CODEWALKER_DIR, then a search."""
    for folder in (settings.get("codewalker_folder", ""), os.environ.get("CODEWALKER_DIR", "")):
        if cwconvert.is_codewalker_folder(folder):
            return os.path.normpath(folder)
    return cwconvert.find_codewalker()


class InstallError(Exception):
    pass


def install_codewalker_zip(zip_path: str, parent: str = INSTALL_PARENT) -> str:
    """Unzip a CodeWalker release into <parent>/<zip name>. Returns the folder
    holding CodeWalker.Core.dll."""
    stem = os.path.splitext(os.path.basename(zip_path))[0]
    if not stem.lower().startswith("codewalker"):
        stem = "CodeWalker"  # cwconvert.find_codewalker looks for CodeWalker* folders
    dest = os.path.join(parent, stem)
    try:
        with zipfile.ZipFile(zip_path) as z:
            members = [(m, m.filename.replace("\\", "/")) for m in z.infolist()
                       if not m.is_dir()]
            dlls = [n for _, n in members if n.split("/")[-1] == cwconvert.DLL]
            if not dlls:
                raise InstallError(f"This zip has no {cwconvert.DLL}, so it isn't CodeWalker.")
            # The files may sit inside a folder in the zip: unzip from there, so
            # CodeWalker.exe ends up directly in dest.
            top = os.path.dirname(min(dlls, key=len))
            prefix = top + "/" if top else ""
            root = os.path.realpath(dest)
            targets = []
            for m, n in members:
                if not n.startswith(prefix):
                    continue
                target = os.path.realpath(os.path.join(dest, n[len(prefix):]))
                if not target.startswith(root + os.sep):
                    raise InstallError(f"The zip has an unsafe path in it: {n}")
                targets.append((m, target))
            if os.path.exists(dest) and os.listdir(dest):
                raise InstallError(f"{dest} already exists. Remove it, or pick it with "
                                   "Tools > Set CodeWalker folder.")
            for m, target in targets:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(m) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
    except (zipfile.BadZipFile, OSError) as ex:
        raise InstallError(f"Couldn't unzip {os.path.basename(zip_path)}: {ex}") from ex
    if not cwconvert.is_codewalker_folder(dest):
        raise InstallError(f"Unzipped, but {cwconvert.DLL} isn't where it should be.")
    return os.path.normpath(dest)


# ------------------------------------------------------------------ GTA V
def _is_gta_folder(folder: str) -> bool:
    return bool(folder) and os.path.isfile(os.path.join(folder, "GTA5.exe"))


def _gta_setting(config: str) -> str:
    try:
        node = ET.parse(config).find(".//setting[@name='GTAFolder']/value")
    except (ET.ParseError, OSError):
        return ""
    return node.text.strip() if node is not None and node.text else ""


def codewalker_gta_folder(local_appdata: str | None = None,
                          codewalker: str | None = None) -> str:
    """The GTA V folder CodeWalker was set up with (its newest user.config).
    .NET leaves a setting out of user.config while it has its default value,
    so a game in CodeWalker's default folder (Steam's) is only in
    CodeWalker.exe.config. There may be no user.config at all then (seen on
    the laptop: CodeWalker only ever started by the add-on)."""
    base = local_appdata or os.environ.get("LOCALAPPDATA", "")
    configs = glob.glob(os.path.join(base, "dexyfex_software", "CodeWalker.exe_*", "*",
                                     "user.config"))
    found = _gta_setting(max(configs, key=os.path.getmtime)) if configs else ""
    return found or (
        _gta_setting(os.path.join(codewalker, "CodeWalker.exe.config")) if codewalker else "")


def find_gta(codewalker: str | None = None) -> tuple[str | None, bool]:
    """(GTA V folder, whether CodeWalker knows it). Same order as tools/cwenv.ps1."""
    env = os.environ.get("GTA5_DIR", "")
    cw = codewalker_gta_folder(codewalker=codewalker)
    known = _is_gta_folder(cw)
    if _is_gta_folder(env):
        return os.path.normpath(env), known
    if known:
        return os.path.normpath(cw), True
    return None, False


# ------------------------------------------------------------------ .NET SDK
def dotnet_sdk_major() -> int | None:
    """Newest installed .NET SDK major version, or None."""
    exe = shutil.which("dotnet") or os.path.join(os.environ.get("ProgramFiles", ""),
                                                 "dotnet", "dotnet.exe")
    try:
        r = subprocess.run([exe, "--list-sdks"], capture_output=True, text=True, timeout=15,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    majors = [int(line.split(".")[0]) for line in r.stdout.splitlines()
              if line[:1].isdigit()]
    return max(majors, default=None)


# ------------------------------------------------------------------ all checks
def run_checks(settings: dict) -> list[Check]:
    py = sys.version_info
    out = [Check("Python 3.10 or newer", py >= (3, 10), f"Python {py.major}.{py.minor}")]
    cw = find_codewalker(settings)
    out.append(Check("CodeWalker", bool(cw), cw or
                     "Not found. It converts your files for the game and shows the 3D view."))
    gta, known = find_gta(cw)
    if gta and not known:
        detail = f"{gta} (open CodeWalker once and pick this folder)"
    else:
        detail = gta or ("Not found. Needed for the 3D view and reading the game's own "
                         "interiors. Open CodeWalker once and pick your GTA V folder.")
    out.append(Check("GTA V (Legacy)", bool(gta), detail, required=False))
    sdk = dotnet_sdk_major()
    out.append(Check(".NET SDK 8 or newer", bool(sdk and sdk >= 8),
                     f".NET SDK {sdk}" if sdk else
                     "Not found. Only needed to build the CodeWalker add-on.",
                     required=False))
    return out
