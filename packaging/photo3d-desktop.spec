# PyInstaller: la finestra grafica (Windows e Linux). Come l'eseguibile del server,
# ma senza console e con Tkinter e il generatore di QR dentro.
from PyInstaller.utils.hooks import collect_all

pacchetti = ("fastapi", "starlette", "uvicorn", "zeroconf", "pydantic", "PIL", "anyio",
             "click", "h11", "qrcode")
datas, binaries, hiddenimports = [], [], ["photo3d_server", "photo3d_server.desktop",
                                          "uvicorn.logging", "uvicorn.protocols",
                                          "tkinter", "PIL.ImageTk"]
for nome in pacchetti:
    d, b, h = collect_all(nome)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(["avvio-finestra.py"], pathex=["mac"], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports, noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="Photo3D Server",
          console=False, upx=False, strip=False)
