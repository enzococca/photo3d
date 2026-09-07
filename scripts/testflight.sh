#!/bin/bash
# Prepara e (se richiesto) carica l'app iOS su TestFlight.
#
#   scripts/testflight.sh              -> crea build/Photo3D.ipa
#   scripts/testflight.sh --upload     -> crea l'ipa e lo carica su App Store Connect
#
# Per l'upload servono le variabili (chiave API di App Store Connect, tipo AuthKey_XXXX.p8):
#   ASC_KEY_ID, ASC_ISSUER_ID e la chiave in ~/.appstoreconnect/private_keys/
# In alternativa: apri Transporter.app e trascina l'ipa.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IOS="$ROOT/ios"
BUILD="$ROOT/build"
ARCHIVE="$BUILD/Photo3D.xcarchive"
UPLOAD=0
[ "${1:-}" = "--upload" ] && UPLOAD=1

command -v xcodegen >/dev/null || { echo "Manca xcodegen (brew install xcodegen)"; exit 1; }

echo "==> Genero il progetto e i pod (GroundSdk di Parrot)"
command -v pod >/dev/null || { echo "Manca CocoaPods (brew install cocoapods): serve per GroundSdk"; exit 1; }
(cd "$IOS" && xcodegen generate && pod install)

echo "==> Numero di build: uso la data corrente"
BUILD_NUMBER="$(date +%Y%m%d%H%M)"

# La versione mostrata dall'app viene dall'ultimo tag (v1.5.0 -> 1.5.0): e' quella che
# l'app confronta con l'ultima Release per dire "e' uscita la 1.6.0". Lasciarla a mano
# significa un'app che si crede aggiornata quando non lo e'.
VERSIONE_APP="${PHOTO3D_VERSION:-$(git -C "$ROOT" describe --tags --abbrev=0 2>/dev/null || echo "0.0.0")}"
VERSIONE_APP="${VERSIONE_APP#v}"
echo "==> Versione dichiarata dall'app: $VERSIONE_APP"

echo "==> Archivio (può chiedere l'accesso al portachiavi la prima volta)"
mkdir -p "$BUILD"
rm -rf "$ARCHIVE"
xcodebuild -workspace "$IOS/Photo3D.xcworkspace" -scheme Photo3D \
  -destination "generic/platform=iOS" -configuration Release \
  -archivePath "$ARCHIVE" \
  CURRENT_PROJECT_VERSION="$BUILD_NUMBER" \
  MARKETING_VERSION="$VERSIONE_APP" \
  -allowProvisioningUpdates archive

echo "==> Esporto l'ipa"
rm -rf "$BUILD/export"
xcodebuild -exportArchive -archivePath "$ARCHIVE" \
  -exportOptionsPlist "$IOS/ExportOptions-appstore.plist" \
  -exportPath "$BUILD/export" -allowProvisioningUpdates

IPA="$(find "$BUILD/export" -name '*.ipa' | head -1)"
echo "==> Fatto: $IPA"

if [ "$UPLOAD" = "1" ]; then
  # Le credenziali stanno gia' in ~/.appstoreconnect: pretenderle nell'ambiente faceva
  # fermare lo script QUI, a ipa gia' costruito, e da fuori sembrava tutto riuscito
  # mentre su TestFlight non arrivava niente.
  CHIAVI=~/.appstoreconnect/private_keys
  if [ -z "${ASC_KEY_ID:-}" ]; then
    P8=$(ls "$CHIAVI"/AuthKey_*.p8 2>/dev/null | head -1)
    [ -n "$P8" ] && ASC_KEY_ID=$(basename "$P8" .p8 | sed 's/^AuthKey_//')
  fi
  if [ -z "${ASC_ISSUER_ID:-}" ] && [ -f ~/.appstoreconnect/issuer_id ]; then
    ASC_ISSUER_ID=$(tr -d '[:space:]' < ~/.appstoreconnect/issuer_id)
  fi
  : "${ASC_KEY_ID:?serve ASC_KEY_ID (o una chiave in ~/.appstoreconnect/private_keys)}"
  : "${ASC_ISSUER_ID:?serve ASC_ISSUER_ID (o ~/.appstoreconnect/issuer_id)}"
  echo "==> Chiave $ASC_KEY_ID"
  echo "==> Carico su App Store Connect"
  xcrun altool --upload-app -f "$IPA" -t ios \
    --apiKey "$ASC_KEY_ID" --apiIssuer "$ASC_ISSUER_ID"
  echo "==> Caricato. In App Store Connect > TestFlight comparirà dopo l'elaborazione (10-30 min)."
else
  echo "Per caricarlo: scripts/testflight.sh --upload  (oppure trascina l'ipa in Transporter.app)"
fi
