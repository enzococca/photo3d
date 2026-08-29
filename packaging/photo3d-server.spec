# PyInstaller: un solo eseguibile col server (senza SAM2/torch: resta un extra opzionale).
# Uso: pyinstaller packaging/photo3d-server.spec
from PyInstaller.utils.hooks import collect_all

pacchetti = ("fastapi", "starlette", "uvicorn", "zeroconf", "pydantic", "PIL", "anyio", "click", "h11")
datas, binaries, hiddenimports = [], [], ["photo3d_server", "uvicorn.logging", "uvicorn.protocols"]
for nome in pacchetti:
    d, b, h = collect_all(nome)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(["avvio.py"], pathex=["mac"], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports, noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="photo3d-server",
          console=True, upx=False, strip=False)
