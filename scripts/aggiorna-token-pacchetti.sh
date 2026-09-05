#!/bin/bash
# Sostituisce il token con cui la CI pubblica l'APK sul repo pubblico dei pacchetti.
#
#   1. revoca il vecchio:  https://github.com/settings/personal-access-tokens
#   2. creane uno nuovo:   Only select repositories -> photo3d-releases
#                          Permissions -> Contents: Read and write
#   3. scrivilo in un file e lancia:  scripts/aggiorna-token-pacchetti.sh ~/Downloads/token.txt
#
# Il token passa da un file, non dalla riga di comando: cosi' non finisce nella
# cronologia della shell ne' in nessuna trascrizione.
set -euo pipefail
FILE="${1:?uso: scripts/aggiorna-token-pacchetti.sh percorso/del/file/col/token}"
[ -f "$FILE" ] || { echo "Non trovo $FILE"; exit 1; }

GH_TOKEN="$(tr -d '[:space:]' < "$FILE")" gh api repos/enzococca/photo3d-releases \
  --jq '"Il token vede: \(.full_name)"' >/dev/null || {
    echo "Questo token non arriva a photo3d-releases: controlla i permessi."; exit 1; }

gh secret set REPO_PACCHETTI_TOKEN --repo enzococca/photo3d < "$FILE"
echo "Secret aggiornato. Ora cancella il file:  rm -P $FILE"
