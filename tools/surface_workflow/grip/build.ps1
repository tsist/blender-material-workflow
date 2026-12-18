# Always launch as a child: pwsh -NoProfile -File .../grip/build.ps1
$ErrorActionPreference = "Stop"
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot "..\..\..\runtime"))
$tools = Join-Path $root "tools\rust"
$audit = Join-Path $root "audit\material-b2-grip-20261217"
$env:CARGO_HOME = Join-Path $tools "cargo"
$env:RUSTUP_HOME = Join-Path $tools "rustup"
$env:PATH = (Join-Path $env:CARGO_HOME "bin") + ";" + $env:PATH
$env:CARGO_TARGET_DIR = Join-Path $audit "target"
$env:TEMP = $env:TMP = Join-Path $audit "tmp"
New-Item -ItemType Directory -Path $env:TEMP -Force | Out-Null
Set-Location (Join-Path $PSScriptRoot "native")
$cargo = Join-Path $env:CARGO_HOME "bin\cargo.exe"
& $cargo test --release --frozen
if ($LASTEXITCODE) { throw "surface-grip tests failed" }
& $cargo build --release --frozen
if ($LASTEXITCODE) { throw "surface-grip build failed" }
