# Motore open (COLMAP + OpenMVS + Open3D) — piano di lavoro

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** aggiungere a Photo3D un terzo motore, gratuito e open, che sugli oggetti faccia quello che
oggi fa solo Metashape, e che si installi da solo su richiesta su macOS, Windows e Linux.

**Architecture:** il motore vive in una cartella propria con un interprete Python 3.12 suo
(`engines/open/`), e viene lanciato dalla coda come processo esterno — esattamente come Metashape,
che gira nel suo 3.9. Il venv del server resta a 3.13 e immutato. La pipeline parla lo stesso
protocollo degli altri motori (`PROGRESS <fase> <pct>` su stdout, `metashape/result.json` alla fine),
quindi le app non cambiano per mostrare avanzamento e risultato.

**Tech Stack:** Python 3.13 (server) e 3.12 (motore), pycolmap 4.1.1, Open3D 0.19.0, OpenMVS 2.4.0
(binari ufficiali), uv, FastAPI, pytest, SwiftUI (app Mac), Tk (`desktop.py`).

**Spec:** `docs/superpowers/specs/2026-09-01-motore-open-design.md`

## Global Constraints

Valgono per **ogni** task, senza ripeterle.

- **Niente attribuzione AI nei commit.** Nessun trailer `Co-Authored-By: Claude`, nessuna riga
  "Generated with…". È una regola globale dell'utente, vale in ogni repo.
- **Il venv del server resta Python 3.13 e non guadagna dipendenze.** pycolmap, Open3D e numpy vanno
  **solo** nell'interprete del motore. Se un task ti porta ad aggiungere una di queste a
  `mac/pyproject.toml`, hai sbagliato strada.
- **Nomi di fase da riusare** (i client li traducono già, `ios/Photo3D/Sessions/SessionDetailView.swift:546-560`):
  `addPhotos`, `matchPhotos`, `alignCameras`, `buildDepthMaps`, `buildPointCloud`,
  `exportPointCloud`, `buildModel`, `buildTexture`, `exportModel`. Non inventarne di nuovi: un nome
  sconosciuto arriva all'utente così com'è, in inglese.
- **La percentuale è per fase, 0→100 dentro ogni passo**, non un avanzamento complessivo. È la
  convenzione di `Progress` in `metashape_job.py:378`. Non calcolare bande globali.
- **Chiavi di `result.json`**: `outputs.model`, `outputs.pointCloud`, `outputs.directory`,
  `stats.camerasTotal`, `stats.camerasAligned`, `stats.faces`, `stats.masked`, più `scale` se c'è.
- **`ENGINE_NAMES = ("metashape", "odm", "open")`**. Motore sconosciuto → **422**. Motore valido ma
  non installato → **409**.
- **Sicurezza dei download**: solo `https://`, sha256 **fissati nel codice**, niente esecuzione di
  nulla che non sia nella tabella. Il `manifest.json` si scrive **per ultimo** ed è la bandiera di
  "installato": un'installazione a metà non deve esistere.
- **macOS**: dopo lo scompattamento, `xattr -dr com.apple.quarantine` sui binari, altrimenti
  Gatekeeper li blocca e il motore non parte al primo colpo.
- **Mac Intel**: pycolmap non pubblica la wheel `x86_64` per macOS. Rifiutare l'installazione con la
  ragione scritta, mai fallire a metà.
- **Maschere**: mai nel matching (`extract_features` gira senza `mask_path`); entrano dopo il denso
  come filtro. Partecipano solo se `useMasks && objectPoint`.
- **Ordine scala/pulizia**: la scala si calcola sulla nuvola **grezza** (tavolo compreso), il fattore
  si applica all'esportazione. Invertirli fa cadere i raggi della stecca nel vuoto.
- **Stringhe UI**: app Mac in `en.lproj` **e** `it.lproj`; Android in `values/` **e** `values-it/`.
- **I test non devono richiedere i 220 MB installati.** Ogni download e ogni binario esterno si
  sostituisce con un finto, nello stile di `FakeNode` in `mac/tests/test_odm_job.py`.
- **Comandi dei test**: dalla cartella `mac/`, `uv run pytest tests/<file> -v`.

---

## Struttura dei file

**Nuovi, lato server** (`mac/photo3d_server/`):

| file | responsabilità |
|---|---|
| `engines/__init__.py` | riesporta `available`, `python_open`, `openmvs_dir`, `manifest` |
| `engines/registry.py` | dove stanno le cose, se ci sono, come si lanciano |
| `engines/install.py` | tabella piattaforme, download+sha256, venv 3.12, scompattamento, manifest |
| `colmap_job.py` | il conduttore: legge l'ambiente, stampa `PROGRESS`, scrive `result.json` |
| `open_pipeline/sfm.py` | pycolmap: feature, abbinamento, mappatura |
| `open_pipeline/dense.py` | involucri sui binari OpenMVS + lettura delle loro percentuali |
| `open_pipeline/scala.py` | da `scale.json` al fattore in millimetri |
| `open_pipeline/pulizia.py` | piano del tavolo, grappoli, outlier, guscio visivo |
| `open_pipeline/esporta.py` | OBJ+MTL+texture, PLY, `result.json` |

**Modificati, lato server**: `config.py` (`ENGINE_NAMES`), `queue.py` (ramo `open`, intestazione del
log, eco dei comandi), `api.py` (health, installazione, registro), `__main__.py` (opzioni CLI),
`desktop.py` (bottone motore, scheda registro).

**Nuovi, app Mac**: `Core/LogReader.swift`, `Core/EngineInstaller.swift`, `Views/LogWindow.swift`.
**Modificati, app Mac**: `Views/ServerWindow.swift`, `en.lproj/Localizable.strings`,
`it.lproj/Localizable.strings`, `Photo3DServerApp.swift` (la nuova finestra).

**Nuovi test**: `tests/test_engines_install.py`, `tests/test_colmap_job.py`,
`tests/test_open_pipeline.py`. **Modificati**: `tests/test_api.py`, `tests/test_queue.py`.

---

# Fase 0 — Il registro

Va per prima perché serve a te che implementi il resto: senza, non vedi cosa fanno i binari esterni.
È anche utile da sola, subito, per Metashape e ODM.

## Task 1: endpoint del registro

**Files:**
- Modify: `mac/photo3d_server/api.py` (nuova rotta, accanto a `get_session`)
- Test: `mac/tests/test_api.py`

**Interfaces:**
- Consumes: `storage.metashape_dir(session_id) -> Path`, `_status_or_404(session_id) -> dict`
- Produces: `GET /api/sessions/{id}/log?da=<int>` → `{"engine": str, "fase": str|None, "righe": list[str], "prossimo": int}`

- [ ] **Step 1: Scrivi i test che falliscono**

In `mac/tests/test_api.py`, in fondo:

```python
def test_log_legge_da_un_offset(client, storage):
    """Il polling manda solo il nuovo: 'prossimo' riparte da dove si era arrivati."""
    client.post("/api/sessions", json=BODY)
    log = storage.metashape_dir(SID) / "log.txt"
    log.write_text("INFO uno\nINFO due\n")
    primo = client.get(f"/api/sessions/{SID}/log").json()
    assert primo["righe"] == ["INFO uno", "INFO due"]
    log.write_text("INFO uno\nINFO due\nINFO tre\n")
    secondo = client.get(f"/api/sessions/{SID}/log", params={"da": primo["prossimo"]}).json()
    assert secondo["righe"] == ["INFO tre"]


def test_log_non_taglia_le_righe_a_meta(client, storage):
    """Con un tetto di byte piccolo si restituiscono solo righe intere."""
    client.post("/api/sessions", json=BODY)
    (storage.metashape_dir(SID) / "log.txt").write_text("INFO una riga lunghissima\nINFO due\n")
    r = client.get(f"/api/sessions/{SID}/log", params={"max_bytes": 20}).json()
    assert r["righe"] == ["INFO una riga lunghissima"]
    assert r["prossimo"] == len("INFO una riga lunghissima\n")


def test_log_senza_file_risponde_200_vuoto(client):
    """Lavoro non ancora partito: non è un errore, è un registro vuoto."""
    client.post("/api/sessions", json=BODY)
    r = client.get(f"/api/sessions/{SID}/log")
    assert r.status_code == 200
    assert r.json() == {"engine": "metashape", "fase": None, "righe": [], "prossimo": 0}


def test_log_di_sessione_sconosciuta_404(client):
    r = client.get("/api/sessions/00000000-0000-4000-8000-000000000000/log")
    assert r.status_code == 404
```

- [ ] **Step 2: Esegui e verifica che falliscano**

Run: `cd mac && uv run pytest tests/test_api.py -k log -v`
Expected: 4 FAIL, `assert 404 == 200` o simili (la rotta non esiste).

- [ ] **Step 3: Implementa la rotta**

In `mac/photo3d_server/api.py`, subito dopo `get_session`:

```python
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
        if prossimo < size:
            taglio = blocco.rfind(b"\n")
            if taglio >= 0:
                blocco = blocco[: taglio + 1]
                prossimo = inizio + taglio + 1
        return {
            "engine": motore,
            "fase": st.get("stage"),
            "righe": blocco.decode("utf-8", "replace").splitlines(),
            "prossimo": prossimo,
        }
```

- [ ] **Step 4: Esegui e verifica che passino**

Run: `cd mac && uv run pytest tests/test_api.py -v`
Expected: PASS, compresi i test già esistenti.

- [ ] **Step 5: Commit**

```bash
git add mac/photo3d_server/api.py mac/tests/test_api.py
git commit -m "server: il registro di elaborazione si legge dall'API, per offset"
```

## Task 2: intestazione del registro ed eco dei comandi

Senza questa, un visualizzatore mostra righe che non dicono con che cosa è stato fatto il lavoro.

**Files:**
- Modify: `mac/photo3d_server/queue.py` (`ProcessingQueue.process`, nuovi metodi `_intestazione`, `_versioni`)
- Test: `mac/tests/test_queue.py`

**Interfaces:**
- Consumes: `self.settings.metashape_app`, `self.settings.odm_node`, `storage.status(sid)`
- Produces: `ProcessingQueue._intestazione(st: dict) -> list[str]`, `ProcessingQueue._versioni(motore: str) -> str`

- [ ] **Step 1: Scrivi i test che falliscono**

In `mac/tests/test_queue.py`:

```python
def test_il_log_si_apre_con_motore_preset_e_versioni(storage, settings):
    """Un log riaperto fra sei mesi deve dire con che cosa era stato fatto il lavoro."""
    prepare(storage)
    storage.update(SID, engine="odm")
    q = ProcessingQueue(storage, settings, runner=script_runner([], result={}))
    q.process(SID)
    testo = (storage.metashape_dir(SID) / "log.txt").read_text()
    assert "motore: odm" in testo
    assert "preset: high" in testo
    assert "foto: 1" in testo
    assert settings.odm_node in testo


def test_il_log_riporta_il_comando_lanciato(storage, settings):
    """'sta elaborando' non basta: si deve vedere che cosa è stato eseguito."""
    prepare(storage)
    q = ProcessingQueue(storage, settings, runner=script_runner([], result={}))
    q.process(SID)
    testo = (storage.metashape_dir(SID) / "log.txt").read_text()
    assert "COMANDO " in testo
    assert str(settings.metashape_app) in testo
```

- [ ] **Step 2: Esegui e verifica che falliscano**

Run: `cd mac && uv run pytest tests/test_queue.py -k "log_si_apre or comando" -v`
Expected: 2 FAIL, `assert 'motore: odm' in ''`.

- [ ] **Step 3: Implementa**

In `mac/photo3d_server/queue.py`, aggiungi i due metodi alla classe:

```python
    def _versioni(self, motore: str) -> str:
        """Che cosa ha fatto davvero il lavoro: percorso, nodo o manifest del motore."""
        if motore == "open":
            from . import engines

            m = engines.manifest() or {}
            return "pycolmap %s, open3d %s, openmvs %s, cuda %s" % (
                m.get("pycolmap", "?"), m.get("open3d", "?"),
                m.get("openmvs", "?"), m.get("cuda", "?"),
            )
        if motore == "odm":
            return self.settings.odm_node
        return str(self.settings.metashape_app)

    def _intestazione(self, st: dict) -> list[str]:
        motore = st.get("engine") or "metashape"
        maschere = "sì" if st.get("useMasks") and st.get("objectPoint") else "no"
        return [
            "=== Photo3D %s ===" % now_iso(),
            "sessione: %s (%s)" % (st.get("name"), st.get("id")),
            "motore: %s" % motore,
            "preset: %s" % st.get("preset"),
            "foto: %d" % (st.get("photoCount") or 0),
            "maschere: %s" % maschere,
            "versioni: %s" % self._versioni(motore),
        ]
```

In `process`, subito dopo aver definito `on_line` e prima di `self._write_scale_file(st, on_line)`:

```python
                st = self.storage.status(session_id)
                for riga in self._intestazione(st):
                    on_line(riga)
```

e sostituisci la riga `code = self.runner(argv, env, on_line)` con:

```python
                on_line("COMANDO " + " ".join(argv))
                code = self.runner(argv, env, on_line)
```

Nota: `st` viene già letto poco sotto; togli il secondo `st = self.storage.status(session_id)`
per non leggerlo due volte.

- [ ] **Step 4: Esegui e verifica che passino**

Run: `cd mac && uv run pytest tests/test_queue.py -v`
Expected: PASS. Se `_versioni` fallisce sull'import di `engines` (non esiste ancora), è corretto:
il ramo `open` non viene percorso da questi test.

- [ ] **Step 5: Commit**

```bash
git add mac/photo3d_server/queue.py mac/tests/test_queue.py
git commit -m "server: ogni log si apre con motore, preset e versioni, e riporta il comando lanciato"
```

## Task 3: finestra Registro nell'app Mac

**Files:**
- Create: `mac-app/Photo3DServer/Core/LogReader.swift`
- Create: `mac-app/Photo3DServer/Views/LogWindow.swift`
- Modify: `mac-app/Photo3DServer/Views/ServerWindow.swift:265-280` (bottone "Apri il registro…")
- Modify: `mac-app/Photo3DServer/Photo3DServerApp.swift` (registra la `Window`)
- Modify: `mac-app/Photo3DServer/en.lproj/Localizable.strings`, `it.lproj/Localizable.strings`

**Interfaces:**
- Consumes: `GET /api/sessions/{id}/log?da=` e `GET /api/sessions` (Task 1), `ServerController.log`,
  `PythonEnvironment.log`
- Produces: `@Observable final class LogReader` con `righe: [String]`, `engine: String?`,
  `fase: String?`, `func segui(sessione: String)`, `func ferma()`

- [ ] **Step 1: Scrivi `LogReader.swift`**

```swift
import Foundation
import Observation

/// Legge il registro di una sessione dall'API, per offset: a ogni giro chiede solo il nuovo.
@MainActor @Observable
final class LogReader {
    private(set) var righe: [String] = []
    private(set) var engine: String?
    private(set) var fase: String?
    private(set) var errore: String?

    private var offset = 0
    private var task: Task<Void, Never>?
    private let porta: Int
    private let token: String?

    init(porta: Int, token: String?) {
        self.porta = porta
        self.token = token
    }

    func segui(sessione: String) {
        ferma()
        righe = []
        offset = 0
        task = Task { [weak self] in
            while !Task.isCancelled {
                await self?.unGiro(sessione: sessione)
                try? await Task.sleep(for: .seconds(1))
            }
        }
    }

    func ferma() {
        task?.cancel()
        task = nil
    }

    private func unGiro(sessione: String) async {
        var componenti = URLComponents(string: "http://127.0.0.1:\(porta)/api/sessions/\(sessione)/log")!
        componenti.queryItems = [URLQueryItem(name: "da", value: String(offset))]
        var richiesta = URLRequest(url: componenti.url!)
        if let token { richiesta.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        do {
            let (dati, _) = try await URLSession.shared.data(for: richiesta)
            let risposta = try JSONDecoder().decode(Risposta.self, from: dati)
            engine = risposta.engine
            fase = risposta.fase
            offset = risposta.prossimo
            righe.append(contentsOf: risposta.righe)
            if righe.count > 5000 { righe.removeFirst(righe.count - 5000) }
            errore = nil
        } catch {
            errore = error.localizedDescription
        }
    }

    private struct Risposta: Decodable {
        let engine: String
        let fase: String?
        let righe: [String]
        let prossimo: Int
    }
}
```

- [ ] **Step 2: Scrivi `LogWindow.swift`**

```swift
import SwiftUI

/// Finestra "Registro": app, server, oppure il log di elaborazione di una sessione.
struct LogWindow: View {
    enum Sorgente: String, CaseIterable, Identifiable {
        case app, server, elaborazione
        var id: String { rawValue }
        var etichetta: String {
            switch self {
            case .app: String(localized: "App")
            case .server: String(localized: "Server")
            case .elaborazione: String(localized: "Processing")
            }
        }
    }

    let environment: PythonEnvironment
    let server: ServerController
    @State private var sorgente: Sorgente = .elaborazione
    @State private var sessioni: [Sessione] = []
    @State private var sessioneScelta: String?
    @State private var filtro = ""
    @State private var autoscroll = true
    @State private var lettore: LogReader?

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            barra
            ScrollViewReader { scorri in
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 1) {
                        ForEach(Array(righeFiltrate.enumerated()), id: \.offset) { i, riga in
                            Text(riga)
                                .font(.system(size: 11, design: .monospaced))
                                .foregroundStyle(colore(riga))
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .id(i)
                        }
                    }
                    .padding(6)
                }
                .textSelection(.enabled)
                .onChange(of: righeFiltrate.count) { _, n in
                    if autoscroll, n > 0 { scorri.scrollTo(n - 1, anchor: .bottom) }
                }
            }
            .background(.quaternary.opacity(0.3))
        }
        .padding(12)
        .frame(minWidth: 720, minHeight: 460)
        .task { await caricaSessioni() }
    }

    private var barra: some View {
        HStack(spacing: 10) {
            Picker("", selection: $sorgente) {
                ForEach(Sorgente.allCases) { Text($0.etichetta).tag($0) }
            }
            .pickerStyle(.segmented)
            .frame(width: 260)

            if sorgente == .elaborazione {
                Picker("", selection: $sessioneScelta) {
                    ForEach(sessioni) { Text($0.name).tag(Optional($0.id)) }
                }
                .frame(width: 200)
                .onChange(of: sessioneScelta) { _, nuova in
                    if let nuova { lettore?.segui(sessione: nuova) }
                }
                if let lettore, let engine = lettore.engine {
                    Text(engine.uppercased())
                        .font(.caption2.bold())
                        .padding(.horizontal, 6).padding(.vertical, 2)
                        .background(.tint.opacity(0.2), in: Capsule())
                    if let fase = lettore.fase { Text(fase).font(.caption).foregroundStyle(.secondary) }
                }
            }

            TextField(String(localized: "Filter"), text: $filtro).frame(width: 160)
            Toggle(String(localized: "Follow"), isOn: $autoscroll).toggleStyle(.checkbox)
            Spacer()
            Button(String(localized: "Copy all")) {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(righeFiltrate.joined(separator: "\n"), forType: .string)
            }
        }
    }

    private var righe: [String] {
        switch sorgente {
        case .app: environment.log
        case .server: server.log
        case .elaborazione: lettore?.righe ?? []
        }
    }

    private var righeFiltrate: [String] {
        filtro.isEmpty ? righe : righe.filter { $0.localizedCaseInsensitiveContains(filtro) }
    }

    private func colore(_ riga: String) -> Color {
        if riga.hasPrefix("COMANDO ") { return .accentColor }
        if riga.contains("ERRORE") || riga.lowercased().contains("error") { return .red }
        if riga.hasPrefix("INFO ") || riga.hasPrefix("===") { return .secondary }
        return .primary
    }

    private func caricaSessioni() async {
        lettore = LogReader(porta: server.porta, token: server.token)
        guard let url = URL(string: "http://127.0.0.1:\(server.porta)/api/sessions") else { return }
        var richiesta = URLRequest(url: url)
        if let t = server.token { richiesta.setValue("Bearer \(t)", forHTTPHeaderField: "Authorization") }
        guard let (dati, _) = try? await URLSession.shared.data(for: richiesta),
              let elenco = try? JSONDecoder().decode([Sessione].self, from: dati) else { return }
        sessioni = elenco
        sessioneScelta = elenco.first?.id
        if let primo = elenco.first?.id { lettore?.segui(sessione: primo) }
    }

    struct Sessione: Decodable, Identifiable {
        let id: String
        let name: String
    }
}
```

- [ ] **Step 3: Aggancia la finestra e il bottone**

In `Photo3DServerApp.swift`, accanto alla `WindowGroup` esistente:

```swift
        Window(String(localized: "Log"), id: "registro") {
            LogWindow(environment: environment, server: server)
        }
```

In `ServerWindow.swift`, dentro `logSection`, sotto la `ScrollView`:

```swift
                HStack {
                    Spacer()
                    Button(String(localized: "Open the log…")) { apriRegistro("registro") }
                }
```

con, in cima alla `struct`:

```swift
    @Environment(\.openWindow) private var apriRegistro
```

- [ ] **Step 4: Traduci le stringhe nuove**

In `mac-app/Photo3DServer/en.lproj/Localizable.strings`:

```
"App" = "App";
"Server" = "Server";
"Processing" = "Processing";
"Filter" = "Filter";
"Follow" = "Follow";
"Copy all" = "Copy all";
"Log" = "Log";
"Open the log…" = "Open the log…";
```

In `it.lproj/Localizable.strings`:

```
"App" = "App";
"Server" = "Server";
"Processing" = "Elaborazione";
"Filter" = "Filtra";
"Follow" = "Segui";
"Copy all" = "Copia tutto";
"Log" = "Registro";
"Open the log…" = "Apri il registro…";
```

- [ ] **Step 5: Verifica che compili e che funzioni**

Run:
```bash
cd mac-app && xcodegen generate && xcodebuild -project Photo3DServer.xcodeproj \
  -scheme Photo3DServer -configuration Debug build 2>&1 | tail -5
```
Expected: `** BUILD SUCCEEDED **`

Poi a mano: avvia l'app, lancia una sessione qualsiasi, apri **Registro** → *Elaborazione*.
Devi vedere l'intestazione con motore e versioni, la riga `COMANDO …` in colore, e le righe che
arrivano da sole mentre il lavoro procede. Prova il filtro con `PROGRESS`.

Se `server.porta` o `server.token` non esistono con questi nomi in `ServerController`, usa quelli
veri: leggili con `grep -n "porta\|token\|port" mac-app/Photo3DServer/Core/ServerController.swift`
e adegua `LogReader` e `LogWindow`, senza cambiare le firme pubbliche indicate in **Interfaces**.

- [ ] **Step 6: Commit**

```bash
git add mac-app/Photo3DServer
git commit -m "app Mac: finestra Registro con app, server ed elaborazione, motore e fase in evidenza"
```

## Task 4: scheda Registro nella finestra Windows/Linux

**Files:**
- Modify: `mac/photo3d_server/desktop.py` (`Finestra._costruisci`, nuovo metodo `_scheda_registro`)
- Test: manuale (Tk non si collauda utilmente in pytest)

**Interfaces:**
- Consumes: `GET /api/sessions`, `GET /api/sessions/{id}/log?da=` (Task 1)
- Produces: nessuna interfaccia usata da altri task

- [ ] **Step 1: Aggiungi la scheda**

In `desktop.py`, dentro `_costruisci`, dove oggi si impila il riquadro del log, sostituisci con un
`ttk.Notebook` a due schede: quella esistente e questa.

```python
    def _scheda_registro(self, genitore) -> None:
        """Registro dell'elaborazione: stessa origine dell'app Mac, letta per offset."""
        import tkinter as tk
        from tkinter import ttk

        riga = ttk.Frame(genitore)
        riga.pack(fill="x", padx=8, pady=6)
        self._sessioni = ttk.Combobox(riga, state="readonly", width=32)
        self._sessioni.pack(side="left")
        self._sessioni.bind("<<ComboboxSelected>>", lambda _e: self._cambia_sessione())
        self._etichetta_motore = ttk.Label(riga, text="")
        self._etichetta_motore.pack(side="left", padx=8)
        ttk.Button(riga, text="Aggiorna", command=self._carica_sessioni).pack(side="right")

        self._testo_registro = tk.Text(genitore, height=18, wrap="none",
                                       font=("Menlo", 10))
        self._testo_registro.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self._offset_registro = 0
        self._sessione_registro = None
        self._carica_sessioni()
        self._pompa_registro()

    def _carica_sessioni(self) -> None:
        import json
        import urllib.request

        try:
            with urllib.request.urlopen(self._url("/api/sessions"), timeout=3) as r:
                elenco = json.load(r)
        except OSError:
            return
        self._elenco_sessioni = elenco
        self._sessioni["values"] = [s["name"] for s in elenco]
        if elenco and not self._sessione_registro:
            self._sessioni.current(0)
            self._cambia_sessione()

    def _cambia_sessione(self) -> None:
        i = self._sessioni.current()
        if i < 0:
            return
        self._sessione_registro = self._elenco_sessioni[i]["id"]
        self._offset_registro = 0
        self._testo_registro.delete("1.0", "end")

    def _pompa_registro(self) -> None:
        import json
        import urllib.request

        if self._sessione_registro:
            url = self._url("/api/sessions/%s/log?da=%d" % (self._sessione_registro,
                                                            self._offset_registro))
            try:
                with urllib.request.urlopen(url, timeout=3) as r:
                    dati = json.load(r)
                self._offset_registro = dati["prossimo"]
                if dati["righe"]:
                    self._testo_registro.insert("end", "\n".join(dati["righe"]) + "\n")
                    self._testo_registro.see("end")
                self._etichetta_motore.config(
                    text="%s · %s" % (dati["engine"], dati.get("fase") or "—"))
            except OSError:
                pass
        self.radice.after(1500, self._pompa_registro)
```

La radice Tk è `self.radice` (non `_radice`): vedi `desktop.py:56`.

`_url(percorso)` è un metodo minimo da aggiungere se non c'è: restituisce
`"http://127.0.0.1:%d%s" % (self._impostazioni.port, percorso)`, con l'intestazione del token se
`self._leggi_token()` non è vuoto (usa `urllib.request.Request`).

- [ ] **Step 2: Verifica a mano**

Run: `cd mac && uv run photo3d-desktop`
Expected: la finestra ha due schede; in **Registro** compare l'elenco delle sessioni, la targhetta
`metashape · buildTexture` e le righe che scorrono durante un lavoro.

- [ ] **Step 3: Commit**

```bash
git add mac/photo3d_server/desktop.py
git commit -m "finestra server: scheda Registro con le stesse righe dell'app Mac"
```

---

# Fase 1 — Installare il motore

## Task 5: dove stanno le cose (`engines/registry.py`)

**Files:**
- Create: `mac/photo3d_server/engines/__init__.py`
- Create: `mac/photo3d_server/engines/registry.py`
- Test: `mac/tests/test_engines_install.py`

**Interfaces:**
- Consumes: niente
- Produces: `radice() -> Path`, `cartella_open() -> Path`, `python_open() -> Path`,
  `openmvs_dir() -> Path`, `manifest() -> dict | None`, `available(nome: str) -> bool`,
  `installabile() -> tuple[bool, str]`

- [ ] **Step 1: Scrivi i test che falliscono**

Crea `mac/tests/test_engines_install.py`:

```python
import json

import pytest

from photo3d_server.engines import registry


@pytest.fixture
def dove(tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO3D_ENGINES", str(tmp_path / "engines"))
    return tmp_path / "engines" / "open"


def test_non_disponibile_se_manca_tutto(dove):
    assert registry.available("open") is False


def test_disponibile_solo_col_manifest_e_i_file(dove):
    """Il manifest da solo non basta: devono esserci anche interprete e binari."""
    (dove / "openmvs").mkdir(parents=True)
    registry.python_open().parent.mkdir(parents=True)
    registry.python_open().write_text("#!/bin/sh\n")
    assert registry.available("open") is False
    (dove / "manifest.json").write_text(json.dumps({"openmvs": "2.4.0"}))
    assert registry.available("open") is True
    assert registry.manifest()["openmvs"] == "2.4.0"


def test_manifest_illeggibile_vale_come_assente(dove):
    dove.mkdir(parents=True)
    (dove / "manifest.json").write_text("{ rotto")
    assert registry.manifest() is None


def test_mac_intel_non_installabile(monkeypatch):
    """pycolmap pubblica solo la wheel arm64: meglio dirlo prima che fallire a metà."""
    monkeypatch.setattr(registry.sys, "platform", "darwin")
    monkeypatch.setattr(registry.platform, "machine", lambda: "x86_64")
    ok, ragione = registry.installabile()
    assert ok is False
    assert "Apple Silicon" in ragione


def test_mac_apple_silicon_installabile(monkeypatch):
    monkeypatch.setattr(registry.sys, "platform", "darwin")
    monkeypatch.setattr(registry.platform, "machine", lambda: "arm64")
    assert registry.installabile()[0] is True
```

- [ ] **Step 2: Esegui e verifica che falliscano**

Run: `cd mac && uv run pytest tests/test_engines_install.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'photo3d_server.engines'`.

- [ ] **Step 3: Scrivi `registry.py`**

```python
"""Dove vive il motore open, e se c'è davvero.

Il motore non sta nel venv del server: ha una cartella sua con dentro il proprio interprete,
come Metashape che gira nel suo Python 3.9. Qui ci sono solo percorsi e controlli, niente lavoro.
"""
from __future__ import annotations

import json
import os
import platform
import sys
from pathlib import Path

NOMI = ("metashape", "odm", "open")


def radice() -> Path:
    """Cartella dei motori. Sovrascrivibile con PHOTO3D_ENGINES (lo usano i test)."""
    if os.environ.get("PHOTO3D_ENGINES"):
        return Path(os.environ["PHOTO3D_ENGINES"]).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Photo3D" / "engines"
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Photo3D" / "engines"
    return Path.home() / ".photo3d" / "engines"


def cartella_open() -> Path:
    return radice() / "open"


def python_open() -> Path:
    venv = cartella_open() / "py" / ".venv"
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def openmvs_dir() -> Path:
    return cartella_open() / "openmvs"


def manifest() -> dict | None:
    """Il manifest è la bandiera di 'installato': si scrive per ultimo, e se è illeggibile
    l'installazione va rifatta invece di essere usata a metà."""
    p = cartella_open() / "manifest.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text())
    except ValueError:
        return None


def available(nome: str) -> bool:
    if nome != "open":
        return True  # metashape e odm hanno controlli propri (Settings / nodo raggiungibile)
    return manifest() is not None and python_open().is_file() and openmvs_dir().is_dir()


def installabile() -> tuple[bool, str]:
    """(si può installare qui, ragione se no)."""
    if sys.platform == "darwin" and platform.machine() != "arm64":
        return False, ("Su questo Mac non è disponibile: pycolmap pubblica solo la versione "
                       "Apple Silicon, non quella Intel.")
    if not (sys.platform == "darwin" or os.name == "nt" or sys.platform.startswith("linux")):
        return False, "Piattaforma non supportata: %s" % sys.platform
    return True, ""
```

E `engines/__init__.py`:

```python
from .registry import (available, cartella_open, installabile, manifest, openmvs_dir,
                       python_open, radice)

__all__ = ["available", "cartella_open", "installabile", "manifest", "openmvs_dir",
           "python_open", "radice"]
```

- [ ] **Step 4: Esegui e verifica che passino**

Run: `cd mac && uv run pytest tests/test_engines_install.py -v`
Expected: 5 PASS

- [ ] **Step 5: Commit**

```bash
git add mac/photo3d_server/engines mac/tests/test_engines_install.py
git commit -m "server: registro dei motori, con i percorsi del motore open e i suoi controlli"
```

## Task 6: l'installazione vera (`engines/install.py`)

**Files:**
- Create: `mac/photo3d_server/engines/install.py`
- Modify: `mac/photo3d_server/engines/__init__.py` (riesporta `installa`, `rimuovi`)
- Test: `mac/tests/test_engines_install.py`

**Interfaces:**
- Consumes: `registry.cartella_open()`, `registry.python_open()`, `registry.openmvs_dir()`,
  `registry.installabile()`
- Produces: `installa(log, solo_scarica=False, esegui=None, scaricatore=None) -> dict`,
  `rimuovi() -> None`, `chiave_piattaforma() -> str`, `PESO_MB: dict[str, int]`,
  `BINARI: dict[str, tuple[str, str]]`

I due parametri `esegui` e `scaricatore` esistono perché i test non devono scaricare 220 MB né
eseguire `uv`: si passano finti. In produzione restano `None` e valgono i veri.

- [ ] **Step 1: Scrivi i test che falliscono**

Aggiungi a `mac/tests/test_engines_install.py`:

```python
from photo3d_server.engines import install as inst


class FintoUv:
    """Al posto di uv e xattr: registra i comandi e crea i file che avrebbero creato."""

    def __init__(self, dove):
        self.comandi = []
        self.dove = dove

    def __call__(self, argv, log):
        self.comandi.append(argv)
        if "venv" in argv:
            py = self.dove / "py" / ".venv" / "bin"
            py.mkdir(parents=True, exist_ok=True)
            (py / "python").write_text("#!/bin/sh\n")


def finto_zip(percorso):
    import zipfile
    with zipfile.ZipFile(percorso, "w") as z:
        z.writestr("OpenMVS/DensifyPointCloud", "binario finto")
        z.writestr("OpenMVS/ReconstructMesh", "binario finto")


def scaricatore_ok(url, dest, sha, log):
    finto_zip(dest)


def test_installazione_scrive_il_manifest_per_ultimo(dove, monkeypatch):
    """Il manifest è la bandiera di 'installato': prima di lui non deve esistere."""
    monkeypatch.setattr(inst, "trova_uv", lambda log: "uv")
    monkeypatch.setattr(inst.sys, "platform", "linux")
    righe = []
    uv = FintoUv(dove)
    dati = inst.installa(righe.append, esegui=uv, scaricatore=scaricatore_ok)
    assert dati["openmvs"] == inst.OPENMVS
    assert (dove / "manifest.json").is_file()
    assert (dove / "openmvs" / "DensifyPointCloud").is_file(), "lo zip va appiattito di un livello"
    assert any("pycolmap==" + inst.PYCOLMAP in " ".join(c) for c in uv.comandi)


def test_checksum_sbagliato_non_lascia_niente(dove, monkeypatch):
    monkeypatch.setattr(inst, "trova_uv", lambda log: "uv")
    monkeypatch.setattr(inst.sys, "platform", "linux")

    def scaricatore_rotto(url, dest, sha, log):
        raise RuntimeError("sha256 diverso da quello atteso per %s: abc" % dest.name)

    with pytest.raises(RuntimeError, match="sha256"):
        inst.installa(lambda r: None, esegui=FintoUv(dove), scaricatore=scaricatore_rotto)
    assert not (dove / "manifest.json").exists()


def test_solo_scarica_riempie_la_cache_ma_non_installa(dove, monkeypatch):
    """Preparazione per il campo: la cartella si riempie, il motore resta spento."""
    monkeypatch.setattr(inst, "trova_uv", lambda log: "uv")
    monkeypatch.setattr(inst.sys, "platform", "linux")
    inst.installa(lambda r: None, solo_scarica=True,
                  esegui=FintoUv(dove), scaricatore=scaricatore_ok)
    assert (dove / "_cache" / inst.BINARI["linux"][0]).is_file()
    assert not (dove / "manifest.json").exists()


def test_mac_intel_si_ferma_prima_di_toccare_il_disco(dove, monkeypatch):
    monkeypatch.setattr(inst.registry.sys, "platform", "darwin")
    monkeypatch.setattr(inst.registry.platform, "machine", lambda: "x86_64")
    with pytest.raises(RuntimeError, match="Apple Silicon"):
        inst.installa(lambda r: None, esegui=FintoUv(dove), scaricatore=scaricatore_ok)
    assert not dove.exists()


def test_sha256_del_file_scaricato_viene_verificato(tmp_path):
    """Il vero scaricatore rifiuta un file che non corrisponde alla firma attesa."""
    finto = tmp_path / "finto.zip"
    finto_zip(finto)

    class FintaRisposta:
        def __init__(self, dati): self.dati = dati
        def read(self, n=-1): 
            d, self.dati = self.dati, b""
            return d
        def __enter__(self): return self
        def __exit__(self, *a): return False

    import photo3d_server.engines.install as modulo
    modulo.urllib.request.urlopen = lambda url, timeout=0: FintaRisposta(finto.read_bytes())
    with pytest.raises(RuntimeError, match="sha256"):
        modulo.scarica("https://esempio/x.zip", tmp_path / "out.zip", "0" * 64, lambda r: None)
    assert not (tmp_path / "out.zip").exists()
```

- [ ] **Step 2: Esegui e verifica che falliscano**

Run: `cd mac && uv run pytest tests/test_engines_install.py -v`
Expected: i 5 nuovi FAIL con `ImportError` su `install`.

- [ ] **Step 3: Scrivi `install.py`**

```python
"""Installa il motore open in una cartella con interprete proprio.

Cinque passi sempre uguali: trova uv, crea il venv 3.12, installa le wheel, scarica i binari
OpenMVS verificandone lo sha256, scrive il manifest. Il manifest si scrive PER ULTIMO: è la
bandiera di 'installato', e un'installazione a metà non deve poter esistere.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from . import registry

PYCOLMAP = "4.1.1"
OPEN3D = "0.19.0"
OPENMVS = "2.4.0"
BASE_MVS = "https://github.com/cdcseacave/openMVS/releases/download/v%s/" % OPENMVS

# nome del file e sha256 come pubblicati da GitHub per la release v2.4.0 (verificati 2026-09-01)
BINARI = {
    "darwin": ("OpenMVS_macOS_arm64.zip",
               "3d4c616c97031b1ab6e2eecb0ddd5614fb99513c0782a32c9350602faf38799b"),
    "win32": ("OpenMVS_Windows_x64.zip",
              "0c31660c15c9ebc4c106873cf67564d9570d404aef7a6403451da1b6178b2167"),
    "linux": ("OpenMVS_Ubuntu_x64.zip",
              "7104ae1ddd6ca38fbca9e0e4a70b20af59e21e0b497eb7181c864fbf38ca8d00"),
}
PESO_MB = {"darwin": 220, "win32": 145, "linux": 670}
PACCHETTI = ["pycolmap==" + PYCOLMAP, "open3d==" + OPEN3D, "numpy", "pillow"]

Log = Callable[[str], None]


def chiave_piattaforma() -> str:
    if sys.platform == "darwin":
        return "darwin"
    if os.name == "nt":
        return "win32"
    return "linux"


def cuda_presente() -> bool:
    return sys.platform != "darwin" and shutil.which("nvidia-smi") is not None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for blocco in iter(lambda: fh.read(1 << 20), b""):
            h.update(blocco)
    return h.hexdigest()


def scarica(url: str, dest: Path, sha: str, log: Log) -> None:
    """Solo https, e il file si tiene solo se la firma corrisponde."""
    if not url.startswith("https://"):
        raise RuntimeError("scaricamento rifiutato, non è https: " + url)
    log("INFO scarico %s" % url)
    tmp = dest.with_name(dest.name + ".parziale")
    with urllib.request.urlopen(url, timeout=300) as risposta, open(tmp, "wb") as out:
        shutil.copyfileobj(risposta, out)
    trovato = _sha256(tmp)
    if trovato != sha:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("sha256 diverso da quello atteso per %s: %s" % (dest.name, trovato))
    tmp.replace(dest)
    log("INFO verificato %s" % dest.name)


def trova_uv(log: Log) -> str:
    candidati = [
        Path.home() / "Library/Application Support/Photo3D/uv",   # quello che scarica l'app Mac
        Path.home() / ".local/bin/uv",
        Path("/opt/homebrew/bin/uv"),
        Path("/usr/local/bin/uv"),
    ]
    nel_path = shutil.which("uv")
    if nel_path:
        return nel_path
    for c in candidati:
        if c.is_file():
            return str(c)
    raise RuntimeError("uv non trovato. Installalo con: curl -LsSf https://astral.sh/uv/install.sh | sh")


def _esegui(argv: list[str], log: Log) -> None:
    log("COMANDO " + " ".join(argv))
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, bufsize=1)
    assert proc.stdout is not None
    for riga in proc.stdout:
        log(riga.rstrip("\n"))
    if proc.wait() != 0:
        raise RuntimeError("%s ha risposto %d" % (Path(argv[0]).name, proc.returncode))


def _appiattisci(cartella: Path) -> None:
    """Gli zip di OpenMVS hanno una cartella sola dentro: se ne porta su il contenuto."""
    voci = list(cartella.iterdir())
    if len(voci) == 1 and voci[0].is_dir():
        interna = voci[0]
        for v in list(interna.iterdir()):
            v.rename(cartella / v.name)
        interna.rmdir()


def installa(log: Log, solo_scarica: bool = False,
             esegui: Callable[[list[str], Log], None] | None = None,
             scaricatore: Callable[[str, Path, str, Log], None] | None = None) -> dict:
    ok, ragione = registry.installabile()
    if not ok:
        raise RuntimeError(ragione)
    esegui = esegui or _esegui
    scaricatore = scaricatore or scarica

    dove = registry.cartella_open()
    cache = dove / "_cache"
    cache.mkdir(parents=True, exist_ok=True)
    (dove / "manifest.json").unlink(missing_ok=True)  # da qui in poi vale "non installato"

    uv = trova_uv(log)
    esegui([uv, "python", "install", "3.12"], log)
    log("PROGRESS install 10")

    nome, sha = BINARI[chiave_piattaforma()]
    zip_path = cache / nome
    if not zip_path.is_file():
        scaricatore(BASE_MVS + nome, zip_path, sha, log)
    log("PROGRESS install 45")

    if solo_scarica:
        prep = cache / "prep"
        esegui([uv, "venv", "--seed", "--python", "3.12", str(prep)], log)
        py = prep / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        esegui([str(py), "-m", "pip", "download", "-d", str(cache / "wheels"), *PACCHETTI], log)
        shutil.rmtree(prep, ignore_errors=True)
        log("INFO cache pronta in %s: da qui l'installazione funziona senza rete" % cache)
        log("PROGRESS install 100")
        return {"soloScarica": True, "cache": str(cache)}

    venv = dove / "py" / ".venv"
    esegui([uv, "venv", "--relocatable", "--python", "3.12", str(venv)], log)
    log("PROGRESS install 55")
    argomenti = [uv, "pip", "install", "--python", str(registry.python_open())]
    ruota = cache / "wheels"
    if ruota.is_dir():
        argomenti += ["--no-index", "--find-links", str(ruota)]
    esegui(argomenti + PACCHETTI, log)
    log("PROGRESS install 85")

    mvs = registry.openmvs_dir()
    shutil.rmtree(mvs, ignore_errors=True)
    mvs.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(mvs)
    _appiattisci(mvs)
    for voce in mvs.rglob("*"):
        if voce.is_file() and voce.suffix in ("", ".sh"):
            voce.chmod(0o755)
    if sys.platform == "darwin":
        # senza questo Gatekeeper blocca i binari presi da uno zip e il motore non parte mai
        esegui(["/usr/bin/xattr", "-dr", "com.apple.quarantine", str(mvs)], log)
    log("PROGRESS install 95")

    dati = {
        "pycolmap": PYCOLMAP,
        "open3d": OPEN3D,
        "openmvs": OPENMVS,
        "piattaforma": chiave_piattaforma(),
        "cuda": cuda_presente(),
        "sha256": sha,
        "data": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    (dove / "manifest.json").write_text(json.dumps(dati, indent=2))
    log("INFO motore open installato in %s" % dove)
    log("PROGRESS install 100")
    return dati


def rimuovi() -> None:
    shutil.rmtree(registry.cartella_open(), ignore_errors=True)
```

Aggiungi a `engines/__init__.py`:

```python
from .install import installa, rimuovi
```

- [ ] **Step 4: Esegui e verifica che passino**

Run: `cd mac && uv run pytest tests/test_engines_install.py -v`
Expected: 10 PASS

- [ ] **Step 5: Commit**

```bash
git add mac/photo3d_server/engines mac/tests/test_engines_install.py
git commit -m "server: installazione del motore open, con firme sha256 fissate e manifest per ultimo"
```

## Task 7: API del motore

**Files:**
- Modify: `mac/photo3d_server/config.py:9` (`ENGINE_NAMES`)
- Modify: `mac/photo3d_server/api.py` (health, 409, tre rotte nuove)
- Test: `mac/tests/test_api.py`

**Interfaces:**
- Consumes: `engines.available`, `engines.installa`, `engines.rimuovi`,
  `install.PESO_MB`, `install.chiave_piattaforma()` (Task 5 e 6)
- Produces: `GET /api/health` con `openAvailable: bool` e `openDownloadMB: int`;
  `POST|GET /api/engines/open/install`; `DELETE /api/engines/open`

- [ ] **Step 1: Scrivi i test che falliscono**

In `mac/tests/test_api.py`:

```python
def test_health_dice_se_il_motore_open_c_e_e_quanto_pesa(client):
    body = client.get("/api/health").json()
    assert body["openAvailable"] is False
    assert body["openDownloadMB"] in (145, 220, 670)


def test_motore_open_non_installato_risponde_409(client):
    """409 = 'manca, te lo installo?'. 422 resta per i nomi sbagliati."""
    r = client.post("/api/sessions", json={**BODY, "engine": "open"})
    assert r.status_code == 409
    assert "non installato" in r.json()["detail"]


def test_motore_inesistente_resta_422(client):
    r = client.post("/api/sessions", json={**BODY, "engine": "pippo"})
    assert r.status_code == 422


def test_installazione_parte_e_si_puo_seguire(client, monkeypatch):
    from photo3d_server.engines import install as inst

    def finta(log, solo_scarica=False, **kw):
        log("INFO comincio")
        log("PROGRESS install 100")
        return {"openmvs": "2.4.0"}

    monkeypatch.setattr(inst, "installa", finta)
    r = client.post("/api/engines/open/install", json={"soloScarica": False})
    assert r.status_code == 202
    for _ in range(50):
        stato = client.get("/api/engines/open/install").json()
        if stato["stato"] in ("fatto", "fallito"):
            break
        import time
        time.sleep(0.05)
    assert stato["stato"] == "fatto"
    assert stato["percentuale"] == 100.0
    assert any("comincio" in r for r in stato["righe"])


def test_installazione_fallita_riporta_la_ragione(client, monkeypatch):
    from photo3d_server.engines import install as inst

    def finta(log, solo_scarica=False, **kw):
        raise RuntimeError("Su questo Mac non è disponibile")

    monkeypatch.setattr(inst, "installa", finta)
    client.post("/api/engines/open/install", json={"soloScarica": False})
    for _ in range(50):
        stato = client.get("/api/engines/open/install").json()
        if stato["stato"] in ("fatto", "fallito"):
            break
        import time
        time.sleep(0.05)
    assert stato["stato"] == "fallito"
    assert "non è disponibile" in stato["messaggio"]
```

- [ ] **Step 2: Esegui e verifica che falliscano**

Run: `cd mac && uv run pytest tests/test_api.py -k "open or motore or health" -v`
Expected: FAIL (`KeyError: 'openAvailable'`, `404` sulle rotte nuove).

- [ ] **Step 3: Implementa**

In `config.py` riga 9:

```python
ENGINE_NAMES = ("metashape", "odm", "open")
```

In `api.py`, in cima:

```python
import re
import threading

from .engines import install as engine_install
from .engines import registry as engine_registry

PROGRESS_INSTALL_RE = re.compile(r"PROGRESS install ([0-9.]+)")
```

Un corpo per la richiesta, accanto agli altri modelli:

```python
class InstallBody(BaseModel):
    soloScarica: bool = False
```

Dentro `create_app`, prima delle rotte:

```python
    stato_motore: dict = {"stato": "fermo", "messaggio": "", "percentuale": 0.0, "righe": []}
    lucchetto_motore = threading.Lock()

    def _registra(riga: str) -> None:
        with lucchetto_motore:
            stato_motore["righe"].append(riga)
            del stato_motore["righe"][:-300]
            m = PROGRESS_INSTALL_RE.search(riga)
            if m:
                stato_motore["percentuale"] = float(m.group(1))
            else:
                stato_motore["messaggio"] = riga
```

In `health`, aggiungi due chiavi:

```python
            "openAvailable": engine_registry.available("open"),
            "openDownloadMB": engine_install.PESO_MB[engine_install.chiave_piattaforma()],
```

In `create_session`, subito dopo il controllo su `ENGINE_NAMES`:

```python
        if body.engine == "open" and not engine_registry.available("open"):
            raise HTTPException(status_code=409, detail="Motore open non installato sul server")
```

Lo stesso controllo va in `update_session`, dentro il ramo `if body.engine is not None:`.

E le tre rotte nuove:

```python
    @app.post("/api/engines/open/install", status_code=202)
    def installa_motore(body: InstallBody) -> dict:
        with lucchetto_motore:
            if stato_motore["stato"] == "in corso":
                raise HTTPException(status_code=409, detail="Installazione già in corso")
            stato_motore.update(stato="in corso", messaggio="", percentuale=0.0, righe=[])

        def lavora() -> None:
            try:
                engine_install.installa(_registra, solo_scarica=body.soloScarica)
                with lucchetto_motore:
                    stato_motore.update(stato="fatto", percentuale=100.0)
            except Exception as exc:  # noqa: BLE001 - la ragione deve arrivare all'utente
                with lucchetto_motore:
                    stato_motore.update(stato="fallito", messaggio=str(exc))

        threading.Thread(target=lavora, name="photo3d-install", daemon=True).start()
        return dict(stato_motore)

    @app.get("/api/engines/open/install")
    def stato_installazione() -> dict:
        with lucchetto_motore:
            return dict(stato_motore, righe=list(stato_motore["righe"]))

    @app.delete("/api/engines/open")
    def rimuovi_motore() -> dict:
        engine_install.rimuovi()
        with lucchetto_motore:
            stato_motore.update(stato="fermo", messaggio="", percentuale=0.0, righe=[])
        return {"openAvailable": engine_registry.available("open")}
```

Nota: la rotta chiama `engine_install.installa`, non un riferimento importato direttamente, perché
i test sostituiscono l'attributo sul modulo.

- [ ] **Step 4: Esegui e verifica che passino**

Run: `cd mac && uv run pytest tests/ -v`
Expected: tutta la suite PASS.

- [ ] **Step 5: Commit**

```bash
git add mac/photo3d_server/api.py mac/photo3d_server/config.py mac/tests/test_api.py
git commit -m "server: API per installare, seguire e rimuovere il motore open; 409 se manca"
```

## Task 8: comandi da terminale

**Files:**
- Modify: `mac/photo3d_server/__main__.py`
- Test: `mac/tests/test_engines_install.py`

**Interfaces:**
- Consumes: `engines.installa`, `engines.rimuovi` (Task 6)
- Produces: `photo3d-server --installa-motore open [--solo-scarica]`, `--rimuovi-motore open`

- [ ] **Step 1: Scrivi il test che fallisce**

```python
def test_cli_installa_motore(monkeypatch, capsys):
    """Serve a chi ha il server su una macchina senza schermo."""
    from photo3d_server import __main__ as principale
    from photo3d_server.engines import install as inst

    chiamate = []
    monkeypatch.setattr(inst, "installa",
                        lambda log, solo_scarica=False, **kw: chiamate.append(solo_scarica))
    codice = principale.main(["--installa-motore", "open", "--solo-scarica"])
    assert codice == 0
    assert chiamate == [True]
```

- [ ] **Step 2: Esegui e verifica che fallisca**

Run: `cd mac && uv run pytest tests/test_engines_install.py -k cli -v`
Expected: FAIL, `main()` non accetta argomenti o l'opzione non esiste.

- [ ] **Step 3: Implementa**

In `__main__.py`, aggiungi le opzioni al parser esistente e, prima di avviare il server:

```python
    parser.add_argument("--installa-motore", choices=["open"],
                        help="installa il motore gratuito (COLMAP + OpenMVS + Open3D)")
    parser.add_argument("--solo-scarica", action="store_true",
                        help="riempi solo la cache, per preparare una macchina che andrà offline")
    parser.add_argument("--rimuovi-motore", choices=["open"], help="cancella il motore installato")
```

```python
    if args.installa_motore:
        from .engines import install as engine_install

        try:
            engine_install.installa(lambda r: print(r, flush=True),
                                    solo_scarica=args.solo_scarica)
        except RuntimeError as exc:
            print("ERRORE %s" % exc)
            return 1
        return 0
    if args.rimuovi_motore:
        from .engines import install as engine_install

        engine_install.rimuovi()
        print("motore rimosso")
        return 0
```

Se `main()` oggi non accetta una lista di argomenti, cambiane la firma in
`def main(argv: list[str] | None = None) -> int:` e passa `argv` a `parser.parse_args(argv)`.

- [ ] **Step 4: Esegui e verifica che passi**

Run: `cd mac && uv run pytest tests/ -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add mac/photo3d_server/__main__.py mac/tests/test_engines_install.py
git commit -m "server: --installa-motore, --solo-scarica e --rimuovi-motore da terminale"
```

## Task 9: il bottone nelle due finestre

**Files:**
- Create: `mac-app/Photo3DServer/Core/EngineInstaller.swift`
- Modify: `mac-app/Photo3DServer/Views/ServerWindow.swift` (riquadro nuovo sotto quello delle maschere)
- Modify: `mac-app/Photo3DServer/en.lproj/Localizable.strings`, `it.lproj/Localizable.strings`
- Modify: `mac/photo3d_server/desktop.py` (bottone nella scheda principale)

**Interfaces:**
- Consumes: `POST|GET /api/engines/open/install`, `GET /api/health` (Task 7)
- Produces: `@Observable final class EngineInstaller` con `stato: String`, `messaggio: String`,
  `percentuale: Double`, `disponibile: Bool`, `pesoMB: Int`, `func aggiorna() async`,
  `func installa() async`

- [ ] **Step 1: Scrivi `EngineInstaller.swift`**

```swift
import Foundation
import Observation

/// Installa il motore gratuito passando dal server, e ne segue l'avanzamento.
/// L'installazione vera la fa il Python: qui si chiede e si guarda.
@MainActor @Observable
final class EngineInstaller {
    private(set) var stato = "fermo"
    private(set) var messaggio = ""
    private(set) var percentuale: Double = 0
    private(set) var disponibile = false
    private(set) var pesoMB = 220

    private let porta: Int
    private let token: String?

    init(porta: Int, token: String?) {
        self.porta = porta
        self.token = token
    }

    func aggiorna() async {
        guard let salute: Salute = await chiedi("/api/health") else { return }
        disponibile = salute.openAvailable
        pesoMB = salute.openDownloadMB
    }

    func installa() async {
        let avvio: Stato? = await chiedi("/api/engines/open/install", metodo: "POST",
                                         corpo: #"{"soloScarica": false}"#)
        guard let avvio else {
            stato = "fallito"
            messaggio = String(localized: "The server did not answer")
            return
        }
        stato = avvio.stato
        // tetto ai giri: se il server smette di rispondere il ciclo deve finire lo stesso
        for _ in 0..<3600 {
            if stato == "fatto" || stato == "fallito" { break }
            try? await Task.sleep(for: .seconds(1))
            guard let s: Stato = await chiedi("/api/engines/open/install") else { continue }
            stato = s.stato
            messaggio = s.messaggio
            percentuale = s.percentuale
        }
        await aggiorna()
    }

    private func chiedi<T: Decodable>(_ percorso: String, metodo: String = "GET",
                                      corpo: String? = nil) async -> T? {
        guard let url = URL(string: "http://127.0.0.1:\(porta)\(percorso)") else { return nil }
        var richiesta = URLRequest(url: url)
        richiesta.httpMethod = metodo
        if let token { richiesta.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        if let corpo {
            richiesta.httpBody = Data(corpo.utf8)
            richiesta.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        guard let (dati, _) = try? await URLSession.shared.data(for: richiesta) else { return nil }
        return try? JSONDecoder().decode(T.self, from: dati)
    }

    private struct Salute: Decodable { let openAvailable: Bool; let openDownloadMB: Int }
    private struct Stato: Decodable {
        let stato: String; let messaggio: String; let percentuale: Double
    }
}
```

- [ ] **Step 2: Aggiungi il riquadro in `ServerWindow.swift`**

Sotto la sezione del riconoscimento oggetto:

```swift
    private var motoreSection: some View {
        GroupBox(String(localized: "Free engine · COLMAP + OpenMVS")) {
            VStack(alignment: .leading, spacing: 8) {
                if motore.disponibile {
                    Label(String(localized: "Installed"), systemImage: "checkmark.circle.fill")
                        .foregroundStyle(.green)
                } else if motore.stato == "in corso" {
                    ProgressView(value: motore.percentuale, total: 100)
                    Text(motore.messaggio).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                } else {
                    Text(String(localized: "Free alternative to Metashape for objects. Slower on Mac: no GPU acceleration."))
                        .font(.caption).foregroundStyle(.secondary)
                    Button(String(format: String(localized: "Install (≈%d MB)"), motore.pesoMB)) {
                        Task { await motore.installa() }
                    }
                    if motore.stato == "fallito" {
                        Text(motore.messaggio).font(.caption).foregroundStyle(.red)
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .task { await motore.aggiorna() }
    }
```

con `@State private var motore = EngineInstaller(porta: 8765, token: nil)` inizializzato dai valori
veri di `ServerController` (come in Task 3), e `motoreSection` aggiunto alla pila principale
accanto a `logSection`.

- [ ] **Step 3: Traduci**

`en.lproj`:
```
"Free engine · COLMAP + OpenMVS" = "Free engine · COLMAP + OpenMVS";
"Installed" = "Installed";
"Free alternative to Metashape for objects. Slower on Mac: no GPU acceleration." = "Free alternative to Metashape for objects. Slower on Mac: no GPU acceleration.";
"Install (≈%d MB)" = "Install (≈%d MB)";
"The server did not answer" = "The server did not answer";
```

`it.lproj`:
```
"Free engine · COLMAP + OpenMVS" = "Motore gratuito · COLMAP + OpenMVS";
"Installed" = "Installato";
"Free alternative to Metashape for objects. Slower on Mac: no GPU acceleration." = "Alternativa gratuita a Metashape per gli oggetti. Sul Mac è più lento: niente accelerazione GPU.";
"Install (≈%d MB)" = "Installa (≈%d MB)";
"The server did not answer" = "Il server non ha risposto";
```

- [ ] **Step 4: Bottone anche nella finestra Tk**

In `desktop.py`, nella scheda principale:

```python
        ttk.Button(riquadro, text="Installa il motore gratuito",
                   command=self._installa_motore).pack(anchor="w", pady=4)
```

```python
    def _installa_motore(self) -> None:
        """Lancia l'installazione sul server e lascia che il Registro mostri l'avanzamento."""
        import json
        import urllib.request

        richiesta = urllib.request.Request(
            self._url("/api/engines/open/install"), method="POST",
            data=json.dumps({"soloScarica": False}).encode(),
            headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(richiesta, timeout=5).read()
            self._scrivi("Installazione del motore avviata: guarda la scheda Registro")
        except OSError as exc:
            self._scrivi("Installazione non avviata: %s" % exc)
```

- [ ] **Step 5: Verifica**

Run:
```bash
cd mac-app && xcodegen generate && xcodebuild -project Photo3DServer.xcodeproj \
  -scheme Photo3DServer -configuration Debug build 2>&1 | tail -5
```
Expected: `** BUILD SUCCEEDED **`

Poi **l'installazione vera, una volta sola**: premi il bottone e aspetta. Al termine
`~/Library/Application Support/Photo3D/engines/open/manifest.json` deve esistere e
`engines/open/openmvs/DensifyPointCloud --help` deve rispondere senza essere bloccato da Gatekeeper.

- [ ] **Step 6: Commit**

```bash
git add mac-app/Photo3DServer mac/photo3d_server/desktop.py
git commit -m "app server: bottone per installare il motore gratuito, con avanzamento"
```

---

# Fase 2 — La pipeline

Da qui in poi il codice gira nell'**interprete del motore** (Python 3.12), non in quello del server.
Quindi `colmap_job.py` e `open_pipeline/` possono importare `pycolmap`, `open3d` e `numpy`, ma
**non** FastAPI né gli altri moduli del server. Per la stessa ragione, i test di questa fase
collaudano solo le funzioni pure: il resto si verifica con il collaudo vero in Task 16.

## Task 10: scheletro del lavoro e ramo nella coda

**Files:**
- Create: `mac/photo3d_server/colmap_job.py`
- Create: `mac/photo3d_server/open_pipeline/__init__.py` (vuoto)
- Modify: `mac/photo3d_server/queue.py:88-98` (`build_command`)
- Test: `mac/tests/test_queue.py`, `mac/tests/test_colmap_job.py`

**Interfaces:**
- Consumes: `engines.python_open()`, `engines.openmvs_dir()` (Task 5)
- Produces: `colmap_job.progress(fase: str, pct: float) -> None`,
  `colmap_job.info(msg: str) -> None`, `colmap_job.trova_foto(session_dir: Path) -> list[Path]`,
  `colmap_job.usa_maschere(session_dir: Path) -> bool`,
  `colmap_job.spazio_sufficiente(session_dir: Path, n_foto: int) -> tuple[bool, str]`,
  `colmap_job.scrivi_risultato(ms_dir: Path, outputs: dict, stats: dict, scala: dict|None) -> dict`

- [ ] **Step 1: Scrivi i test che falliscono**

Crea `mac/tests/test_colmap_job.py`:

```python
import json

from photo3d_server import colmap_job


def make_session(tmp_path, use_masks=True, object_point=True):
    d = tmp_path / "sessione"
    (d / "photos").mkdir(parents=True)
    (d / "metashape").mkdir()
    (d / "photos" / "IMG_0001.jpg").write_bytes(b"foto")
    (d / "photos" / "IMG_0002.JPG").write_bytes(b"foto")
    (d / "photos" / "._IMG_0003.jpg").write_bytes(b"junk appledouble")
    (d / "photos" / "note.txt").write_text("non è una foto")
    d.joinpath("session.json").write_text(json.dumps({
        "useMasks": use_masks,
        "objectPoint": {"x": 0.5, "y": 0.4} if object_point else None,
    }))
    return d


def test_trova_foto_salta_appledouble_e_non_foto(tmp_path):
    d = make_session(tmp_path)
    nomi = [p.name for p in colmap_job.trova_foto(d)]
    assert nomi == ["IMG_0001.jpg", "IMG_0002.JPG"]


def test_maschere_solo_se_c_e_un_punto_oggetto(tmp_path):
    """Su un rilievo col drone le maschere bucherebbero il terreno: servono solo sugli oggetti."""
    assert colmap_job.usa_maschere(make_session(tmp_path)) is True
    assert colmap_job.usa_maschere(make_session(tmp_path, object_point=False)) is False
    assert colmap_job.usa_maschere(make_session(tmp_path, use_masks=False)) is False


def test_spazio_su_disco_controllato_prima_di_cominciare(tmp_path, monkeypatch):
    """La densificazione scrive temporanei grossi: meglio fermarsi subito che a metà notte."""
    import collections

    d = make_session(tmp_path)
    finto = collections.namedtuple("Uso", "total used free")
    monkeypatch.setattr(colmap_job.shutil, "disk_usage", lambda _p: finto(0, 0, 500 * 1024**3))
    assert colmap_job.spazio_sufficiente(d, 150)[0] is True
    monkeypatch.setattr(colmap_job.shutil, "disk_usage", lambda _p: finto(0, 0, 1 * 1024**3))
    ok, motivo = colmap_job.spazio_sufficiente(d, 150)
    assert ok is False
    assert "GB" in motivo


def test_progress_stampa_il_formato_che_la_coda_sa_leggere(capsys):
    from photo3d_server.queue import PROGRESS_RE

    colmap_job.progress("buildDepthMaps", 42.5)
    riga = capsys.readouterr().out.strip()
    m = PROGRESS_RE.search(riga)
    assert m.group(1) == "buildDepthMaps" and float(m.group(2)) == 42.5


def test_risultato_ha_le_chiavi_di_metashape(tmp_path):
    ms = tmp_path / "metashape"
    ms.mkdir()
    dati = colmap_job.scrivi_risultato(
        ms,
        outputs={"model": "/x/model.obj", "pointCloud": "/x/nuvola.ply", "directory": str(ms)},
        stats={"camerasTotal": 10, "camerasAligned": 9, "faces": 1234, "masked": True},
        scala={"method": "tap", "factor": 2.5},
    )
    su_disco = json.loads((ms / "result.json").read_text())
    assert su_disco == dati
    assert set(dati["outputs"]) == {"model", "pointCloud", "directory"}
    assert dati["stats"]["camerasAligned"] == 9
    assert dati["scale"]["factor"] == 2.5
```

E in `mac/tests/test_queue.py`:

```python
def test_build_command_del_motore_open(storage, settings, monkeypatch, tmp_path):
    """Il motore open si lancia col SUO interprete, non con quello del server."""
    from photo3d_server.engines import registry

    monkeypatch.setenv("PHOTO3D_ENGINES", str(tmp_path / "engines"))
    prepare(storage)
    storage.update(SID, engine="open")
    q = ProcessingQueue(storage, settings)
    argv, env = q.build_command(SID)
    assert argv[0] == str(registry.python_open())
    assert argv[1:] == ["-m", "photo3d_server.colmap_job"]
    assert env["PHOTO3D_OPENMVS"] == str(registry.openmvs_dir())
    assert "photo3d_server" not in env["PYTHONPATH"], "il PYTHONPATH punta alla cartella che CONTIENE il pacchetto"
```

- [ ] **Step 2: Esegui e verifica che falliscano**

Run: `cd mac && uv run pytest tests/test_colmap_job.py tests/test_queue.py -k "colmap or open" -v`
Expected: FAIL, `ModuleNotFoundError: photo3d_server.colmap_job`.

- [ ] **Step 3: Scrivi lo scheletro**

`mac/photo3d_server/colmap_job.py`:

```python
"""Elaborazione con COLMAP + OpenMVS + Open3D — il motore gratuito per gli oggetti.

Gira nell'interprete del motore (`engines/open/py/.venv`), non in quello del server, perché
Open3D non pubblica la wheel per Python 3.13. Parla lo stesso protocollo degli altri motori:
righe "PROGRESS <fase> <pct>" su stdout e metashape/result.json alla fine, così server e app
non distinguono i tre motori.

La percentuale è PER FASE, da 0 a 100 dentro ogni passo: è il nome della fase a dire a che punto
siamo, come fa Metashape.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

ESTENSIONI = (".jpg", ".jpeg", ".png", ".tif", ".tiff")
# la densificazione scrive mappe di profondità e nuvole intermedie: circa 40 MB per foto,
# misurato su sessioni da 12 MP, più 2 GB di margine per mesh e texture.
MB_PER_FOTO = 40
MARGINE_BYTE = 2 * 1024**3


def progress(fase: str, pct: float) -> None:
    print("PROGRESS %s %.1f" % (fase, pct), flush=True)


def info(msg: str) -> None:
    print("INFO " + msg, flush=True)


def comando(argv: list[str]) -> None:
    """Ogni comando esterno si stampa prima di eseguirlo: è ciò che rende il registro leggibile."""
    print("COMANDO " + " ".join(str(a) for a in argv), flush=True)


def trova_foto(session_dir: Path) -> list[Path]:
    foto = []
    for p in sorted((Path(session_dir) / "photos").iterdir()):
        if p.name.startswith("."):      # gli AppleDouble ._* degli exFAT
            continue
        if p.suffix.lower() in ESTENSIONI:
            foto.append(p)
    return foto


def usa_maschere(session_dir: Path) -> bool:
    """Come per ODM: le maschere valgono solo se l'utente ha isolato un oggetto col tocco."""
    try:
        sess = json.loads((Path(session_dir) / "session.json").read_text())
    except (OSError, ValueError):
        return False
    return bool(sess.get("useMasks")) and sess.get("objectPoint") is not None


def spazio_sufficiente(session_dir: Path, n_foto: int) -> tuple[bool, str]:
    """(basta, ragione se no). Fermarsi ora costa un secondo; scoprirlo a metà notte costa la notte."""
    servono = n_foto * MB_PER_FOTO * 1024**2 + MARGINE_BYTE
    libero = shutil.disk_usage(session_dir).free
    if libero >= servono:
        return True, ""
    return False, ("spazio insufficiente: servono circa %.1f GB, liberi %.1f GB"
                   % (servono / 1024**3, libero / 1024**3))


def scrivi_risultato(ms_dir: Path, outputs: dict, stats: dict, scala: dict | None) -> dict:
    result: dict = {"outputs": outputs, "stats": stats}
    if scala:
        result["scale"] = scala
    (Path(ms_dir) / "result.json").write_text(json.dumps(result, indent=2))
    print("RESULT " + json.dumps(result), flush=True)
    return result


def main() -> int:
    session_dir = Path(os.environ["PHOTO3D_SESSION_DIR"])
    preset = os.environ.get("PHOTO3D_PRESET", "medium")
    openmvs = Path(os.environ["PHOTO3D_OPENMVS"])
    info("motore open, preset %s, cartella %s" % (preset, session_dir))
    raise SystemExit("pipeline non ancora collegata")  # Task 16 la completa


if __name__ == "__main__":
    sys.exit(main())
```

Crea `mac/photo3d_server/open_pipeline/__init__.py` vuoto.

In `queue.py`, `build_command`, sostituisci il corpo dell'`if`:

```python
        motore = st.get("engine") or "metashape"
        if motore == "odm":
            argv = [sys.executable, "-m", "photo3d_server.odm_job"]
            env["PHOTO3D_ODM_NODE"] = self.settings.odm_node
        elif motore == "open":
            from .engines import registry as engine_registry

            argv = [str(engine_registry.python_open()), "-m", "photo3d_server.colmap_job"]
            env["PYTHONPATH"] = str(Path(__file__).parent.parent)
            env["PHOTO3D_OPENMVS"] = str(engine_registry.openmvs_dir())
        else:
            argv = [str(self.settings.metashape_app), "-r", str(JOB_SCRIPT)]
        return argv, env
```

- [ ] **Step 4: Esegui e verifica che passino**

Run: `cd mac && uv run pytest tests/ -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add mac/photo3d_server/colmap_job.py mac/photo3d_server/open_pipeline mac/photo3d_server/queue.py mac/tests/test_colmap_job.py mac/tests/test_queue.py
git commit -m "server: scheletro del motore open e ramo nella coda, col suo interprete"
```

## Task 11: pose e nuvola sparsa (`sfm.py`)

**Files:**
- Create: `mac/photo3d_server/open_pipeline/sfm.py`
- Test: `mac/tests/test_open_pipeline.py`

**Interfaces:**
- Consumes: `colmap_job.progress`, `colmap_job.info`
- Produces: `lato_massimo(preset: str) -> int`, `modo_abbinamento(n_foto: int) -> str`,
  `ricostruisci(foto_dir: Path, lavoro: Path, preset: str, log, avanza) -> Reconstruction`,
  `SOGLIA_ESAUSTIVO: int`

- [ ] **Step 1: Scrivi i test che falliscono**

Crea `mac/tests/test_open_pipeline.py`:

```python
import pytest

from photo3d_server.open_pipeline import sfm


def test_lato_massimo_per_preset():
    assert sfm.lato_massimo("preview") == 1600
    assert sfm.lato_massimo("medium") == 2400
    assert sfm.lato_massimo("high") == 3200


def test_preset_sconosciuto_cade_su_medium():
    assert sfm.lato_massimo("pippo") == 2400


def test_abbinamento_esaustivo_fino_alla_soglia():
    """L'esaustivo cresce col quadrato: 150 foto = 11.000 coppie, 400 = 80.000."""
    assert sfm.modo_abbinamento(150) == "esaustivo"
    assert sfm.modo_abbinamento(sfm.SOGLIA_ESAUSTIVO) == "esaustivo"
    assert sfm.modo_abbinamento(sfm.SOGLIA_ESAUSTIVO + 1) == "sequenziale"
```

- [ ] **Step 2: Esegui e verifica che falliscano**

Run: `cd mac && uv run pytest tests/test_open_pipeline.py -v`
Expected: FAIL, `ModuleNotFoundError` su `sfm`.

- [ ] **Step 3: Scrivi `sfm.py`**

```python
"""Pose e nuvola sparsa con pycolmap.

REGOLA: le maschere NON entrano qui. COLMAP le applicherebbe all'estrazione delle feature, quindi
anche al matching, e il contesto attorno all'oggetto è proprio ciò che tiene insieme le pose.
Entrano dopo il denso, come filtro (vedi pulizia.py).

`import pycolmap` sta dentro le funzioni: così i test delle parti pure girano nel venv del server,
dove pycolmap non c'è e non deve esserci.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

SOGLIA_ESAUSTIVO = 300
LATI = {"preview": 1600, "medium": 2400, "high": 3200}


def lato_massimo(preset: str) -> int:
    return LATI.get(preset, LATI["medium"])


def modo_abbinamento(n_foto: int) -> str:
    return "esaustivo" if n_foto <= SOGLIA_ESAUSTIVO else "sequenziale"


def ricostruisci(foto_dir: Path, lavoro: Path, preset: str,
                 log: Callable[[str], None], avanza: Callable[[str, float], None]):
    """Ritorna la Reconstruction più grande. Solleva se non ne esce nessuna."""
    import pycolmap

    lavoro.mkdir(parents=True, exist_ok=True)
    db = lavoro / "database.db"
    foto = [p.name for p in sorted(foto_dir.iterdir())
            if not p.name.startswith(".") and p.suffix.lower() in
            (".jpg", ".jpeg", ".png", ".tif", ".tiff")]
    if not foto:
        raise RuntimeError("nessuna foto in %s" % foto_dir)
    avanza("addPhotos", 100.0)

    opzioni = pycolmap.SiftExtractionOptions()
    opzioni.max_image_size = lato_massimo(preset)
    # camera unica: lo zoom dell'app è bloccato a 1x, quindi un solo set di intrinseci per tutte.
    log("INFO %d foto, camera unica, lato massimo %d px" % (len(foto), lato_massimo(preset)))
    pycolmap.extract_features(database_path=db, image_path=foto_dir, image_list=foto,
                              camera_mode=pycolmap.CameraMode.SINGLE, sift_options=opzioni)
    avanza("matchPhotos", 50.0)

    if modo_abbinamento(len(foto)) == "esaustivo":
        pycolmap.match_exhaustive(db)
    else:
        log("INFO oltre %d foto: abbinamento sequenziale con anelli, non esaustivo"
            % SOGLIA_ESAUSTIVO)
        pycolmap.match_sequential(db)
    avanza("matchPhotos", 100.0)

    uscita = lavoro / "sparse"
    uscita.mkdir(exist_ok=True)
    mappe = pycolmap.incremental_mapping(database_path=db, image_path=foto_dir, output_path=uscita)
    if not mappe:
        raise RuntimeError("COLMAP non è riuscito ad allineare nessuna foto")
    migliore = max(mappe.values(), key=lambda r: r.num_reg_images())
    if len(mappe) > 1:
        log("INFO ricostruzione spezzata in %d modelli: tengo il più grande (%d camere su %d)"
            % (len(mappe), migliore.num_reg_images(), len(foto)))
    if migliore.num_reg_images() < 0.6 * len(foto):
        log("INFO ATTENZIONE: allineate solo %d camere su %d"
            % (migliore.num_reg_images(), len(foto)))
    avanza("alignCameras", 100.0)
    return migliore
```

- [ ] **Step 4: Esegui e verifica che passino**

Run: `cd mac && uv run pytest tests/test_open_pipeline.py -v`
Expected: 3 PASS

- [ ] **Step 5: Verifica le firme di pycolmap contro la versione installata**

Le firme di `pycolmap` cambiano fra versioni. Con il motore installato (Task 9):

```bash
ENG=~/Library/Application\ Support/Photo3D/engines/open/py/.venv/bin/python
"$ENG" -c "import pycolmap, inspect; print(inspect.signature(pycolmap.extract_features)); print(inspect.signature(pycolmap.incremental_mapping)); print(pycolmap.__version__)"
```
Expected: i nomi dei parametri usati sopra (`database_path`, `image_path`, `image_list`,
`camera_mode`, `sift_options`, `output_path`) compaiono nelle firme. Se un nome è diverso, adegua
`sfm.py` — **non** i test, che non li toccano.

- [ ] **Step 6: Commit**

```bash
git add mac/photo3d_server/open_pipeline/sfm.py mac/tests/test_open_pipeline.py
git commit -m "motore open: pose e nuvola sparsa con pycolmap, senza maschere nel matching"
```

## Task 12: nuvola densa con OpenMVS (`dense.py`)

**Files:**
- Create: `mac/photo3d_server/open_pipeline/dense.py`
- Test: `mac/tests/test_open_pipeline.py`

**Interfaces:**
- Consumes: `PHOTO3D_OPENMVS` (cartella dei binari), `colmap_job.comando`
- Produces: `percentuale(riga: str) -> float | None`,
  `opzioni_densificazione(preset: str, cuda: bool) -> list[str]`,
  `esegui(binario: Path, argomenti: list[str], fase: str, log, avanza) -> None`,
  `densifica(openmvs: Path, lavoro: Path, preset: str, cuda: bool, log, avanza) -> Path`

- [ ] **Step 1: Scrivi i test che falliscono**

Aggiungi a `mac/tests/test_open_pipeline.py`:

```python
from photo3d_server.open_pipeline import dense


def test_percentuale_letta_dalle_righe_di_openmvs():
    assert dense.percentuale("Estimated depth-maps 42%  (00m12s)") == 42.0
    assert dense.percentuale("Fusing depth-maps 100%") == 100.0
    assert dense.percentuale("Loading scene...") is None


def test_percentuale_ignora_i_numeri_fuori_scala():
    """Una riga con '250%' non è un avanzamento: meglio niente che una barra impazzita."""
    assert dense.percentuale("scene has 250% more points than expected") is None


def test_opzioni_densificazione_per_preset():
    assert "--resolution-level" in dense.opzioni_densificazione("medium", cuda=False)
    livello = dense.opzioni_densificazione("preview", cuda=False)
    assert livello[livello.index("--resolution-level") + 1] == "3"
    assert dense.opzioni_densificazione("high", cuda=False)[1] == "1"


def test_texture_piu_piccola_solo_in_anteprima():
    assert dense.opzioni_texture("preview")[1] == "4096"
    assert dense.opzioni_texture("medium")[1] == "8192"
    assert dense.opzioni_texture("high")[1] == "8192"


def test_senza_cuda_niente_uso_della_gpu():
    assert "--cuda-device" not in dense.opzioni_densificazione("high", cuda=False)
    assert "--cuda-device" in dense.opzioni_densificazione("high", cuda=True)


def test_esegui_traduce_le_percentuali_in_progress(monkeypatch, tmp_path):
    """Lo stdout di OpenMVS diventa PROGRESS per la coda, senza inventare bande globali."""
    righe = ["Loading scene...", "Estimated depth-maps 10%", "Estimated depth-maps 90%", "done"]
    avanzamenti = []

    class FintoProc:
        returncode = 0
        stdout = iter(r + "\n" for r in righe)
        def wait(self): return 0

    monkeypatch.setattr(dense.subprocess, "Popen", lambda *a, **k: FintoProc())
    dense.esegui(tmp_path / "DensifyPointCloud", [], "buildDepthMaps",
                 log=lambda r: None, avanza=lambda f, p: avanzamenti.append((f, p)))
    assert avanzamenti == [("buildDepthMaps", 10.0), ("buildDepthMaps", 90.0)]
```

- [ ] **Step 2: Esegui e verifica che falliscano**

Run: `cd mac && uv run pytest tests/test_open_pipeline.py -k "percentuale or densificazione or cuda or esegui" -v`
Expected: FAIL, `ModuleNotFoundError` su `dense`.

- [ ] **Step 3: Scrivi `dense.py`**

```python
"""Involucri sui binari OpenMVS e traduzione del loro stdout in PROGRESS.

I binari stampano già le loro percentuali: qui si riscrivono nel formato che la coda legge,
esattamente come odm_job.py fa con le percentuali di NodeODM.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Callable

PERCENTUALE = re.compile(r"\b(\d{1,3})%")
LIVELLI = {"preview": "3", "medium": "2", "high": "1"}


def percentuale(riga: str) -> float | None:
    m = PERCENTUALE.search(riga)
    if not m:
        return None
    valore = float(m.group(1))
    return valore if 0.0 <= valore <= 100.0 else None


def opzioni_densificazione(preset: str, cuda: bool) -> list[str]:
    opzioni = ["--resolution-level", LIVELLI.get(preset, "2")]
    if cuda:
        opzioni += ["--cuda-device", "0"]
    return opzioni


def opzioni_texture(preset: str) -> list[str]:
    """4096 in anteprima, 8192 altrove: una texture grande su un preset veloce è sprecata."""
    return ["--max-texture-size", "4096" if preset == "preview" else "8192"]


def esegui(binario: Path, argomenti: list[str], fase: str,
           log: Callable[[str], None], avanza: Callable[[str, float], None]) -> None:
    argv = [str(binario), *[str(a) for a in argomenti]]
    log("COMANDO " + " ".join(argv))
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, bufsize=1)
    ultima = -1.0
    for riga in proc.stdout:
        riga = riga.rstrip("\n")
        pct = percentuale(riga)
        if pct is not None and pct != ultima:
            ultima = pct
            avanza(fase, pct)
        else:
            log(riga)
    if proc.wait() != 0:
        raise RuntimeError("%s ha risposto %d" % (Path(argv[0]).name, proc.returncode))


def densifica(openmvs: Path, lavoro: Path, preset: str, cuda: bool,
              log: Callable[[str], None], avanza: Callable[[str, float], None]) -> Path:
    """Da COLMAP a una nuvola densa. Ritorna il .mvs denso."""
    scena = lavoro / "scene.mvs"
    esegui(openmvs / "InterfaceCOLMAP",
           ["-i", lavoro, "-o", scena, "--image-folder", lavoro.parent / "photos"],
           "buildDepthMaps", log, avanza)
    esegui(openmvs / "DensifyPointCloud",
           [scena, *opzioni_densificazione(preset, cuda), "-w", lavoro],
           "buildDepthMaps", log, avanza)
    denso = lavoro / "scene_dense.mvs"
    if not denso.is_file():
        raise RuntimeError("DensifyPointCloud non ha prodotto %s" % denso.name)
    return denso
```

- [ ] **Step 4: Esegui e verifica che passino**

Run: `cd mac && uv run pytest tests/test_open_pipeline.py -v`
Expected: 9 PASS

- [ ] **Step 5: Verifica i nomi delle opzioni contro i binari installati**

I flag di OpenMVS cambiano fra versioni. Con il motore installato (Task 9):

```bash
MVS=~/Library/Application\ Support/Photo3D/engines/open/openmvs
"$MVS/DensifyPointCloud" --help 2>&1 | grep -E "resolution-level|cuda-device"
"$MVS/TextureMesh" --help 2>&1 | grep -E "texture-size|export-type"
```
Expected: i quattro flag usati in `dense.py` compaiono nell'elenco. Se uno ha un nome diverso,
correggi `dense.py` **e** il test che lo nomina, e scrivi il nome vero in un commento.

- [ ] **Step 6: Commit**

```bash
git add mac/photo3d_server/open_pipeline/dense.py mac/tests/test_open_pipeline.py
git commit -m "motore open: nuvola densa con OpenMVS, con le sue percentuali tradotte in PROGRESS"
```

## Task 13: la scala dal tocco (`scala.py`)

**Files:**
- Create: `mac/photo3d_server/open_pipeline/scala.py`
- Test: `mac/tests/test_open_pipeline.py`

**Interfaces:**
- Consumes: `scale.json` scritto da `queue._write_scale_file` (chiavi `method`, `photo`, `a`, `b`,
  `lengthMM`), una `pycolmap.Reconstruction`, la nuvola densa
- Produces: `raggio(camera, immagine, punto_px) -> tuple[np.ndarray, np.ndarray]`,
  `punto_sul_raggio(punti: np.ndarray, origine, direzione, raggio_cilindro: float) -> np.ndarray | None`,
  `calcola(scale_json: dict, ricostruzione, punti: np.ndarray, log) -> dict | None`

- [ ] **Step 1: Scrivi i test che falliscono**

Aggiungi a `mac/tests/test_open_pipeline.py`:

```python
import numpy as np

from photo3d_server.open_pipeline import scala


def test_punto_sul_raggio_prende_il_piu_vicino_alla_camera():
    """Fra i punti dentro il cilindro vince quello davanti, che è la superficie vista."""
    origine = np.array([0.0, 0.0, 0.0])
    direzione = np.array([0.0, 0.0, 1.0])
    punti = np.array([
        [0.001, 0.0, 5.0],    # sulla linea, lontano  (retro dell'oggetto)
        [0.002, 0.0, 2.0],    # sulla linea, vicino   (fronte: questo)
        [1.000, 0.0, 1.0],    # vicinissimo ma fuori dal cilindro
    ])
    trovato = scala.punto_sul_raggio(punti, origine, direzione, raggio_cilindro=0.01)
    assert np.allclose(trovato, [0.002, 0.0, 2.0])


def test_punto_sul_raggio_torna_none_se_non_c_e_niente():
    """Tocco sullo sfondo: meglio nessuna scala che una scala inventata."""
    punti = np.array([[5.0, 5.0, 5.0]])
    assert scala.punto_sul_raggio(punti, np.zeros(3), np.array([0.0, 0.0, 1.0]), 0.01) is None


def test_fattore_di_scala_su_geometria_nota():
    """Due punti a 0.05 unità dichiarati 100 mm: il fattore deve essere 2000 mm/unità."""
    a = np.array([0.0, 0.0, 1.0])
    b = np.array([0.05, 0.0, 1.0])
    assert scala.fattore(a, b, lunghezza_mm=100.0) == pytest.approx(2000.0)


def test_fattore_rifiuta_due_punti_coincidenti():
    a = np.array([1.0, 1.0, 1.0])
    with pytest.raises(ValueError):
        scala.fattore(a, a.copy(), lunghezza_mm=100.0)
```

- [ ] **Step 2: Esegui e verifica che falliscano**

Run: `cd mac && uv run pytest tests/test_open_pipeline.py -k "raggio or fattore" -v`
Expected: FAIL, `ModuleNotFoundError` su `scala`.

- [ ] **Step 3: Scrivi `scala.py`**

```python
"""Dal tocco dell'utente ai millimetri.

`scale.json` lo scrive già la coda, con i due punti in pixel RAW sulla foto toccata. Qui quei due
punti diventano due raggi nel mondo e poi due punti 3D sulla nuvola.

ORDINE VINCOLANTE: si calcola sulla nuvola GREZZA, tavolo compreso, perché la stecca sta sul tavolo
e non sull'oggetto. Il fattore, che è un numero puro, si applica all'esportazione.
"""
from __future__ import annotations

from typing import Callable

import numpy as np


def raggio(camera, immagine, punto_px) -> tuple[np.ndarray, np.ndarray]:
    """(origine, direzione unitaria) nel mondo, per un punto in pixel sull'immagine."""
    normalizzato = camera.cam_from_img(np.asarray([punto_px], dtype=float))[0]
    dir_cam = np.array([normalizzato[0], normalizzato[1], 1.0])
    posa = immagine.cam_from_world.inverse()
    origine = np.asarray(posa.translation, dtype=float)
    direzione = np.asarray(posa.rotation.matrix(), dtype=float) @ dir_cam
    return origine, direzione / np.linalg.norm(direzione)


def punto_sul_raggio(punti: np.ndarray, origine: np.ndarray, direzione: np.ndarray,
                     raggio_cilindro: float) -> np.ndarray | None:
    """Fra i punti entro un cilindro stretto attorno al raggio, il più vicino alla camera."""
    relativi = punti - origine
    lungo = relativi @ direzione
    davanti = lungo > 0
    if not davanti.any():
        return None
    scarto = np.linalg.norm(relativi - np.outer(lungo, direzione), axis=1)
    dentro = davanti & (scarto <= raggio_cilindro)
    if not dentro.any():
        return None
    indici = np.flatnonzero(dentro)
    return punti[indici[np.argmin(lungo[indici])]]


def fattore(a: np.ndarray, b: np.ndarray, lunghezza_mm: float) -> float:
    distanza = float(np.linalg.norm(np.asarray(b) - np.asarray(a)))
    if distanza <= 0:
        raise ValueError("i due punti coincidono: impossibile ricavare la scala")
    return lunghezza_mm / distanza


def calcola(scale_json: dict, ricostruzione, punti: np.ndarray,
            log: Callable[[str], None]) -> dict | None:
    """None quando la scala non si può ricavare: mai un numero inventato."""
    metodo = scale_json.get("method")
    if metodo == "targets":
        log("INFO scala: i marker codificati non sono supportati dal motore open, "
            "usa il tocco o la stecca")
        return None
    if metodo not in ("tap", "ruler"):
        return None

    stem = scale_json["photo"]
    trovata = next((im for im in ricostruzione.images.values()
                    if im.name.rsplit(".", 1)[0] == stem), None)
    if trovata is None:
        log("INFO scala: la foto %s non è fra quelle allineate" % stem)
        return None
    camera = ricostruzione.cameras[trovata.camera_id]

    diagonale = float(np.linalg.norm(punti.max(axis=0) - punti.min(axis=0)))
    cilindro = diagonale * 0.01
    estremi = []
    for chiave in ("a", "b"):
        origine, direzione = raggio(camera, trovata, scale_json[chiave])
        p = punto_sul_raggio(punti, origine, direzione, cilindro)
        if p is None:
            log("INFO scala: il punto %s cade nel vuoto (sfondo?), modello senza scala" % chiave)
            return None
        estremi.append(p)

    try:
        f = fattore(estremi[0], estremi[1], float(scale_json["lengthMM"]))
    except ValueError as exc:
        log("INFO scala: %s" % exc)
        return None
    log("INFO scala: %s, fattore %.4f mm per unità" % (metodo, f))
    return {"method": metodo, "factor": f, "lengthMM": float(scale_json["lengthMM"]),
            "photo": stem}
```

- [ ] **Step 4: Esegui e verifica che passino**

Run: `cd mac && uv run pytest tests/test_open_pipeline.py -v`
Expected: 13 PASS. Serve `import pytest` in cima al file di test, se non c'è già.

- [ ] **Step 5: Commit**

```bash
git add mac/photo3d_server/open_pipeline/scala.py mac/tests/test_open_pipeline.py
git commit -m "motore open: la scala dal tocco, calcolata sulla nuvola grezza"
```

## Task 14: staccare l'oggetto dal tavolo (`pulizia.py`)

**Files:**
- Create: `mac/photo3d_server/open_pipeline/pulizia.py`
- Test: `mac/tests/test_open_pipeline.py`

**Interfaces:**
- Consumes: `numpy`, `open3d`, il seme 3D ricavato dal tocco (`scala.raggio` +
  `scala.punto_sul_raggio`)
- Produces: `grappolo_del_seme(etichette: np.ndarray, punti: np.ndarray, seme: np.ndarray) -> int`,
  `applica_o_rinuncia(prima: int, dopo: int, log) -> bool`, `SOGLIA_RINUNCIA: float`,
  `pulisci(nuvola, seme, mm_per_unita, log, maschere=None) -> "open3d.geometry.PointCloud"`

- [ ] **Step 1: Scrivi i test che falliscono**

```python
from photo3d_server.open_pipeline import pulizia


def test_grappolo_del_seme_non_e_il_piu_grande():
    """La lezione della ciotola: 'il grappolo più grande' sbaglia quando il tavolo è enorme."""
    punti = np.array([[0.0, 0, 0], [0.1, 0, 0], [0.2, 0, 0],   # tavolo, grappolo 0
                      [5.0, 0, 0], [5.1, 0, 0]])                # oggetto, grappolo 1
    etichette = np.array([0, 0, 0, 1, 1])
    seme = np.array([5.05, 0.0, 0.0])
    assert pulizia.grappolo_del_seme(etichette, punti, seme) == 1


def test_grappolo_del_seme_ignora_il_rumore():
    """DBSCAN marca il rumore con -1: un seme finito lì non deve scegliere il rumore."""
    punti = np.array([[0.0, 0, 0], [5.0, 0, 0], [5.1, 0, 0]])
    etichette = np.array([-1, 1, 1])
    assert pulizia.grappolo_del_seme(etichette, punti, np.array([0.01, 0.0, 0.0])) == 1


def test_la_pulizia_si_tira_indietro_se_toglie_troppo():
    """Il guscio visivo al 96% aveva cancellato tutto: da qui in poi non può più succedere."""
    righe = []
    assert pulizia.applica_o_rinuncia(10_000, 9_000, righe.append) is True
    assert pulizia.applica_o_rinuncia(10_000, 500, righe.append) is False
    assert any("tiro indietro" in r for r in righe)


def test_soglia_di_rinuncia_al_novanta_per_cento():
    assert pulizia.SOGLIA_RINUNCIA == pytest.approx(0.10)
    assert pulizia.applica_o_rinuncia(1000, 100, lambda r: None) is True
    assert pulizia.applica_o_rinuncia(1000, 99, lambda r: None) is False
```

- [ ] **Step 2: Esegui e verifica che falliscano**

Run: `cd mac && uv run pytest tests/test_open_pipeline.py -k "grappolo or pulizia or rinuncia or soglia" -v`
Expected: FAIL, `ModuleNotFoundError` su `pulizia`.

- [ ] **Step 3: Scrivi `pulizia.py`**

```python
"""Staccare l'oggetto dal tavolo, senza cancellarlo per sbaglio.

Ordine: piano RANSAC (il tavolo), grappolo DBSCAN che contiene il SEME del tocco (non il più
grande: sulla ciotola oggetto e tavolo erano un corpo solo), rimozione outlier leggera.

E sopra a tutto una guardia: se la pulizia toglie più del 90% dei punti NON si applica.
"""
from __future__ import annotations

from typing import Callable

import numpy as np

SOGLIA_RINUNCIA = 0.10   # sotto il 10% dei punti superstiti, la pulizia ha sbagliato


def grappolo_del_seme(etichette: np.ndarray, punti: np.ndarray, seme: np.ndarray) -> int:
    """Etichetta del grappolo che contiene il punto toccato. -1 (rumore) non conta mai."""
    validi = np.flatnonzero(etichette >= 0)
    if validi.size == 0:
        raise RuntimeError("DBSCAN non ha trovato nessun grappolo")
    distanze = np.linalg.norm(punti[validi] - np.asarray(seme), axis=1)
    return int(etichette[validi[int(np.argmin(distanze))]])


def applica_o_rinuncia(prima: int, dopo: int, log: Callable[[str], None]) -> bool:
    if prima <= 0:
        return False
    if dopo >= prima * SOGLIA_RINUNCIA:
        return True
    log("INFO pulizia: da %d a %d punti, troppo aggressiva: mi tiro indietro e tengo la nuvola grezza"
        % (prima, dopo))
    return False


def pulisci(nuvola, seme: np.ndarray, mm_per_unita: float | None,
            log: Callable[[str], None], maschere: dict | None = None):
    """`nuvola` è una open3d.geometry.PointCloud. Ritorna quella pulita, o l'originale."""
    import open3d as o3d

    originale = nuvola
    punti = np.asarray(nuvola.points)
    prima = len(punti)
    if prima == 0:
        return originale

    # 1. il piano più grande è il tavolo; soglia in millimetri veri quando la scala si conosce
    soglia = (2.0 / mm_per_unita) if mm_per_unita else float(np.linalg.norm(
        punti.max(axis=0) - punti.min(axis=0))) * 0.002
    modello, dentro = nuvola.segment_plane(distance_threshold=soglia,
                                           ransac_n=3, num_iterations=1000)
    tenuti = nuvola.select_by_index(dentro, invert=True)
    log("INFO pulizia: tolto il piano del tavolo (%d punti)" % len(dentro))

    # 2. il grappolo che contiene il seme, non il più grande
    etichette = np.asarray(tenuti.cluster_dbscan(eps=soglia * 5, min_points=20))
    punti_t = np.asarray(tenuti.points)
    try:
        scelto = grappolo_del_seme(etichette, punti_t, seme)
    except RuntimeError as exc:
        log("INFO pulizia: %s, tengo la nuvola grezza" % exc)
        return originale
    tenuti = tenuti.select_by_index(np.flatnonzero(etichette == scelto).tolist())

    # 3. outlier, con mano leggera
    tenuti, _ = tenuti.remove_statistical_outlier(nb_neighbors=20, std_ratio=2.5)

    if not applica_o_rinuncia(prima, len(tenuti.points), log):
        return originale
    log("INFO pulizia: da %d a %d punti" % (prima, len(tenuti.points)))
    return tenuti
```

- [ ] **Step 4: Esegui e verifica che passino**

Run: `cd mac && uv run pytest tests/test_open_pipeline.py -v`
Expected: 17 PASS

- [ ] **Step 5: Commit**

```bash
git add mac/photo3d_server/open_pipeline/pulizia.py mac/tests/test_open_pipeline.py
git commit -m "motore open: pulizia col grappolo del seme e la guardia che si tira indietro"
```

## Task 15: il guscio visivo dalle maschere

**Files:**
- Modify: `mac/photo3d_server/open_pipeline/pulizia.py` (aggiunge `guscio_visivo`)
- Test: `mac/tests/test_open_pipeline.py`

**Interfaces:**
- Consumes: `masks/<stem>.png` (bianco = oggetto), una `pycolmap.Reconstruction`
- Produces: `dentro_maschera(maschera: np.ndarray, uv: np.ndarray) -> np.ndarray`,
  `guscio_visivo(punti, ricostruzione, masks_dir, frazione_minima, log) -> np.ndarray`

- [ ] **Step 1: Scrivi i test che falliscono**

```python
def test_dentro_maschera_legge_bianco_come_oggetto():
    maschera = np.zeros((10, 20), dtype=np.uint8)
    maschera[2:6, 3:9] = 255
    uv = np.array([[5.0, 3.0],      # dentro il bianco
                   [15.0, 8.0],     # sul nero
                   [-1.0, 4.0],     # fuori dall'immagine
                   [19.0, 9.0]])
    dentro = pulizia.dentro_maschera(maschera, uv)
    assert dentro.tolist() == [True, False, False, False]


def test_guscio_scarta_solo_chi_e_fuori_in_troppe_viste():
    """Le maschere sono imperfette: un punto perso in una vista su dieci deve restare."""
    visto_dentro = np.array([9, 1])       # punto 0 dentro in 9 viste, punto 1 in 1 vista
    visto_totale = np.array([10, 10])
    tenuti = pulizia.decide_guscio(visto_dentro, visto_totale, frazione_minima=0.6)
    assert tenuti.tolist() == [True, False]


def test_guscio_tiene_i_punti_che_nessuna_maschera_vede():
    """Senza informazione non si butta: è la regola che ha salvato la ciotola."""
    tenuti = pulizia.decide_guscio(np.array([0]), np.array([0]), frazione_minima=0.6)
    assert tenuti.tolist() == [True]
```

- [ ] **Step 2: Esegui e verifica che falliscano**

Run: `cd mac && uv run pytest tests/test_open_pipeline.py -k "maschera or guscio" -v`
Expected: FAIL, `AttributeError: module ... has no attribute 'dentro_maschera'`.

- [ ] **Step 3: Aggiungi a `pulizia.py`**

```python
def dentro_maschera(maschera: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """True dove la proiezione cade su pixel bianchi (oggetto). Fuori immagine = False."""
    h, w = maschera.shape[:2]
    x = np.round(uv[:, 0]).astype(int)
    y = np.round(uv[:, 1]).astype(int)
    valido = (x >= 0) & (x < w) & (y >= 0) & (y < h)
    out = np.zeros(len(uv), dtype=bool)
    if valido.any():
        out[valido] = maschera[y[valido], x[valido]] > 0
    return out


def decide_guscio(visto_dentro: np.ndarray, visto_totale: np.ndarray,
                  frazione_minima: float) -> np.ndarray:
    """Un punto resta se sta dentro maschera in abbastanza viste — o se nessuna lo vede.
    Le maschere SAM2 non sono perfette: pretendere l'unanimità cancella l'oggetto."""
    con_viste = visto_totale > 0
    tenuti = np.ones(len(visto_totale), dtype=bool)
    tenuti[con_viste] = (visto_dentro[con_viste] / visto_totale[con_viste]) >= frazione_minima
    return tenuti


def guscio_visivo(punti: np.ndarray, ricostruzione, masks_dir, frazione_minima: float,
                  log: Callable[[str], None]) -> np.ndarray:
    """Indici dei punti da tenere. Il modello di distorsione lo applica pycolmap."""
    from pathlib import Path

    from PIL import Image

    visto_dentro = np.zeros(len(punti), dtype=int)
    visto_totale = np.zeros(len(punti), dtype=int)
    usate = 0
    for immagine in ricostruzione.images.values():
        percorso = Path(masks_dir) / (immagine.name.rsplit(".", 1)[0] + ".png")
        if not percorso.is_file():
            continue
        maschera = np.asarray(Image.open(percorso).convert("L"))
        camera = ricostruzione.cameras[immagine.camera_id]
        in_cam = immagine.cam_from_world * punti
        davanti = in_cam[:, 2] > 0
        if not davanti.any():
            continue
        uv = camera.img_from_cam(in_cam[davanti])
        visto_totale[davanti] += 1
        indici = np.flatnonzero(davanti)
        visto_dentro[indici[dentro_maschera(maschera, uv)]] += 1
        usate += 1
    log("INFO guscio visivo: %d maschere usate" % usate)
    return np.flatnonzero(decide_guscio(visto_dentro, visto_totale, frazione_minima))
```

E in `pulisci`, dopo il passo 3, prima della guardia:

```python
    if maschere is not None:
        indici = guscio_visivo(np.asarray(tenuti.points), maschere["ricostruzione"],
                               maschere["cartella"], 0.6, log)
        if len(indici) > 0:
            tenuti = tenuti.select_by_index(indici.tolist())
```

Il parametro `maschere` è già nella firma scritta nel Task 14.

- [ ] **Step 4: Esegui e verifica che passino**

Run: `cd mac && uv run pytest tests/test_open_pipeline.py -v`
Expected: 20 PASS

- [ ] **Step 5: Commit**

```bash
git add mac/photo3d_server/open_pipeline/pulizia.py mac/tests/test_open_pipeline.py
git commit -m "motore open: guscio visivo dalle maschere, senza pretendere l'unanimità"
```

## Task 16: mesh, texture, esportazione e collegamento

**Files:**
- Create: `mac/photo3d_server/open_pipeline/esporta.py`
- Modify: `mac/photo3d_server/colmap_job.py` (`main` completo)
- Test: `mac/tests/test_open_pipeline.py` + collaudo vero

**Interfaces:**
- Consumes: tutti i moduli dei Task 11–15
- Produces: `applica_fattore(mesh, fattore: float) -> None`,
  `nomi_uscita(ms_dir: Path) -> dict[str, Path]`, `main()` completo

- [ ] **Step 1: Scrivi i test che falliscono**

```python
from photo3d_server.open_pipeline import esporta


def test_nomi_uscita_sono_quelli_che_le_app_si_aspettano(tmp_path):
    nomi = esporta.nomi_uscita(tmp_path)
    assert nomi["model"].name == "model.obj"
    assert nomi["pointCloud"].name == "nuvola.ply"
    assert nomi["model"].parent == tmp_path


def test_applica_fattore_scala_attorno_all_origine():
    punti = np.array([[1.0, 0.0, 0.0], [0.0, 2.0, 0.0]])
    scalati = esporta.applica_fattore_ai_punti(punti, 10.0)
    assert np.allclose(scalati, [[10.0, 0, 0], [0, 20.0, 0]])


def test_fattore_none_lascia_i_punti_come_sono():
    punti = np.array([[1.0, 2.0, 3.0]])
    assert np.allclose(esporta.applica_fattore_ai_punti(punti, None), punti)
```

- [ ] **Step 2: Esegui e verifica che falliscano**

Run: `cd mac && uv run pytest tests/test_open_pipeline.py -k "uscita or fattore_ai_punti or fattore_none" -v`
Expected: FAIL, `ModuleNotFoundError` su `esporta`.

- [ ] **Step 3: Scrivi `esporta.py`**

```python
"""Ultimo passo: applica la scala e scrive i file che le app già sanno aprire."""
from __future__ import annotations

from pathlib import Path

import numpy as np


def nomi_uscita(ms_dir: Path) -> dict[str, Path]:
    return {"model": Path(ms_dir) / "model.obj", "pointCloud": Path(ms_dir) / "nuvola.ply"}


def applica_fattore_ai_punti(punti: np.ndarray, fattore: float | None) -> np.ndarray:
    """Il fattore è un numero puro: si applica alla fine, dopo che la scala è stata misurata
    sulla nuvola grezza (vedi scala.py)."""
    if not fattore:
        return punti
    return np.asarray(punti) * float(fattore)


def applica_fattore(geometria, fattore: float | None) -> None:
    """Scala in loco una geometria Open3D (nuvola o mesh) attorno all'origine."""
    if not fattore:
        return
    geometria.scale(float(fattore), center=(0.0, 0.0, 0.0))
```

- [ ] **Step 4: Completa `main()` in `colmap_job.py`**

```python
def main() -> int:
    import numpy as np
    import open3d as o3d

    from .open_pipeline import dense, esporta, pulizia, scala as scala_mod, sfm

    session_dir = Path(os.environ["PHOTO3D_SESSION_DIR"])
    preset = os.environ.get("PHOTO3D_PRESET", "medium")
    openmvs = Path(os.environ["PHOTO3D_OPENMVS"])
    ms_dir = session_dir / "metashape"
    ms_dir.mkdir(exist_ok=True)
    lavoro = ms_dir / "open"
    lavoro.mkdir(exist_ok=True)
    cuda = os.environ.get("PHOTO3D_CUDA") == "1"

    foto = trova_foto(session_dir)
    basta, motivo = spazio_sufficiente(session_dir, len(foto))
    if not basta:
        raise RuntimeError(motivo)
    info("motore open, preset %s, %d foto, cuda %s" % (preset, len(foto), cuda))

    ricostruzione = sfm.ricostruisci(session_dir / "photos", lavoro, preset, info, progress)
    ricostruzione.write(str(lavoro))

    denso = dense.densifica(openmvs, lavoro, preset, cuda, info, progress)
    nuvola = o3d.io.read_point_cloud(str(denso.with_suffix(".ply")))
    punti = np.asarray(nuvola.points)
    progress("buildPointCloud", 30.0)

    # 1) la scala PRIMA della pulizia: la stecca sta sul tavolo, non sull'oggetto
    scala_info = None
    percorso_scala = session_dir / "scale.json"
    if percorso_scala.is_file():
        scala_info = scala_mod.calcola(json.loads(percorso_scala.read_text()),
                                       ricostruzione, punti, info)
    fattore = scala_info["factor"] if scala_info else None
    progress("buildPointCloud", 55.0)

    # 2) la pulizia, col seme preso dal tocco
    if usa_maschere(session_dir):
        sess = json.loads((session_dir / "session.json").read_text())
        tocco = sess["objectPoint"]
        nome = sess.get("objectPhoto") or foto[0].name
        stem = nome.rsplit(".", 1)[0]
        immagine = next((im for im in ricostruzione.images.values()
                         if im.name.rsplit(".", 1)[0] == stem), None)
        seme = None
        if immagine is not None:
            camera = ricostruzione.cameras[immagine.camera_id]
            px = [tocco["x"] * camera.width, tocco["y"] * camera.height]
            origine, direzione = scala_mod.raggio(camera, immagine, px)
            diagonale = float(np.linalg.norm(punti.max(axis=0) - punti.min(axis=0)))
            seme = scala_mod.punto_sul_raggio(punti, origine, direzione, diagonale * 0.01)
        if seme is None:
            info("il punto toccato non si ritrova nella nuvola: salto la pulizia")
        else:
            nuvola = pulizia.pulisci(
                nuvola, seme, fattore, info,
                maschere={"ricostruzione": ricostruzione, "cartella": session_dir / "masks"})
    progress("buildPointCloud", 100.0)

    uscite = esporta.nomi_uscita(ms_dir)
    esporta.applica_fattore(nuvola, fattore)
    o3d.io.write_point_cloud(str(uscite["pointCloud"]), nuvola)
    progress("exportPointCloud", 100.0)

    dense.esegui(openmvs / "ReconstructMesh", [denso, "-w", lavoro], "buildModel", info, progress)
    mesh_mvs = lavoro / "scene_dense_mesh.mvs"
    if cuda and preset != "preview":
        dense.esegui(openmvs / "RefineMesh", [mesh_mvs, "-w", lavoro], "buildModel", info, progress)
        mesh_mvs = lavoro / "scene_dense_mesh_refine.mvs"
    dense.esegui(openmvs / "TextureMesh",
                 [mesh_mvs, "-w", lavoro, "--export-type", "obj",
                  *dense.opzioni_texture(preset)], "buildTexture", info, progress)

    prodotta = next(lavoro.glob("*_texture.obj"), None) or next(lavoro.glob("*mesh*.obj"), None)
    if prodotta is None:
        raise RuntimeError("TextureMesh non ha prodotto nessun .obj in %s" % lavoro)
    mesh = o3d.io.read_triangle_mesh(str(prodotta), enable_post_processing=True)
    esporta.applica_fattore(mesh, fattore)
    o3d.io.write_triangle_mesh(str(uscite["model"]), mesh, write_triangle_uvs=True)
    progress("exportModel", 100.0)

    scrivi_risultato(
        ms_dir,
        outputs={"model": str(uscite["model"]), "pointCloud": str(uscite["pointCloud"]),
                 "directory": str(ms_dir)},
        stats={"camerasTotal": len(foto), "camerasAligned": ricostruzione.num_reg_images(),
               "faces": len(mesh.triangles), "masked": usa_maschere(session_dir)},
        scala=scala_info,
    )
    return 0
```

E in `queue.build_command`, ramo `open`, aggiungi la variabile della GPU:

```python
            manifest = engine_registry.manifest() or {}
            env["PHOTO3D_CUDA"] = "1" if manifest.get("cuda") else "0"
```

- [ ] **Step 5: Esegui i test automatici**

Run: `cd mac && uv run pytest tests/ -v`
Expected: tutta la suite PASS.

- [ ] **Step 6: Il collaudo che conta**

Prendi **una sessione oggetto già elaborata con Metashape**, con la stecca visibile. Duplicala e
rilanciala col motore open dall'app.

Verifica, nell'ordine:
1. `metashape/log.txt` si apre con `motore: open` e le versioni dal manifest;
2. la finestra **Registro** mostra le righe `COMANDO …` di ogni binario OpenMVS;
3. a fine lavoro esistono `metashape/model.obj`, `metashape/nuvola.ply`, `metashape/result.json`;
4. `result.json` ha `stats.camerasAligned` vicino a `camerasTotal`;
5. **la misura**: apri i due modelli e misura lo stesso spigolo. La differenza fra motore open e
   Metashape deve stare **entro l'1%**. Se non ci sta, il sospetto numero uno è il raggio della
   scala che ha agganciato il tavolo invece della stecca: controlla nel log la riga
   `INFO scala: ... fattore ...`.

- [ ] **Step 7: Commit**

```bash
git add mac/photo3d_server/open_pipeline/esporta.py mac/photo3d_server/colmap_job.py mac/photo3d_server/queue.py mac/tests/test_open_pipeline.py
git commit -m "motore open: mesh, texture ed esportazione — la pipeline è collegata"
```

---

# Fase 3 — Le app del telefono

## Task 17: terza voce nel selettore motore

**Files:**
- Modify: `ios/Photo3D/…` (la vista con la scelta del motore) e `ios/Photo3DCore/…` (il modello)
- Modify: `android/app/src/main/res/values/strings.xml`, `values-it/strings.xml`, e la schermata
  con la scelta del motore
- Test: `ios/Photo3DCore/Tests/Photo3DCoreTests/ModelsTests.swift`

**Interfaces:**
- Consumes: `GET /api/health` (`openAvailable`, `openDownloadMB`), `POST /api/engines/open/install`,
  risposta **409** dalla creazione sessione (Task 7)
- Produces: nessuna interfaccia usata da altri task

- [ ] **Step 1: Trova i punti da toccare**

Run:
```bash
grep -rn "odm\|engine" ios/Photo3D ios/Photo3DCore --include=*.swift | grep -v Tests | head -20
grep -rn "engine\|motore" android/app/src/main/java --include=*.kt | head -20
```
Annota i file: ci sarà un enum del motore con due casi e una `Picker`/`SegmentedButton`.

- [ ] **Step 2: Aggiungi il caso `open` al modello iOS e il test**

In `ModelsTests.swift`:

```swift
    @Test func engineOpenSiDecodifica() throws {
        let json = #"{"id":"x","name":"Vaso","engine":"open"}"#
        let sessione = try JSONDecoder().decode(SessionSummary.self, from: Data(json.utf8))
        #expect(sessione.engine == "open")
    }
```

Run: `cd ios && swift test --package-path Photo3DCore 2>&1 | tail -5`
Expected: PASS se `engine` è già una `String`; FAIL se è un enum a due casi — in quel caso aggiungi
il caso `open` all'enum e rilancia.

- [ ] **Step 3: Terza voce nel selettore, con il foglio di installazione**

Nella vista iOS della scelta motore, aggiungi la voce e la gestione del 409:

```swift
    case "open":
        Label("Open (gratuito)", systemImage: "cube.transparent")
```

e, alla risposta 409 dalla creazione sessione:

```swift
    .alert("Motore non installato", isPresented: $mostraInstalla) {
        Button("Installa (\(pesoMB) MB)") { Task { await installaMotore() } }
        Button("Annulla", role: .cancel) {}
    } message: {
        Text("Il motore gratuito non è ancora sul server. L'installazione dura qualche minuto.")
    }
```

- [ ] **Step 4: Le stringhe Android, in tutte e due le lingue**

`android/app/src/main/res/values/strings.xml`:

```xml
<string name="motore_open">Open (free)</string>
<string name="motore_open_assente">The free engine is not installed on the server yet.</string>
<string name="installa_motore">Install (%1$d MB)</string>
```

`values-it/strings.xml`:

```xml
<string name="motore_open">Open (gratuito)</string>
<string name="motore_open_assente">Il motore gratuito non è ancora installato sul server.</string>
<string name="installa_motore">Installa (%1$d MB)</string>
```

- [ ] **Step 5: Verifica sui due telefoni**

Run: `cd android && ./gradlew assembleDebug 2>&1 | tail -3`
Expected: `BUILD SUCCESSFUL`

A mano, su entrambi: scegli il motore Open con il server che non ce l'ha → deve comparire la
proposta di installazione, non un errore. Poi con il motore installato → la sessione parte.
Controlla la schermata in **inglese e in italiano** (su Android:
`adb shell cmd locale set-app-locales <package> --locales it`).

- [ ] **Step 6: Commit**

```bash
git add ios android
git commit -m "app: terza voce nel selettore motore, con la proposta di installarlo se manca"
```

---

# Fase 4 — Documentazione

## Task 18: guida e README

**Files:**
- Modify: `README.md`, `docs/GUIDA.md`, `docs/index.html`, `docs/en.html`
- Modify: `windows/LEGGIMI.md`, `scripts/install-linux.sh` (riga finale di suggerimento)

- [ ] **Step 1: Scrivi la sezione nella guida italiana**

In `docs/GUIDA.md`, accanto alla sezione su NodeODM:

```markdown
### Motore gratuito per gli oggetti (COLMAP + OpenMVS)

Alternativa a Metashape che non costa niente. Si installa da sola: nell'app Mac, riquadro
**Motore gratuito**, bottone **Installa**. Da terminale:

    photo3d-server --installa-motore open

Pesa circa 220 MB su Mac, 145 su Windows, 670 su Linux.

**Prima di partire per il campo**, con la rete ancora buona:

    photo3d-server --installa-motore open --solo-scarica

riempie la cache, così l'installazione vera funziona anche senza connessione.

**Cosa sapere:**

- sul Mac è da tre a cinque volte più lento di Metashape, perché OpenMVS lì gira solo su CPU;
  con una GPU NVIDIA su Windows i tempi tornano paragonabili;
- i **Mac Intel** non sono supportati (pycolmap pubblica solo la versione Apple Silicon);
- la scala funziona col **tocco** e con la **stecca**; i marker codificati no, quelli restano
  solo su Metashape;
- la fusione di due lati non è ancora disponibile su questo motore.
```

- [ ] **Step 2: La stessa sezione in inglese**

Aggiungi la traduzione in `docs/en.html` e la voce corrispondente in `docs/index.html`, seguendo la
struttura già presente per NodeODM (stessa classe CSS, stesso posto nell'indice).

- [ ] **Step 3: README e note di piattaforma**

In `README.md`, sotto la riga del `docker run` di NodeODM, aggiungi:

```markdown
Motore gratuito per gli oggetti, senza Docker: `photo3d-server --installa-motore open`
```

Stessa riga in `windows/LEGGIMI.md` e nell'eco finale di `scripts/install-linux.sh`.

- [ ] **Step 4: Verifica**

Run: `grep -rn "installa-motore" README.md docs windows scripts | wc -l`
Expected: almeno 5 riscontri.

- [ ] **Step 5: Commit**

```bash
git add README.md docs windows scripts
git commit -m "docs: il motore gratuito per gli oggetti, con installazione e limiti"
```
