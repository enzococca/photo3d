#!/bin/bash
# Build firmata a mano e installazione diretta su device (senza Xcode GUI).
# Uso: scripts/device-install.sh [ipad|iphone]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ENT="$HERE/ent-dev.plist"
cd "$HERE/../ios"
IDENTITY="A7A7F7469E551DE49B2EB9D4888FCCB4A5F63C30"
case "${1:-ipad}" in
  ipad)   DEVICE="902105BC-8584-5C06-9047-546FB46A1BEE" ;;
  iphone) DEVICE="AA2B741E-16B9-50CF-9DFD-F9C73A9DAF51" ;;
  *) echo "uso: $0 [ipad|iphone]"; exit 2 ;;
esac
xcodegen generate > /dev/null
xcodebuild -project Photo3D.xcodeproj -scheme Photo3D \
  -destination 'generic/platform=iOS' -configuration Release \
  CODE_SIGNING_ALLOWED=NO ENABLE_DEBUG_DYLIB=NO \
  -derivedDataPath build/dev -quiet build
APP="build/dev/Build/Products/Release-iphoneos/Photo3D.app"
codesign --force --sign "$IDENTITY" \
  --entitlements "$ENT" \
  --generate-entitlement-der "$APP"
xcrun devicectl device install app --device "$DEVICE" "$APP"
echo "INSTALL_OK $1"
