# Photo3D Server su Windows: installa uv se manca, prepara l'ambiente e avvia.
# Doppio click (tasto destro > Esegui con PowerShell) oppure da terminale:
#   powershell -ExecutionPolicy Bypass -File avvia-server.ps1
$ErrorActionPreference = "Stop"
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "==> Installo uv (gestore Python)..."
    irm https://astral.sh/uv/install.ps1 | iex
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}
Set-Location "$PSScriptRoot\server"
Write-Host "==> Preparo l'ambiente (prima volta: qualche minuto)..."
uv sync --inexact
Write-Host "==> Avvio Photo3D Server (Ctrl+C per fermare)"
uv run photo3d-server @args
