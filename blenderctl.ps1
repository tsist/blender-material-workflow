# SPDX-License-Identifier: GPL-3.0-or-later
# Surface-only launcher. Each argument stays a separate argument.
$ErrorActionPreference = 'Stop'
$python = Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1 -ExpandProperty Source
& $python -B -X utf8 (Join-Path $PSScriptRoot 'tools/blenderctl/launcher.py') @args
exit $LASTEXITCODE
