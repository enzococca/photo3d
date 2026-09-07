# PyInstaller: un solo eseguibile col server (senza SAM2/torch: resta un extra opzionale).
# Uso: pyinstaller packaging/photo3d-server.spec
from PyInstaller.utils.hooks import collect_all, collect_data_files

pacchetti = ("fastapi", "starlette", "uvicorn", "zeroconf", "pydantic", "PIL", "anyio", "click", "h11", "openpyxl")
datas, binaries, hiddenimports = [], [], ["photo3d_server", "uvicorn.logging", "uvicorn.protocols"]
for nome in pacchetti:
    d, b, h = collect_all(nome)
    datas += d
    binaries += b
    hiddenimports += h

# la pagina del pianificatore di volo (HTML, JS, Leaflet) sta nel pacchetto, non nei .py
datas += collect_data_files("photo3d_server", subdir="web")

a = Analysis(["avvio.py"], pathex=["mac"], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports, noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="photo3d-server",
          console=True, upx=False, strip=False)
