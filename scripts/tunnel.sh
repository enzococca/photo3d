#!/bin/bash
# Espone photo3d-server su Internet in HTTPS con un tunnel Cloudflare "quick"
# (nessun account, URL casuale *.trycloudflare.com che cambia a ogni avvio).
# Prerequisiti: server avviato (finestra o CLI) e `brew install cloudflared`.
set -euo pipefail
PORTA="${1:-8765}"
TOKEN_FILE="$HOME/.photo3d_token"
if [ ! -s "$TOKEN_FILE" ]; then
  uuidgen | tr 'A-Z' 'a-z' > "$TOKEN_FILE"
  chmod 600 "$TOKEN_FILE"
  echo "Token generato in $TOKEN_FILE — RIAVVIA il server perché lo imponga."
fi
TOKEN="$(cat "$TOKEN_FILE")"
LOG="$(mktemp)"
CONFIG="$HOME/.cloudflared/config-photo3d.yml"
if [ -r "$CONFIG" ]; then
  # tunnel CON NOME: URL stabile letto dalla config (es. photo3d.pyarchinit.com)
  HOSTNAME_FISSO="$(awk '/hostname:/ {print $NF; exit}' "$CONFIG")"
  echo "Tunnel con nome: https://$HOSTNAME_FISSO (URL stabile)"
  cloudflared tunnel --config "$CONFIG" run photo3d > "$LOG" 2>&1 &
  PID=$!
  trap 'kill $PID 2>/dev/null' EXIT
  sleep 3
  echo "==========================================="
  echo " Indirizzo:  https://$HOSTNAME_FISSO"
  echo " Token:      $TOKEN"
  echo "==========================================="
  wait $PID
  exit 0
fi
cloudflared tunnel --url "http://localhost:$PORTA" --no-autoupdate > "$LOG" 2>&1 &
PID=$!
trap 'kill $PID 2>/dev/null' EXIT
URL=""
for i in $(seq 1 30); do
  URL="$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$LOG" | head -1 || true)"
  [ -n "$URL" ] && break
  sleep 1
done
[ -n "$URL" ] || { echo "Tunnel non partito:"; tail -5 "$LOG"; exit 1; }
echo "==========================================="
echo " Photo3D raggiungibile da Internet:"
echo "   URL:   $URL"
echo "   Token: $TOKEN"
echo " Nell'app (anche su LTE): Impostazioni -> Manuale ->"
echo "   indirizzo = URL qui sopra, token = quello qui sopra."
echo " Ctrl+C per chiudere il tunnel."
echo "==========================================="
wait $PID
