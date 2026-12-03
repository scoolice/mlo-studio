# Exports Rockstar MLO .ytyp files (and some placement ymaps) as CodeWalker
# XML, for the lossless test: set MLO_STUDIO_VANILLA_DIR to "<Out>\ytyp" and
# run the tests. The first 60 base-game MLO ytyps give the 91 interiors the
# gate was checked on. Rockstar files are never committed.
#   .\tools\dumpvanilla.ps1 -Out C:\mlo_vanilla
param([string]$Out, [int]$MaxYtyp = 60, [int]$MaxYmap = 60, [string]$CodeWalker, [string]$Gta)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\cwenv.ps1"
New-Item -ItemType Directory -Force "$Out\ytyp", "$Out\ymap" | Out-Null
$rpfman = Open-GameFiles $CodeWalker $Gta

$ytypN = 0; $ymapN = 0
foreach ($arc in $rpfman.BaseRpfs) {
  if (-not $arc.AllEntries) { continue }
  foreach ($e in $arc.AllEntries) {
    if ($e -isnot [CodeWalker.GameFiles.RpfFileEntry]) { continue }
    $n = $e.NameLower
    if ($ytypN -lt $MaxYtyp -and $n.EndsWith('.ytyp')) {
      try {
        $y = New-Object CodeWalker.GameFiles.YtypFile; $y.Load($e.File.ExtractFile($e), $e)
        if ($y.AllArchetypes | Where-Object { $_ -is [CodeWalker.GameFiles.MloArchetype] }) {
          [IO.File]::WriteAllText("$Out\ytyp\$n.xml", (Get-MetaXml $y)); $ytypN++
        }
      } catch { }
    }
    elseif ($ymapN -lt $MaxYmap -and $n.EndsWith('.ymap') -and $n.Contains('milo')) {
      try {
        $m = New-Object CodeWalker.GameFiles.YmapFile; $m.Load($e.File.ExtractFile($e), $e)
        if ($m.CMloInstanceDefs -and $m.CMloInstanceDefs.Length -gt 0) {
          [IO.File]::WriteAllText("$Out\ymap\$n.xml", (Get-MetaXml $m)); $ymapN++
        }
      } catch { }
    }
    if ($ytypN -ge $MaxYtyp -and $ymapN -ge $MaxYmap) { break }
  }
  if ($ytypN -ge $MaxYtyp -and $ymapN -ge $MaxYmap) { break }
}
"dumped $ytypN MLO ytyps and $ymapN milo ymaps to $Out"
