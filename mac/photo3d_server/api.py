from __future__ import annotations

import json
import io
import re
import threading
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Protocol

from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import VERSION
from . import config as config_mod
from .config import ENGINE_NAMES, PRESET_NAMES, Settings, destinations
from . import target
from .engines import install as engine_install
from .engines import ppg as engine_ppg
from .engines import sam2
from .engines import registry as engine_registry
import shutil
import subprocess
import tempfile
from . import consiglio, dem_locale, dji_fly, formati_volo, mappa_tratta, piano_volo, progetta, scheda_volo, terreno
from .storage import MASK_NAME_RE, PHOTO_NAME_RE, InvalidPhotoName, SessionNotFound, SessionStorage

PROGRESS_INSTALL_RE = re.compile(r"PROGRESS install ([0-9.]+)")
# la pagina del pianificatore di volo e i suoi file (Leaflet compreso): dentro il pacchetto,
# così funziona anche senza rete e dentro gli eseguibili
WEB = Path(__file__).parent / "web"


class QueueProtocol(Protocol):
    def enqueue(self, session_id: str) -> None: ...


class NormalizedPointBody(BaseModel):
    x: float
    y: float


class ScaleBarBody(BaseModel):
    a: NormalizedPointBody
    b: NormalizedPointBody
    photo: str
    lengthMM: float


class CreateSessionBody(BaseModel):
    id: str
    name: str
    createdAt: str
    preset: str = "medium"
    device: str = ""
    useMasks: bool = True
    objectPoint: Optional[NormalizedPointBody] = None
    objectPhoto: Optional[str] = None
    scaleBar: Optional[ScaleBarBody] = None
    targetDistanceMM: Optional[float] = None
    autoRuler: bool = False
    rulerLengthMM: Optional[float] = None
    destination: Optional[str] = None
    subfolder: str = ""
    engine: str = "metashape"


class MergeBody(BaseModel):
    sessions: list[str] = Field(min_length=2, max_length=4)
    method: str = "masked"
    name: str = "Sessione unita"
    preset: str = "medium"


class GCPPointBody(BaseModel):
    photo: str
    x: float
    y: float
    east: float
    north: float
    alt: float
    name: Optional[str] = None      # il nome del punto: la pagina /gcp lo ritrova riaprendo la sessione


class GCPPointsBody(BaseModel):
    crs: str = "EPSG:4326"
    points: list[GCPPointBody] = []


class FinishBody(BaseModel):
    expectedPhotoCount: int
    scaleBar: Optional[ScaleBarBody] = None
    targetDistanceMM: Optional[float] = None
    autoRuler: Optional[bool] = None
    rulerLengthMM: Optional[float] = None
    engine: Optional[str] = None


class InstallBody(BaseModel):
    soloScarica: bool = False


# i registri di volo dell'app Android: volo-AAAAMMGG-HHMMSS.csv, e nient'altro
REGISTRO_NAME_RE = re.compile(r"^volo-\d{8}-\d{6}\.csv$")


def create_app(storage: SessionStorage, queue: QueueProtocol, settings: Settings) -> FastAPI:
    app = FastAPI(title="photo3d-server", version=VERSION)

    # le installazioni che il server fa da sé: il motore open e il riconoscimento oggetto (SAM2),
    # ognuna col suo stato, sotto lo stesso lucchetto
    stati_installazione: dict = {nome: {"stato": "fermo", "messaggio": "", "percentuale": 0.0, "righe": []}
                                 for nome in ("open", "sam2", "ppg")}
    stato_motore: dict = stati_installazione["open"]
    lucchetto_motore = threading.Lock()

    def _registratore(nome: str):
        def registra(riga: str) -> None:
            with lucchetto_motore:
                s = stati_installazione[nome]
                s["righe"].append(riga)
                del s["righe"][:-300]
                m = PROGRESS_INSTALL_RE.search(riga)
                if m:
                    s["percentuale"] = float(m.group(1))
                else:
                    s["messaggio"] = riga
        return registra

    _registra = _registratore("open")

    def _avvia_installazione(nome: str, lavoro) -> dict:
        s = stati_installazione[nome]
        with lucchetto_motore:
            # una alla volta: due insieme si contenderebbero uv e il Python da scaricare
            if any(x["stato"] == "in corso" for x in stati_installazione.values()):
                raise HTTPException(status_code=409, detail="Un'altra installazione è in corso: aspetta che finisca")
            s.update(stato="in corso", messaggio="", percentuale=0.0, righe=[])

        def corpo() -> None:
            try:
                lavoro(_registratore(nome))
                with lucchetto_motore:
                    s.update(stato="fatto", percentuale=100.0)
            except Exception as exc:  # noqa: BLE001 - la ragione deve arrivare all'utente
                with lucchetto_motore:
                    s.update(stato="fallito", messaggio=str(exc))

        threading.Thread(target=corpo, name="photo3d-install-" + nome, daemon=True).start()
        with lucchetto_motore:
            return dict(s, righe=list(s["righe"]))

    def _motore_installato(nome: str) -> None:
        # le app riconoscono questo 409 dalle parole «non installato»: vanno tenute
        if nome == "open" and not engine_registry.available("open"):
            raise HTTPException(status_code=409, detail="Motore open non installato sul server")
        if nome == "ppg" and not engine_ppg.available():
            raise HTTPException(status_code=409, detail="Motore ppg non installato sul server")

    def _maschere_disponibili() -> bool:
        return settings.masks_available or sam2.available()

    # Il registro delle richieste: una riga per chiamata dentro la cartella delle foto. Serve dopo,
    # sul campo, quando «l'invio resta a zero» e non si sa se la richiesta sia mai arrivata al Mac.
    REGISTRO_MASSIMO = 2_000_000

    def _registra_richiesta(riga: str) -> None:
        try:
            f = Path(settings.root) / "photo3d-richieste.log"
            f.parent.mkdir(parents=True, exist_ok=True)
            if f.exists() and f.stat().st_size > REGISTRO_MASSIMO:
                f.replace(f.with_suffix(".log.1"))
            with f.open("a", encoding="utf-8") as fuori:
                fuori.write(riga + "\n")
        except OSError:
            pass          # il registro non deve mai far fallire una richiesta

    @app.middleware("http")
    async def _registro_richieste(request, call_next):
        if not request.url.path.startswith("/api"):
            return await call_next(request)
        import time as _t
        inizio = _t.monotonic()
        quando = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        chi = request.client.host if request.client else "?"
        try:
            risposta = await call_next(request)
        except Exception as e:  # noqa: BLE001 - si registra e si rilancia
            _registra_richiesta(f"{quando} {chi} {request.method} {request.url.path} ERRORE {type(e).__name__}: {e}")
            raise
        durata = _t.monotonic() - inizio
        lunghezza = risposta.headers.get("content-length", "-")
        _registra_richiesta(f"{quando} {chi} {request.method} {request.url.path} {risposta.status_code} "
                  f"{lunghezza} byte {durata:.2f} s")
        return risposta

    @app.middleware("http")
    async def _controllo_token(request, call_next):
        # col token configurato il server è pensato per stare su Internet: nessuna
        # chiamata /api passa senza. Senza token (solo LAN) tutto resta com'era.
        if settings.token and request.url.path.startswith("/api"):
            atteso = f"Bearer {settings.token}"
            dato = (request.headers.get("authorization") or request.headers.get("x-photo3d-token")
                    or request.query_params.get("token", ""))
            if dato != atteso and dato != settings.token:
                from fastapi.responses import JSONResponse

                return JSONResponse(status_code=401, content={"detail": "Token mancante o errato"})
        return await call_next(request)

    def _status_or_404(session_id: str) -> dict:
        try:
            return storage.status(session_id)
        except SessionNotFound:
            raise HTTPException(status_code=404, detail="Sessione sconosciuta")

    _odm_cache = {"quando": 0.0, "esito": False}

    def _odm_raggiungibile() -> bool:
        """Il nodo ODM risponde su /info? Sonda breve, ricordata 30 s: la salute
        viene chiesta spesso e un nodo spento non deve costare 2 s a chiamata."""
        import time as _time
        import urllib.request as _url

        adesso = _time.monotonic()
        if adesso - _odm_cache["quando"] < 30:
            return _odm_cache["esito"]
        esito = False
        try:
            with _url.urlopen(settings.odm_node.rstrip("/") + "/info", timeout=0.6) as r:
                esito = r.status == 200
        except OSError:
            esito = False
        _odm_cache.update(quando=adesso, esito=esito)
        return esito

    @app.get("/api/health")
    def health() -> dict:
        return {
            "name": settings.service_name,
            "version": VERSION,
            "root": str(storage.root),
            "metashapeAvailable": settings.metashape_available,
            "odmAvailable": _odm_raggiungibile(),
            "masksAvailable": _maschere_disponibili(),
            "sam2DownloadMB": sam2.PESO_MB[engine_install.chiave_piattaforma()],
            "freeBytes": storage.free_bytes(),
            "openAvailable": engine_registry.available("open"),
            "openDownloadMB": engine_install.PESO_MB[engine_install.chiave_piattaforma()],
            "ppgAvailable": engine_ppg.available(),
            "ppgDownloadMB": engine_ppg.PESO_MB[engine_install.chiave_piattaforma()],
            "ppgInstallable": engine_ppg.installabile()[0],
        }

    @app.get("/api/destinations")
    def list_destinations() -> list:
        return destinations(storage.root)

    @app.get("/api/sessions")
    def list_sessions() -> list:
        return storage.list()

    @app.post("/api/sessions", status_code=201)
    def create_session(body: CreateSessionBody, response: Response) -> dict:
        if body.preset not in PRESET_NAMES:
            raise HTTPException(status_code=422, detail=f"Preset sconosciuto: {body.preset}")
        if body.engine not in ENGINE_NAMES:
            raise HTTPException(status_code=422, detail=f"Motore sconosciuto: {body.engine}")
        _motore_installato(body.engine)
        if body.destination is not None:
            target = Path(body.destination).expanduser()
            if not config_mod._is_writable(target):
                raise HTTPException(status_code=400, detail=f"Cartella non scrivibile: {body.destination}")
            free = __import__("shutil").disk_usage(config_mod._existing_ancestor(target)).free
        else:
            free = storage.free_bytes()
        if free < settings.min_free_bytes:
            raise HTTPException(status_code=507, detail="Spazio su disco insufficiente")
        data, created = storage.create(
            body.id, body.name, body.createdAt, body.preset, body.device,
            use_masks=body.useMasks,
            object_point=(body.objectPoint.model_dump() if body.objectPoint else None),
            object_photo=body.objectPhoto,
            scale_bar=(body.scaleBar.model_dump() if body.scaleBar else None),
            target_distance_mm=body.targetDistanceMM,
            auto_ruler=body.autoRuler,
            ruler_length_mm=body.rulerLengthMM,
            destination=body.destination,
            subfolder=body.subfolder, engine=body.engine,
        )
        if not created:
            response.status_code = 200
        return data

    @app.post("/api/merge", status_code=201)
    def merge_sessions(body: MergeBody) -> dict:
        if body.method not in ("masked", "chunks"):
            raise HTTPException(status_code=422, detail="Metodo di fusione sconosciuto")
        if body.preset not in PRESET_NAMES:
            raise HTTPException(status_code=422, detail=f"Preset sconosciuto: {body.preset}")
        try:
            data = storage.create_merged(body.sessions, body.name, body.method, body.preset)
        except SessionNotFound:
            raise HTTPException(status_code=404, detail="Sessione sorgente sconosciuta")
        data = storage.update(data["id"], status="queued")
        queue.enqueue(data["id"])
        return data

    @app.get("/api/sessions/{session_id}")
    def get_session(session_id: str) -> dict:
        return _status_or_404(session_id)

    @app.get("/api/sessions/{session_id}/log")
    def session_log(session_id: str, da: int = 0, max_bytes: int = 200_000) -> dict:
        """Coda di metashape/log.txt a partire da un byte: il polling manda solo il nuovo.
        Restituisce righe intere, così una riga a metà non arriva spezzata al client."""
        st = _status_or_404(session_id)
        motore = st.get("engine") or "metashape"
        path = storage.metashape_dir(session_id) / "log.txt"
        if not path.is_file():
            return {"engine": motore, "fase": st.get("stage"), "righe": [], "prossimo": 0}
        size = path.stat().st_size
        inizio = max(0, min(da, size))
        with open(path, "rb") as fh:
            fh.seek(inizio)
            blocco = fh.read(max_bytes)
        prossimo = inizio + len(blocco)
        # Tronchiamo a righe intere: se il blocco non termina con newline, lo deferiscilo
        if not blocco.endswith(b"\n"):
            taglio = blocco.rfind(b"\n")
            if taglio >= 0:
                # C'è una newline all'interno, tronchiamo a quella
                blocco = blocco[: taglio + 1]
                prossimo = inizio + taglio + 1
            else:
                # Nessuna newline nel blocco, leggi oltre per trovarne una
                with open(path, "rb") as fh:
                    fh.seek(prossimo)
                    extra = fh.read()
                    taglio_extra = extra.find(b"\n")
                    if taglio_extra >= 0:
                        blocco = blocco + extra[: taglio_extra + 1]
                        prossimo = inizio + len(blocco)
                    else:
                        # Nessuna newline nemmeno nel resto del file, deferiscilo
                        blocco = b""
                        prossimo = inizio
        return {
            "engine": motore,
            "fase": st.get("stage"),
            "righe": blocco.decode("utf-8", "replace").splitlines(),
            "prossimo": prossimo,
        }

    @app.put("/api/sessions/{session_id}/photos/{filename}")
    async def upload_photo(session_id: str, filename: str, request: Request) -> dict:
        if not PHOTO_NAME_RE.match(filename):
            raise HTTPException(status_code=400, detail="Nome file non valido (atteso .jpg)")
        _status_or_404(session_id)
        body = await request.body()
        try:
            size = storage.save_photo(session_id, filename, [body])
        except InvalidPhotoName:
            raise HTTPException(status_code=400, detail="Nome file non valido")
        return {"filename": filename, "byteCount": size}

    @app.put("/api/sessions/{session_id}/registri/{nome}")
    async def carica_registro_di_volo(session_id: str, nome: str, request: Request) -> dict:
        """La scatola nera del volo (un CSV che l'app Android scrive a ogni missione) arriva insieme
        alle foto e resta nella cartella della sessione, in `registri/`: quando sul campo qualcosa non
        torna — un contatore fermo, una quota che non si vede — è lì che si va a guardare."""
        if not REGISTRO_NAME_RE.match(nome):
            raise HTTPException(status_code=400, detail="Nome del registro non valido")
        st = _status_or_404(session_id)
        dati = await request.body()
        if len(dati) > 8 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Registro troppo grande")
        cartella = Path(st["directory"]) / "registri"
        cartella.mkdir(exist_ok=True)
        (cartella / nome).write_bytes(dati)
        return {"nome": nome, "byte": len(dati)}

    @app.get("/api/sessions/{session_id}/registri")
    def elenco_registri_di_volo(session_id: str) -> list:
        st = _status_or_404(session_id)
        cartella = Path(st["directory"]) / "registri"
        return [{"nome": f.name, "byte": f.stat().st_size} for f in sorted(cartella.glob("volo-*.csv"))] if cartella.is_dir() else []

    @app.get("/api/sessions/{session_id}/masks/{filename}")
    def mask_preview(session_id: str, filename: str) -> Response:
        """Anteprima della maschera (ridotta): l'app la sovrappone alla foto per far vedere cosa tiene."""
        if not MASK_NAME_RE.match(filename):
            raise HTTPException(status_code=400, detail="Nome file non valido")
        _status_or_404(session_id)
        path = storage.masks_dir(session_id) / filename
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Maschera non disponibile")
        from PIL import Image

        img = Image.open(path)
        img.thumbnail((512, 512), Image.NEAREST)
        buffer = io.BytesIO()
        img.save(buffer, "PNG", optimize=True)
        return Response(content=buffer.getvalue(), media_type="image/png",
                        headers={"Cache-Control": "no-store"})

    @app.get("/api/sessions/{session_id}/raster/{filename}")
    def raster_file(session_id: str, filename: str):
        """Il modello del terreno e l'ortofoto del rilievo, da aprire in QGIS.

        Li scrivono sia Metashape sia ODM, con lo stesso nome, quando le foto hanno le coordinate:
        su un oggetto ripreso da vicino non esistono, e la risposta è un 404 con la spiegazione."""
        tipi = {"dem.tif": "image/tiff", "orthophoto.tif": "image/tiff"}
        if filename not in tipi:
            raise HTTPException(status_code=400, detail="File non consentito")
        _status_or_404(session_id)
        path = storage.metashape_dir(session_id) / filename
        if not path.is_file():
            raise HTTPException(status_code=404,
                                detail="Non c'è: si crea solo se le foto hanno le coordinate (voli col drone)")
        return FileResponse(path, media_type=tipi[filename],
                            filename=f"{piano_volo.slug(session_id)}-{filename}")

    @app.get("/api/sessions/{session_id}/model/{filename}")
    def model_file(session_id: str, filename: str) -> Response:
        """I tre file del modello, singolarmente: l'app li scarica e li apre nel visore 3D."""
        types = {"model.obj": "text/plain", "model.mtl": "text/plain", "model.jpg": "image/jpeg"}
        if filename not in types:
            raise HTTPException(status_code=400, detail="File non consentito")
        _status_or_404(session_id)
        path = storage.metashape_dir(session_id) / filename
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Modello non ancora disponibile")
        return Response(content=path.read_bytes(), media_type=types[filename])

    @app.get("/api/sessions/{session_id}/pointcloud.ply")
    def point_cloud_file(session_id: str) -> Response:
        """La nuvola di punti colorata, per il visore. Ogni motore la chiama a modo suo:
        nuvola.ply (open), pointcloud.ply (Metashape), o il percorso in outputs.pointCloud
        (ODM) — che si serve solo se sta DENTRO la cartella della sessione."""
        st = _status_or_404(session_id)
        candidati = [storage.metashape_dir(session_id) / n for n in ("nuvola.ply", "pointcloud.ply")]
        dichiarato = (st.get("outputs") or {}).get("pointCloud")
        if dichiarato:
            percorso = Path(dichiarato)
            try:
                percorso.resolve().relative_to(Path(st["directory"]).resolve())
                candidati.append(percorso)
            except ValueError:
                pass  # fuori dalla sessione: non si serve
        for c in candidati:
            if c.is_file():
                return Response(content=c.read_bytes(), media_type="application/octet-stream")
        raise HTTPException(status_code=404, detail="Nuvola non disponibile")

    @app.get("/api/sessions/{session_id}/export.zip")
    def export_model(session_id: str) -> Response:
        _status_or_404(session_id)
        ms_dir = storage.metashape_dir(session_id)
        wanted = ["model.obj", "model.mtl", "model.jpg"]
        present = [(name, ms_dir / name) for name in wanted if (ms_dir / name).is_file()]
        if not present:
            raise HTTPException(status_code=404, detail="Modello non ancora disponibile")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for name, path in present:
                zf.write(path, name)
        return Response(
            content=buffer.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{session_id}.zip"'},
        )

    @app.put("/api/sessions/{session_id}/gcp-points")
    def put_gcp_points(session_id: str, body: GCPPointsBody):
        """Punti toccati nell'app (coordinate normalizzate sulla foto raddrizzata) →
        gcp_list.txt in pixel RAW, lo stesso file per ODM e Metashape."""
        st = _status_or_404(session_id)
        directory = Path(st["directory"])
        if not body.points:
            (directory / "gcp_list.txt").unlink(missing_ok=True)
            storage.update(session_id, gcpPoints=None, gcpLines=None)
            return {"gcpLines": 0}
        from PIL import Image

        from . import orient

        lines = [body.crs]
        for pt in body.points:
            photo_path = next(iter(directory.glob(f"photos/{pt.photo.rsplit('.', 1)[0]}.*")), None)
            if photo_path is None:
                raise HTTPException(status_code=422, detail=f"Foto {pt.photo} non trovata")
            img = Image.open(photo_path)
            img.load()
            o = orient.exif_orientation(img)
            up = orient.to_upright(img, o)
            px, py = orient.point_to_raw((pt.x, pt.y), o, up.size)
            lines.append(f"{pt.east} {pt.north} {pt.alt} {px} {py} {photo_path.name}")
        (directory / "gcp_list.txt").write_text("\n".join(lines) + "\n")
        storage.update(session_id, gcpPoints=body.model_dump(), gcpLines=len(body.points))
        return {"gcpLines": len(body.points)}

    @app.get("/api/sessions/{session_id}/gcp-points")
    def get_gcp_points(session_id: str):
        st = _status_or_404(session_id)
        if not st.get("gcpPoints"):
            raise HTTPException(status_code=404, detail="Nessun punto GCP")
        return st["gcpPoints"]

    def _piani_coi_target() -> list[tuple[str, dict]]:
        """I piani salvati che portano dei target, dal più recente."""
        voci = []
        for v in piani.elenca():
            piano = piani.carica(v["id"])
            if piano and (piano.get("target") or {}).get("punti"):
                voci.append((v["id"], piano))
        return sorted(voci, key=lambda x: str(x[1].get("salvato") or ""), reverse=True)

    def _target_del_sito(session_id: str) -> None:
        """Prima di elaborare: se la sessione non ha i suoi target ma le foto sono state scattate sopra
        quelli di un piano salvato, si usano quelli. Chi vola un piano coi target non deve ricordarsi
        di nient'altro; chi non li vuole li toglie dalla sessione. Mai bloccante."""
        try:
            st = storage.status(session_id)
            cartella = Path(st["directory"])
            if (cartella / target.FILE_DELLA_SESSIONE).exists() or st.get("targets") is False:
                return
            voci = _piani_coi_target()
            if not voci:
                return
            trovato = target.del_sito([p for _, p in voci], target.posizioni_delle_foto(cartella / "photos"))
            if trovato is None:
                return
            id_piano = next(i for i, p in voci if p.get("target") is trovato)
            quanti = target.scrivi_nella_sessione(cartella, trovato)
            storage.update(session_id, targets={"piano": id_piano, "quanti": quanti, "crs": trovato.get("crs")})
        except Exception:  # noqa: BLE001 - i target sono un di più: l'elaborazione parte comunque
            return

    @app.put("/api/sessions/{session_id}/targets")
    def put_targets(session_id: str, corpo: dict) -> dict:
        """I target misurati di questa sessione: da un piano salvato (`piano`) o scritti qui
        (`crs` e `punti`). Metashape li abbina per numero ai target codificati che riconosce nelle
        foto, e i GCP si fanno da soli."""
        st = _status_or_404(session_id)
        if corpo.get("piano"):
            piano = piani.carica(str(corpo["piano"]))
            dati = (piano or {}).get("target")
            if not dati or not dati.get("punti"):
                raise HTTPException(status_code=404, detail="Quel piano non ha target")
        else:
            dati = {"crs": str(corpo.get("crs") or "EPSG:4326"), "punti": corpo.get("punti") or []}
        try:
            quanti = target.scrivi_nella_sessione(Path(st["directory"]), dati)
        except (KeyError, TypeError, ValueError) as e:
            raise HTTPException(status_code=400, detail=f"Target non validi: {e}")
        if quanti < 3:
            (Path(st["directory"]) / target.FILE_DELLA_SESSIONE).unlink(missing_ok=True)
            raise HTTPException(status_code=422, detail="Servono almeno tre target con numero e quota")
        info = {"piano": corpo.get("piano"), "quanti": quanti, "crs": dati.get("crs")}
        storage.update(session_id, targets=info)
        return info

    @app.get("/api/sessions/{session_id}/targets")
    def get_targets(session_id: str) -> dict:
        st = _status_or_404(session_id)
        f = Path(st["directory"]) / target.FILE_DELLA_SESSIONE
        if not f.is_file():
            raise HTTPException(status_code=404, detail="Nessun target per questa sessione")
        return json.loads(f.read_text())

    @app.delete("/api/sessions/{session_id}/targets")
    def delete_targets(session_id: str) -> dict:
        """Via i target da questa sessione, e che non tornino da soli alla prossima elaborazione."""
        st = _status_or_404(session_id)
        target.scrivi_nella_sessione(Path(st["directory"]), None)
        storage.update(session_id, targets=False)
        return {"quanti": 0}

    @app.get("/api/sessions/{session_id}/foto")
    def elenco_foto(session_id: str) -> dict:
        """Le foto della sessione con la loro posizione, i GCP già segnati e i punti misurati che si
        conoscono per questo sito (i target di un piano salvato): quel che serve alla pagina /gcp."""
        st = _status_or_404(session_id)
        cartella = Path(st["directory"])
        foto = target.foto_con_posizione(cartella / "photos")
        misurati = None
        f = cartella / target.FILE_DELLA_SESSIONE
        try:
            voci = _piani_coi_target()
            trovato = target.del_sito([p for _, p in voci], [(x["lat"], x["lon"]) for x in foto if x["lat"] is not None])
            if trovato:
                misurati = {"crs": trovato.get("crs"), "punti": trovato.get("punti", [])}
        except Exception:  # noqa: BLE001 - i punti già noti sono una comodità
            misurati = None
        return {"id": session_id, "nome": st.get("name"), "stato": st.get("status"), "motore": st.get("engine") or "metashape",
                "foto": foto, "gcp": st.get("gcpPoints"), "misurati": misurati, "targetAutomatici": f.is_file()}

    @app.get("/api/sessions/{session_id}/foto/{nome}")
    def una_foto(session_id: str, nome: str, lato: int = 0):
        """Una foto della sessione: intera, o rimpicciolita e raddrizzata con `lato` (il lato lungo in pixel)."""
        st = _status_or_404(session_id)
        if not PHOTO_NAME_RE.match(nome):
            raise HTTPException(status_code=400, detail="Nome di foto non valido")
        cartella = Path(st["directory"])
        f = cartella / "photos" / nome
        if not f.is_file():
            raise HTTPException(status_code=404, detail="Foto sconosciuta")
        if lato > 0:
            try:
                f = target.anteprima(f, cartella / "anteprime", lato)
            except Exception as e:  # noqa: BLE001
                raise HTTPException(status_code=500, detail=f"Anteprima non riuscita: {e}")
        return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})

    @app.post("/api/gcp/leggi")
    def leggi_punti_misurati(corpo: dict) -> dict:
        """Il file dei punti misurati (lo stesso CSV dei target) letto per la pagina dei GCP."""
        vicino = corpo.get("vicino")
        try:
            return target.leggi_csv(str(corpo.get("testo") or ""),
                                    vicino_a=(float(vicino[0]), float(vicino[1])) if vicino else None,
                                    epsg=int(corpo["epsg"]) if corpo.get("epsg") else None, ordine=corpo.get("ordine"))
        except target.ErroreTarget as e:
            raise HTTPException(status_code=400, detail=str(e))
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise HTTPException(status_code=400, detail=f"File non leggibile: {e}")

    @app.put("/api/sessions/{session_id}/gcp")
    async def put_gcp(session_id: str, request: Request):
        st = _status_or_404(session_id)
        text = (await request.body()).decode("utf-8", "replace")
        path = Path(st["directory"]) / "gcp_list.txt"
        if not text.strip():
            path.unlink(missing_ok=True)
            storage.update(session_id, gcpLines=None)
            return {"gcpLines": 0}
        path.write_text(text)
        lines = [ln for ln in text.splitlines()[1:] if len(ln.split()) >= 5]
        storage.update(session_id, gcpLines=len(lines))
        return {"gcpLines": len(lines)}

    @app.get("/api/sessions/{session_id}/gcp")
    def get_gcp(session_id: str):
        st = _status_or_404(session_id)
        path = Path(st["directory"]) / "gcp_list.txt"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Nessun file GCP")
        return PlainTextResponse(path.read_text())

    @app.post("/api/sessions/{session_id}/finish")
    def finish(session_id: str, body: FinishBody) -> dict:
        st = _status_or_404(session_id)
        if st["status"] == "processing":
            raise HTTPException(status_code=409, detail="Sessione già in elaborazione")
        if st["photoCount"] == 0 or st["photoCount"] != body.expectedPhotoCount:
            raise HTTPException(
                status_code=409,
                detail={"expected": body.expectedPhotoCount, "received": st["photoCount"]},
            )
        updates = dict(
            status="queued",
            expectedPhotoCount=body.expectedPhotoCount,
            error=None,
            progress=0.0,
            stage=None,
        )
        if body.scaleBar is not None:
            updates["scaleBar"] = body.scaleBar.model_dump()
        if body.targetDistanceMM is not None:
            updates["targetDistanceMM"] = body.targetDistanceMM
        if body.autoRuler is not None:
            updates["autoRuler"] = body.autoRuler
        if body.engine is not None:
            if body.engine not in ENGINE_NAMES:
                raise HTTPException(status_code=422, detail=f"Motore sconosciuto: {body.engine}")
            _motore_installato(body.engine)
            updates["engine"] = body.engine
        if body.rulerLengthMM is not None:
            updates["rulerLengthMM"] = body.rulerLengthMM
        data = storage.update(session_id, **updates)
        _target_del_sito(session_id)
        queue.enqueue(session_id)
        return data

    @app.post("/api/engines/open/install", status_code=202)
    def installa_motore(body: InstallBody) -> dict:
        return _avvia_installazione("open", lambda log: engine_install.installa(log, solo_scarica=body.soloScarica))

    # il riconoscimento oggetto: nell'eseguibile di Windows e Linux non c'è, si scarica da qui
    @app.post("/api/engines/sam2/install", status_code=202)
    def installa_sam2() -> dict:
        return _avvia_installazione("sam2", lambda log: sam2.installa(log))

    @app.get("/api/engines/sam2/install")
    def stato_installazione_sam2() -> dict:
        with lucchetto_motore:
            return dict(stati_installazione["sam2"], righe=list(stati_installazione["sam2"]["righe"]))

    @app.delete("/api/engines/sam2")
    def rimuovi_sam2() -> dict:
        with lucchetto_motore:
            if stati_installazione["sam2"]["stato"] == "in corso":
                raise HTTPException(status_code=409, detail="Installazione in corso: attendi che finisca prima di rimuovere")
            sam2.rimuovi()
            stati_installazione["sam2"].update(stato="fermo", messaggio="", percentuale=0.0, righe=[])
        return {"masksAvailable": _maschere_disponibili()}

    @app.get("/api/engines/open/install")
    def stato_installazione() -> dict:
        with lucchetto_motore:
            return dict(stato_motore, righe=list(stato_motore["righe"]))

    @app.delete("/api/engines/open")
    def rimuovi_motore() -> dict:
        # controllo E rimozione sotto lo stesso lucchetto: fra i due, prima, una POST
        # poteva partire e trovarsi la cartella cancellata sotto i piedi (TOCTOU)
        with lucchetto_motore:
            if stato_motore["stato"] == "in corso":
                raise HTTPException(status_code=409, detail="Installazione in corso: attendi che finisca prima di rimuovere")
            engine_install.rimuovi()
            stato_motore.update(stato="fermo", messaggio="", percentuale=0.0, righe=[])
        return {"openAvailable": engine_registry.available("open")}

    # il motore PyArchInit Photogrammetry: PyPI sul Mac e su Linux, lo zip dell'app su Windows
    @app.post("/api/engines/ppg/install", status_code=202)
    def installa_ppg() -> dict:
        ok, ragione = engine_ppg.installabile()
        if not ok:
            raise HTTPException(status_code=422, detail=ragione)
        return _avvia_installazione("ppg", lambda log: engine_ppg.installa(log))

    @app.get("/api/engines/ppg/install")
    def stato_installazione_ppg() -> dict:
        with lucchetto_motore:
            return dict(stati_installazione["ppg"], righe=list(stati_installazione["ppg"]["righe"]))

    @app.delete("/api/engines/ppg")
    def rimuovi_ppg() -> dict:
        with lucchetto_motore:
            if stati_installazione["ppg"]["stato"] == "in corso":
                raise HTTPException(status_code=409, detail="Installazione in corso: attendi che finisca prima di rimuovere")
            engine_ppg.rimuovi()
            stati_installazione["ppg"].update(stato="fermo", messaggio="", percentuale=0.0, righe=[])
        return {"ppgAvailable": engine_ppg.available()}

    # ---- il piano di volo del drone: si disegna sul computer, si scarica dal telefono

    piani = piano_volo.Piani(storage.root)

    @app.get("/piano", response_class=HTMLResponse)
    def pagina_piano() -> str:
        # script e stile portano la data del file nell'indirizzo: dopo un aggiornamento il browser
        # non può servirsi la copia vecchia dalla cache, e un bottone nuovo trova il suo codice
        testo = (WEB / "piano.html").read_text(encoding="utf-8")
        for nome in ("piano.js", "piano.css"):
            versione = int((WEB / nome).stat().st_mtime)
            testo = testo.replace(f"/piano/static/{nome}", f"/piano/static/{nome}?v={versione}")
        return testo

    @app.get("/gcp", response_class=HTMLResponse)
    def pagina_gcp() -> str:
        """I punti di controllo segnati a mano sulle foto: dal computer, col mouse e lo schermo grande,
        o dall'app Android che la apre dentro di sé."""
        testo = (WEB / "gcp.html").read_text(encoding="utf-8")
        versione = int((WEB / "gcp.js").stat().st_mtime)
        return testo.replace("/visore/gcp.js", f"/visore/gcp.js?v={versione}")

    @app.get("/modello", response_class=HTMLResponse)
    def pagina_modello() -> str:
        """Il modello ricostruito, girabile col dito: la apre l'app Android e qualunque browser."""
        testo = (WEB / "modello.html").read_text(encoding="utf-8")
        for nome in ("modello.js",):
            versione = int((WEB / nome).stat().st_mtime)
            testo = testo.replace(f"/visore/{nome}", f"/visore/{nome}?v={versione}")
        return testo

    @app.get("/visore/{percorso:path}")
    def file_visore(percorso: str):
        """three.js e il codice del visore: stanno nel pacchetto, quindi funziona anche senza rete."""
        radice = WEB.resolve()
        f = (radice / percorso).resolve() if percorso in ("modello.js", "gcp.js") else (radice / "visore" / percorso).resolve()
        if radice not in f.parents or not f.is_file():
            raise HTTPException(status_code=404, detail="File sconosciuto")
        return FileResponse(f, headers={"Cache-Control": "no-cache"})

    @app.get("/piano/static/{percorso:path}")
    def file_piano(percorso: str):
        radice = WEB.resolve()
        f = (radice / percorso).resolve()
        if radice not in f.parents or not f.is_file():
            raise HTTPException(status_code=404, detail="File sconosciuto")
        return FileResponse(f, headers={"Cache-Control": "no-cache"})

    @app.get("/api/piano/camere")
    def camere() -> list:
        return [c.json() for c in piano_volo.CAMERE]

    @app.post("/api/piano/calcola")
    def calcola_piano(piano: dict) -> dict:
        try:
            return piano_volo.calcola(piano)
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as e:
            raise HTTPException(status_code=400, detail=f"Piano non valido: {e}")

    @app.post("/api/piano/importa")
    async def importa_piano(request: Request, nome: str = "piano", camera: str = "mini4pro",
                            avanti: float = 80.0, alta: bool = False, quota: float = 50.0) -> dict:
        """Un KML, KMZ o GeoJSON: le tracce diventano percorsi, i poligoni aree."""
        dati = await request.body()
        try:
            letto = piano_volo.leggi_file(nome, dati, piano_volo.camera(camera), avanti / 100, alta, quota)
        except Exception as e:  # file rotto o di un altro tipo: si dice il perché
            raise HTTPException(status_code=400, detail=f"File non letto: {e}")
        return {
            "percorsi": [{"nome": p.nome, "punti": [list(q) for q in p.punti], "quota": p.quota,
                          "inclinazione": p.inclinazione, "velocita": p.velocita,
                          "poi": list(p.poi) if p.poi else None, "scattiDichiarati": p.scatti_dichiarati}
                         for p in letto.percorsi],
            "aree": [[list(q) for q in area] for area in letto.aree],
        }

    @app.post("/api/piano/esporta/{formato}")
    def esporta_piano(formato: str, piano: dict, tratta: int = -1, da: int = -1, immagini: bool = True):
        """I file del piano: KML e GeoJSON interi; KMZ (DJI), plan (QGroundControl), mavlink
        (Parrot) e litchi (CSV) uno per tratta, in uno zip, oppure il file di una sola tratta con
        `tratta` (posizione nell'ordine di volo, da 0), come serve al telefono; con `da` la tratta
        riparte dall'ultimo waypoint raggiunto (la ripresa dopo il cambio batteria). La scheda
        delle tratte in `xlsx` e `html` (con le mappe, salvo `immagini=false`), e le sole mappe
        con `immagini`: uno zip di JPEG, o quella di una tratta."""
        _quote_in_ordine(piano)      # un file che dice «segue il terreno» lo deve seguire davvero
        nome = piano_volo.slug(piano.get("nome", "piano"))
        cam = piano_volo.camera(piano.get("camera", "mini4pro"))
        if da >= 0 and tratta >= 0:
            try:
                tratte = piano_volo.tratte_del_piano(piano)
            except (KeyError, TypeError, ValueError, ZeroDivisionError) as e:
                raise HTTPException(status_code=400, detail=f"Piano non valido: {e}")
            if tratta >= len(tratte):
                raise HTTPException(status_code=404, detail=f"Il piano ha {len(tratte)} tratte")
            t = tratte[tratta]
            resto = t.percorso.da_ripresa(da)
            if formato == "kmz":
                dati, tipo = piano_volo.kmz(resto, cam), "application/vnd.google-earth.kmz"
            elif formato in formati_volo.FORMATI:
                dati, tipo = formati_volo.file_della_tratta(resto, formato, t.decollo, t.nome_file), formati_volo.FORMATI[formato][1]
            else:
                raise HTTPException(status_code=404, detail="Formato sconosciuto per la ripresa: kmz, plan, mavlink o litchi")
            return Response(content=dati, media_type=tipo,
                            headers={"Content-Disposition": f'attachment; filename="{t.nome_file}-da{da}.{formati_volo.FORMATI[formato][0] if formato != "kmz" else "kmz"}"'})
        try:
            if formato == "kml":
                dati = piano_volo.kml_del_piano(piano, piano.get("nome", nome)).encode("utf-8")
                tipo, nome_file = "application/vnd.google-earth.kml+xml", f"{nome}.kml"
            elif formato == "aree":
                # SPERIMENTALE: il contorno per DJI Pilot e GS Pro, un file per area
                file = piano_volo.aree_kml(piano)
                if len(file) == 1:
                    nome_file, testo = file[0]
                    dati, tipo = testo.encode("utf-8"), "application/vnd.google-earth.kml+xml"
                else:
                    buffer = io.BytesIO()
                    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
                        for n, testo in file:
                            z.writestr(n, testo)
                    dati, tipo, nome_file = buffer.getvalue(), "application/zip", f"{nome}-aree.zip"
            elif formato == "geojson":
                dati = piano_volo.geojson(piano_volo.percorsi_del_piano(piano), cam, bool(piano.get("alta")),
                                          piano_volo.aree_attive(piano)).encode("utf-8")
                tipo, nome_file = "application/geo+json", f"{nome}.geojson"
            elif formato == "xlsx":
                dati = scheda_volo.excel(piano, immagini=immagini)
                tipo, nome_file = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{nome}-tratte.xlsx"
            elif formato == "html":
                dati = scheda_volo.html(piano, immagini=immagini).encode("utf-8")
                tipo, nome_file = "text/html; charset=utf-8", f"{nome}-scheda.html"
            elif formato == "immagini":
                if tratta >= 0:
                    tratte = piano_volo.tratte_del_piano(piano)
                    if tratta >= len(tratte):
                        raise HTTPException(status_code=404, detail=f"Il piano ha {len(tratte)} tratte")
                    dati, tipo, nome_file = mappa_tratta.immagine_tratta(piano, tratta), "image/jpeg", f"{tratte[tratta].nome_file}.jpg"
                else:
                    dati, tipo, nome_file = mappa_tratta.zip_immagini(piano), "application/zip", f"{nome}-mappe.zip"
            elif formato in ("kmz", *formati_volo.FORMATI):
                if tratta >= 0:
                    file = (piano_volo.kmz_per_tratta(piano) if formato == "kmz"
                            else formati_volo.file_per_tratta(piano, formato))
                    if tratta >= len(file):
                        raise HTTPException(status_code=404, detail=f"Il piano ha {len(file)} tratte")
                    nome_file, dati = file[tratta]
                    tipo = "application/vnd.google-earth.kmz" if formato == "kmz" else formati_volo.FORMATI[formato][1]
                elif formato == "kmz":
                    dati, tipo, nome_file = piano_volo.zip_kmz(piano), "application/zip", f"{nome}.kmz.zip"
                else:
                    dati, tipo, nome_file = formati_volo.zip_formato(piano, formato), "application/zip", f"{nome}-{formato}.zip"
            else:
                raise HTTPException(status_code=404, detail="Formato sconosciuto: kml, aree, geojson, kmz, plan, mavlink, litchi, xlsx, html o immagini")
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as e:
            raise HTTPException(status_code=400, detail=f"Piano non valido: {e}")
        return Response(content=dati, media_type=tipo,
                        headers={"Content-Disposition": f'attachment; filename="{nome_file}"'})

    # ---- il KMZ dentro DJI Fly: la cartella dei waypoint del telecomando o del telefono

    def _tratte_kmz(piano: dict) -> list:
        try:
            _quote_in_ordine(piano)
            return piano_volo.kmz_per_tratta(piano)
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as e:
            raise HTTPException(status_code=400, detail=f"Piano non valido: {e}")

    def _create(corpo: dict, piano: dict, contenitori: list) -> list:
        """L'ora di creazione di ogni missione fittizia scelta: quella mandata dalla pagina, o
        quella ricordata nel piano per la cartella; altrimenti nessuna (la copia legge il file)."""
        mandate = corpo.get("create") or []
        per_cartella = {v.get("cartella"): v.get("creata") for v in (piano.get("djiFly") or {}).values() if isinstance(v, dict)}
        out = []
        for k, c in enumerate(contenitori):
            v = mandate[k] if k < len(mandate) else None
            if v is None:
                v = per_cartella.get(c)
            try:
                out.append(float(v) if v is not None else None)
            except (TypeError, ValueError):
                out.append(None)
        return out

    def _anteprime(piano: dict, indici: list) -> list:
        """Le anteprime per la libreria di DJI Fly, una per tratta indicata; se la mappa non si
        può disegnare la tratta resta senza (il KMZ va comunque)."""
        out = []
        for k in indici:
            try:
                out.append(mappa_tratta.anteprima_dji(piano, k, k + 1))
            except Exception:  # noqa: BLE001 - l'anteprima è un di più
                out.append(None)
        return out

    @app.get("/api/piano/dji-fly/cartelle")
    def dji_fly_cartelle(percorso: str = "") -> dict:
        """Le cartelle waypoint viste come percorso (e su Windows i dispositivi MTP), con le
        missioni salvate dentro; con `percorso` si guarda solo quella, anche se è la radice del
        dispositivo o della scheda."""
        voci = []
        if percorso.strip():
            if dji_fly.e_mtp(percorso):
                voci = [d for d in dji_fly.dispositivi_mtp() if d["percorso"] == percorso]
                if not voci:
                    raise HTTPException(status_code=400, detail=f"Dispositivo non trovato: {percorso}")
            else:
                try:
                    cartella = dji_fly.normalizza(percorso)
                    voci = [{"percorso": str(cartella), "missioni": [m.json() for m in dji_fly.missioni(cartella)],
                             "solaLettura": dji_fly.e_copia_locale(cartella)}]
                except dji_fly.ErroreDjiFly as e:
                    raise HTTPException(status_code=400, detail=str(e))
                except OSError as e:
                    raise HTTPException(status_code=400, detail=f"Cartella non leggibile: {e}")
        else:
            for cartella in dji_fly.candidati():
                try:
                    voci.append({"percorso": str(cartella), "missioni": [m.json() for m in dji_fly.missioni(cartella)],
                                 "solaLettura": dji_fly.e_copia_locale(cartella)})
                except OSError:
                    continue
            voci += dji_fly.dispositivi_mtp()
        return {"cartelle": voci, "sottocartella": dji_fly.SOTTOCARTELLA.as_posix(), "ios": dji_fly.CARTELLA_IOS}

    @app.post("/api/piano/dji-fly/tratte")
    def dji_fly_tratte(piano: dict) -> list:
        """Le tratte del piano nell'ordine di volo: chiave, nome del file, punti, scatti, minuti,
        decollo; per DJI Fly anche il nome del KMZ e i suoi byte."""
        try:
            tratte = piano_volo.tratte_del_piano(piano)
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as e:
            raise HTTPException(status_code=400, detail=f"Piano non valido: {e}")
        cam = piano_volo.camera(piano.get("camera", "mini4pro"))
        out = []
        for t in tratte:
            dati = piano_volo.kmz(t.percorso, cam)
            voce = t.json()
            voce.update({"nome": f"{t.nome_file}.kmz", "byte": len(dati)})
            out.append(voce)
        return out

    @app.post("/api/piano/dji-fly/copia")
    def dji_fly_copia(corpo: dict) -> dict:
        """Scrive il KMZ di ogni tratta al posto della missione fittizia scelta, col suo nome; con
        `solo` (posizione della tratta, da 0) ne scrive una sola, così la pagina mostra l'avanzamento
        e verifica tratta per tratta."""
        piano = corpo.get("piano") or {}
        percorso = str(corpo.get("percorso") or "")
        contenitori = [str(c).strip() for c in (corpo.get("contenitori") or [])]
        tratte = _tratte_kmz(piano)
        solo = corpo.get("solo")
        indici = list(range(len(tratte)))
        if solo is not None:
            try:
                k = int(solo)
                tratte, contenitori, indici = [tratte[k]], [contenitori[k]], [k]
            except (ValueError, IndexError):
                raise HTTPException(status_code=400, detail=f"Tratta {solo} inesistente: il piano ne ha {len(tratte)}")
        anteprime = _anteprime(piano, indici) if corpo.get("anteprime", True) else None
        create = _create(corpo, piano, contenitori)
        try:
            if dji_fly.e_mtp(percorso):
                esiti = dji_fly.copia_mtp(percorso, tratte, contenitori)
            else:
                if not percorso.strip():
                    raise dji_fly.ErroreDjiFly("scegli la cartella dei waypoint del dispositivo")
                esiti = dji_fly.copia(dji_fly.normalizza(percorso), tratte, contenitori, anteprime, create)
        except dji_fly.ErroreDjiFly as e:
            raise HTTPException(status_code=400, detail=str(e))
        except OSError as e:
            raise HTTPException(status_code=500, detail=f"Scrittura fallita: {e}")
        return {"copiati": esiti}

    @app.post("/api/piano/dji-fly/zip")
    def dji_fly_zip(corpo: dict):
        """Le cartelle pronte da trascinare, quando il dispositivo non si vede come cartella."""
        piano = corpo.get("piano") or {}
        contenitori = [str(c).strip() for c in (corpo.get("contenitori") or [])]
        tratte = _tratte_kmz(piano)
        anteprime = _anteprime(piano, list(range(len(tratte)))) if corpo.get("anteprime", True) else None
        try:
            dati = dji_fly.zip_contenitori(tratte, contenitori, anteprime, _create(corpo, piano, contenitori))
        except dji_fly.ErroreDjiFly as e:
            raise HTTPException(status_code=400, detail=str(e))
        nome = piano_volo.slug(piano.get("nome", "piano"))
        return Response(content=dati, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{nome}-dji-fly.zip"'})

    # ---- il video della simulazione: il browser registra, il server converte se ha ffmpeg

    @app.get("/api/piano/video")
    def video_disponibile() -> dict:
        return {"ffmpeg": shutil.which("ffmpeg") is not None}

    @app.post("/api/piano/video/mp4")
    async def video_mp4(request: Request):
        """Il WebM registrato dal browser diventa un MP4 H.264 che si apre ovunque."""
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise HTTPException(status_code=400, detail="ffmpeg non è installato sul server")
        dati = await request.body()
        if not dati:
            raise HTTPException(status_code=400, detail="Nessun video ricevuto")
        with tempfile.TemporaryDirectory(prefix="photo3d-video-") as tmp:
            dentro, fuori = Path(tmp, "in.webm"), Path(tmp, "out.mp4")
            dentro.write_bytes(dati)
            esito = subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(dentro), "-c:v", "libx264", "-preset", "veryfast",
                                    "-crf", "22", "-pix_fmt", "yuv420p", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                                    "-movflags", "+faststart", "-an", str(fuori)], capture_output=True, text=True, timeout=600)
            if esito.returncode != 0 or not fuori.is_file():
                raise HTTPException(status_code=500, detail=f"Conversione fallita: {esito.stderr.strip()[:300]}")
            return Response(content=fuori.read_bytes(), media_type="video/mp4",
                            headers={"Content-Disposition": 'attachment; filename="simulazione.mp4"'})

    # ---- il progettista: dall'obiettivo al volo, con le quote del terreno e, se si vuole, con l'AI

    def _dem_del_piano(piano: dict, corpo: dict):
        """Il DEM da usare: quello di una sessione già elaborata, se è stato scelto."""
        scelta = corpo.get("demSessione")
        if scelta is None:
            scelta = piano.get("demSessione")
        if not scelta:
            piano.pop("demSessione", None)
            return None
        piano["demSessione"] = str(scelta)
        f = storage.metashape_dir(str(scelta)) / "dem.tif"
        try:
            return dem_locale.DemLocale(f)
        except dem_locale.ErroreDem as e:
            raise HTTPException(status_code=400, detail=f"DEM di «{scelta}» non usabile: {e}")

    @app.get("/api/piano/terreno/dem")
    def dem_disponibili() -> list:
        """I DEM già prodotti dalle elaborazioni: sono le quote vere del sito, alla risoluzione del
        rilievo, e il volo dopo può seguirle invece di seguire il modello mondiale a 30 m."""
        fuori = []
        for voce in storage.list():
            f = storage.metashape_dir(voce["id"]) / "dem.tif"
            if not f.is_file():
                continue
            riga = {"id": voce["id"], "nome": voce.get("name") or voce["id"],
                    "quando": voce.get("createdAt"), "byte": f.stat().st_size}
            try:
                riga.update(dem_locale.DemLocale(f).json())
            except dem_locale.ErroreDem as e:
                riga["problema"] = str(e)
            fuori.append(riga)
        return fuori

    @app.get("/api/piano/terreno/dettagli")
    def dettagli_del_terreno() -> list:
        """Quanto fitto leggere le quote. Più fitto non inventa terreno dove il dato non ce l'ha
        (30 m in Siria), ma toglie i gradini fra un waypoint e l'altro; dove il dato è migliore
        (10 m negli Stati Uniti, 10-25 m in Europa) si guadagna davvero."""
        return [{"id": nome, "zoom": z, "magliaM": round(terreno.metri_per_pixel(z, 41.0), 1)}
                for nome, z in terreno.DETTAGLI.items()]

    @app.get("/api/piano/obiettivi")
    def obiettivi_di_volo() -> list:
        """Cosa si può voler ottenere: ortofoto, DEM, modello 3D, ispezione, ricognizione, GSD a mano."""
        return progetta.OBIETTIVI

    def _area(corpo: dict) -> list:
        area = [(float(p[0]), float(p[1])) for p in (corpo.get("area") or [])]
        if len(area) < 3:
            raise HTTPException(status_code=400, detail="Disegna prima l'area: servono almeno tre vertici.")
        return area

    @app.post("/api/piano/terreno")
    def terreno_dell_area(corpo: dict) -> dict:
        """Le quote dell'area disegnata: minima, massima, dislivello, pendenza, ettari. Le tegole
        sono quelle libere di AWS (SRTM/ASTER), niente chiavi e niente conti da aprire."""
        try:
            return terreno.statistiche(_area(corpo), float(corpo.get("passo", 20.0)),
                                       terreno.zoom_del_dettaglio(corpo.get("dettaglio")))
        except terreno.ErroreTerreno as e:
            raise HTTPException(status_code=503, detail=str(e))
        except (TypeError, ValueError, OSError) as e:
            raise HTTPException(status_code=400, detail=f"Quote non lette: {e}")

    @app.post("/api/piano/terreno/rilievo")
    def rilievo_dell_area(corpo: dict) -> dict:
        """Il terreno da vedere sulla mappa: il rilievo colorato quota per quota e le isoipse.

        Serve a controllare che le quote siano vere prima di fidarsene per il volo: il tell si deve
        vedere alzarsi dalla piana, e le curve di livello devono chiudersi attorno alla cima."""
        import base64
        try:
            griglia = terreno.griglia_quote(_area(corpo), int(corpo.get("lato", 192)),
                                            terreno.zoom_del_dettaglio(corpo.get("dettaglio")))
            png = terreno.immagine_rilievo(griglia)
            curve = terreno.isoipse(griglia, corpo.get("passo"))
        except terreno.ErroreTerreno as e:
            raise HTTPException(status_code=503, detail=str(e))
        except (TypeError, ValueError, OSError) as e:
            raise HTTPException(status_code=400, detail=f"Quote non lette: {e}")
        return {
            "png": "data:image/png;base64," + base64.b64encode(png).decode(),
            "bordi": [[griglia["sud"], griglia["ovest"]], [griglia["nord"], griglia["est"]]],
            "passoM": griglia["passoM"], "fonte": terreno.ATTRIBUZIONE, **curve,
        }

    @app.post("/api/piano/progetta")
    def progetta_il_volo(corpo: dict) -> dict:
        """Il piano che serve per quell'obiettivo: quota dal GSD, sovrapposizioni, obliqui se il
        modello 3D li chiede, e una quota per waypoint se il volo deve seguire il terreno."""
        decollo = corpo.get("decollo")
        try:
            return progetta.progetta(
                _area(corpo), str(corpo.get("obiettivo", "orto")), float(corpo.get("valore", 2.0)),
                camera=str(corpo.get("camera", "mini4pro")), alta=bool(corpo.get("alta", True)),
                minuti_batteria=float(corpo.get("minutiBatteria", 18.0)),
                segui_terreno=bool(corpo.get("seguiTerreno")), modo=str(corpo.get("modo", "per_punto")),
                decollo=(float(decollo[0]), float(decollo[1])) if decollo else None,
                nome=str(corpo.get("nome") or "Piano progettato"))
        except (KeyError, IndexError, TypeError, ValueError, ZeroDivisionError) as e:
            raise HTTPException(status_code=400, detail=f"Non si può progettare: {e}")

    @app.post("/api/piano/terreno/applica")
    def terreno_sul_piano(corpo: dict) -> dict:
        """Accende o spegne il volo che segue il terreno: ogni waypoint prende la sua quota rispetto
        al decollo, così il GSD resta quello anche dove il terreno sale.

        Con `blocco` (la sua posizione nel piano) si tocca quel blocco soltanto: in un piano capita
        di volerlo su una griglia che sale sul tell e non su un anello a quota fissa."""
        piano = corpo.get("piano") or {}
        if corpo.get("dettaglio"):
            piano["dettaglioTerreno"] = str(corpo["dettaglio"])
        solo = corpo.get("blocco")
        solo = int(solo) if solo is not None else None
        if corpo.get("attivo") is False:
            progetta.togli_terreno(piano, solo)
            return {"piano": piano, "seguiTerreno": bool(piano.get("seguiTerreno")),
                    "conti": piano_volo.calcola(piano)}
        dem = _dem_del_piano(piano, corpo)
        try:
            esito = progetta.applica_terreno(piano, solo=solo, dem=dem)
            return {"piano": piano, "seguiTerreno": True, "terreno": esito,
                    "conti": piano_volo.calcola(piano)}
        except terreno.ErroreTerreno as e:
            raise HTTPException(status_code=503, detail=str(e))
        except (KeyError, TypeError, ValueError, ZeroDivisionError, OSError) as e:
            raise HTTPException(status_code=400, detail=f"Quote non applicate: {e}")

    @app.post("/api/piano/target/importa")
    def importa_target(corpo: dict) -> dict:
        """Il file dei target misurati (CSV, in gradi o in UTM) entra nel piano: su ogni target
        nasce un punto speciale con la discesa a scaletta, e le coordinate restano nel piano per
        fare da GCP quando si elabora."""
        piano = corpo.get("piano") or {}
        vicino = corpo.get("vicino") or piano.get("decollo")
        if not vicino:
            for b in piano.get("blocchi", []):
                punti = b.get("area") or b.get("punti") or ([b["centro"]] if b.get("centro") else [])
                if punti:
                    vicino = punti[0]
                    break
        try:
            letti = target.leggi_csv(str(corpo.get("testo") or ""),
                                     vicino_a=(float(vicino[0]), float(vicino[1])) if vicino else None,
                                     epsg=int(corpo["epsg"]) if corpo.get("epsg") else None,
                                     ordine=corpo.get("ordine"))
            blocco = corpo.get("blocco")
            target.metti_nel_piano(piano, letti, int(blocco) if blocco is not None else None,
                                   float(corpo.get("metri") or target.METRI_DAL_SUOLO))
        except target.ErroreTarget as e:
            raise HTTPException(status_code=400, detail=str(e))
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise HTTPException(status_code=400, detail=f"File dei target non leggibile: {e}")
        try:
            progetta.misura_il_suolo(piano, dem=_dem_del_piano(piano, corpo))   # le discese sono «dal suolo»
        except Exception:  # noqa: BLE001 - senza rete i target entrano lo stesso: l'avviso resta sotto ognuno
            pass
        return {"piano": piano, "target": letti, "conti": piano_volo.calcola(piano)}

    @app.post("/api/piano/target/togli")
    def togli_target(corpo: dict) -> dict:
        piano = target.togli_dal_piano(corpo.get("piano") or {})
        return {"piano": piano, "conti": piano_volo.calcola(piano)}

    @app.post("/api/piano/terreno/suolo")
    def suolo_per_i_punti_speciali(corpo: dict) -> dict:
        """Misura il terreno attorno al sito senza far seguire il terreno a nessun blocco: i punti
        speciali che scendono devono sapere dov'è il suolo, per contare i metri da lì e per non
        toccarlo. Il piano torna indietro con la sua griglia, e i conti con le quote basse vere."""
        piano = corpo.get("piano") or {}
        dem = _dem_del_piano(piano, corpo)
        try:
            esito = progetta.misura_il_suolo(piano, dem=dem)
            return {"piano": piano, "suolo": esito, "conti": piano_volo.calcola(piano)}
        except terreno.ErroreTerreno as e:
            raise HTTPException(status_code=503, detail=str(e))
        except (KeyError, TypeError, ValueError, ZeroDivisionError, OSError) as e:
            raise HTTPException(status_code=400, detail=f"Terreno non misurato: {e}")

    @app.get("/api/piano/ai")
    def ai_com_e_messa() -> dict:
        """Se l'AI è pronta e da dove viene la chiave. La chiave non esce mai da qui: solo le ultime
        quattro lettere, per riconoscerla."""
        return consiglio.stato()

    @app.post("/api/piano/ai/chiave")
    def ai_registra_chiave(corpo: dict) -> dict:
        """La chiave Anthropic si registra una volta sola: resta in ~/.photo3d, fuori dal repo."""
        try:
            return consiglio.salva_chiave(str(corpo.get("chiave") or ""))
        except consiglio.ErroreAI as e:
            raise HTTPException(status_code=400, detail=str(e))
        except OSError as e:
            raise HTTPException(status_code=500, detail=f"Chiave non salvata: {e}")

    @app.delete("/api/piano/ai/chiave")
    def ai_dimentica_chiave() -> dict:
        return consiglio.dimentica_chiave()

    @app.post("/api/piano/ai/consiglia")
    def ai_consiglia_il_volo(corpo: dict) -> dict:
        """Claude legge area, terreno e camera e propone il volo per quel che si vuole ottenere; i
        numeri li rifà comunque il programma, così il piano è volabile anche se l'AI sbaglia."""
        decollo = corpo.get("decollo")
        try:
            return consiglio.consiglia(
                _area(corpo), str(corpo.get("richiesta") or ""), camera=str(corpo.get("camera", "mini4pro")),
                minuti_batteria=float(corpo.get("minutiBatteria", 18.0)),
                nome=str(corpo.get("nome") or "Piano consigliato"),
                decollo=(float(decollo[0]), float(decollo[1])) if decollo else None,
                modo=str(corpo.get("modo", "per_punto")))
        except consiglio.ErroreAI as e:
            raise HTTPException(status_code=400, detail=str(e))
        except (KeyError, IndexError, TypeError, ValueError, ZeroDivisionError) as e:
            raise HTTPException(status_code=400, detail=f"Consiglio non applicabile: {e}")

    @app.get("/api/piani")
    def elenca_piani() -> list:
        return piani.elenca()

    def _quote_in_ordine(piano: dict) -> dict:
        """Prima di scrivere un file si rifanno le quote dei blocchi che le hanno vecchie: il
        blocco è cambiato dopo il calcolo, e senza questo il file volerebbe piatto mentre la
        pagina dice «segue il terreno»."""
        if not progetta.blocchi_con_quote_vecchie(piano) and not progetta.decolli_da_rimisurare(piano):
            return {"rifatti": [], "falliti": []}
        try:
            dem = _dem_del_piano(piano, {})
        except HTTPException:
            dem = None
        return progetta.rinfresca_terreno(piano, dem)

    @app.put("/api/piani/{id_piano}")
    def salva_piano(id_piano: str, piano: dict) -> dict:
        piano = dict(piano)
        piano.setdefault("nome", id_piano)
        try:
            terreno_rifatto = _quote_in_ordine(piano)
            risposta = {"id": piani.salva(piano)}
            # solo se c'era qualcosa da rifare: la risposta di sempre resta quella che i telefoni
            # conoscono, e la pagina riceve il piano sistemato quando serve
            if terreno_rifatto["rifatti"] or terreno_rifatto["falliti"] or terreno_rifatto.get("suolo"):
                risposta.update({"terreno": terreno_rifatto, "piano": piano})
            return risposta
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as e:
            raise HTTPException(status_code=400, detail=f"Piano non valido: {e}")

    @app.get("/api/piani/{id_piano}")
    def leggi_piano(id_piano: str) -> dict:
        piano = piani.carica(id_piano)
        if piano is None:
            raise HTTPException(status_code=404, detail="Piano sconosciuto")
        return piano

    @app.get("/api/piani/{id_piano}/{nome_file}")
    def file_del_piano(id_piano: str, nome_file: str):
        # Il telefono scarica il file scritto al salvataggio. Se il piano segue il terreno ma è stato
        # salvato quando le quote erano vecchie, o prima che il terreno viaggiasse col piano, lo si
        # rimette in ordine QUI: altrimenti bisognerebbe riaprire e risalvare a mano ogni piano.
        piano = piani.carica(id_piano)
        if piano is not None:
            try:
                esito = _quote_in_ordine(piano)
                if esito["rifatti"] or esito.get("suolo"):
                    for chiave in ("salvato", "riassunto"):
                        piano.pop(chiave, None)
                    piani.salva(piano)
            except (KeyError, TypeError, ValueError, ZeroDivisionError, OSError):
                pass          # senza rete o con un piano strano si serve il file com'è
        f = piani.file(id_piano, nome_file)
        if f is None:
            raise HTTPException(status_code=404, detail="File sconosciuto")
        tipi = {"json": "application/json", "kml": "application/vnd.google-earth.kml+xml",
                "geojson": "application/geo+json", "zip": "application/zip"}
        return FileResponse(f, media_type=tipi.get(f.suffix.lstrip("."), "application/octet-stream"),
                            filename=f"{piano_volo.slug(id_piano)}-{f.name}")

    @app.delete("/api/piani/{id_piano}")
    def elimina_piano(id_piano: str) -> dict:
        if not piani.elimina(id_piano):
            raise HTTPException(status_code=404, detail="Piano sconosciuto")
        return {"ok": True}

    return app
