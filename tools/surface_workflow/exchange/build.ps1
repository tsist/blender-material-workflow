[CmdletBinding()]
param([Parameter(Mandatory)][string]$Audit, [switch]$StageForCli)
$ErrorActionPreference = 'Stop'
$Audit = [IO.Path]::GetFullPath($Audit)
$tools = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../../runtime/tools/rust'))
$bin = Join-Path $tools 'rustup/toolchains/stable-x86_64-pc-windows-msvc/bin'
$prev = @{}
foreach ($k in 'CARGO_HOME','CARGO_TARGET_DIR','PATH','TEMP','TMP') {
    $prev[$k] = [Environment]::GetEnvironmentVariable($k,'Process')
}
try {
    $env:PATH = "$bin;" + $env:PATH
    $env:CARGO_HOME = Join-Path $Audit 'build/cargo'
    $env:CARGO_TARGET_DIR = Join-Path $Audit 'build/target'
    $env:TEMP = $env:TMP = Join-Path $Audit 'build/tmp'
    New-Item -ItemType Directory -Force -Path $env:TEMP | Out-Null
    # Keep Cargo's mutable registry/cache and lock files entirely in the audit.
    $reg = Join-Path $env:CARGO_HOME 'registry'
    New-Item -ItemType Directory -Force -Path $reg | Out-Null
    foreach ($part in 'cache','index') {
        if (!(Test-Path -LiteralPath (Join-Path $reg $part))) {
            Copy-Item -Recurse -LiteralPath (Join-Path $tools "cargo/registry/$part") -Destination $reg
        }
    }
    foreach ($op in 'test','build') {
        & (Join-Path $bin 'cargo.exe') $op --manifest-path (Join-Path $PSScriptRoot 'Cargo.toml') --release --frozen -j 2
        if ($LASTEXITCODE) {throw "cargo $op failed"}
    }
    if ($StageForCli) {
        $name = 'surface-exchange.exe'
        $binary = Join-Path $env:CARGO_TARGET_DIR "release/$name"
        $folder = Join-Path $PSScriptRoot 'target/release'
        [void][IO.Directory]::CreateDirectory($folder)
        $dst = Join-Path $folder $name
        if (!(Test-Path -LiteralPath $dst)) { [IO.File]::Copy($binary, $dst, $false) }
        if ((Get-FileHash -LiteralPath $binary).Hash -ne (Get-FileHash -LiteralPath $dst).Hash) {
            throw "Existing CLI build differs. Preserve the old executable before upgrading."
        }
    }
} finally {
    foreach ($k in $prev.Keys) {[Environment]::SetEnvironmentVariable($k,$prev[$k],'Process')}
}
