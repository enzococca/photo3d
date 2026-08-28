# Photo3D

Fotogrammetria con iPhone/iPad + Mac + Agisoft Metashape Pro.

1. **App iOS `Photo3D`** — crei una sessione, scatti le foto attorno all'oggetto (zoom bloccato a 1×), le invii al Mac.
2. **Server Mac `photo3d-server`** — riceve le foto, le salva (SSD esterno o Mac), le elabora in Metashape e ti mostra lo stato nell'app.

## Requisiti

- macOS con **Agisoft Metashape Professional** in `/Applications/MetashapePro.app` (licenza attiva).
- [uv](https://docs.astral.sh/uv/) (`brew install uv`) — gestisce Python e dipendenze del server.
- Xcode 16+ per compilare l'app; iPhone/iPad con iOS 17+.
- iPhone e Mac sulla **stessa rete Wi‑Fi**.

## Server sul Mac

```bash
cd mac
uv run photo3d-server                      # radice automatica: SSD esterno o ~/Pictures/Photo3D
uv run photo3d-server --root /Volumes/extesione4T/Photo3D
uv run photo3d-server --port 9000 --name "Mac studio"
```

All'avvio stampa la cartella usata e l'indirizzo. Il servizio viene annunciato in rete come `_photo3d._tcp`, l'app lo trova da sola. La variabile `PHOTO3D_ROOT` equivale a `--root`.

Ogni sessione finisce in `<root>/<data>_<nome>/`:

```
photos/          foto JPEG ricevute
session.json     stato (created → uploading → queued → processing → done | failed)
metashape/       project.psx, model.obj + model.mtl + model.jpg, log.txt, result.json
```

Preset (scelti nell'app): `preview` (veloce), `medium`, `high` (lento, massima qualità). Pipeline: allineamento → mappe di profondità → mesh → UV → texture → export OBJ.

Per rilanciare a mano una sessione:

```bash
PHOTO3D_SESSION_DIR="/Volumes/extesione4T/Photo3D/2026-08-28_143012_vaso" PHOTO3D_PRESET=high \
  /Applications/MetashapePro.app/Contents/MacOS/MetashapePro -r mac/photo3d_server/metashape_job.py
```

### Wi‑Fi lenta (hotel, uffici, reti 2,4 GHz affollate)

Il trasferimento passa dal router: se la Wi‑Fi è scadente, le foto da 5–10 MB arrivano a pochi Mbit/s. Due modi per aggirarla:

- **Hotspot personale dell'iPhone**: attivalo e collega il Mac alla rete dell'iPhone (link diretto, di solito 5 GHz). Riavvia `photo3d-server` dopo il cambio di rete.
- **Cavo USB**: iPhone collegato al Mac con Hotspot personale attivo → in Impostazioni di Rete del Mac compare «iPhone USB». Il server annuncia tutti gli indirizzi del Mac, quindi l'app trova la via del cavo da sola (oppure imposta a mano, nelle Impostazioni dell'app, l'IP mostrato dal server per quell'interfaccia).

L'upload continua in background anche a schermo bloccato; se chiudi l'app dallo switcher riprende da dove era al prossimo avvio.

Test: `cd mac && uv run pytest -q`.

## App iOS

```bash
cd ios
xcodegen generate          # solo se hai modificato project.yml (brew install xcodegen)
open Photo3D.xcodeproj
```

In Xcode: seleziona il target `Photo3D` → *Signing & Capabilities* → scegli il tuo Team, collega l'iPhone e premi Run. Al primo avvio concedi **Fotocamera** e **Rete locale**.

Uso:
1. `+` → nome e qualità → **Inizia a scattare**. Gira attorno all'oggetto con scatti ogni 10–15°, sovrapposizione ≥ 60%. Lo zoom è fisso a 1× per tutta la sessione (stessa focale in ogni foto).
2. **Fine** → apri la sessione → **Invia al Mac** (riprende da dove era se si interrompe).
3. Lo stato Metashape (coda, fase, percentuale, esito) compare nella stessa schermata; a fine lavoro trovi il percorso del modello.

Le foto restano anche sull'iPhone (visibili in File › Photo3D) finché non usi **Elimina dal dispositivo**.

Test del package: `cd ios/Photo3DCore && swift test`.

## Struttura

```
mac/photo3d_server/   server FastAPI, coda, script Metashape
ios/Photo3DCore/      Swift Package: modelli, client HTTP (testato su Mac)
ios/Photo3D/          app SwiftUI
docs/superpowers/     spec e piano
```
