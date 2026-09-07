# Photo3D Server per Windows

1. **Avvio con la finestra** (consigliato): doppio click su **Photo3D Server.exe**.
   Il server **parte da solo** all'apertura («Ferma» lo spegne); la finestra ha la cartella,
   la parola d'ordine, il collegamento da fuori casa, il QR da inquadrare con l'app e
   «Pianifica il volo…». Nella scheda *Server* leggi subito se Metashape, WebODM e il motore
   gratuito ci sono. Se qualcosa non parte, il motivo è scritto lì, e per intero nel file
   `photo3d-finestra.log` dentro la cartella delle foto.
   Le **maschere SAM2** non sono incluse nell'eseguibile: le foto si usano intere (vedi punto 3).

   Senza finestra (solo terminale): `photo3d-server.exe`, oppure tasto destro su
   `avvia-server.ps1` → *Esegui con PowerShell*.
   Alla prima esecuzione scarica da solo Python e le dipendenze (~1 minuto).
   Poi stampa l'indirizzo: l'app su iPhone/iPad lo trova da sola (stessa rete Wi-Fi),
   oppure inserisci a mano IP e porta nelle Impostazioni dell'app.
2. **Motore di elaborazione** (almeno uno):
   - **WebODM (gratuito)**: installa Docker Desktop, poi in un terminale:
     `docker run -d -p 3000:3000 --name nodeodm --restart unless-stopped opendronemap/nodeodm`
   - **Agisoft Metashape Pro** (licenza): installalo nel percorso standard
     (`C:\Program Files\Agisoft\Metashape Pro`), viene trovato da solo; percorso
     diverso → variabile `PHOTO3D_METASHAPE`.
   - **Motore gratuito per gli oggetti**, senza Docker: `photo3d-server --installa-motore open`
3. **Maschere SAM2** (facoltative, per isolare l'oggetto): nel terminale dentro `server\`:
   `uv sync --inexact --extra masks` (scarica ~1-2 GB; con NVIDIA usa la GPU da sola).
4. **Dove salva**: nella prima unità esterna scrivibile (D:, E:, …) in `Photo3D\`,
   altrimenti in `Immagini\Photo3D`. Cartella diversa: `photo3d-server --root PERCORSO`.

## Da fuori casa (facoltativo)

In rete locale non serve nulla: l'app trova il server da sola.
Per usarlo da Internet (LTE, altra rete) ci sono due strade, **una sola basta**:

* **Tunnel Cloudflare** — tasto destro su `tunnel.ps1` → *Esegui con PowerShell*:
  scarica da solo `cloudflared`, crea il **token** se manca e stampa l'indirizzo
  `https://….trycloudflare.com` (cambia a ogni avvio). Nell'app: Impostazioni →
  Manuale → indirizzo + token.
* **Tailscale** (indirizzo che non cambia) — installa Tailscale per Windows, accedi, poi:
  `tailscale funnel 8765`. Serve comunque il token: `genera-token.ps1`.

Il token si crea anche da solo con `genera-token.ps1` (poi riavvia il server): da quel
momento il server accetta **solo** chiamate che lo portano, anche in rete locale.
