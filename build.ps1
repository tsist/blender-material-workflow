# SPDX-License-Identifier: GPL-3.0-or-later
[CmdletBinding()]
param([switch]$Offline, [switch]$Test)
$ErrorActionPreference = "Stop"
if ([Environment]::OSVersion.Platform -ne "Win32NT" -or ![Environment]::Is64BitProcess) {
    throw "Requires Windows x64 and Rust MSVC."
}
if ($env:CARGO_TARGET_DIR -or $env:CARGO_BUILD_TARGET) {
    throw "Clear CARGO_TARGET_DIR and CARGO_BUILD_TARGET for the default x86_64 MSVC layout."
}
$cargo = Get-Command cargo.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1 -ExpandProperty Source
$lock = if ($Offline) { "--frozen" } else { "--locked" }
$root = Join-Path $PSScriptRoot 'tools/surface_workflow'
$crates = [ordered]@{ 'native'='core'; 'exchange'='exchange'; 'portable'='portable'; 'rebind/native'='rebind' }
foreach ($dir in $crates.Keys) {
    $manifest = Join-Path $root "$dir/Cargo.toml"
    & $cargo build --release $lock --manifest-path $manifest
    if ($LASTEXITCODE -or !(Test-Path -LiteralPath (Join-Path $root "$dir/target/release/surface-$($crates[$dir]).exe"))) {
        throw "Failed to build $dir. Check the x86_64-pc-windows-msvc host and Cargo output directory."
    }
}
if ($Test) {
    foreach ($dir in @('native','layers/native','exchange','portable','rebind/native','lineage/native','grip/native','catalog/native')) {
        & $cargo test --release $lock --manifest-path (Join-Path $root "$dir/Cargo.toml") --target-dir (Join-Path $root 'native/target')
        if ($LASTEXITCODE) { throw "Tests failed in $dir" }
    }
}
