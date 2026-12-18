[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$base=[IO.Path]::GetFullPath("$PSScriptRoot\..\..\..")
$out="$base\runtime\audit\material-b3-catalog-20261217"
$rust="$base\runtime\tools\rust"
$keep=@{}
foreach($k in 'CARGO_TARGET_DIR','CARGO_HOME','RUSTUP_HOME','PATH','TEMP','TMP','CARGO_NET_OFFLINE'){
    $keep[$k]=[Environment]::GetEnvironmentVariable($k,'Process')
}
try {
    $env:CARGO_TARGET_DIR="$out\target"
    $env:CARGO_HOME="$rust\cargo"
    $env:RUSTUP_HOME="$rust\rustup"
    $env:CARGO_NET_OFFLINE='true'
    $env:PATH="$rust\cargo\bin;$env:PATH"
    $env:TEMP=$env:TMP="$out\tmp"
    New-Item -ItemType Directory -Force -Path $env:TEMP | Out-Null
    foreach($cmd in "test","build"){
        & "$rust\cargo\bin\cargo.exe" $cmd -j 2 --manifest-path "$PSScriptRoot\native\Cargo.toml" --release --frozen
        if($LASTEXITCODE){ throw "catalog $cmd failed" }
    }
} finally {
    foreach($k in $keep.Keys){[Environment]::SetEnvironmentVariable($k,$keep[$k],'Process')}
}
