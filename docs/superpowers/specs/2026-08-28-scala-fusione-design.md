# Photo3D — scala metrica e fusione sessioni

Data: 2026-08-28 sera. Decisioni utente: tutti e tre i metodi di scala; fusione con entrambi i
metodi selezionabili, maschere nel matching per l'unione (ricetta vaso_pipeline2 di Lagoi);
ordine: prima la scala, poi la fusione.

## A. Scala metrica

Oggi il modello è in unità arbitrarie. Tre vie, in ordine di precedenza se più d'una è configurata:

1. **Tocco 2 punti + distanza (primario)** — nell'app l'utente tocca le due estremità della
   stecca su una foto e scrive la distanza in mm. `CaptureSession.scaleBar = {a, b, photo, lengthMM}`.
   Lato job: dopo buildModel, raggio dalla camera attraverso i due pixel → `model.pickPoint` →
   due punti 3D → distanza in unità chunk → fattore = mm/1000 / distanza → si scala
   `chunk.transform.matrix` (come vaso_fusione). Poi UV/texture/export escono **in metri**.
2. **Target codificati** — `detectMarkers(CircularTarget12bit)`; se ≥2 target e l'utente ha
   impostato la distanza (mm) tra i target: `addScalebar(m1, m2)` + `updateTransform()`.
3. **Stecca a scacchi automatica** — CV sulla foto di riferimento: trova la strip giallo/nera,
   conta le tacche (dimensione tacca configurabile, default 10 mm), ricava le due estremità e
   procede come (1) senza tocchi. Validata sulle foto reali del frammento (stecca presente).

`result.json` aggiunge `scale: {method, lengthMM, factor, residual}`; l'app mostra "In scala:
sì (barra 130 mm, metodo tocco)". Se nessun metodo riesce → il modello resta non scalato con
avviso, MAI errore bloccante.

## B. Fusione di due sessioni (oggetto in due posizioni)

- App: nel dettaglio, "Unisci con un'altra sessione…" → scelta della seconda sessione + metodo →
  `POST /api/merge {sessions:[a,b], method, name}`. L'app crea una sessione-guscio locale (0 foto,
  localStatus uploaded) con l'id restituito: stato, modello, condivisione funzionano come sempre.
- Server: nuova sessione con foto hard-linkate dalle sorgenti con prefisso `a_`/`b_` (e maschere
  idem); `merge.json` nella cartella con `{groups, method}`.
- Job, metodo **"masked" (default, ricetta vaso_pipeline2)**: chunk unico, maschere OBBLIGATORIE
  anche nel matching (`filter_mask=True`) perché lo sfondo tra le posizioni è incoerente e senza
  maschere l'aggancio avviene sul tavolo (misurato a Lagoi). Verifiche: frazione allineata per
  gruppo + conteggio dei tie point con proiezioni in entrambi i gruppi; se sotto soglia → errore
  chiaro ("le due sessioni non si agganciano: superficie troppo uniforme…").
- Metodo **"chunks"**: due chunk allineati con `alignChunks` + merge; con il controllo anti-
  capovolgimento (confronto dei profili radiali, dal tuo vaso_cam_verifica) prima di fondere.
- Dopo l'aggancio: pipeline standard (nuvola con confidenza, mesh senza interpolazione, texture,
  export) + scala se una delle sorgenti ce l'ha.

## Ordine di lavoro

1. Scala: A1 (tocco) → A2 target → A3 stecca automatica (validata su foto reali).
2. Fusione: server (merge+job masked) → app UI → metodo "chunks" con verifica.
