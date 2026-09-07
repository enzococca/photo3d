# Photo3D

Fotogrammetria con iPhone/iPad + Mac + Agisoft Metashape Pro.

**[📖 Guida di campo](https://enzococca.github.io/photo3d-guida/)** — installazione e uso passo passo, per chi usa Photo3D senza doverne conoscere le viscere ([anche in Markdown](docs/GUIDA.md) · [English](https://enzococca.github.io/photo3d-guida/en.html)).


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

## Server su Windows

Il server è Python puro e gira anche su Windows (Metashape Pro per Windows o WebODM/Docker
come motore; SAM2 usa la GPU NVIDIA se c'è, altrimenti la CPU). Pacchetto pronto:

```bash
scripts/package-windows.sh        # crea build/Photo3DServer-Windows.zip
```

Chi lo riceve: scompatta, tasto destro su `avvia-server.ps1` → *Esegui con PowerShell*
(istruzioni complete in `LEGGIMI.md` dentro lo zip). Non ancora collaudato su una macchina
Windows reale: alla prima prova su hardware vero, segnala cosa non torna.

## App Android (companion per i tester)

In `android/` c'è la versione Android (Kotlin + Compose): scatto con **zoom bloccato a 1×**,
importazione dalla galleria, scoperta del server in rete (o indirizzo manuale), scelta motore,
tocco dell'oggetto per le maschere, invio con avanzamento, stato e condivisione del modello (zip).
Non ha (ancora): visore 3D, profili, scala col tocco, GCP.

```bash
cd android && ./gradlew assembleDebug   # -> app/build/outputs/apk/debug/app-debug.apk
```

L'APK di debug si installa direttamente ("consenti da origini sconosciute"); copia pronta in
`build/Photo3D-Android-debug.apk`. Serve un JDK 21 (Gradle usa il JBR di Android Studio,
vedi `android/gradle.properties`).

## Da fuori rete: tunnel HTTPS

Per usare l'app lontano dal Mac (LTE, altra rete) senza aprire porte:

```bash
scripts/tunnel.sh        # stampa URL https://…trycloudflare.com + token
```

La prima volta genera `~/.photo3d_token` (poi riavvia il server, che da quel momento
esige `Authorization: Bearer <token>` su tutta l'API). Nell'app: Impostazioni →
Manuale → incolla l'URL del tunnel come indirizzo e il token nel campo dedicato.
L'URL cambia a ogni avvio del tunnel (indirizzo fisso = "named tunnel" con un
dominio su Cloudflare).

### Alternativa: Tailscale (URL stabile)

`scripts/tailscale.sh` espone il server con **Funnel** su un indirizzo che NON cambia
(`https://<mac>.<tailnet>.ts.net`). Una tantum: `brew install --cask tailscale`, apri
Tailscale.app e accedi; la prima volta abilita HTTPS/Funnel dal link che il comando
stampa. Stesso token del tunnel (`~/.photo3d_token`). In più, coi dispositivi nello
stesso tailnet (app Tailscale su iPhone/iPad), il Mac è raggiungibile in VPN privata
anche senza Funnel: indirizzo `http://<ip-100.x>:8765`.

## Server su Linux

Il server gira su Linux ed è lì che rende di più: Metashape Pro ha la versione Linux e
**NodeODM in Docker può usare la GPU NVIDIA** (`--gpus all`), come pure le maschere SAM2.

```bash
scripts/package-linux.sh                  # crea build/Photo3DServer-Linux.tar.gz
# sulla macchina Linux:
tar xzf Photo3DServer-Linux.tar.gz && cd Photo3DServer-Linux
bash scripts/install-linux.sh
```

L'installatore copia il server in `~/photo3d`, prepara l'ambiente con `uv`, genera il token
e registra il servizio **systemd** `photo3d` (avvio all'accensione, riavvio in caso di errore).
Comandi: `systemctl status photo3d`, `journalctl -u photo3d -f`. I dischi esterni montati in
`/media/<utente>`, `/run/media/<utente>` o `/mnt` sono proposti come cartelle di salvataggio.

## Motore alternativo: WebODM/ODM (gratuito)

Ogni sessione può essere elaborata da **Metashape** (default) o da **OpenDroneMap** — utile
per la topografia col drone o su Mac senza licenza Metashape. Si sceglie alla creazione
della sessione ("Motore di elaborazione").

Serve un NodeODM in ascolto (Docker, una volta sola):

```bash
docker run -d -p 3000:3000 --name nodeodm --restart unless-stopped opendronemap/nodeodm
```

Motore gratuito per gli oggetti, senza Docker: `photo3d-server --installa-motore open`

Il server lo cerca su `http://127.0.0.1:3000` (cambia con `PHOTO3D_ODM_NODE`). Cosa passa a ODM:
le foto, le maschere SAM2 (convenzione `_mask.png`) e, se c'è, `gcp_list.txt`.

- **Topografia / GCP**: nella sessione (motore ODM) il bottone "Punti di controllo (GCP)…"
  accetta il formato ODM: prima riga il sistema di riferimento (`EPSG:32633`), poi
  `X Y Z pixelX pixelY nomefoto` per punto. Con GPS nelle foto (drone) la georeferenziazione
  è comunque automatica.
- **Limiti**: la scala col tocco/stecca/target e la fusione di due sessioni restano solo
  Metashape; su Mac ODM gira in Docker solo CPU (più lento).

## Piano di volo del drone (pianificatore web)

Il server serve anche il pianificatore dei voli: `http://127.0.0.1:8765/piano` (bottone
**Pianifica il volo…** nella finestra Mac e in quella Windows/Linux). Blocchi a griglia, anelli e
percorsi importati da KML/KMZ/GeoJSON; per ogni blocco scatti, minuti, batterie, tratte, GSD e
cadenza della camera, con un interruttore per accenderlo o spegnerlo. I piani salvati finiscono in
`<root>/piani/<nome>/` (JSON, KML, GeoJSON, zip dei KMZ per tratta, scritti come li scrive DJI Fly:
li volano Mini 4 Pro, Mini 5 Pro, Air 3/3S, Mavic 3 e 4 Pro, copiati nel telecomando) e l'app
Android li scarica con **Piano dal server**. API: `POST /api/piano/calcola`,
`POST /api/piano/importa`, `POST /api/piano/esporta/{kml,geojson,kmz,plan,mavlink,litchi}` (con `?tratta=N` il file
della singola tratta), `POST /api/piano/dji-fly/{tratte,copia,zip}`, `GET /api/piano/dji-fly/cartelle`,
`GET/PUT/DELETE /api/piani/{id}`. I formati per gli altri droni (QGroundControl, Parrot, Litchi) sono in
`formati_volo.py`, la copia nel telecomando in `dji_fly.py`.
La logica è in `mac/photo3d_server/piano_volo.py`, gemella di `Missione.kt` nell'app Android.

## App iOS

```bash
cd ios
xcodegen generate          # il progetto non e' nel repo: lo genera project.yml (brew install xcodegen)
open Photo3D.xcodeproj
```

In Xcode: seleziona il target `Photo3D` → *Signing & Capabilities* → scegli il tuo Team, collega l'iPhone e premi Run. Al primo avvio concedi **Fotocamera** e **Rete locale**.

Uso:
1. `+` → nome e qualità → **Inizia a scattare**. Gira attorno all'oggetto con scatti ogni 10–15°, sovrapposizione ≥ 60%. Lo zoom è fisso a 1× per tutta la sessione (stessa focale in ogni foto).
2. **Fine** → apri la sessione → **Invia al Mac** (riprende da dove era se si interrompe).
3. Lo stato Metashape (coda, fase, percentuale, esito) compare nella stessa schermata; a fine lavoro trovi il percorso del modello.

### Scala metrica

Il modello esce in metri se dai al server una misura reale. Tre modi, nella schermata della sessione:

- **Tocca due punti** su una foto (barra "Imposta la scala") e scrivi la distanza in mm — il modo piu' preciso, vince sugli altri.
- **Stecca a scacchi**: attiva "Trova la stecca da solo" e indica la lunghezza della stecca (default 130 mm); il server la cerca nelle foto.
- **Target codificati** Metashape (cerchi a 12 bit, stampali dal menu Tools di Metashape): indica la distanza tra due target.

La scala si puo' aggiungere anche dopo l'elaborazione: "Applica la scala (rielabora)". L'esito (fattore applicato) compare nello stato della sessione.

### Unire due sessioni

Per un oggetto ripreso in due posizioni (in piedi + capovolto): elabora le due sessioni, poi
**Unisci con un'altra sessione…** nella schermata di una delle due. Due metodi:

- **maschere** (consigliato con le maschere attive): un unico chunk, l'aggancio ignora lo sfondo incoerente tra le posizioni;
- **chunk allineati**: due chunk allineati e fusi da Metashape (alignChunks + mergeChunks).

Nasce una sessione nuova con tutte le foto; le maschere delle sorgenti vengono riusate senza ricalcolarle.

Le foto restano anche sull'iPhone (visibili in File › Photo3D) finché non usi **Elimina dal dispositivo**.

Test del package: `cd ios/Photo3DCore && swift test`.

## Distribuzione

### Server sul Mac: `Photo3D Server.app`

App con finestra **e** icona nella barra dei menu: bottone **Avvia/Ferma**, semaforo di stato,
cartella di salvataggio, indirizzi + **QR da inquadrare con l'iPhone**, e un bottone per installare
il riconoscimento oggetto solo quando serve.

```bash
cd mac-app
xcodegen generate
xcodebuild -project Photo3DServer.xcodeproj -scheme Photo3DServer -configuration Release \
  -derivedDataPath build build
open build/Build/Products/Release/Photo3DServer.app
```

L'app si porta dietro il server Python (1,5 MB). Al primo avvio prepara da sola l'ambiente in
`~/Library/Application Support/Photo3D` usando `uv` (lo scarica se non c'è): pochi secondi e ~35 MB.
Il **riconoscimento oggetto (SAM2)** si installa con il bottone: ~1 GB di torch + 88 MB di modello,
solo se lo vuoi. Diario tecnico in `~/Library/Application Support/Photo3D/app.log`.

Per darla ad altri Mac senza avvisi serve un certificato **Developer ID Application** (da creare nel
portale Apple) e la notarizzazione: non ancora fatto, per ora l'app gira sul Mac che la compila.

### App iOS: TestFlight

```bash
scripts/testflight.sh            # crea build/export/Photo3D.ipa
scripts/testflight.sh --upload   # e lo carica su App Store Connect
```

Prima volta, da fare una sola volta nel tuo account sviluppatore (non posso farlo io):

1. registra il bundle id `com.enzo.photo3d` nel team 668967U5LQ;
2. crea la scheda dell'app in App Store Connect;
3. crea una chiave API (Utenti e accessi › Integrazioni › chiavi App Store Connect), salva il file
   `.p8` in `~/.appstoreconnect/private_keys/` e imposta `ASC_KEY_ID` e `ASC_ISSUER_ID`.

Senza chiave API puoi caricare l'ipa trascinandolo in **Transporter.app**. Poi in TestFlight inviti
chi vuoi: installano dall'app TestFlight, senza cavo, e ricevono gli aggiornamenti da soli.

## Rilasciare una versione

```bash
scripts/rilascia.sh v1.2.0 "cosa cambia"
```

Un comando solo: spinge il tag, aspetta che GitHub compili exe, deb e APK, poi costruisce
**firma e notarizza il DMG macOS** su questo Mac e lo allega alla Release. Il DMG non può
uscire dalla CI (serve il certificato Developer ID locale), quindi passa sempre da qui.

## Pacchetti automatici (GitHub Actions)

Con il repository su GitHub, `.github/workflows/build.yml` compila su macchine vere:

| Job | Risultato |
|---|---|
| `windows` | `photo3d-server.exe` (PyInstaller) + script PowerShell, in uno zip |
| `linux` | eseguibile + `photo3d-server_<ver>_<arch>.deb` con servizio systemd (compilato dentro Debian 12 per compatibilità glibc) |
| `android` | `app-debug.apk` |

Si lancia a mano (Actions → *Pacchetti* → Run workflow) oppure con un tag `v*`, che crea
anche la **Release** con tutti i file allegati. L'eseguibile non include SAM2/torch: le
maschere restano un extra da installare a parte. Il DMG macOS resta locale
(`scripts/release-macapp.sh`): richiede certificato Developer ID e notarizzazione.

## Struttura

```
mac/photo3d_server/   server FastAPI, coda, maschere SAM2, script Metashape
mac-app/              app macOS che avvia il server con un bottone
ios/Photo3DCore/      Swift Package: modelli, client HTTP (testato su Mac)
ios/Photo3D/          app SwiftUI
scripts/testflight.sh archivio e caricamento su TestFlight
docs/superpowers/     spec e piani
```
