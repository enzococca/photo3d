#!/bin/bash
# Impacchetta il server per Windows: build/Photo3DServer-Windows.zip
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STAGE="$(mktemp -d)/Photo3DServer-Windows"
mkdir -p "$STAGE/server"
rsync -a --exclude .venv --exclude __pycache__ --exclude "._*" "$ROOT/mac/" "$STAGE/server/"
cp "$ROOT/windows/avvia-server.ps1" "$ROOT/windows/LEGGIMI.md" "$STAGE/"
mkdir -p "$ROOT/build"
rm -f "$ROOT/build/Photo3DServer-Windows.zip"
(cd "$(dirname "$STAGE")" && zip -qr "$ROOT/build/Photo3DServer-Windows.zip" "$(basename "$STAGE")" -x "*.DS_Store")
echo "PRONTO: $ROOT/build/Photo3DServer-Windows.zip"
