#!/bin/bash
# Sostituisce il token con cui la CI pubblica l'APK sul repo pubblico dei pacchetti.
#
#   1. revoca il vecchio:  https://github.com/settings/personal-access-tokens
#   2. creane uno nuovo:   Repository access -> Only select repositories -> photo3d-releases
#                          Permissions -> Contents: Read and write     <-- non "Read only"
#   3. scrivilo in un file e lancia:  scripts/aggiorna-token-pacchetti.sh ~/Downloads/token.txt
#
# Il token passa da un file, non dalla riga di comando: cosi' non finisce nella
# cronologia della shell ne' in nessuna trascrizione.
set -euo pipefail
FILE="${1:?uso: scripts/aggiorna-token-pacchetti.sh percorso/del/file/col/token}"
[ -f "$FILE" ] || { echo "Non trovo $FILE"; exit 1; }
REPO="enzococca/photo3d-releases"
TOKEN="$(tr -d '[:space:]' < "$FILE")"

# Si verifica la SCRITTURA, non la lettura: un token di sola lettura supera qualunque
# prova in GET e poi fa fallire il rilascio con un 403, a compilazione gia' fatta.
# La prova e' una Release in bozza, che non crea nessun tag e non si vede da fuori.
echo "==> Provo a pubblicare su $REPO"
ID=$(GH_TOKEN="$TOKEN" gh api -X POST "repos/$REPO/releases" \
       -f tag_name="prova-permessi" -F draft=true --jq '.id' 2>/dev/null) || {
  echo "Questo token non puo' pubblicare su $REPO."
  echo "Controlla che abbia 'Contents: Read and write' (non 'Read only') e che il repo"
  echo "selezionato sia proprio $REPO."
  exit 1
}
GH_TOKEN="$TOKEN" gh api -X DELETE "repos/$REPO/releases/$ID" >/dev/null
echo "    permessi giusti"

gh secret set REPO_PACCHETTI_TOKEN --repo enzococca/photo3d < "$FILE"
echo "Secret aggiornato. Ora cancella il file:  rm -P $FILE"
