param(
    [int]$Port = 8001
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port $Port
