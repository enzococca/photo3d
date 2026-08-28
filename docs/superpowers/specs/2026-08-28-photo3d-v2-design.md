# Photo3D v2 — nuove funzioni

Data: 2026-08-28. Estende [2026-08-28-photo3d-design.md]. Rami: `features-v2`.

## Obiettivo

Sei funzioni nuove, in ordine di realizzazione (ognuna lascia l'app compilabile e installabile):

1. **Album + HEIC→JPG** — scegliere foto esistenti dalla libreria, non solo scattarle;
   conversione automatica HEIC (e altri formati) in JPEG conservando l'EXIF.
2. **Inglese** — UI localizzata IT + EN, segue la lingua di sistema, con override
   (Sistema / Italiano / English) nelle Impostazioni.
3. **Scelta cartella sul Mac** — per sessione: scegliere tra le destinazioni offerte dal
   server (volumi scrivibili + ~/Pictures) **oppure** digitare un percorso libero, più un
   nome sottocartella.
4. **Nuvola con confidenza + maschere (tocco) + export** — la pipeline costruisce la
   nuvola densa con confidenza; le maschere SAM2 (punto scelto toccando l'oggetto
   nell'app) tengono solo l'oggetto; export di OBJ+texture e della nuvola PLY.
5. **Condivisione** — a fine elaborazione l'app scarica OBJ+MTL+texture (zip) dal Mac e
   apre il foglio di condivisione iOS (AirDrop, File, Mail…).

## Decisioni prese

- **Maschera = tocco nell'app**: l'utente tocca l'oggetto su una foto di riferimento
  (la mediana della sessione). Si salva un punto normalizzato `objectPoint (x,y)` in
  [0,1] nello spazio **immagine raddrizzata EXIF**. Il server usa quel punto come prompt
  positivo SAM2 su ogni foto (angoli come negativi). Se l'utente non tocca, default =
  centro (0.5, 0.5). Toggle `useMasks` per sessione (default acceso).
- **Cartella**: il server offre un elenco di destinazioni (`GET /api/destinations`);
  l'app sceglie una destinazione **o** digita un percorso, più `subfolder`. Il percorso
  effettivo è inviato nel corpo di `POST /api/sessions` come `destination` (assoluto) +
  `subfolder`. Il server valida: esiste/creabile, scrivibile, spazio ≥ 2 GB.
- **Condivisione**: `GET /api/sessions/{id}/export.zip` → zip con `model.obj`, `model.mtl`,
  `model.jpg`. L'app scarica in un file temporaneo e apre `UIActivityViewController`.
- **SAM2 sul server** (Python 3.13): extra opzionale `masks` (torch + ultralytics).
  Pesi default `…/Lagoi2026/scripts/maschere/sam2.1_s.pt` (config `PHOTO3D_SAM_WEIGHTS`),
  device MPS→CPU. Se l'extra o i pesi mancano e `useMasks` è on: la sessione va in
  `failed` con messaggio chiaro (niente reconstruction senza maschere richieste).

## Orientamento EXIF (punto critico)

Metashape legge la foto e le applica l'orientamento EXIF; alla maschera file-based applica
lo **stesso** orientamento. Quindi le maschere si salvano in **pixel raw** (come gli script
Lagoi). Il tocco però arriva nello spazio raddrizzato. Il passo maschere quindi, per ogni
foto: legge l'orientamento EXIF → `exif_transpose` a pixel dritti → SAM2 col punto
normalizzato dritto → maschera dritta → **anti-trasforma** all'orientamento raw → salva.
Così l'orientamento che Metashape riapplica riporta tutto in registro. Helper
`orient.py` con le 8 casistiche + test.

## Modifiche per componente

### Photo3DCore (Swift, testato su Mac)
- `CaptureSession`: aggiungi `objectPoint: NormalizedPoint?`, `useMasks: Bool = true`,
  `destination: String?`, `subfolder: String?`, `source: PhotoSource` per foto (camera/album).
  `PhotoRecord` invariato. `NormalizedPoint(x,y)` Codable in [0,1].
- `ServerModels`: `ServerStatus` aggiunge `pointCloud?`, `masksCovered?`; nuova
  `Destination(path, label, kind, freeBytes, writable)`; `ServerHealth` aggiunge
  `masksAvailable: Bool`.
- `CreateSessionBody`: aggiunge `useMasks`, `objectPoint`, `destination`, `subfolder`.
- `ServerClient`: `destinationsRequest()/destinations()`, `exportRequest(sessionID:)`,
  builder aggiornato di create. Tutti i builder restano puri e testati.
- Nuovo `HEICConverter` NON in Core (usa ImageIO/UIKit, sta nell'app).

### App iOS
- `Capture/PhotoImporter.swift` — `PHPickerViewController` (multipla), per ogni risultato
  carica i dati, converte in JPEG **conservando EXIF** con ImageIO
  (`CGImageDestination`, tipo `public.jpeg`, copia le proprietà, forza focale se presente),
  salva nella sessione via `SessionStore.addPhoto`. HEIC, JPEG, PNG → sempre JPEG.
- `Capture/HEICConverter.swift` — `convertToJPEG(data:) -> Data?` con ImageIO, preserva
  il dizionario proprietà (EXIF/TIFF/GPS), qualità 0.92. Se già JPEG lo ripassa invariato.
- `Sessions/NewSessionSheet.swift` — toggle "Isola l'oggetto (maschere)"; scelta iniziale
  destinazione; sorgente foto (Scatta / Dalla libreria).
- `Sessions/ObjectPointPicker.swift` — mostra la foto mediana, tocco → `objectPoint`
  (mirino sul punto). Accessibile dal dettaglio prima dell'invio quando `useMasks`.
- `Sessions/SessionDetailView.swift` — sezione "Oggetto" (tocco), sezione "Destinazione"
  (picker destinazioni + campo percorso + sottocartella), pulsante "Aggiungi da libreria",
  a fine lavoro "Condividi modello (OBJ)".
- `Sessions/DestinationPicker.swift` — carica `GET /api/destinations`, lista + campo libero.
- `Transfer/ModelSharer.swift` — scarica `export.zip` in tmp, `UIActivityViewController`.
- `Settings/SettingsView.swift` — lingua (Sistema/Italiano/English) + preset default.
- **Localizzazione**: `Localizable.xcstrings` (String Catalog) IT+EN; override lingua via
  `UserDefaults `AppleLanguages`` impostato da `AppSettings.language`.
- Info.plist: `NSPhotoLibraryUsageDescription`.

### Server (Python 3.13)
- `config.py` — `sam_weights` (env `PHOTO3D_SAM_WEIGHTS`, default percorso Lagoi),
  `masks_available` (torch+ultralytics importabili **e** pesi presenti). `destinations()`.
- `storage.py` — `create(...)` accetta `destination` (root effettiva) e opzioni
  (`use_masks`, `object_point`, `subfolder`); la sessione può stare fuori dalla root di
  default. `session.json` porta i nuovi campi. Nuovo: cartella `masks/`.
- `api.py`:
  - `GET /api/destinations` → `[Destination]` (volumi esterni scrivibili + ~/Pictures +
    root corrente), con `freeBytes`.
  - `POST /api/sessions` — corpo esteso; valida `destination` (creabile/scrivibile/spazio).
  - `GET /api/sessions/{id}/export.zip` → zip di `metashape/model.obj|mtl|jpg`.
  - health aggiunge `masksAvailable`.
- `masks.py` — `generate_masks(session_dir, object_point, weights, log)`:
  carica SAM2, per ogni foto in `photos/` → orientamento → dritto → SAM2(point) → maschera
  dritta → raw → `masks/<stem>.png` (bianco=oggetto). Report coperture. Import lazy di
  torch/ultralytics (test con fake). `orient.py` per le trasformazioni.
- `queue.py` — prima di Metashape, se `use_masks`: esegue il passo maschere in-process
  (py3.13) e aggiorna stage `masks`; poi lancia Metashape.
- `metashape_job.py` — se esiste `masks/`: `generateMasks(MaskingModeFile, Replacement)`,
  `matchPhotos(filter_mask=True, mask_tiepoints=True)`; sempre `buildPointCloud(
  source_data=DepthMapsData, point_colors=True, point_confidence=True)` prima del modello;
  `buildModel(source_data=DepthMapsData, ...)`; export `model.obj` + `pointcloud.ply`
  (`exportPointCloud(..., save_point_confidence=True)`); `result.json` aggiunge
  `pointCloud`, `masksCovered`.

## Stati / pipeline (aggiornati)

`created → uploading → queued → processing(masks → matchPhotos → alignCameras →
buildDepthMaps → buildPointCloud → buildModel → buildUV → buildTexture → export) →
done | failed`.

## Test

- Core: nuovi campi Codable, builder create con opzioni, `destinations` decode, export
  request path.
- Server: `orient` (8 casi round-trip), `destinations` (volumi finti), API create con
  destination/subfolder + validazioni (percorso non scrivibile → 400, spazio → 507),
  export.zip (contenuto), `masks.generate_masks` con SAM2 finto e foto ruotate, `queue`
  esegue il passo maschere (fake), `metashape_job` chiama buildPointCloud con confidence e
  generateMasks quando c'è `masks/` (Metashape finto).
- App: build simulatore; conversione HEIC verificata su un HEIC campione (EXIF preservato).

## Fuori scopo v2

- Pulizia interattiva della nuvola nell'app (le maschere + confidenza fanno la pulizia).
- Scala metrica/marker, registrazione multi-lato (come negli script Lagoi avanzati).
- Anteprima 3D del modello nell'app.
