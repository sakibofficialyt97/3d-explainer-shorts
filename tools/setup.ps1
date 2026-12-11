# One-time setup on a new Windows machine (run from the repo folder):
#   powershell -ExecutionPolicy Bypass -File tools\setup.ps1              # check tools, install packages, make .env
#   powershell -ExecutionPolicy Bypass -File tools\setup.ps1 -Characters  # also build the character .blend files (needs MPFB)
param([switch]$Characters)

$root = Resolve-Path (Join-Path $PSScriptRoot '..')
Set-Location $root
$ok = $true

function Test-Tool($name, $hint) {
    $cmd = Get-Command $name -ErrorAction SilentlyContinue
    if ($cmd) { Write-Host "[ok]   $name -> $($cmd.Source)" -ForegroundColor Green; return $true }
    Write-Host "[miss] $name : $hint" -ForegroundColor Yellow
    return $false
}

$ok = (Test-Tool node 'Node.js 20+  (winget install OpenJS.NodeJS.LTS)') -and $ok
$ok = (Test-Tool python 'Python 3.10+ (winget install Python.Python.3.12)') -and $ok
$ok = (Test-Tool ffmpeg 'ffmpeg       (winget install Gyan.FFmpeg)') -and $ok
$ok = (Test-Tool git 'Git          (winget install Git.Git)') -and $ok

$blender = (Get-Command blender -ErrorAction SilentlyContinue).Source
if (-not $blender) {
    $blender = Get-ChildItem 'C:\Program Files\Blender Foundation\*\blender.exe' -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
}
if ($blender) { Write-Host "[ok]   blender -> $blender" -ForegroundColor Green }
else { Write-Host '[miss] Blender 5.3 (winget install BlenderFoundation.Blender)' -ForegroundColor Yellow; $ok = $false }

if (Get-Command python -ErrorAction SilentlyContinue) {
    Write-Host 'Installing Python packages (numpy, pillow)...'
    python -m pip install --quiet --upgrade numpy pillow
}
if (Get-Command npm -ErrorAction SilentlyContinue) {
    Write-Host 'Installing the Remotion studio (npm install)...'
    Push-Location studio
    npm install --no-fund --no-audit
    Pop-Location
}

if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host '[todo] .env created from .env.example: put your ai33 API key and voice id in it.' -ForegroundColor Yellow
} else {
    Write-Host '[ok]   .env exists' -ForegroundColor Green
}

New-Item -ItemType Directory -Force output | Out-Null

if ($Characters -and $blender) {
    Write-Host 'Building the character roster (needs the MPFB extension + MakeHuman system assets)...'
    & $blender --background --python blender/characters.py -- all
}

if ($ok) { Write-Host "`nSetup done. Open this folder in Claude Code and ask for a new video topic." -ForegroundColor Green }
else { Write-Host "`nInstall the missing tools above, then run this script again." -ForegroundColor Yellow }
