# Finds CodeWalker and GTA V on whichever PC this runs on, and opens the game
# files. Dot-source it from the other tools:  . "$PSScriptRoot\cwenv.ps1"
#
# CodeWalker folder, first match wins:
#   1. -CodeWalker parameter of the calling script
#   2. CODEWALKER_DIR environment variable
#   3. MLO Studio's setting (%APPDATA%\MLO Studio\settings.json, codewalker_folder)
#   4. a CodeWalker* folder next to the repo folder
# GTA V folder: -Gta parameter, GTA5_DIR, then the folder CodeWalker itself
# was set up with (its user.config, or CodeWalker.exe.config's default).

function Test-CodeWalkerDir([string]$d) {
  return $d -and (Test-Path (Join-Path $d 'CodeWalker.Core.dll'))
}

function Resolve-CodeWalker([string]$Given) {
  if (Test-CodeWalkerDir $Given) { return $Given }
  if (Test-CodeWalkerDir $env:CODEWALKER_DIR) { return $env:CODEWALKER_DIR }
  $s = Join-Path $env:APPDATA 'MLO Studio\settings.json'
  if (Test-Path $s) {
    $d = (Get-Content $s -Raw | ConvertFrom-Json).codewalker_folder
    if (Test-CodeWalkerDir $d) { return $d }
  }
  $repoParent = Split-Path (Split-Path $PSScriptRoot)
  foreach ($d in Get-ChildItem $repoParent -Directory -Filter 'CodeWalker*' -ErrorAction SilentlyContinue) {
    if (Test-CodeWalkerDir $d.FullName) { return $d.FullName }
  }
  throw "CodeWalker not found. Set CODEWALKER_DIR, pass -CodeWalker, or set it in MLO Studio (Tools > Set CodeWalker folder)."
}

function Get-GtaSetting([string]$Config) {
  if (-not (Test-Path $Config)) { return '' }
  $node = ([xml](Get-Content $Config -Raw)).SelectSingleNode("//setting[@name='GTAFolder']/value")
  if ($node) { return $node.InnerText } else { return '' }
}

function Resolve-Gta([string]$Given, [string]$CodeWalker) {
  if ($Given -and (Test-Path $Given)) { return $Given }
  if ($env:GTA5_DIR -and (Test-Path $env:GTA5_DIR)) { return $env:GTA5_DIR }
  $root = Join-Path $env:LOCALAPPDATA 'dexyfex_software'
  $cfg = Get-ChildItem $root -Recurse -Filter user.config -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -like '*CodeWalker.exe_*' } | Sort-Object LastWriteTime -Descending | Select-Object -First 1
  $gta = ''
  if ($cfg) { $gta = Get-GtaSetting $cfg.FullName }
  # .NET leaves a setting out of user.config while it has its default value, so a
  # game in CodeWalker's default folder (Steam's) is only in CodeWalker.exe.config.
  # There may be no user.config at all then.
  if (-not $gta -and $CodeWalker) { $gta = Get-GtaSetting (Join-Path $CodeWalker 'CodeWalker.exe.config') }
  if ($gta -and (Test-Path $gta)) { return $gta }
  throw "GTA V folder not found. Set GTA5_DIR, pass -Gta, or open CodeWalker once and pick the game folder."
}

# Loads CodeWalker.Core and indexes the game archives. Returns the RpfManager.
function Open-GameFiles([string]$CodeWalker, [string]$Gta) {
  $cw = Resolve-CodeWalker $CodeWalker
  $gta = Resolve-Gta $Gta $cw
  [void][Reflection.Assembly]::UnsafeLoadFrom((Join-Path $cw 'CodeWalker.Core.dll'))
  [CodeWalker.GameFiles.GTA5Keys]::LoadFromPath($gta, $false, $null)
  $rpfman = New-Object CodeWalker.GameFiles.RpfManager
  $noop = [Action[string]] { param($s) }
  $rpfman.Init($gta, $false, $noop, $noop, $false, $false)
  # Teach CodeWalker every file name, so XML shows real names (v_66_counter)
  # instead of hash_XXXXXXXX, the same as RPF Explorer's Export XML.
  foreach ($e in $rpfman.EntryDict.Values) {
    $n = $e.NameLower
    [void][CodeWalker.GameFiles.JenkIndex]::Ensure($n)
    $dot = $n.IndexOf('.')
    if ($dot -gt 0) { [void][CodeWalker.GameFiles.JenkIndex]::Ensure($n.Substring(0, $dot)) }
  }
  $strings = Join-Path $cw 'strings.txt'   # CodeWalker's own list of known names
  if (Test-Path $strings) {
    foreach ($line in [IO.File]::ReadLines($strings)) {
      if ($line) { [void][CodeWalker.GameFiles.JenkIndex]::Ensure($line.Trim()) }
    }
  }
  return $rpfman
}

# CodeWalker-style XML for a loaded meta file (ytyp/ymap).
function Get-MetaXml($file) {
  $name = ''
  return [CodeWalker.GameFiles.MetaXml]::GetXml($file, [ref]$name)
}
