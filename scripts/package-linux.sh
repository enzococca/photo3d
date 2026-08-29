#!/bin/bash
# Pacchetto per Linux: build/Photo3DServer-Linux.tar.gz
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STAGE="$(mktemp -d)/Photo3DServer-Linux"
mkdir -p "$STAGE/mac" "$STAGE/scripts"
rsync -a --exclude .venv --exclude __pycache__ --exclude "._*" "$ROOT/mac/" "$STAGE/mac/"
cp "$ROOT/scripts/install-linux.sh" "$STAGE/scripts/"
cp "$ROOT/scripts/tunnel.sh" "$ROOT/scripts/tailscale.sh" "$STAGE/scripts/" 2>/dev/null || true
cat > "$STAGE/LEGGIMI.md" <<'DOC'
# Photo3D Server per Linux

    bash scripts/install-linux.sh

Installa il server in ~/photo3d, prepara l'ambiente con uv, genera il token e crea il
servizio systemd `photo3d` (avvio automatico, riavvio in caso di errore).

Motore di elaborazione (almeno uno):
* WebODM gratuito:  docker run -d -p 3000:3000 --name nodeodm --restart unless-stopped \
                      --gpus all opendronemap/nodeodm     (senza NVIDIA: togli --gpus all)
* Agisoft Metashape Pro: installalo in /opt/metashape-pro (oppure variabile PHOTO3D_METASHAPE).

Maschere SAM2 (facoltative):  cd ~/photo3d && uv sync --inexact --extra masks
(su GPU NVIDIA vengono usate da sole).

Comandi utili:
    systemctl status photo3d      journalctl -u photo3d -f
    systemctl restart photo3d     (dopo aver cambiato il token)

Da fuori casa: scripts/tunnel.sh (Cloudflare) oppure scripts/tailscale.sh (URL stabile).
DOC
mkdir -p "$ROOT/build"; rm -f "$ROOT/build/Photo3DServer-Linux.tar.gz"
tar -czf "$ROOT/build/Photo3DServer-Linux.tar.gz" -C "$(dirname "$STAGE")" "$(basename "$STAGE")"
echo "PRONTO: $ROOT/build/Photo3DServer-Linux.tar.gz"
