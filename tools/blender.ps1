# Run the Blender pipeline without typing Blender's full path.
#   .\tools\blender.ps1 build  pilot-blister
#   .\tools\blender.ps1 render pilot-blister --shots 2,3 --engine eevee --scale 50
param(
    [Parameter(Mandatory = $true)][ValidateSet('build', 'render')][string]$Command,
    [Parameter(Mandatory = $true)][string]$Project,
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$Rest
)

$blender = (Get-Command blender -ErrorAction SilentlyContinue).Source
if (-not $blender) {
    $blender = Get-ChildItem 'C:\Program Files\Blender Foundation\*\blender.exe' -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
}
if (-not $blender) {
    Write-Error 'Blender not found. Install it from https://www.blender.org/download/ (or: winget install BlenderFoundation.Blender)'
    exit 1
}

$script = Join-Path $PSScriptRoot '..\blender\pipeline.py'
& $blender --background --python $script -- $Command --project $Project @Rest
exit $LASTEXITCODE
