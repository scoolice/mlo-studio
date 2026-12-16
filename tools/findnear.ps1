# Finds the game's map models (plain entities in placement .ymap files) near
# a position: what's already standing where you want to build. Scans every
# archive, so it takes a few minutes.
#   .\tools\findnear.ps1 -X 794.1 -Y -742.4 -Z 28.9 -Radius 40
param([double]$X, [double]$Y, [double]$Z, [double]$Radius = 40,
      [string]$CodeWalker, [string]$Gta)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\cwenv.ps1"
$rpfman = Open-GameFiles $CodeWalker $Gta
"map models within $Radius m of $X,$Y,$Z"

foreach ($arc in $rpfman.AllRpfs) {
  if (-not $arc.AllEntries) { continue }
  foreach ($e in $arc.AllEntries) {
    if ($e -isnot [CodeWalker.GameFiles.RpfFileEntry] -or -not $e.NameLower.EndsWith('.ymap')) { continue }
    try {
      $m = New-Object CodeWalker.GameFiles.YmapFile; $m.Load($e.File.ExtractFile($e), $e)
      # Skip files whose entities are all far away (their extents don't come near).
      $mn = $m._CMapData.entitiesExtentsMin; $mx = $m._CMapData.entitiesExtentsMax
      if ($X -lt $mn.X - $Radius -or $X -gt $mx.X + $Radius -or $Y -lt $mn.Y - $Radius -or $Y -gt $mx.Y + $Radius) { continue }
      foreach ($d in @($m.CEntityDefs)) {
        if (-not $d) { continue }
        $p = $d.position
        $dist = [Math]::Sqrt(($p.X-$X)*($p.X-$X) + ($p.Y-$Y)*($p.Y-$Y) + ($p.Z-$Z)*($p.Z-$Z))
        if ($dist -lt $Radius) {
          "{0,6:N1} m  {1,-40} lod={2,-24} lodDist={3,-6} {4}" -f $dist, $d.archetypeName, $d.lodLevel, $d.lodDist, $e.Path
        }
      }
    } catch { }
  }
}
