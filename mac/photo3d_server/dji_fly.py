"""Il KMZ dentro DJI Fly: la cartella dei waypoint sul telecomando o sul telefono, le missioni
fittizie che fanno da contenitore, la copia col nome giusto.

DJI Fly non importa file: tiene ogni missione in `Android/data/dji.go.v5/files/waypoint/<uuid>/
<uuid>.kmz` (RC 2, RC Pro e telefoni Android; su iPhone in `DJI Fly/wayline_mission`, che dal
computer non si raggiunge). Si crea una missione qualsiasi in DJI Fly e si sostituisce il suo file
con quello della tratta, rinominato col nome della cartella. Qui si fa quel copia-incolla-rinomina:
la cartella si trova da sola quando il dispositivo è visibile come percorso (Linux via gvfs, una
scheda SD, un percorso incollato), su Windows passando dalla shell per i dispositivi MTP; dove non
c'è un percorso (Mac con l'RC 2) si preparano le cartelle pronte da trascinare.
"""
from __future__ import annotations

import datetime
import glob
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional
from xml.etree import ElementTree as ET

SOTTOCARTELLA = Path("Android") / "data" / "dji.go.v5" / "files" / "waypoint"
CARTELLA_IOS = "DJI Fly/wayline_mission"
PREFISSO_MTP = "mtp://"
_UUID = re.compile(r"^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$")


@dataclass(frozen=True)
class Missione:
    """Una missione salvata da DJI Fly: la cartella e il suo KMZ omonimo. `creata` è il
    createTime del template (secondi): DJI Fly non fa rinominare le missioni e le chiama con
    quell'ora, quindi `nome_dji` è il nome che si legge nella libreria."""
    cartella: str
    modificato: float
    punti: Optional[int] = None
    autore: Optional[str] = None
    dimensione: int = 0
    creata: Optional[float] = None

    @property
    def nome_dji(self) -> Optional[str]:
        if self.creata is None:
            return None
        return datetime.datetime.fromtimestamp(self.creata).strftime("%d/%m/%Y %H:%M:%S")

    def json(self) -> dict:
        d = asdict(self)
        d["nomeDji"] = self.nome_dji
        return d


class ErroreDjiFly(ValueError):
    pass


# ------------------------------------------------------------------ dove sta la cartella

def _modelli_percorso() -> list[str]:
    s = str(SOTTOCARTELLA)
    if sys.platform.startswith("linux"):
        return [f"/run/user/*/gvfs/mtp:host=*/*/{s}", f"/run/media/*/*/{s}", f"/media/*/*/{s}", f"/media/*/{s}"]
    if sys.platform == "darwin":
        return [f"/Volumes/*/{s}"]
    if sys.platform.startswith("win"):
        return [f"{lettera}:/{s}" for lettera in "DEFGHIJKLMNOPQRSTUVWXYZ"]
    return []


COPIE_IDROID = ["~/Library/Containers/com.leonboettger.idroid/Data/tmp/waypoint"]


def candidati() -> list[Path]:
    """Le cartelle dei waypoint raggiungibili come percorso, senza che l'utente le cerchi. Sul
    Mac anche la copia temporanea di iDroid, buona solo per leggere i nomi delle missioni."""
    trovate: list[Path] = []
    for modello in _modelli_percorso():
        for p in sorted(glob.glob(modello)):
            if Path(p).is_dir():
                trovate.append(Path(p))
    for p in COPIE_IDROID:
        cartella = Path(os.path.expanduser(p))
        if cartella.is_dir() and cartella not in trovate:
            trovate.append(cartella)
    return trovate


def normalizza(percorso: str) -> Path:
    """Accetta la radice del dispositivo, `Android`, `.../files` o la cartella waypoint stessa."""
    base = Path(os.path.expanduser(percorso.strip()))
    if not base.is_dir():
        raise ErroreDjiFly(f"la cartella non esiste: {base}")
    if base.name == "waypoint":
        return base
    parti = SOTTOCARTELLA.parts
    for k in range(len(parti)):
        candidata = base.joinpath(*parti[k:])
        if candidata.is_dir():
            return candidata
    raise ErroreDjiFly(f"sotto {base} non c'è la cartella dei waypoint di DJI Fly ({SOTTOCARTELLA})")


# ------------------------------------------------------------------ le missioni dentro

def punti_del_kmz(dati: bytes) -> tuple[Optional[int], Optional[str]]:
    """Quanti waypoint ha il KMZ, e chi lo ha scritto (wpml:author): «Photo3D» se è già nostro."""
    punti, autore, _ = info_kmz(dati)
    return punti, autore


def info_kmz(dati: bytes) -> tuple[Optional[int], Optional[str], Optional[float]]:
    """Waypoint, autore e ora di creazione (secondi, dal createTime in millisecondi) del KMZ."""
    try:
        with zipfile.ZipFile(io.BytesIO(dati)) as z:
            nomi = z.namelist()
            linee = next((n for n in nomi if n.endswith("waylines.wpml")), None)
            modello = next((n for n in nomi if n.endswith("template.kml")), None)
            punti = None
            if linee:
                radice = ET.fromstring(z.read(linee))
                punti = sum(1 for e in radice.iter() if e.tag.endswith("}Placemark") or e.tag == "Placemark")
            autore, creata = None, None
            if modello:
                radice = ET.fromstring(z.read(modello))
                el = next((e for e in radice.iter() if e.tag.endswith("}author")), None)
                autore = (el.text or "").strip() if el is not None else None
                el = next((e for e in radice.iter() if e.tag.endswith("}createTime")), None)
                try:
                    creata = int((el.text or "").strip()) / 1000.0 if el is not None else None
                except ValueError:
                    creata = None
            return punti, autore, creata
    except (zipfile.BadZipFile, ET.ParseError, KeyError, OSError):
        return None, None, None


def con_create_time(dati: bytes, creata: float) -> bytes:
    """Lo stesso KMZ con `createTime` e `updateTime` (millisecondi) messi all'ora `creata`
    (secondi): scrivendolo al posto di una missione fittizia, DJI Fly continua a chiamarla con
    l'ora in cui era stata creata, e il nome resta quello che si è abbinato alla tratta."""
    ms = str(int(round(creata * 1000)))
    try:
        with zipfile.ZipFile(io.BytesIO(dati)) as z:
            voci = [(i, z.read(i.filename)) for i in z.infolist()]
    except zipfile.BadZipFile:
        return dati
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for info, contenuto in voci:
            if info.filename.endswith((".kml", ".wpml")):
                testo = contenuto.decode("utf-8", "replace")
                testo = re.sub(r"(<wpml:createTime>)\d+(</wpml:createTime>)", rf"\g<1>{ms}\g<2>", testo)
                testo = re.sub(r"(<wpml:updateTime>)\d+(</wpml:updateTime>)", rf"\g<1>{ms}\g<2>", testo)
                contenuto = testo.encode("utf-8")
            z.writestr(info.filename, contenuto)
    return buffer.getvalue()


def missioni(cartella: Path) -> list[Missione]:
    """Le missioni salvate in una cartella waypoint, dalla più recente."""
    trovate: list[Missione] = []
    for sotto in cartella.iterdir():
        if not sotto.is_dir():
            continue
        kmz = sotto / f"{sotto.name}.kmz"
        if not kmz.is_file():
            continue
        st = kmz.stat()
        punti, autore, creata = info_kmz(kmz.read_bytes())
        trovate.append(Missione(sotto.name, st.st_mtime, punti, autore, st.st_size, creata))
    # nell'ordine in cui sono state create: così la prima fittizia prende la prima tratta
    trovate.sort(key=lambda m: (m.creata if m.creata is not None else m.modificato))
    return trovate


# ------------------------------------------------------------------ la copia

def _controlla(tratte: list[tuple[str, bytes]], contenitori: list[str]) -> None:
    if not tratte:
        raise ErroreDjiFly("nessuna tratta da copiare: il piano non ha blocchi accesi")
    if len(contenitori) < len(tratte):
        raise ErroreDjiFly(f"servono {len(tratte)} contenitori, ne hai scelti {len(contenitori)}: "
                           "crea in DJI Fly una missione fittizia per ogni tratta")
    if len(set(contenitori)) != len(contenitori):
        raise ErroreDjiFly("lo stesso contenitore è scelto per due tratte")
    for c in contenitori:
        if not c or "/" in c or "\\" in c or c in (".", ".."):
            raise ErroreDjiFly(f"nome di contenitore non valido: {c!r}")


COPIE_LOCALI = ("/Library/Containers/com.leonboettger.idroid/", "/Library/Containers/", "/Library/Caches/")
SOLO_VOLUMI = sys.platform == "darwin"   # sul Mac un dispositivo o una scheda stanno solo sotto /Volumes


def e_copia_locale(cartella: Path) -> bool:
    """Le app MTP del Mac (iDroid e simili) tengono una copia temporanea delle cartelle del
    dispositivo dentro il loro contenitore, e l'utente può scaricarsi la cartella waypoint sul
    disco: scriverci non tocca il telecomando. Sul Mac un dispositivo o una scheda stanno solo
    sotto /Volumes: tutto il resto è una copia locale."""
    testo = str(cartella)
    if any(pezzo in testo for pezzo in COPIE_LOCALI) and "/tmp/" in testo:
        return True
    return SOLO_VOLUMI and not testo.startswith("/Volumes/")


ANTEPRIME = "map_preview"


def copia(cartella: Path, tratte: list[tuple[str, bytes]], contenitori: list[str],
          anteprime: Optional[list[Optional[bytes]]] = None, create: Optional[list[Optional[float]]] = None) -> list[dict]:
    """Scrive `contenitore/contenitore.kmz` per ogni tratta, nell'ordine, e se ci sono le
    anteprime anche `map_preview/contenitore/contenitore.jpg`, l'immagine che la libreria di DJI
    Fly mostra per la missione. I contenitori devono già esserci: sono le missioni fittizie
    salvate da DJI Fly."""
    _controlla(tratte, contenitori)
    if e_copia_locale(cartella):
        raise ErroreDjiFly(f"{cartella} è una copia sul Mac (iDroid o una cartella scaricata), non il telecomando: "
                           "scrivere qui non cambia nulla sul dispositivo e i file scaricati si mischiano. Usa "
                           "«Scarica le cartelle pronte» e trascina le cartelle nel dispositivo con iDroid o OpenMTP.")
    esiti = []
    for (nome, dati), contenitore in zip(tratte, contenitori):
        dest = cartella / contenitore
        if not dest.is_dir():
            raise ErroreDjiFly(f"in {cartella} non c'è la missione {contenitore}")
        file = dest / f"{contenitore}.kmz"
        # il nome che DJI Fly mostra è l'ora di creazione della fittizia: la si conserva nel KMZ nuovo
        creata = create[len(esiti)] if create and len(esiti) < len(create) else None
        if creata is None and file.is_file():
            try:
                creata = info_kmz(file.read_bytes())[2]
            except OSError:
                creata = None
        if creata:
            dati = con_create_time(dati, creata)
        # si scrive sopra al file di DJI Fly: sui dispositivi MTP montati (gvfs) il rinomina non
        # sempre riesce, quindi niente file temporaneo
        file.write_bytes(dati)
        # si rilegge dal dispositivo: sui percorsi MTP montati la scrittura può riuscire a metà
        try:
            scritti = file.stat().st_size
        except OSError:
            scritti = -1
        esito = {"tratta": nome, "contenitore": contenitore, "file": str(file), "byte": len(dati),
                 "letti": scritti, "verificato": scritti == len(dati)}
        anteprima = anteprime[len(esiti)] if anteprime and len(esiti) < len(anteprime) else None
        if anteprima:
            cartella_anteprima = cartella / ANTEPRIME / contenitore
            cartella_anteprima.mkdir(parents=True, exist_ok=True)
            (cartella_anteprima / f"{contenitore}.jpg").write_bytes(anteprima)
            esito["anteprima"] = str(cartella_anteprima / f"{contenitore}.jpg")
        esiti.append(esito)
    return esiti


def zip_contenitori(tratte: list[tuple[str, bytes]], contenitori: list[str],
                    anteprime: Optional[list[Optional[bytes]]] = None, create: Optional[list[Optional[float]]] = None) -> bytes:
    """Le cartelle pronte, `<contenitore>/<contenitore>.kmz` e `map_preview/<contenitore>/
    <contenitore>.jpg`, da trascinare nella cartella waypoint con iDroid, OpenMTP o Android File
    Transfer quando il dispositivo non si vede come percorso."""
    _controlla(tratte, contenitori)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for k, ((nome, dati), contenitore) in enumerate(zip(tratte, contenitori)):
            creata = create[k] if create and k < len(create) else None
            z.writestr(f"{contenitore}/{contenitore}.kmz", con_create_time(dati, creata) if creata else dati)
            if anteprime and k < len(anteprime) and anteprime[k]:
                z.writestr(f"{ANTEPRIME}/{contenitore}/{contenitore}.jpg", anteprime[k])
        z.writestr("LEGGIMI.txt", "Trascina le cartelle delle missioni in Android/data/dji.go.v5/files/waypoint del "
                   "telecomando o del telefono, sostituendo quelle con lo stesso nome (le missioni fittizie "
                   "salvate in DJI Fly); le cartelle dentro map_preview vanno in waypoint/map_preview, sempre "
                   "sostituendo: sono le anteprime che la libreria di DJI Fly mostra, col numero e il nome della "
                   "tratta.\nDrag the mission folders into Android/data/dji.go.v5/files/waypoint on the controller "
                   "or phone, replacing the ones with the same name (the placeholder missions saved in DJI Fly); "
                   "the folders inside map_preview go into waypoint/map_preview, again replacing: they are the "
                   "previews DJI Fly's library shows, with the leg number and name.\n")
    return buffer.getvalue()


# ------------------------------------------------------------------ Windows: i dispositivi MTP dalla shell

_PS_TROVA = r'''
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject Shell.Application
$out = New-Object System.Collections.ArrayList
foreach ($dev in $shell.NameSpace(17).Items()) {
  if (-not $dev.IsFolder) { continue }
  $f = $null; try { $f = $dev.GetFolder } catch { continue }
  if ($null -eq $f) { continue }
  foreach ($store in $f.Items()) {
    if (-not $store.IsFolder) { continue }
    $wp = $null
    try {
      $cur = $store
      foreach ($nome in @('Android', 'data', 'dji.go.v5', 'files', 'waypoint')) {
        $cur = $cur.GetFolder.ParseName($nome)
        if ($null -eq $cur) { break }
      }
      $wp = $cur
    } catch { $wp = $null }
    if ($null -eq $wp) { continue }
    $missioni = New-Object System.Collections.ArrayList
    foreach ($m in $wp.GetFolder.Items()) {
      if (-not $m.IsFolder) { continue }
      $k = $m.GetFolder.ParseName($m.Name + '.kmz')
      if ($null -ne $k) { [void]$missioni.Add(@{ cartella = $m.Name; modificato = $k.ModifyDate.ToString('o'); dimensione = $k.Size }) }
    }
    [void]$out.Add(@{ dispositivo = $dev.Name; memoria = $store.Name; missioni = $missioni })
  }
}
ConvertTo-Json -InputObject $out -Depth 6 -Compress
'''

_PS_COPIA = r'''
$ErrorActionPreference = 'Stop'
$a = $env:P3D_ARGS | ConvertFrom-Json
$shell = New-Object -ComObject Shell.Application
$wp = $null
foreach ($dev in $shell.NameSpace(17).Items()) {
  if (-not $dev.IsFolder -or $dev.Name -ne $a.dispositivo) { continue }
  foreach ($store in $dev.GetFolder.Items()) {
    if (-not $store.IsFolder -or $store.Name -ne $a.memoria) { continue }
    $cur = $store
    foreach ($nome in @('Android', 'data', 'dji.go.v5', 'files', 'waypoint')) { $cur = $cur.GetFolder.ParseName($nome); if ($null -eq $cur) { break } }
    $wp = $cur
  }
}
if ($null -eq $wp) { throw "dispositivo $($a.dispositivo) / $($a.memoria) non trovato, o senza la cartella waypoint" }
$src = $shell.NameSpace($a.cartellaTemp)
foreach ($c in $a.coppie) {
  $dest = $wp.GetFolder.ParseName($c.contenitore)
  if ($null -eq $dest) { throw "nel dispositivo non c'e' la missione $($c.contenitore)" }
  $item = $src.ParseName($c.file)
  # 16 = rispondi si' a tutto: il file con lo stesso nome viene sostituito senza domande
  $dest.GetFolder.CopyHere($item, 16)
  $t = 0
  do { Start-Sleep -Milliseconds 500; $t += 1; $ok = $dest.GetFolder.ParseName($c.file) } while ($null -eq $ok -and $t -lt 120)
  if ($null -eq $ok) { throw "la copia di $($c.file) non e' riuscita" }
}
'ok'
'''


def _powershell(script: str, ambiente: Optional[dict] = None) -> str:
    env = dict(os.environ)
    if ambiente:
        env.update(ambiente)
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, text=True, env=env, timeout=180)
    if r.returncode != 0:
        raise ErroreDjiFly((r.stderr or r.stdout).strip() or "PowerShell non ha risposto")
    return r.stdout


def dispositivi_mtp() -> list[dict]:
    """Su Windows: telecomandi e telefoni collegati via USB che hanno la cartella dei waypoint.
    Ogni voce ha `percorso` nella forma `mtp://<dispositivo>/<memoria>`, da passare a copia_mtp."""
    if not sys.platform.startswith("win"):
        return []
    try:
        testo = _powershell(_PS_TROVA).strip()
    except (OSError, subprocess.SubprocessError, ErroreDjiFly):
        return []
    if not testo:
        return []
    dati = json.loads(testo)
    if isinstance(dati, dict):
        dati = [dati]
    voci = []
    for d in dati:
        missioni_ = d.get("missioni") or []
        if isinstance(missioni_, dict):
            missioni_ = [missioni_]
        voci.append({"percorso": f"{PREFISSO_MTP}{d['dispositivo']}/{d['memoria']}",
                     "dispositivo": d["dispositivo"], "memoria": d["memoria"],
                     "missioni": [{"cartella": m["cartella"], "modificato": m.get("modificato"),
                                   "dimensione": m.get("dimensione", 0), "punti": None, "autore": None}
                                  for m in missioni_]})
    return voci


def copia_mtp(percorso: str, tratte: list[tuple[str, bytes]], contenitori: list[str]) -> list[dict]:
    """Copia sulle cartelle del dispositivo MTP di Windows (`mtp://<dispositivo>/<memoria>`)."""
    _controlla(tratte, contenitori)
    resto = percorso[len(PREFISSO_MTP):]
    if "/" not in resto:
        raise ErroreDjiFly(f"percorso MTP non valido: {percorso}")
    dispositivo, memoria = resto.split("/", 1)
    with tempfile.TemporaryDirectory(prefix="photo3d-djifly-") as tmp:
        coppie = []
        for (nome, dati), contenitore in zip(tratte, contenitori):
            file = f"{contenitore}.kmz"
            Path(tmp, file).write_bytes(dati)
            coppie.append({"contenitore": contenitore, "file": file, "tratta": nome, "byte": len(dati)})
        argomenti = json.dumps({"dispositivo": dispositivo, "memoria": memoria, "cartellaTemp": tmp, "coppie": coppie})
        _powershell(_PS_COPIA, {"P3D_ARGS": argomenti})
    return [{"tratta": c["tratta"], "contenitore": c["contenitore"],
             "file": f"{percorso}/{SOTTOCARTELLA.as_posix()}/{c['contenitore']}/{c['file']}", "byte": c["byte"]} for c in coppie]


def e_mtp(percorso: str) -> bool:
    return percorso.startswith(PREFISSO_MTP)
