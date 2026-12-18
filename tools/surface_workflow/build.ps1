[CmdletBinding()]
param([switch]$Fetch)
$ErrorActionPreference = "Stop"
$toolsRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot "..\..\runtime\tools\rust"))
$oldCargo = $env:CARGO_HOME
$oldRustup = $env:RUSTUP_HOME
$oldPath = $env:PATH
Push-Location (Join-Path $PSScriptRoot "native")
try {
    $env:CARGO_HOME = Join-Path $toolsRoot "cargo"
    $env:RUSTUP_HOME = Join-Path $toolsRoot "rustup"
    $env:PATH = (Join-Path $env:CARGO_HOME "bin") + ";" + $oldPath
    $cargo = Join-Path $env:CARGO_HOME "bin\cargo.exe"
    if ($Fetch) {
        & $cargo fetch --locked --target x86_64-pc-windows-msvc
        if ($LASTEXITCODE) {throw "cargo fetch failed"}
    }
    & $cargo test --release --frozen
    if ($LASTEXITCODE) {throw "native tests failed"}
    & $cargo build --release --frozen
    if ($LASTEXITCODE) {throw "build failed"}
} finally {
    Pop-Location
    $env:CARGO_HOME = $oldCargo
    $env:RUSTUP_HOME = $oldRustup
    $env:PATH = $oldPath
}
