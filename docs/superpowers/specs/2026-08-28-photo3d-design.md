# Photo3D — design

Data: 2026-08-28

## Obiettivo

Un sistema in due parti per fare fotogrammetria con iPhone/iPad e Agisoft Metashape Pro:

1. **App iOS "Photo3D"** (iPhone e iPad): crea una *sessione*, scatta molte foto attorno
   all'oggetto, le invia al Mac e mostra lo stato dell'elaborazione.
2. **Server Mac "photo3d-server"** (Python): riceve le foto, le salva su Mac o su SSD
   esterno, mette la sessione in coda e la elabora in Metashape (allineamento → depth
   maps → mesh → texture → export), esponendo lo stato all'app.

## Assunzioni

- "Foto 3D" = fotogrammetria classica: N scatti JPEG a piena risoluzione. Niente ARKit/LiDAR
  in v1 (i frame ARKit sono a risoluzione più bassa delle foto AVFoundation; le pose camera
  ARKit sono un'estensione futura, importabili in Metashape come reference).
- Metashape **Professional** 2.1.3 installato in `/Applications/MetashapePro.app`, licenza
  attiva. Si usa l'interprete Python interno (3.9) via `MetashapePro -r script.py`.
- iPhone e Mac sulla stessa rete locale. Scoperta del Mac via Bonjour (`_photo3d._tcp`),
  fallback con host:porta manuale.
- Formato immagine JPEG (Metashape non legge HEIC), EXIF conservato (focale ecc. servono
  alla calibrazione iniziale di Metashape).
- Archiviazione: cartella radice configurabile; default l'SSD esterno se montato
  (es. `/Volumes/extesione4T/Photo3D`), altrimenti `~/Pictures/Photo3D`.

## Architettura

```
iPhone/iPad (Photo3D app, SwiftUI)                 Mac (photo3d-server, Python 3.13 + uv)
┌─────────────────────────────┐                    ┌─────────────────────────────────────┐
│ CaptureView  ─► CameraService│   HTTP (LAN)       │ FastAPI  ─► Storage (root/sessione) │
│ SessionStore (Documents/)    │ ◄─── Bonjour ────  │ zeroconf  _photo3d._tcp             │
│ UploadManager ─► ServerClient│ ───► PUT foto ───► │ ProcessingQueue (thread)            │
│ Photo3DCore (SPM, testato)   │ ◄─── GET stato ──  │   └► subprocess MetashapePro -r     │
└─────────────────────────────┘                    │        metashape_job.py (py3.9)     │
                                                   └─────────────────────────────────────┘
```

### Layout del repository

```
photo-3d/
  README.md                       istruzioni d'uso (italiano)
  ios/
    project.yml                   XcodeGen → Photo3D.xcodeproj
    Photo3D/                      app SwiftUI (target iOS 17+, iPhone+iPad)
    Photo3DCore/                  Swift Package: modelli, API client, logica testabile su Mac
  mac/
    pyproject.toml                uv project: fastapi, uvicorn, zeroconf; dev: pytest, httpx
    photo3d_server/               package server
    photo3d_server/metashape_job.py   script eseguito DENTRO Metashape (Python 3.9)
    tests/
  docs/superpowers/specs/
```

## Componenti

### App iOS

Target iOS 17, SwiftUI, Swift 6. UI in italiano.

- **Photo3DCore** (Swift Package, dipendenze solo Foundation, testabile con `swift test` su Mac)
  - `CaptureSession`: `id (UUID)`, `name`, `createdAt`, `preset`, `photos: [PhotoRecord]`,
    `localStatus` (`capturing | captured | uploading | uploaded`), `serverStatus?`.
  - `PhotoRecord`: `filename` (`IMG_0001.jpg`…), `byteCount`.
  - `ProcessingPreset`: `preview | medium | high` (raw value inviato al server).
  - `ServerStatus` (decodifica di `GET /api/sessions/{id}`): `status`, `progress`,
    `stage`, `photoCount`, `photos: [name: size]`, `error?`, `outputs?`.
  - `ServerEndpoint`: `host`, `port` → `baseURL`.
  - `ServerClient`: costruisce le `URLRequest` per ogni endpoint; l'esecuzione passa da
    un protocollo `HTTPTransport` (implementazione reale con `URLSession`, mock nei test).
  - `UploadPlanner`: dato l'elenco locale e il manifest del server, calcola le foto ancora
    da caricare (nome mancante o dimensione diversa) → ripresa upload idempotente.
- **App** (`ios/Photo3D/`)
  - `Photo3DApp.swift` — entry point, inietta `SessionStore`, `ServerDiscovery`.
  - `Store/SessionStore.swift` — persistenza in `Documents/Sessions/<id>/session.json` +
    `photos/`. Cartella esposta in Files (`UIFileSharingEnabled`) come fallback via cavo.
  - `Capture/CameraService.swift` — `AVCaptureSession`, camera grandangolare posteriore
    fisica, `videoZoomFactor` **bloccato a 1x** per tutta la sessione (nessun gesto di zoom,
    nessun cambio lente automatico, correzione content-aware della distorsione disattivata:
    la focale deve essere identica in ogni scatto), `AVCapturePhotoOutput` a dimensione
    massima supportata, codec JPEG, priorità qualità; rotazione corretta via
    `AVCaptureDevice.RotationCoordinator`; scrive `fileDataRepresentation()` su disco.
  - `Capture/CameraPreview.swift` — `UIViewRepresentable` per `AVCaptureVideoPreviewLayer`.
  - `Capture/CaptureView.swift` — anteprima a schermo intero, pulsante scatto, contatore,
    ultima miniatura, pulsante "Fine".
  - `Transfer/ServerDiscovery.swift` — `NWBrowser` su `_photo3d._tcp`, risolve
    host/porta; espone `discovered: [ServerEndpoint]` + endpoint manuale da Settings.
  - `Transfer/UploadManager.swift` — per sessione: `POST /api/sessions`, `GET` manifest,
    upload sequenziale delle foto mancanti con `URLSession.upload(for:fromFile:)`,
    progresso (n/N), retry con backoff (3 tentativi), poi `POST …/finish`. Se l'app va in
    background gli upload si fermano e riprendono da dove erano al prossimo "Invia".
  - `Sessions/SessionListView.swift` — elenco sessioni, indicatore server
    (trovato/non trovato, cartella radice sul Mac), "Nuova sessione", ingranaggio.
  - `Sessions/NewSessionSheet.swift` — nome (default data/ora) e preset.
  - `Sessions/SessionDetailView.swift` — griglia miniature, "Invia al Mac" con barra di
    progresso, stato server (polling ogni 3 s finché `queued|processing`), esito
    (percorso output o errore), "Elimina dal dispositivo" (mai automatica).
  - `Settings/SettingsView.swift` — server: automatico (Bonjour) o manuale host:porta;
    preset di default.
  - `Info.plist`: `NSCameraUsageDescription`, `NSLocalNetworkUsageDescription`,
    `NSBonjourServices = [_photo3d._tcp]`, `UIFileSharingEnabled`,
    `LSSupportsOpeningDocumentsInPlace`.

### Server Mac

Python 3.13 gestito da uv. Avvio: `cd mac && uv run photo3d-server [--root DIR] [--port 8765]`.

- `config.py` — `Settings`: `root` (arg `--root` / env `PHOTO3D_ROOT` / autodetect: primo
  volume in `/Volumes` diverso dal disco di sistema e scrivibile, altrimenti
  `~/Pictures/Photo3D`), `port` (default 8765), `metashape_app`
  (default `/Applications/MetashapePro.app/Contents/MacOS/MetashapePro`), `service_name`
  (hostname del Mac).
- `storage.py` — `SessionStorage`: cartella sessione `<root>/<YYYY-MM-DD_HHMMSS>_<slug>/`
  con `photos/`, `session.json` (metadati + stato + progresso), `metashape/` (`.psx`,
  export, `log.txt`). Scrittura atomica di `session.json`. Manifest = elenco `photos/`
  con dimensioni. Le foto sono scritte prima in `.part` e poi rinominate.
- `api.py` — FastAPI:
  - `GET  /api/health` → `{name, version, root, metashapeAvailable}`
  - `GET  /api/sessions` → elenco riassuntivo
  - `POST /api/sessions` `{id, name, createdAt, preset, device}` → 201 (o 200 se esiste già)
  - `GET  /api/sessions/{id}` → stato completo (vedi `ServerStatus`)
  - `PUT  /api/sessions/{id}/photos/{filename}` corpo = JPEG → `{filename, byteCount}`;
    idempotente (sovrascrive). Solo nomi `[A-Za-z0-9_.-]+\.jpe?g`.
  - `POST /api/sessions/{id}/finish` `{expectedPhotoCount}` → 409 se il conteggio non
    corrisponde, altrimenti stato `queued` e enqueue.
- `bonjour.py` — registra `_photo3d._tcp` con `zeroconf` (TXT: `root`, `version`).
- `queue.py` — `ProcessingQueue`: thread worker, una sessione alla volta; per ogni job
  lancia `MetashapePro -r metashape_job.py --session DIR --preset P`, legge stdout riga
  per riga, interpreta le righe `PROGRESS <stage> <pct>` aggiornando `session.json`,
  salva tutto in `metashape/log.txt`; exit code ≠ 0 → `failed` con ultime righe di log.
  All'avvio del server, le sessioni trovate in stato `queued|processing` vengono rimesse
  in coda. Il runner del subprocess è iniettabile (fake nei test).
- `metashape_job.py` — script **compatibile Python 3.9** (gira dentro Metashape):
  argomenti `--session`, `--preset`; pipeline:
  `addPhotos → matchPhotos → alignCameras → buildDepthMaps → buildModel → buildUV →
  buildTexture → save .psx → exportModel OBJ (+texture JPEG)`; stampa
  `PROGRESS <stage> <pct>` tramite le callback `progress=`; scrive
  `metashape/result.json` (`cameras aligned/total`, `faces`, `outputs`). Preset:

  | preset  | matchPhotos downscale | depth maps downscale | face_count |
  |---------|-----------------------|----------------------|------------|
  | preview | 4                     | 8                    | Low        |
  | medium  | 2                     | 4                    | Medium     |
  | high    | 1                     | 2                    | High       |

- `__main__.py` — CLI (argparse), avvia uvicorn + bonjour + queue, log su stdout.

### Stati di una sessione (lato server)

`created → uploading → queued → processing → done | failed`

(`uploading` = ha ricevuto almeno una foto; `finish` porta a `queued`).
L'app mostra `serverStatus` + `stage`/`progress` durante `processing`.

## Flusso dati

1. Utente: "Nuova sessione" → nome + preset → CaptureView. Ogni scatto salva
   `Documents/Sessions/<id>/photos/IMG_nnnn.jpg` e aggiorna `session.json`.
2. "Fine" → stato `captured`. Nel dettaglio: "Invia al Mac".
3. UploadManager: `POST /api/sessions` (idempotente) → `GET` manifest → `UploadPlanner`
   → `PUT` foto mancanti in sequenza → `POST finish {expectedPhotoCount}`.
4. Server: `queued` → worker → `processing` (progresso da stdout) → `done` con output in
   `<root>/<sessione>/metashape/` (`project.psx`, `model.obj`, `model.jpg`, `log.txt`).
5. App: polling stato; mostra "Completato — <root>/<sessione>/metashape/model.obj".

## Gestione errori

- Server non trovato: indicatore rosso, pulsante "Invia" disabilitato, hint per
  impostare host manuale.
- Upload interrotto (rete/background): stato resta `uploading` in locale; nuovo tap su
  "Invia" riprende dalle foto mancanti (manifest). Ogni PUT ha 3 tentativi con backoff.
- `finish` con conteggio errato → 409: l'app riesegue il sync manifest e riprova.
- Metashape fallisce (poche foto allineate, memoria, licenza): stato `failed` + coda di log
  nell'app e in `metashape/log.txt`; la sessione può essere rilanciata con
  `POST finish` di nuovo (rimessa in coda).
- SSD non montato all'avvio: il server usa il fallback e lo scrive in `/api/health` e a
  log; l'app mostra la cartella radice corrente.
- Spazio su disco: il server rifiuta `POST /api/sessions` con 507 se lo spazio libero
  nella radice è < 2 GB.

## Test

- **Photo3DCore** (`swift test`): codifica/decodifica modelli, costruzione richieste di
  `ServerClient` (metodo, path, header, body), `UploadPlanner` (mancanti, dimensioni
  diverse, tutto caricato), `ServerEndpoint.baseURL`.
- **Server** (`pytest`): storage (creazione cartella, manifest, scrittura atomica),
  API con `TestClient` (crea, PUT foto, manifest, finish 409/200, nomi file non validi,
  507 spazio), queue con runner finto (parsing `PROGRESS`, exit ≠ 0 → failed, ripresa
  delle sessioni `queued` all'avvio), `metashape_job` (selezione preset, parsing
  argomenti — importato con modulo `Metashape` finto) + `py_compile` con il Python 3.9
  di Metashape.
- **Build iOS**: `xcodegen generate` + `xcodebuild build` per iOS Simulator (la camera
  non funziona in simulatore; verifica solo la compilazione). Il test end-to-end con
  Metashape reale va fatto a mano dal Mac con foto vere.

## Fuori scopo (v1)

- Pose camera ARKit/LiDAR come reference in Metashape.
- Upload in streaming durante lo scatto e upload in background (URLSession background).
- Interfaccia web sul Mac; più sessioni in elaborazione in parallelo.
- Marker, scala, maschere, GCP.
