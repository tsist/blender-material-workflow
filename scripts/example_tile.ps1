# SPDX-License-Identifier: GPL-3.0-or-later
# Creates a new synthetic pack. Does not change Blender preferences or existing libraries.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $skill = (Resolve-Path ./skills/blender-material-authoring).Path
    $ctl = (Resolve-Path ./blenderctl.ps1).Path
    $work = Join-Path $PWD.Path ('runtime/tile-' + [guid]::NewGuid().ToString('N'))
    $pack = Join-Path $work 'pack'
    New-Item -ItemType Directory -Path $pack | Out-Null
    $jobs = Join-Path $work 'jobs'
    function Get-TileDigest([string]$Path) {
        (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
    }
    function Invoke-TileExample([string]$Action, [string]$Request) {
        $stamp = Get-TileDigest $Request
        $raw = & $ctl --jobs-dir $jobs --timeout 1800 surface $Action --request $Request --expected-sha256 $stamp
        $code = $LASTEXITCODE
        $raw | Set-Content -LiteralPath "$work/$Action-result.json" -Encoding utf8
        $result = $raw | ConvertFrom-Json -Depth 100
        if ($code -ne 0 -or !$result.ok) { throw "$Action failed. Inspect $work/$Action-result.json" }
        $result.data
    }
    Write-Output "Synthetic tile workspace: $work"
    python -B "$skill/scripts/tile_fields.py" filament "$work/input" --width 512 --metres 0.24 --seed 42 --preview 128
    if ($LASTEXITCODE) { throw 'Field generation failed. Check NumPy and the checkout.' }
    $tile = Invoke-TileExample 'tile-bake' "$work/input/maps.json"
    $request = Get-Content -LiteralPath "$skill/assets/tile-finish.json" -Raw -Encoding utf8 | ConvertFrom-Json
    $request.manifest = $tile.manifest
    $request.expected_sha256 = $tile.manifest_sha256
    if ((Get-TileDigest $request.manifest) -ne $request.expected_sha256) { throw 'Tile changed' }
    $request.preview = 192
    $request.studio.proof_size = 128
    $request | ConvertTo-Json -Depth 16 | Set-Content -LiteralPath "$work/finish.json" -Encoding utf8
    $finish = Invoke-TileExample 'tile-finish' "$work/finish.json"
    $pin = Get-TileDigest "$($finish.job)/receipt.json"
    $pin | Set-Content -LiteralPath "$work/receipt.sha256" -Encoding ascii
    python -B "$skill/scripts/check_finish.py" $finish.job --receipt-sha256 $pin
    if ($LASTEXITCODE) { throw 'Finish evidence mismatch' }
    Copy-Item -LiteralPath $finish.library -Destination "$pack/filament.blend"
    Copy-Item -LiteralPath $finish.build.preview.path -Destination "$pack/filament.png"
    if ((Get-TileDigest "$pack/filament.blend") -ne $finish.build.sha256 -or
        (Get-TileDigest "$pack/filament.png") -ne $finish.build.preview.sha256) { throw 'Pack changed' }
    $maps = Get-Content -LiteralPath "$($finish.job)/package/textures/manifest.json" -Raw -Encoding utf8 | ConvertFrom-Json
    $entry = [ordered]@{
        id='example-filament'; name='Synthetic filament'; category='Examples'; version='v001'
        file='filament.blend'; material=$maps.recipe.name; sha256=$finish.build.sha256; preview='filament.png'
    }
    @{schema='surface.builtin.v1'; items=@($entry)} | ConvertTo-Json -Depth 5 |
        Set-Content -LiteralPath "$pack/index.json" -Encoding utf8
    @{source=(Join-Path $pack 'filament.blend'); expected_sha256=$entry.sha256} | ConvertTo-Json |
        Set-Content -LiteralPath "$work/retrieve.json" -Encoding utf8
    $prior = $env:SURFACE_BUILTIN_LIBRARY
    try {
        $env:SURFACE_BUILTIN_LIBRARY = $pack
        $receiver = Invoke-TileExample 'tile-retrieve' "$work/retrieve.json"
        if (!$receiver.result.cold.restored -or $receiver.result.cold.linked) { throw 'Check receiver' }
    } finally {
        $env:SURFACE_BUILTIN_LIBRARY = $prior
    }
    Write-Output "Choose this directory in Surface: $pack"
    Write-Output "Inspect both renderers and the exported maps in $($finish.job)"
} finally {
    Pop-Location
}
