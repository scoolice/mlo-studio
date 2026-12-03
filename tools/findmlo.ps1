# Finds which game file defines an interior, and which placement files put an
# interior near a position. Scans every archive, so it takes a few minutes.
#   .\tools\findmlo.ps1 -Name v_shop_247 -X 376.14 -Y 329.26 -Z 102.57
param([string]$Name, [double]$X, [double]$Y, [double]$Z, [double]$Radius = 60,
      [string]$CodeWalker, [string]$Gta)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\cwenv.ps1"
$rpfman = Open-GameFiles $CodeWalker $Gta
$want = [CodeWalker.GameFiles.JenkHash]::GenHash($Name.ToLowerInvariant())
"looking for $Name (hash $want) near $X,$Y,$Z"

foreach ($arc in $rpfman.AllRpfs) {
  if (-not $arc.AllEntries) { continue }
  foreach ($e in $arc.AllEntries) {
    if ($e -isnot [CodeWalker.GameFiles.RpfFileEntry]) { continue }
    $n = $e.NameLower
    if ($n.EndsWith('.ytyp')) {
      try {
        $t = New-Object CodeWalker.GameFiles.YtypFile; $t.Load($e.File.ExtractFile($e), $e)
        foreach ($a in $t.AllArchetypes) {
          if ($a -is [CodeWalker.GameFiles.MloArchetype] -and $a._BaseArchetypeDef.name.Hash -eq $want) {
            "YTYP  $($e.Path)"
          }
        }
      } catch { }
    }
    elseif ($n.EndsWith('.ymap')) {
      try {
        $m = New-Object CodeWalker.GameFiles.YmapFile; $m.Load($e.File.ExtractFile($e), $e)
        foreach ($d in @($m.CMloInstanceDefs)) {
          if (-not $d) { continue }
          $p = $d.CEntityDef.position
          $dist = [Math]::Sqrt(($p.X-$X)*($p.X-$X) + ($p.Y-$Y)*($p.Y-$Y) + ($p.Z-$Z)*($p.Z-$Z))
          if ($dist -lt $Radius -or $d.CEntityDef.archetypeName.Hash -eq $want) {
            "YMAP  $($e.Path)  archetype=$($d.CEntityDef.archetypeName)  at $([int]$p.X),$([int]$p.Y),$([int]$p.Z)  dist=$([int]$dist)"
          }
        }
      } catch { }
    }
  }
}
"done"
