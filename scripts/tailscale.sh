#!/bin/bash
# HTTPS con URL STABILE via Tailscale Funnel: https://<nome-mac>.<tailnet>.ts.net
# Prerequisiti (una tantum): brew install --cask tailscale, aprire Tailscale.app e accedere.
# Poi: scripts/tailscale.sh  (il server deve girare; il token vale come per il tunnel).
set -euo pipefail
TS="/Applications/Tailscale.app/Contents/MacOS/Tailscale"
[ -x "$TS" ] || TS="$(command -v tailscale || true)"
[ -n "${TS:-}" ] || { echo "Installa Tailscale: brew install --cask tailscale"; exit 1; }
"$TS" status >/dev/null 2>&1 || { echo "Apri Tailscale.app, accedi col tuo account, poi rilancia questo script."; exit 1; }
PORTA="${1:-8765}"
TOKEN_FILE="$HOME/.photo3d_token"
if [ ! -s "$TOKEN_FILE" ]; then
  uuidgen | tr 'A-Z' 'a-z' > "$TOKEN_FILE"; chmod 600 "$TOKEN_FILE"
  echo "Token generato in $TOKEN_FILE — riavvia il server perché lo imponga."
fi
echo "Token di accesso: $(cat "$TOKEN_FILE")"
echo "==> Funnel pubblico della porta $PORTA (la prima volta Tailscale può chiedere"
echo "    di abilitare HTTPS/Funnel nel pannello: segui il link che stampa)."
echo "    URL stabile: lo stampa la riga qui sotto. Ctrl+C per fermare."
exec "$TS" funnel "$PORTA"
