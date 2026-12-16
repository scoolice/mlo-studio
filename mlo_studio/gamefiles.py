"""Copies of the game's own files, as CodeWalker XML: the models and
collision of a building MLO Studio cuts doorways into (see buildings.py).

Nothing of the game's is kept in a project, only where each file is in the
game's archives (e.g. "x64j.rpf\\levels\\...\\id2_19.rpf\\id2_19_diner.ydr").
The XML is made from the user's own game when needed and kept in a cache
folder, the same way RPF Explorer's "Export XML..." makes it. Like
cwconvert, this drives CodeWalker.Core.dll from Windows PowerShell 5.1. It
opens only the archive a file is in, which takes seconds; indexing every
archive (as tools/cwenv.ps1 does) takes minutes.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile

from . import cwconvert, setup_check

# For each "game path <tab> output .xml" line of the list file: opens the
# top archive (under the game folder), finds the file in it or the archives
# inside it, and writes its XML. A model's own textures go next to its XML
# as .dds files. Prints "OK <game path>" for each.
_SCRIPT = r"""
param([string]$Dll, [string]$Gta, [string]$List)
$ErrorActionPreference = 'Stop'
[void][Reflection.Assembly]::UnsafeLoadFrom($Dll)
[CodeWalker.GameFiles.GTA5Keys]::LoadFromPath($Gta, $false, $null)
$noop = [Action[string]] { param($s) }
$open = @{}
function Find-Entry($rpf, [string]$want) {
  foreach ($e in $rpf.AllEntries) {
    if ($e -is [CodeWalker.GameFiles.RpfFileEntry] -and $e.Path.ToLowerInvariant() -eq $want) { return $e }
  }
  foreach ($c in @($rpf.Children)) {
    if ($c -and $want.StartsWith($c.Path.ToLowerInvariant() + '\')) {
      $found = Find-Entry $c $want
      if ($found) { return $found }
    }
  }
  return $null
}
foreach ($line in [IO.File]::ReadAllLines($List)) {
  if (-not $line) { continue }
  $path, $out = $line.Split("`t")
  $want = $path.ToLowerInvariant()
  $top = $want.Substring(0, $want.IndexOf('.rpf') + 4)
  if (-not $open.ContainsKey($top)) {
    $rpf = New-Object CodeWalker.GameFiles.RpfFile((Join-Path $Gta $top), $top)
    $rpf.ScanStructure($noop, $noop)
    $open[$top] = $rpf
  }
  $e = Find-Entry $open[$top] $want
  if (-not $e) { throw "Not found in the game files: $path" }
  $dir = [IO.Path]::GetDirectoryName($out)
  [void][IO.Directory]::CreateDirectory($dir)
  $name = ''
  $xml = [CodeWalker.GameFiles.MetaXml]::GetXml($e, $e.File.ExtractFile($e), [ref]$name, $dir)
  if (-not $xml) { throw "CodeWalker can't make XML of $path" }
  [IO.File]::WriteAllText($out, $xml)
  "OK $path"
}
"""


class GameFileError(Exception):
    """A problem the user can fix; the message says how."""


def cache_folder() -> str:
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    return os.path.join(base, "MLO Studio", "game")


def xml_path(game_path: str, cache: str | None = None) -> str:
    """Where the XML of that game file is kept: a folder per file, since a
    model's textures go next to it."""
    norm = game_path.replace("/", "\\").lower()
    name = norm.rsplit("\\", 1)[-1]
    key = hashlib.sha1(norm.encode("utf-8")).hexdigest()[:12]
    return os.path.join(cache or cache_folder(), f"{name}_{key}", name + ".xml")


def find_gta(codewalker: str) -> str:
    gta, _known = setup_check.find_gta(codewalker)
    if not gta:
        raise GameFileError("MLO Studio needs your GTA V folder to read the building's "
                            "files. Open CodeWalker once and pick it, or see Tools > Setup check....")
    return gta


def export(game_paths: list[str], codewalker: str, cache: str | None = None,
           gta: str | None = None, timeout: float = 600) -> dict[str, str]:
    """{game path: its XML file}, made first if it isn't in the cache yet.
    Slow the first time (seconds per archive): call it off the UI thread."""
    out = {g: xml_path(g, cache) for g in game_paths}
    todo = [g for g in game_paths if not os.path.isfile(out[g])]
    if not todo:
        return out
    if not cwconvert.supported():
        raise GameFileError("Reading the game's files needs Windows PowerShell.")
    dll = os.path.join(codewalker, cwconvert.DLL)
    if not os.path.isfile(dll):
        raise GameFileError(f"{cwconvert.DLL} not found in {codewalker}")
    gta = gta or find_gta(codewalker)
    with tempfile.TemporaryDirectory() as tmp:
        script = os.path.join(tmp, "export.ps1")
        with open(script, "w", encoding="utf-8-sig") as fh:
            fh.write(_SCRIPT)
        listing = os.path.join(tmp, "files.txt")
        with open(listing, "w", encoding="utf-8") as fh:
            fh.write("".join(f"{g}\t{out[g]}\n" for g in todo))
        cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
               "-File", script, "-Dll", dll, "-Gta", gta, "-List", listing]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                               cwd=codewalker, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired) as ex:
            raise GameFileError(f"Could not run PowerShell: {ex}") from ex
    done = {line[3:].strip().lower() for line in r.stdout.splitlines() if line.startswith("OK ")}
    missing = [g for g in todo if g.lower() not in done or not os.path.isfile(out[g])]
    if r.returncode != 0 or missing:
        detail = (r.stderr or r.stdout).strip().splitlines()
        msg = detail[0] if detail else f"PowerShell exit code {r.returncode}"
        raise GameFileError("Couldn't read the game's files: " + msg.split(".ps1 : ", 1)[-1])
    return out
