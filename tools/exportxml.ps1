# Exports one .ytyp or .ymap from the game files as CodeWalker XML, like
# RPF Explorer's "Export XML...".
#   .\tools\exportxml.ps1 -Path "x64h.rpf\levels\gta5\interiors\v_int_66.rpf\v_int_66.ytyp" -Out imports\v_int_66.ytyp.xml
param([string]$Path, [string]$Out, [string]$CodeWalker, [string]$Gta)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\cwenv.ps1"
$rpfman = Open-GameFiles $CodeWalker $Gta
$e = $rpfman.GetEntry($Path)
if (-not $e) { throw "Not found in the game files: $Path" }
$f = if ($Path.ToLower().EndsWith('.ytyp')) { New-Object CodeWalker.GameFiles.YtypFile } else { New-Object CodeWalker.GameFiles.YmapFile }
$f.Load($e.File.ExtractFile($e), $e)
[IO.File]::WriteAllText([IO.Path]::GetFullPath($Out), (Get-MetaXml $f))
"wrote $Out"
