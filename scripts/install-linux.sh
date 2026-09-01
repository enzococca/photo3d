#!/bin/bash
# Installa photo3d-server su Linux (Debian/Ubuntu, Fedora, Arch...) e lo avvia da solo
# all'accensione. Uso:  bash install-linux.sh  [--user <utente>]
set -euo pipefail
UTENTE="${SUDO_USER:-$USER}"
[ "${1:-}" = "--user" ] && UTENTE="$2"
CASA="$(getent passwd "$UTENTE" | cut -d: -f6)"
DEST="$CASA/photo3d"

echo "==> Copio il server in $DEST"
mkdir -p "$DEST"
rsync -a --exclude .venv --exclude __pycache__ "$(cd "$(dirname "$0")/../mac" && pwd)/" "$DEST/"
chown -R "$UTENTE" "$DEST" 2>/dev/null || true

if ! sudo -u "$UTENTE" test -x "$CASA/.local/bin/uv" && ! command -v uv >/dev/null; then
  echo "==> Installo uv (gestore Python)"
  sudo -u "$UTENTE" sh -c 'curl -LsSf https://astral.sh/uv/install.sh | sh'
fi
UV="$CASA/.local/bin/uv"; [ -x "$UV" ] || UV="$(command -v uv)"

echo "==> Preparo l'ambiente"
sudo -u "$UTENTE" sh -c "cd '$DEST' && '$UV' sync --inexact"

if [ ! -s "$CASA/.photo3d_token" ]; then
  echo "==> Genero il token di accesso"
  sudo -u "$UTENTE" sh -c "cat /proc/sys/kernel/random/uuid > '$CASA/.photo3d_token'; chmod 600 '$CASA/.photo3d_token'"
fi

echo "==> Servizio systemd (avvio automatico)"
cat > /tmp/photo3d.service <<UNIT
[Unit]
Description=Photo3D server
After=network-online.target docker.service
Wants=network-online.target

[Service]
Type=simple
User=$UTENTE
WorkingDirectory=$DEST
Environment=PATH=$CASA/.local/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=$UV run photo3d-server --port 8765
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
sudo install -m 644 /tmp/photo3d.service /etc/systemd/system/photo3d.service
sudo systemctl daemon-reload
sudo systemctl enable --now photo3d.service
sleep 3
echo
echo "==========================================="
sudo systemctl --no-pager --lines=0 status photo3d.service | head -3
echo " Token: $(cat "$CASA/.photo3d_token")"
echo " Indirizzo in LAN: http://$(hostname -I 2>/dev/null | awk '{print $1}'):8765"
echo " Motore gratuito:  docker run -d -p 3000:3000 --name nodeodm --restart unless-stopped \\"
echo "                     --gpus all opendronemap/nodeodm      (togli --gpus se non hai NVIDIA)"
echo " Motore open:      photo3d-server --installa-motore open (COLMAP + OpenMVS)"
echo " Metashape Pro:    installa in /opt/metashape-pro (o imposta PHOTO3D_METASHAPE)"
echo " Log:  journalctl -u photo3d -f"
echo "==========================================="
