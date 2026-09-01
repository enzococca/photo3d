# Espone il server su Internet in HTTPS (tunnel Cloudflare, nessun account).
# Scarica cloudflared se manca. Tasto destro > Esegui con PowerShell.
$ErrorActionPreference = "Stop"
$porta = if ($args.Count -gt 0) { $args[0] } else { 8765 }

# token: creato al volo se non c'è
$fileToken = Join-Path $HOME ".photo3d_token"
if (-not (Test-Path $fileToken) -or -not (Get-Content $fileToken -ErrorAction SilentlyContinue)) {
    [guid]::NewGuid().ToString() | Set-Content -NoNewline $fileToken
    Write-Host "Token creato: RIAVVIA il server perché lo imponga." -ForegroundColor Yellow
}
$token = Get-Content $fileToken

# cloudflared: winget, altrimenti scarico l'eseguibile accanto a questo script
$exe = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
if (-not $exe) {
    $locale = Join-Path $PSScriptRoot "cloudflared.exe"
    if (-not (Test-Path $locale)) {
        Write-Host "==> Scarico cloudflared..."
        $url = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
        Invoke-WebRequest -Uri $url -OutFile $locale
    }
    $exe = $locale
}

# tunnel CON NOME: se la config esiste, l'indirizzo è stabile e non cambia mai
$config = Join-Path $HOME ".cloudflared\config-photo3d.yml"
if (Test-Path $config) {
    $hostname = (Select-String -Path $config -Pattern "hostname:").Line.Split(":")[-1].Trim()
    Write-Host "==========================================="
    Write-Host " Indirizzo (stabile):  https://$hostname"
    Write-Host " Token:                $token"
    Write-Host "==========================================="
    & $exe tunnel --config $config run photo3d
    exit $LASTEXITCODE
}

Write-Host "==> Apro il tunnel sulla porta $porta (Ctrl+C per chiudere)"
Write-Host "    Token di accesso: $token" -ForegroundColor Green
Write-Host "    Copia qui sotto l'indirizzo https://....trycloudflare.com e mettilo"
Write-Host "    nell'app: Impostazioni > Manuale > indirizzo + token."
& $exe tunnel --url "http://localhost:$porta" --no-autoupdate
