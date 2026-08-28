# Distribuzione Photo3D — design

Data: 2026-08-28. Decisioni prese con l'utente: TestFlight per iOS, app Mac con finestra **e**
icona nella barra dei menu, firma Developer ID rimandata.

## Il problema

Oggi il server si avvia solo da terminale (`cd mac && uv run photo3d-server`) e l'app iOS si installa
solo via cavo. Serve: un'app Mac che si avvia con un bottone e si porta dietro il suo Python, con il
riconoscimento oggetto (SAM2/torch) **opzionale**; e un modo per installare l'app iOS su altri
dispositivi senza cavo.

## Numeri che vincolano il progetto (misurati)

| Cosa | Peso |
|---|---|
| Dipendenze server base (FastAPI, uvicorn, zeroconf, Pillow…) | ~35 MB |
| Con SAM2 (torch 479 MB + opencv 125 MB + …) | ~976 MB |
| Pesi SAM2 `sam2.1_s.pt` | 88 MB |
| Binario `uv` | 40 MB (singolo file, sa installarsi anche Python) |

Conseguenza: **torch non può stare nel pacchetto**. Va installato su richiesta, con un bottone.

## Architettura

```
Photo3DServer.app  (SwiftUI, macOS 14+, NON sandboxed)
├── finestra "Photo3D Server"      stato, Avvia/Ferma, cartella, indirizzi + QR, log, maschere
├── icona barra dei menu           semaforo + Avvia/Ferma + apri finestra
└── Resources/photo3d_server/      sorgente Python + pyproject.toml (copiati dal repo a build time)
        ↓ al primo avvio
~/Library/Application Support/Photo3D/
├── uv                             scaricato se non presente nel sistema
├── project/                       copia del sorgente + venv creato da uv
└── weights/sam2.1_s.pt            scaricato solo con "Installa riconoscimento oggetto"
```

Un solo meccanismo di installazione (uv) per base e maschere: niente PyInstaller, aggiornamenti
banali (si sostituisce il sorgente nelle Resources).

## Componenti (app Mac)

- `PythonEnvironment` — trova `uv` (PATH, Homebrew, Application Support) o lo scarica dal sito
  ufficiale; copia il sorgente dal bundle a `Application Support/Photo3D/project`; `prepareBase()`
  = `uv sync`; `installMasks()` = `uv sync --extra masks` + scarica i pesi SAM2 se mancano;
  `state`: `notReady | preparing(String) | ready | failed(String)`. Espone `masksInstalled`.
- `ServerController` — lancia `uv run photo3d-server --root … --port …`, legge stdout riga per riga
  (banner, indirizzi, log), `status`: `stopped | starting | running(addresses) | failed(String)`;
  `start()`, `stop()`, riavvio quando cambiano cartella/porta. Ferma il processo all'uscita dell'app.
- `AppSettings` (Mac) — cartella di salvataggio (default: come il server, SSD se montato), porta
  (8765), avvio automatico del server all'apertura dell'app.
- `ServerWindow` — semaforo + indirizzo, **Avvia/Ferma**, "Cambia cartella…" (NSOpenPanel),
  QR dell'indirizzo per l'iPhone, riquadro Metashape (trovato/non trovato), sezione **Riconoscimento
  oggetto**: stato (installato / non installato), bottone "Installa (≈1 GB)" con avanzamento, log.
- `MenuBarExtra` — pallino di stato, Avvia/Ferma, "Apri finestra", "Esci".
- `QRCodeView` — CoreImage, mostra `http://<ip>:<porta>` così l'iPhone trova il Mac anche senza Bonjour.

## Distribuzione iOS (TestFlight)

Prerequisiti che restano all'utente (servono i permessi del suo account):
1. registrare il bundle id `com.enzo.photo3d` nel team 668967U5LQ;
2. creare la scheda app in App Store Connect;
3. creare una chiave API di App Store Connect (.p8) — oppure caricare a mano con Transporter.

Nel repo: `ios/ExportOptions-appstore.plist` e `scripts/testflight.sh` (archive → export .ipa →
upload con `xcrun altool` e la chiave API). Istruzioni nel README.

## Fuori scopo

- Firma Developer ID e notarizzazione dell'app Mac (decisione rimandata).
- Aggiornamento automatico dell'app Mac.
- Installazione di Metashape (resta a carico dell'utente).
