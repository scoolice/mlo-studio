# Exports one .ytyp, .ymap, .ydr (model) or .ybn (collision) from the game
# files as CodeWalker XML, like RPF Explorer's "Export XML...".
#   .\tools\exportxml.ps1 -Path "x64h.rpf\levels\gta5\interiors\v_int_66.rpf\v_int_66.ytyp" -Out imports\v_int_66.ytyp.xml
# A model's embedded textures (if any) go next to the XML as .dds files.
param([string]$Path, [string]$Out, [string]$CodeWalker, [string]$Gta)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\cwenv.ps1"
$rpfman = Open-GameFiles $CodeWalker $Gta
$e = $rpfman.GetEntry($Path)
if (-not $e) { throw "Not found in the game files: $Path" }
$ext = [IO.Path]::GetExtension($Path).ToLower()
$f = switch ($ext) {
  '.ytyp' { New-Object CodeWalker.GameFiles.YtypFile }
  '.ymap' { New-Object CodeWalker.GameFiles.YmapFile }
  '.ydr'  { New-Object CodeWalker.GameFiles.YdrFile }
  '.ybn'  { New-Object CodeWalker.GameFiles.YbnFile }
  default { throw "Can't export $ext files" }
}
$f.Load($e.File.ExtractFile($e), $e)
$full = [IO.Path]::GetFullPath($Out)
if ($ext -eq '.ydr') {
  $name = ''
  $xml = [CodeWalker.GameFiles.MetaXml]::GetXml($f, [ref]$name, [IO.Path]::GetDirectoryName($full))
} else {
  $xml = Get-MetaXml $f
}
[IO.File]::WriteAllText($full, $xml)
"wrote $Out"
