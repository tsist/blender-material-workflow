# Run in a child PowerShell. Only uses the installed project toolchain / cached sources.
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../..'))
$rust = Join-Path $root 'runtime/tools/rust'
$bin = Join-Path $rust 'rustup/toolchains/stable-x86_64-pc-windows-msvc/bin'
$env:PATH = "$bin;$env:PATH"
$env:CARGO_TARGET_DIR = Join-Path $PSScriptRoot 'native/target'
$env:CARGO_HOME = Join-Path $env:CARGO_TARGET_DIR 'cargo-home'
$env:TEMP = $env:TMP = Join-Path $env:CARGO_TARGET_DIR 'tmp'
New-Item -ItemType Directory -Path $env:TEMP, $env:CARGO_HOME -Force | Out-Null
if (!(Test-Path -LiteralPath "$env:CARGO_HOME/registry")) {
    Copy-Item -LiteralPath "$rust/cargo/registry" -Destination "$env:CARGO_HOME/registry" -Recurse
}
Set-Location -LiteralPath "$PSScriptRoot/native"
$cargo = Join-Path $bin 'cargo.exe'
& $cargo test --release --frozen -j 2
if ($LASTEXITCODE) { throw 'rebind tests failed' }
& $cargo build --release --frozen -j 2
if ($LASTEXITCODE) { throw 'rebind build failed' }
