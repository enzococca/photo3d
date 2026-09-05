#!/bin/bash
# Rilascio completo in un comando:  scripts/rilascia.sh v1.2.0 ["note della versione"]
#
#   1. controlla che il lavoro sia committato e spinto
#   2. crea e spinge il tag  ->  GitHub compila exe, deb e APK e apre la Release
#   3. costruisce, FIRMA e NOTARIZZA il DMG del server macOS (solo questo Mac può farlo)
#   4. allega il DMG alla Release
#   5. controlla che l'APK sia finito sul repo pubblico, da cui le app si aggiornano
#
# Il passo 3 è il motivo per cui esiste questo script: la CI non può firmare per Apple,
# e una Release senza DMG lascia fuori tutti gli utenti Mac.
set -euo pipefail
VERSIONE="${1:?uso: scripts/rilascia.sh v1.2.0 [note]}"
NOTE="${2:-}"
# repo pubblico dei soli pacchetti: le app ci chiedono qual e' l'ultima versione
REPO_PUBBLICO="enzococca/photo3d-releases"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

[ -z "$(git status --porcelain)" ] || { echo "Ci sono modifiche non committate: sistemale prima."; exit 1; }
git push -q origin main

echo "==> Tag $VERSIONE"
if [ -n "$NOTE" ]; then git tag -a "$VERSIONE" -m "$NOTE"; else git tag -a "$VERSIONE" -m "Photo3D $VERSIONE"; fi
git push -q origin "$VERSIONE"

echo "==> Attendo la compilazione su GitHub (exe, deb, APK)…"
# Si cerca la corsa DEL TAG: prendere "l'ultima corsa" pescava quella di un push a main
# ancora in corso, e si finiva ad aspettare la compilazione sbagliata.
RUN=""
for _ in $(seq 1 30); do
  RUN=$(gh run list --workflow=build.yml --branch "$VERSIONE" --limit 1 --json databaseId --jq '.[0].databaseId // empty')
  [ -n "$RUN" ] && break
  sleep 10
done
[ -n "$RUN" ] || { echo "GitHub non ha avviato nessuna compilazione per $VERSIONE"; exit 1; }
gh run watch "$RUN" --exit-status >/dev/null 2>&1 || { echo "La build su GitHub è fallita: $RUN"; exit 1; }
echo "    build completata"

echo "==> DMG macOS: build, firma Developer ID, notarizzazione Apple"
bash "$ROOT/scripts/release-macapp.sh" > /tmp/dmg.log 2>&1 || { tail -5 /tmp/dmg.log; exit 1; }
spctl -a -t open --context context:primary-signature -v "$ROOT/build/Photo3DServer.dmg" 2>&1 | tail -1

echo "==> Allego il DMG alla Release"
for i in 1 2 3; do
  gh release upload "$VERSIONE" "$ROOT/build/Photo3DServer.dmg" --clobber && break
  sleep 20
done

# L'APK sul repo pubblico ce lo mette la CI: e' da li' che le app si aggiornano, e se
# manca l'aggiornamento automatico non parte per nessuno. Qui si controlla soltanto,
# perche' un rilascio che sembra riuscito e non aggiorna nessuno e' peggio di uno fallito.
echo "==> Controllo che l'APK sia arrivato su $REPO_PUBBLICO"
if gh release view "$VERSIONE" --repo "$REPO_PUBBLICO" --json assets \
     --jq '.assets[].name' 2>/dev/null | grep -q '\.apk$'; then
  echo "    ok: https://github.com/$REPO_PUBBLICO/releases/tag/$VERSIONE"
else
  echo "    ATTENZIONE: nessun APK sul repo pubblico, le app non vedranno l'aggiornamento." >&2
fi

echo
gh release view "$VERSIONE" --json url,assets --jq '"PRONTA: \(.url)", (.assets[] | "  \(.name) — \(.size/1048576 | floor) MB")'
