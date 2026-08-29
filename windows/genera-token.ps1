# Crea il token di accesso del server (serve solo se esponi Photo3D su Internet).
# Tasto destro > Esegui con PowerShell. Poi RIAVVIA il server.
$file = Join-Path $HOME ".photo3d_token"
if (-not (Test-Path $file) -or -not (Get-Content $file -ErrorAction SilentlyContinue)) {
    [guid]::NewGuid().ToString() | Set-Content -NoNewline $file
}
$token = Get-Content $file
Write-Host ""
Write-Host "Token di accesso: $token"
Write-Host "File: $file"
Write-Host "Riavvia il server: da questo momento ogni chiamata deve portare il token."
Write-Host "Nell'app: Impostazioni > Manuale > campo Token."
Write-Host ""
Read-Host "Premi Invio per chiudere"
