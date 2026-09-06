#!/bin/bash
# Photo3D Server distribuibile: firma Developer ID + notarizzazione + DMG.
#
# Prerequisito UNA TANTUM: certificato "Developer ID Application" (solo l'Account
# Holder può crearlo):
#   - da Xcode: Impostazioni > Account > (Apple ID) > Gestisci certificati > + >
#     Developer ID Application   (finisce da solo nel portachiavi)
#   - oppure su developer.apple.com > Certificates > + > Developer ID Application,
#     caricando ~/Desktop/richiesta-developer-id.csr; il .cer scaricato va messo in
#     ~/.appstoreconnect/devid.cer (lo importa questo script).
# Poi: scripts/release-macapp.sh  ->  build/Photo3DServer.dmg pronto per qualunque Mac.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source ~/.appstoreconnect/photo3d.env

if ! security find-identity -v -p codesigning | grep -q "Developer ID Application"; then
  for cer in ~/.appstoreconnect/devid.cer ~/Desktop/developerID_application.cer; do
    [ -f "$cer" ] || continue
    echo "==> Importo il certificato scaricato ($cer)"
    security import ~/.appstoreconnect/devid.key -k ~/Library/Keychains/login.keychain-db -T /usr/bin/codesign 2>/dev/null || true
    security import "$cer" -k ~/Library/Keychains/login.keychain-db -T /usr/bin/codesign
    break
  done
fi
IDENTITY=$(security find-identity -v -p codesigning | grep "Developer ID Application" | head -1 | awk '{print $2}')
[ -n "${IDENTITY:-}" ] || { echo "Manca il certificato 'Developer ID Application': crealo (vedi intestazione dello script) e rilancia."; exit 1; }
echo "==> Identità: $IDENTITY"

cd "$ROOT/mac-app"
xcodegen generate > /dev/null
# La versione mostrata dall'app viene dall'ultimo tag (v1.8.2 -> 1.8.2), come per iOS e Android:
# lasciarla fissa nel progetto faceva credere a chi la guardava di avere sempre la 1.4.0.
VERSIONE_APP="${PHOTO3D_VERSION:-$(git -C "$ROOT" describe --tags --abbrev=0 2>/dev/null | sed 's/^v//')}"
VERSIONE_APP="${VERSIONE_APP:-0.0.0}"
xcodebuild -project Photo3DServer.xcodeproj -scheme Photo3DServer -configuration Release \
  -derivedDataPath build -quiet MARKETING_VERSION="$VERSIONE_APP" \
  CURRENT_PROJECT_VERSION="$(date +%Y%m%d%H%M)" build
APP="build/Build/Products/Release/Photo3DServer.app"

echo "==> Firma (hardened runtime + timestamp)"
codesign --force --deep --options runtime --timestamp --sign "$IDENTITY" "$APP"
codesign --verify --deep --strict "$APP"

echo "==> DMG (app + collegamento ad Applicazioni)"
DMG="$ROOT/build/Photo3DServer.dmg"
mkdir -p "$ROOT/build"; rm -f "$DMG"
STAGE="$(mktemp -d)/Photo3D Server"
mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applicazioni"
hdiutil create -volname "Photo3D Server" -srcfolder "$STAGE" -ov -format UDZO "$DMG" > /dev/null
codesign --force --timestamp --sign "$IDENTITY" "$DMG"

echo "==> Notarizzazione Apple (qualche minuto)…"
xcrun notarytool submit "$DMG" \
  --key ~/.appstoreconnect/private_keys/AuthKey_"$ASC_KEY_ID".p8 \
  --key-id "$ASC_KEY_ID" --issuer "$ASC_ISSUER_ID" --wait
xcrun stapler staple "$DMG"
echo "PRONTO: $DMG — si apre su qualunque Mac senza avvisi."
