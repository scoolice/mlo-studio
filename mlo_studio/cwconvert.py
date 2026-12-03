"""Optional: convert the generated XML to binary .ytyp/.ymap with CodeWalker.

FiveM only streams binary files. If CodeWalker is installed, its
CodeWalker.Core.dll can do the "Import XML" step for us. It is a .NET
Framework library, so we drive it from Windows PowerShell 5.1. Nothing is
installed: if CodeWalker isn't found (or this isn't Windows) the build simply
leaves the manual step in NEXT_STEPS.txt.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile

DLL = "CodeWalker.Core.dll"

# Writes each XML file's binary into OutDir, then loads it back to prove it parses.
_SCRIPT = r"""
param([string]$Dll, [string]$OutDir,
      [Parameter(ValueFromRemainingArguments = $true)][string[]]$Xml)
$ErrorActionPreference = 'Stop'
[void][Reflection.Assembly]::UnsafeLoadFrom($Dll)
foreach ($path in $Xml) {
  $name = [IO.Path]::GetFileName($path)
  $trim = 0
  $fmt = [CodeWalker.GameFiles.XmlMeta]::GetXMLFormat($name, [ref]$trim)
  $doc = New-Object System.Xml.XmlDocument
  $doc.Load($path)
  $data = [CodeWalker.GameFiles.XmlMeta]::GetData($doc, $fmt, [IO.Path]::GetDirectoryName($path))
  if ($data -eq $null -or $data.Length -eq 0) { throw "CodeWalker could not convert $name" }
  $outName = $name.Substring(0, $name.Length - $trim)
  if ($outName.EndsWith('.ytyp')) { $f = New-Object CodeWalker.GameFiles.YtypFile }
  elseif ($outName.EndsWith('.ymap')) { $f = New-Object CodeWalker.GameFiles.YmapFile }
  elseif ($outName.EndsWith('.ydr')) { $f = New-Object CodeWalker.GameFiles.YdrFile }
  elseif ($outName.EndsWith('.ybn')) { $f = New-Object CodeWalker.GameFiles.YbnFile }
  else { throw "Unexpected file type: $name" }
  $f.Load($data)
  [IO.File]::WriteAllBytes((Join-Path $OutDir $outName), $data)
  "OK $outName"
}
"""


class ConvertError(Exception):
    pass


# ------------------------------------------------------------------ settings
def settings_path() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "MLO Studio", "settings.json")


def load_settings() -> dict:
    try:
        with open(settings_path(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(d: dict) -> None:
    path = settings_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=2)


# ------------------------------------------------------------------ discovery
def supported() -> bool:
    return os.name == "nt" and shutil.which("powershell.exe") is not None


def is_codewalker_folder(folder: str) -> bool:
    return bool(folder) and os.path.isfile(os.path.join(folder, DLL))


def _search_roots() -> list[str]:
    app_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    home = os.path.expanduser("~")
    roots = [os.path.dirname(app_dir), os.path.dirname(os.path.dirname(app_dir))]
    roots += [os.path.join(home, d) for d in ("Desktop", "Downloads", "Documents")]
    roots += [os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")]
    return [r for r in roots if r and os.path.isdir(r)]


def find_codewalker(roots: list[str] | None = None, depth: int = 2) -> str | None:
    """Look for a folder named CodeWalker* holding CodeWalker.Core.dll."""
    for root in (roots if roots is not None else _search_roots()):
        level = [root]
        for _ in range(depth):
            nxt = []
            for d in level:
                try:
                    entries = list(os.scandir(d))
                except OSError:
                    continue
                for e in entries:
                    if not e.is_dir():
                        continue
                    if e.name.lower().startswith("codewalker") and is_codewalker_folder(e.path):
                        return e.path
                    nxt.append(e.path)
            level = nxt
    return None


def configured_folder(settings: dict | None = None) -> str | None:
    """The CodeWalker folder to use for builds, or None if auto-convert is off."""
    s = load_settings() if settings is None else settings
    if not s.get("auto_convert", True):
        return None
    folder = s.get("codewalker_folder", "")
    return folder if is_codewalker_folder(folder) else None


# ------------------------------------------------------------------ convert
def convert(xml_paths: list[str], out_dir: str, codewalker_folder: str,
            timeout: float = 180) -> list[str]:
    """Convert .ytyp.xml/.ymap.xml files into out_dir. Returns the file names written."""
    if not supported():
        raise ConvertError("Automatic conversion needs Windows PowerShell.")
    dll = os.path.join(codewalker_folder, DLL)
    if not os.path.isfile(dll):
        raise ConvertError(f"{DLL} not found in {codewalker_folder}")
    with tempfile.TemporaryDirectory() as tmp:
        script = os.path.join(tmp, "convert.ps1")
        with open(script, "w", encoding="utf-8-sig") as fh:
            fh.write(_SCRIPT)
        cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
               "-File", script, "-Dll", dll, "-OutDir", out_dir, *xml_paths]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired) as ex:
            raise ConvertError(f"Could not run PowerShell: {ex}") from ex
    written = [line[3:].strip() for line in r.stdout.splitlines() if line.startswith("OK ")]
    if r.returncode != 0 or len(written) != len(xml_paths):
        detail = (r.stderr or r.stdout).strip().splitlines()
        msg = detail[0] if detail else f"PowerShell exit code {r.returncode}"
        raise ConvertError(msg.split(".ps1 : ", 1)[-1])
    return written
