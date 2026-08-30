#!/bin/bash
# Costruisce photo3d-server_<versione>_<arch>.deb attorno all'eseguibile PyInstaller.
# ATTENZIONE: compila il binario dentro Debian 12 (python:3.12-slim-bookworm), non su
# distro piu' nuove: PyInstaller lega la glibc di build e il pacchetto non partirebbe.
# In locale:
#   docker run --rm --platform linux/amd64 -v "$PWD":/src -w /src python:3.12-slim-bookworm \
#     bash -c 'apt-get update -qq && apt-get install -y -qq binutils dpkg-dev && \
#              pip install -q pyinstaller ./mac && \
#              pyinstaller --noconfirm --distpath /tmp/dist packaging/photo3d-server.spec && \
#              bash packaging/build-deb.sh /tmp/dist/photo3d-server && cp *.deb build/'
set -euo pipefail
BIN="${1:?serve il percorso del binario}"
FINESTRA="${2:-}"
VERSIONE="${3:-1.0.0}"
ARCH="$(dpkg --print-architecture 2>/dev/null || echo amd64)"
STAGE="$(mktemp -d)/photo3d"
mkdir -p "$STAGE/DEBIAN" "$STAGE/usr/bin" "$STAGE/lib/systemd/system"
install -m 755 "$BIN" "$STAGE/usr/bin/photo3d-server"
if [ -n "$FINESTRA" ] && [ -f "$FINESTRA" ]; then
  install -m 755 "$FINESTRA" "$STAGE/usr/bin/photo3d-desktop"
  mkdir -p "$STAGE/usr/share/applications"
  cat > "$STAGE/usr/share/applications/photo3d.desktop" <<'DESK'
[Desktop Entry]
Type=Application
Name=Photo3D Server
Comment=Server di fotogrammetria Photo3D
Exec=/usr/bin/photo3d-desktop
Terminal=false
Categories=Graphics;Science;
DESK
fi
cat > "$STAGE/DEBIAN/control" <<CTRL
Package: photo3d-server
Version: $VERSIONE
Section: science
Priority: optional
Architecture: $ARCH
Maintainer: Photo3D
Description: Server di fotogrammetria Photo3D
 Riceve le foto dall'app Photo3D ed elabora i modelli 3D
 con Agisoft Metashape Pro oppure con WebODM/NodeODM.
CTRL
cat > "$STAGE/lib/systemd/system/photo3d.service" <<UNIT
[Unit]
Description=Photo3D server
After=network-online.target docker.service
Wants=network-online.target

[Service]
Type=simple
ExecStart=/usr/bin/photo3d-server --port 8765
Restart=on-failure
RestartSec=5
DynamicUser=yes
StateDirectory=photo3d

[Install]
WantedBy=multi-user.target
UNIT
cat > "$STAGE/DEBIAN/postinst" <<'POST'
#!/bin/sh
set -e
systemctl daemon-reload || true
echo "Photo3D installato."
echo "  Finestra:  cerca «Photo3D Server» tra le applicazioni (o photo3d-desktop)"
echo "  Servizio:  sudo systemctl enable --now photo3d"
echo "Motore gratuito: docker run -d -p 3000:3000 --name nodeodm --restart unless-stopped --gpus all opendronemap/nodeodm"
POST
chmod 755 "$STAGE/DEBIAN/postinst"
dpkg-deb --build --root-owner-group "$STAGE" "photo3d-server_${VERSIONE}_${ARCH}.deb"
echo "PRONTO: photo3d-server_${VERSIONE}_${ARCH}.deb"
