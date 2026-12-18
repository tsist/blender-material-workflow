[CmdletBinding()]
param()
$ErrorActionPreference = "Stop"
$tools = [IO.Path]::GetFullPath("$PSScriptRoot/../../../runtime/tools/rust")
$bin = "$tools/rustup/toolchains/stable-x86_64-pc-windows-msvc/bin"
$previous = @{}
foreach ($key in "CARGO_HOME","CARGO_TARGET_DIR","PATH","TEMP","TMP","CARGO_NET_OFFLINE") {
    $previous[$key]=[Environment]::GetEnvironmentVariable($key,"Process")
}
try {
    $env:CARGO_TARGET_DIR = "$PSScriptRoot/target"
    $env:CARGO_HOME = "$PSScriptRoot/target/home"
    $env:TMP = $env:TEMP = "$PSScriptRoot/target/tmp"
    $env:PATH = "$bin;$env:PATH"
    $env:CARGO_NET_OFFLINE = "true"
    $reg = "$env:CARGO_HOME/registry"
    New-Item -ItemType Directory -Path $env:TMP,$reg -Force | Out-Null
    foreach ($part in "cache","index") {
        if (!(Test-Path -LiteralPath "$reg/$part")) {
            Copy-Item -Recurse -LiteralPath "$tools/cargo/registry/$part" -Destination $reg
        }
    }
    foreach ($op in "test","build") {
        & "$bin/cargo.exe" $op --manifest-path "$PSScriptRoot/Cargo.toml" --release --frozen -j 2
        if ($LASTEXITCODE) { throw "portable $op failed" }
    }
} finally {
    foreach ($key in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($key,$previous[$key],"Process")
    }
}
