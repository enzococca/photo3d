# Motore open per gli oggetti (COLMAP + OpenMVS + Open3D) — design

Data: 2026-09-01. Decisioni prese con l'utente: sostituto **completo** per gli oggetti (non un
motore ridotto); motore in una **cartella propria con il suo interprete** (non un extra del venv del
server, non Docker); prima versione a **sessione singola**, fusione di due lati rimandata; deve
girare su Mac Apple Silicon, PC Windows con NVIDIA, Linux con NVIDIA e su un portatile **senza rete**.
Aggiunta in revisione: **visualizzatore del registro** nell'app server (finestra completa su Mac,
scheda essenziale su Windows/Linux; sul telefono no, per ora).

## Il problema

Oggi l'unico motore capace di trattare gli oggetti è Metashape, che costa una licenza. Il motore
gratuito già presente, ODM, è nato per i rilievi da drone: non ha la scala dal tocco, non usa le
maschere come servirebbe a un oggetto, e richiede Docker acceso. Serve un terzo motore, gratuito,
che sugli **oggetti** faccia quello che fa Metashape — maschere, scala, misure, mesh texturizzata,
esportazione — e che si installi **da solo, su richiesta**, sulle tre piattaforme.

## Numeri che vincolano il progetto (misurati il 2026-09-01)

| Componente | macOS arm64 | Windows x64 | Linux x64 |
|---|---|---|---|
| Python 3.12 installato da `uv` | ~30 MB | ~30 MB | ~30 MB |
| pycolmap 4.1.1 (wheel PyPI) | 20 MB | 23 MB | 28 MB |
| Open3D 0.19.0 (wheel PyPI) | 103 MB | 69 MB | 448 MB |
| OpenMVS 2.4.0 (binari ufficiali) | 68 MB | 22 MB | 165 MB |
| **totale da scaricare** | **~220 MB** | **~145 MB** | **~670 MB** |

Confronto: il pacchetto SAM2 già gestito allo stesso modo pesa ~1 GB.

Vincoli che discendono dalle misure:

- **Open3D non pubblica la wheel per Python 3.13**, che è la versione del venv del server. Il motore
  ha quindi bisogno di un interprete proprio (3.12). È la ragione tecnica della scelta B.
- **pycolmap non pubblica la wheel per macOS Intel** (solo `macosx_14_0_arm64`): sui Mac Intel il
  motore open non è installabile e va rifiutato con una ragione esplicita.
- **La build CUDA di OpenMVS per Windows è un `.7z`**, che la libreria standard di Python non apre;
  l'installazione automatica prende la build `zip` (CPU). Su Linux la build CUDA non è pubblicata.

## Architettura

```
<Application Support|~/.photo3d>/Photo3D/engines/open/
├── manifest.json          versioni, sha256, piattaforma, cuda sì/no — scritto PER ULTIMO
├── py/.venv/              Python 3.12 (uv) + pycolmap, open3d, numpy, pillow
└── openmvs/               InterfaceCOLMAP, DensifyPointCloud, ReconstructMesh,
                           RefineMesh, TextureMesh
```

Il venv del server resta a Python 3.13 e immutato. La coda lancia il motore come **processo
esterno**, esattamente come fa oggi con Metashape (che gira nel proprio interprete 3.9):

```python
elif engine == "open":
    argv = [str(engines.python_open()), "-m", "photo3d_server.colmap_job"]
    env["PYTHONPATH"] = str(Path(__file__).parent.parent)
    env["PHOTO3D_OPENMVS"] = str(engines.openmvs_dir())
```

Conseguenze volute: il controllo di avvio della app Mac (`uv sync --inexact` a ogni lancio) non si
appesantisce per chi il motore open non lo usa; disinstallare è cancellare una cartella; la cartella
è autosufficiente e si può **copiare su chiavetta** per il campo senza rete.

## Componenti

- **`photo3d_server/engines/registry.py`** — sa quali motori esistono, se sono disponibili e come si
  lanciano. Estrae dalla `queue.build_command` il ramo che oggi è scritto in linea. Espone
  `available("open") -> bool`, `python_open() -> Path`, `openmvs_dir() -> Path`, `manifest() -> dict`,
  riesportate da `engines/__init__.py` perché la coda scriva `engines.python_open()`.
- **`photo3d_server/engines/install.py`** — cinque passi sempre uguali: trova o scarica `uv`; crea il
  venv 3.12; installa le wheel; scarica lo zip OpenMVS **verificando lo sha256**; scrive il manifest.
  Tabella per piattaforma di URL e checksum **fissata nel codice**; solo https; niente esecuzione di
  ciò che non è in tabella. Su macOS toglie la quarantena dai binari scompattati
  (`xattr -dr com.apple.quarantine`), senza cui Gatekeeper impedisce l'esecuzione. Modalità
  `solo_scarica` per preparare il campo. Stampa avanzamento riga per riga.
- **`photo3d_server/colmap_job.py`** — il conduttore, gira nell'interprete a fianco. Legge le stesse
  variabili d'ambiente dello script Metashape, stampa `PROGRESS <fase> <pct>`, scrive
  `metashape/result.json`. Non contiene algoritmi: chiama i moduli sotto.
- **`photo3d_server/open_pipeline/sfm.py`** — pycolmap: estrazione feature, abbinamento, mappatura
  incrementale. Organizzato in modo che una futura ricostruzione **a due lati nella stessa mappa**
  sia un'aggiunta, non una riscrittura.
- **`photo3d_server/open_pipeline/dense.py`** — involucri sui binari OpenMVS; traduce il loro stdout
  in percentuali, come `odm_job.py` fa con NodeODM.
- **`photo3d_server/open_pipeline/scala.py`** — da `scale.json` al fattore in millimetri.
- **`photo3d_server/open_pipeline/pulizia.py`** — piano del tavolo, grappoli, outlier, guscio visivo.
- **`photo3d_server/open_pipeline/esporta.py`** — OBJ+MTL+texture, PLY, `result.json`.
- **`mac-app/Photo3DServer/Views/LogWindow.swift`** — finestra *Registro*: selettore della sorgente,
  targhetta del motore e fase corrente, filtro, autoscroll con pausa, "Copia tutto", "Mostra nel
  Finder". Il `DisclosureGroup` alto 160 px di `ServerWindow.swift:267` **resta** come sbirciata
  rapida, con in più un bottone "Apri il registro…" che porta alla finestra.
- **`mac-app/Photo3DServer/Core/LogReader.swift`** — interroga `GET /api/sessions/{id}/log` per
  offset e accumula; una sola sorgente di verità per finestra e sbirciata.

## Pipeline

Le fasi **riusano i nomi che i client già traducono** (`ios/Photo3D/Sessions/SessionDetailView.swift:553`),
così le tre app non cambiano per mostrare l'avanzamento.

| # | fase | cosa fa |
|---|---|---|
| 1 | `addPhotos` | raccoglie le foto, saltando i `._*` degli exFAT |
| 2 | `matchPhotos` | `extract_features` + `match_exhaustive` |
| 3 | `alignCameras` | `incremental_mapping` → pose e nuvola sparsa |
| 4 | `buildDepthMaps` | `InterfaceCOLMAP` + `DensifyPointCloud` |
| 5 | `buildPointCloud` | scala sulla nuvola grezza, poi pulizia |
| 6 | `exportPointCloud` | scrive la nuvola pulita |
| 7 | `buildModel` | `ReconstructMesh` (+ `RefineMesh` solo con CUDA) |
| 8 | `buildTexture` | `TextureMesh` |
| 9 | `exportModel` | applica la scala, OBJ+MTL+texture, `result.json` |

**La percentuale è per fase, da 0 a 100 dentro ogni passo** — non un avanzamento complessivo. È la
convenzione già in uso: `Progress` in `metashape_job.py:378` stampa `PROGRESS <fase> <pct>` con
`pct` relativo al singolo passo, e la coda aggiorna `stage` e `progress` insieme
(`queue.py`, `storage.update(..., stage=..., progress=...)`). Le app mostrano il nome della fase più
la sua percentuale.

`result.json` esce con le chiavi di oggi — `outputs.model`, `outputs.pointCloud`,
`outputs.directory`, `stats.camerasTotal/camerasAligned/faces/masked`, e `scale` quando c'è.

**Una camera sola**: `camera_mode=SINGLE`, lecito perché lo zoom dell'app è bloccato a 1x. Su un
oggetto ripreso in tondo l'autocalibrazione con un solo set di intrinseci è molto più stabile.

**Oltre le 300 foto** l'abbinamento esaustivo (che cresce col quadrato: 150 foto = 11.000 coppie,
400 foto = 80.000) passa da solo a sequenziale con anelli di chiusura, **scrivendolo nel log**.
Niente vocabulary tree in questa versione.

### Preset

| | `preview` | `medium` | `high` |
|---|---|---|---|
| lato massimo foto | 1600 px | 2400 px | 3200 px |
| abbinamento | sequenziale + anelli | esaustivo | esaustivo |
| `DensifyPointCloud` | livello 3 | livello 2 | livello 1 |
| `RefineMesh` | no | solo con CUDA | solo con CUDA |
| texture | 4096 | 8192 | 8192 |

CUDA si rileva **una volta sola all'installazione** (`nvidia-smi` presente e build disponibile) e
finisce nel manifest. Su Mac è sempre no, e `RefineMesh` resta spento anche in `high`: su CPU
raddoppia i tempi senza cambiare granché su un oggetto piccolo.

### Tempi attesi (150 foto da 12 MP, preset `medium`)

| | tempo |
|---|---|
| Mac Apple Silicon, solo CPU | ~3–5 ore, quasi tutte in `DensifyPointCloud` |
| PC/Linux con NVIDIA | ~40–60 minuti |
| Metashape sullo stesso Mac, oggi | ~1 ora |

Sul Mac il motore open è **da tre a cinque volte più lento** di Metashape. È gratuito, non è veloce.
Per questo `preview` deve restare davvero leggero: serve a capire in mezz'ora se le riprese tengono.

## Maschere

COLMAP applica le maschere in estrazione feature, quindi **anche al matching** — l'opposto della
regola stabilita nel progetto (maschere solo in ricostruzione). La regola vince:

- `matchPhotos` e `alignCameras` girano **senza** maschere: contesto completo, pose solide.
- La maschera entra **dopo il denso**, come filtro sulla nuvola (guscio visivo): ogni punto si
  proietta nelle camere che lo vedono e si scarta se cade fuori maschera in troppe. Con pycolmap il
  modello di distorsione lo fornisce la libreria (`Camera.img_from_cam`), non va riscritto.

Le maschere partecipano solo se `useMasks && objectPoint`, la stessa condizione di `odm_job.py:115`:
su un rilievo col drone bucherebbero il terreno.

I file restano come sono — `masks/<stem>.png`, piena risoluzione, orientamento RAW, bianco =
oggetto — e li legge direttamente il guscio visivo. **Nessuna rinomina**: la convenzione
`<nome-immagine>.png` servirebbe solo per passarle a COLMAP, che è proprio quello che non facciamo.

## Scala

`scale.json` lo scrive già `queue._write_scale_file`, con i due punti in pixel RAW sulla foto.
Nel motore open:

1. la foto è una camera registrata → pose e intrinseci noti;
2. i due punti 2D si sdistorcono e diventano due raggi nel mondo;
3. per ogni raggio si prendono i punti densi entro un cilindro stretto attorno all'asse (albero KD
   di Open3D) e fra quelli si sceglie il **più vicino alla camera**, che è la superficie vista →
   due punti 3D;
4. `scala = lunghezzaMM / distanza`, scritta in `result["scale"]` con le chiavi di Metashape.

**L'ordine è vincolante**: la stecca sta sul *tavolo*, non sull'oggetto. La scala si calcola sulla
**nuvola grezza, tavolo compreso** (inizio fase 5); il fattore, che è un numero puro, si applica
in fase 8. Pulire prima e misurare dopo farebbe cadere i raggi nel vuoto.

Se un raggio non trova nulla (tocco sullo sfondo), il modello esce **senza scala e con un messaggio
esplicito**, mai con una scala inventata.

**Non supportato**: `method: "targets"` (marker codificati), che dipende da `detectMarkers` di
Metashape. L'app lo segnala prima di partire e ripiega su tocco o stecca. Un rilevatore di target
circolari è un progetto a sé.

## Pulizia

Solo in modalità oggetto, nell'ordine:

1. **Piano RANSAC**: il piano più grande è il tavolo; si tengono i punti dal lato dell'oggetto, con
   soglia in **millimetri veri** (la scala a questo punto è nota).
2. **DBSCAN**, e si tiene il grappolo **che contiene il seme del tocco** — non il più grande. Il
   raggio del punto toccato dà un seme 3D sull'oggetto. "Il più grande" è ciò che è fallito sulla
   ciotola, dove oggetto e tavolo erano un corpo solo.
3. **Rimozione outlier statistica**, leggera.
4. **Guscio visivo** dalle maschere, se presenti.

**Guardia**: se la pulizia toglie più del **90%** dei punti non si applica; si scrive nel log perché
si è tirata indietro e si tiene la nuvola grezza. (Il guscio visivo al 96% che aveva cancellato
tutto è la ragione per cui questa riga esiste.)

## API

```
GET    /api/health                    + "openAvailable": bool   ("metashapeAvailable" invariato)
POST   /api/engines/open/install      202, {"soloScarica": false}  → installa in un thread
GET    /api/engines/open/install      {stato, messaggio, percentuale, ultimeRighe}
DELETE /api/engines/open              cancella la cartella
GET    /api/sessions/{id}/log?da=N    {engine, fase, righe, prossimo} — coda di metashape/log.txt
```

`ENGINE_NAMES` diventa `("metashape", "odm", "open")`. Motore sconosciuto resta **422**; motore
valido ma non installato è **409**, così l'app distingue "hai sbagliato" da "manca, lo installo?".
Gli endpoint di installazione passano dal middleware del token come tutto il resto: è giusto che
siano protetti, perché scaricano ed eseguono binari.

## Interfacce

- **app Mac**: riquadro "Motore gratuito · COLMAP + OpenMVS" accanto a quello del riconoscimento
  oggetto; stato, peso, bottone, avanzamento, come `installMasks()`. Più la finestra *Registro*
  (§ Registro). Stringhe in `en.lproj` e `it.lproj`.
- **Windows/Linux**: bottone nella finestra `desktop.py` e scheda *Registro* nella stessa finestra,
  più
  `photo3d-server --installa-motore open [--solo-scarica]` e `--rimuovi-motore open` per chi lavora
  senza schermo.
- **iOS/Android**: terza voce nel selettore motore; se manca, un foglio "Non installato sul
  server · Installa" con **la dimensione dichiarata dal server** (≈220 MB su Mac, ≈145 su Windows,
  ≈670 su Linux: `GET /api/health` la riporta), che chiama l'endpoint e segue l'avanzamento.
  Su Android le stringhe vanno in `values/` **e** `values-it/`. Il registro sul telefono resta fuori.

## Registro

Oggi il log dell'elaborazione **non è visibile da nessuna interfaccia**: la coda lo scrive in
`<sessione>/metashape/log.txt` e verso l'app arriva solo la percentuale. Il riquadro "Technical
details" mostra lo stdout del *server*, non quello del lavoro. Con otto fasi che chiamano binari
esterni questo diventa insostenibile.

**Origine unica**: `GET /api/sessions/{id}/log?da=<byte>` legge il file da un offset e risponde
`{engine, fase, righe, prossimo}`; il polling manda solo il nuovo. Funziona anche sulle **sessioni
già archiviate**, perché quei `log.txt` esistono dal primo giorno, e lascia la porta aperta a un
registro sul telefono senza altro lavoro lato server.

**Perché le righe dicano qualcosa**, due aggiunte lato server:

1. **Intestazione** scritta dalla coda all'inizio di ogni lavoro: motore, preset, numero di foto,
   maschere sì/no e **le versioni** — build di Metashape, versione del nodo ODM, oppure COLMAP e
   OpenMVS letti dal manifest. Un log riaperto fra sei mesi dice con che cosa era stato fatto.
2. **Ogni comando esterno stampato per intero prima di eseguirlo**: `DensifyPointCloud
   --resolution-level 2 --max-threads 8 …` per il motore open, le opzioni inviate al nodo per ODM.
   È questo che trasforma "sta elaborando" in "sta facendo questo".

**Interfacce**: su Mac una finestra *Registro* con tre sorgenti — *App* (`app.log` e le righe di
`PythonEnvironment`: installazioni, download, uv), *Server* (stdout del processo), *Elaborazione*
(la sessione scelta, quella in corso preselezionata) — testo monospaziato selezionabile, filtro,
autoscroll con pausa. Su Windows/Linux una scheda essenziale nella finestra `desktop.py` con le
stesse righe.

**Nota di riservatezza**: le righe contengono percorsi assoluti, quindi nome utente e nomi dei
volumi. Restano in locale e dietro il token come il resto, ma "Copia tutto" invita a incollare
altrove: è una scelta consapevole, non una svista.

## Errori previsti

1. **Gatekeeper su macOS**: i binari da zip arrivano in quarantena e non partono. Va tolto
   l'attributo dopo lo scompattamento. Senza, il motore non funziona su Mac al primo colpo.
2. **Mac Intel**: rifiuto all'installazione con la ragione scritta, non un fallimento a metà.
3. **Download interrotto**: il manifest si scrive per ultimo ed è la bandiera di "installato".
   Un'installazione a metà non esiste: o c'è il manifest, o si ricomincia.
4. **Ricostruzione spezzata in più modelli** (oggetti lisci): si prende il più grande e lo si scrive
   nel log; l'app mostra già camere allineate su totali.
5. **Meno del 60% di camere registrate**: il lavoro prosegue, il risultato porta l'avviso.
6. **Spazio disco**: la densificazione scrive temporanei grossi; si controlla prima riusando
   `min_free_bytes`.

## Collaudo

Test automatici che **non richiedono i 220 MB installati**, con finti scaricatori, nello stile di
`test_odm_job.py`:

- `test_engines_install.py` — scelta della piattaforma, checksum sbagliato → niente manifest,
  rifiuto su Mac Intel, modalità solo-scarica, manifest scritto per ultimo.
- `test_colmap_job.py` — percentuali lette da campioni di stdout OpenMVS, bande di avanzamento,
  `result.json` con le chiavi di Metashape, **scala verificata su geometria sintetica** (due punti 3D
  noti, camera finta, fattore atteso esatto), guardia della pulizia (>90% rimosso → nuvola grezza).
- `test_queue.py` — `build_command` per `engine="open"`.
- `test_api.py` — 409 se manca, 422 se il nome è sbagliato, endpoint di installazione.
- `test_api.py` (registro) — lettura per offset (`da=` oltre la fine → nessuna riga e stesso
  `prossimo`), sessione senza `log.txt` → 200 con lista vuota, sessione sconosciuta → 404,
  intestazione presente e con le versioni giuste.

**Criterio di riuscita, a carico dell'utente**: una sessione vera elaborata coi due motori,
confrontando la misura della stecca (attesa entro l'1%) e l'aspetto del modello.

## Fuori portata in questa versione

- **Fusione di due lati.** Rimandata per scelta. Nota progettuale: con COLMAP i due lati si possono
  mettere **nella stessa ricostruzione** invece di allinearne due separate, perché pose e tie point
  sono nostri. `sfm.py` va organizzato lasciando quella porta aperta.
- **Sostituzione di ODM per i rilievi da drone**: ortofoto, DSM e GCP restano ad ODM.
- **Marker codificati** (`method: "targets"`).
- **Registro sulle app del telefono**: l'endpoint c'è, la schermata no.
- **Build CUDA automatica** su Windows (`.7z`) e su Linux (non pubblicata): percorso indicato a mano,
  documentato nella guida.
- **Accelerazione Metal/MPS su Mac**: non esiste per COLMAP né per OpenMVS (backend solo CUDA;
  verificato sul motore installato: `pycolmap.Device` conosce solo auto/cpu/cuda). MPS lavora già
  dove può: le maschere SAM2 lo usano (`masks.py`). La via Metal vera per la fotogrammetria su Mac
  è **Apple PhotogrammetrySession / Object Capture** (macOS 12+): sarebbe un QUARTO motore, solo
  Mac, veloce ma chiuso — niente controllo su maschere e tie point, scala da gestire a parte.
  Porta lasciata aperta, decisione rimandata.
