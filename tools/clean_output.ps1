# Frees disk space: deletes regenerable footage in output\ and keeps the finished videos.
#   Deleted : output\<project>\renders\*  (Blender PNG frames - "render" makes them again)
#             output\<project>\previews\  (test stills, contact sheets, render logs)
#             output\<project>\*.png      (Remotion test stills), .props.json
#             output\_characters\         (character test portraits)
#   Kept    : output\<project>\*.mp4      (final videos)
#             everything outside output\  (scripts, shots.json, voice, sfx, .blend scenes, characters)
# Started by CLEAN_OUTPUT.bat (double-click). -Yes skips the question.
param([switch]$Yes)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$out = Join-Path $root "output"
if (-not (Test-Path $out)) { Write-Host "Nothing to clean: $out does not exist."; exit 0 }
$outFull = (Resolve-Path $out).Path

$targets = @()
foreach ($proj in Get-ChildItem $outFull -Directory) {
    $r = Join-Path $proj.FullName "renders"
    if (Test-Path $r) { $targets += Get-ChildItem $r -Force }            # contents only: the folder stays
    $p = Join-Path $proj.FullName "previews"
    if (Test-Path $p) { $targets += Get-Item $p }
    $targets += Get-ChildItem $proj.FullName -File -Force | Where-Object { $_.Extension -ne ".mp4" }
    if ($proj.Name -eq "_characters") { $targets += Get-ChildItem $proj.FullName -Force }
}
# Safety: never touch anything outside output\
$targets = $targets | Where-Object { $_.FullName.StartsWith($outFull, [StringComparison]::OrdinalIgnoreCase) } | Sort-Object FullName -Unique

$bytes = 0
foreach ($t in $targets) {
    if ($t.PSIsContainer) { $bytes += (Get-ChildItem $t.FullName -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum }
    else { $bytes += $t.Length }
}
$gb = [math]::Round($bytes / 1GB, 2)
$videos = Get-ChildItem $outFull -Recurse -File -Filter *.mp4

Write-Host ""
Write-Host "  Clean output folder: $outFull"
Write-Host "  Will delete: renders, previews, test stills, logs  ($gb GB)"
Write-Host "  Will KEEP  : $($videos.Count) final video(s):"
foreach ($v in $videos) { Write-Host "      $($v.FullName.Substring($outFull.Length + 1))" }
Write-Host "  Projects (scripts, voice, scenes) are not touched."
Write-Host ""
if ($targets.Count -eq 0) { Write-Host "  Already clean."; exit 0 }
if (-not $Yes) {
    $a = Read-Host "  Delete now? (Y/N)"
    if ($a -notmatch '^[Yy]') { Write-Host "  Cancelled. Nothing deleted."; exit 0 }
}
foreach ($t in $targets) { Remove-Item -LiteralPath $t.FullName -Recurse -Force -ErrorAction SilentlyContinue }
Write-Host "  Done. Freed about $gb GB."
