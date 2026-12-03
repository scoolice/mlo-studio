# Dumps the 3D models (.ydr) in one game archive as JSON:
#   { "hash_XXXXXXXX": { "name": ..., "v": [x,y,z,...], "t": [i,j,k,...] }, ... }
# Keys match the hash_ names MLO Studio shows for archetypes.
#   .\tools\dumpmesh.ps1 -Rpf "x64h.rpf\levels\gta5\interiors\v_int_66.rpf" -Out v_int_66_mesh.json
# Note: PowerShell variable names ignore case, so don't name a variable $rpf
# next to the -Rpf parameter: it gets turned into a string.
param([string]$Rpf, [string]$Out, [string]$CodeWalker, [string]$Gta)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\cwenv.ps1"
$rpfman = Open-GameFiles $CodeWalker $Gta
$arc = $rpfman.FindRpfFile($Rpf)
if (-not $arc) { throw "Archive not found: $Rpf" }
$sb = New-Object Text.StringBuilder
[void]$sb.Append('{')
$first = $true
foreach ($e in $arc.AllEntries) {
  if ($e -isnot [CodeWalker.GameFiles.RpfFileEntry] -or -not $e.NameLower.EndsWith('.ydr')) { continue }
  $y = New-Object CodeWalker.GameFiles.YdrFile; $y.Load($e.File.ExtractFile($e), $e)
  $models = $y.Drawable.AllModels   # DrawableModels.High is empty on some files
  if ($null -eq $models) { continue }
  $verts = New-Object Collections.Generic.List[string]
  $tris = New-Object Collections.Generic.List[string]
  $base = 0
  foreach ($m in $models) {
    foreach ($g in $m.Geometries) {
      $vb = $g.VertexData.VertexBytes; $st = $g.VertexStride   # position = first 12 bytes
      for ($i = 0; $i -lt $g.VerticesCount; $i++) {
        $o = $i * $st
        $verts.Add(('{0:0.###},{1:0.###},{2:0.###}' -f [BitConverter]::ToSingle($vb, $o), [BitConverter]::ToSingle($vb, $o + 4), [BitConverter]::ToSingle($vb, $o + 8)))
      }
      $ix = $g.IndexBuffer.Indices
      for ($i = 0; $i + 2 -lt $ix.Length; $i += 3) {
        $tris.Add(('{0},{1},{2}' -f ($ix[$i] + $base), ($ix[$i+1] + $base), ($ix[$i+2] + $base)))
      }
      $base += $g.VerticesCount
    }
  }
  $name = [IO.Path]::GetFileNameWithoutExtension($e.NameLower)
  $h = [CodeWalker.GameFiles.JenkHash]::GenHash($name)
  if (-not $first) { [void]$sb.Append(',') }; $first = $false
  [void]$sb.Append(('"hash_{0:X8}":{{"name":"{1}","v":[{2}],"t":[{3}]}}' -f $h, $name, ($verts -join ','), ($tris -join ',')))
}
[void]$sb.Append('}')
[IO.File]::WriteAllText([IO.Path]::GetFullPath($Out), $sb.ToString())
"wrote $Out"
