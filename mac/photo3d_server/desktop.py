"""Finestra di controllo per Windows e Linux: gli stessi bottoni dell'app Mac.

Avvio/arresto del server, cartella di salvataggio, parola d'ordine (token), collegamento
pubblico (Cloudflare o Tailscale) e QR da inquadrare con l'app. Tkinter fa parte di Python:
nessuna dipendenza in più, e PyInstaller la porta dentro l'eseguibile.
"""
from __future__ import annotations

import io
import os
import platform
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import tkinter as tk
import uuid
import webbrowser
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

from .config import DEFAULT_PORT, Settings, resolve_root

URL_PUBBLICO = re.compile(r"https://[\w.-]+\.(?:trycloudflare\.com|ts\.net)")

# ---------- la lingua della finestra: italiano se il sistema parla italiano, altrimenti inglese.
# Il codice resta leggibile in italiano; l'inglese sta qui, riga per riga.
TRADUZIONI = {
    "Server spento": "Server off",
    "Server acceso": "Server running",
    "Avvia": "Start",
    "Ferma": "Stop",
    "Dove salvare le foto": "Where to save the photos",
    "Cambia…": "Change…",
    "Porta": "Port",
    "nessuna rete": "no network",
    "Accesso da fuori casa": "Access from outside",
    "Chiedi una parola d'ordine (token)": "Ask for a password (token)",
    "Copia": "Copy",
    "Cloudflare (subito)": "Cloudflare (right away)",
    "Tailscale (indirizzo fisso)": "Tailscale (fixed address)",
    "Apri al pubblico": "Open to the public",
    "Chiudi": "Close",
    "Motore gratuito · COLMAP + OpenMVS": "Free engine · COLMAP + OpenMVS",
    "Installa il motore gratuito": "Install the free engine",
    "Volo del drone": "Drone flight",
    "Pianifica il volo…": "Plan a flight…",
    "Punti di controllo (GCP)…": "Ground control points (GCP)…",
    "Avvia prima il server: la pagina dei GCP è sua.": "Start the server first: the GCP page is one of its pages.",
    "Griglie, anelli, tratte per batteria; KMZ e KML per l'app Android e per DJI Fly.":
        "Grids, orbits, legs per battery; KMZ and KML for the Android app and DJI Fly.",
    "Server": "Server",
    "Registro": "Log",
    "Aggiorna": "Refresh",
    "Avvia prima il server: il pianificatore è una sua pagina.": "Start the server first: the planner is one of its pages.",
    "Avvia prima il server.": "Start the server first.",
    "Manca cloudflared: scaricalo da\nhttps://github.com/cloudflare/cloudflared/releases":
        "cloudflared is missing: download it from\nhttps://github.com/cloudflare/cloudflared/releases",
    "Installa Tailscale e accedi col tuo account.": "Install Tailscale and sign in with your account.",
    "Scarico cloudflared (circa 60 MB): il collegamento pubblico parte da solo appena è pronto.":
        "Downloading cloudflared (about 60 MB): the public link opens by itself as soon as it is ready.",
    "cloudflared scaricato.": "cloudflared downloaded.",
    "Non sono riuscito a scaricare cloudflared: %s": "Could not download cloudflared: %s",
    "Collegamento pubblico in corso…": "Opening the public link…",
    "Collegamento pubblico chiuso.": "Public link closed.",
    "Indirizzo pubblico pronto: inquadra il QR dall'app.": "Public address ready: scan the QR from the app.",
    "Installazione avviata: l'avanzamento è qui sotto e nella scheda Registro.":
        "Installation started: progress is shown below and in the Log tab.",
    "Serve il server acceso per installare.": "The server must be running to install.",
    "Installato": "Installed",
    "Non installato": "Not installed",
    "Installazione in corso": "Installing",
    "Problema: %s": "Problem: %s",
    "Dettagli": "Details",
    "Un'altra installazione è in corso: aspetta che finisca.": "Another installation is running: wait for it to finish.",
    "Installazione · motore gratuito": "Installation · free engine",
    "Installazione · motore PyArchInit": "Installation · PyArchInit engine",
    "Motore PyArchInit Photogrammetry": "PyArchInit Photogrammetry engine",
    "Installa PyArchInit (circa 500 MB)": "Install PyArchInit (about 500 MB)",
    "Senza licenza, per scavi, oggetti e voli: allinea, georeferenzia coi target ArUco, fa DEM, ortofoto e modello. Va in una cartella a parte (serve internet, una volta sola).":
        "No licence, for excavations, objects and flights: aligns, georeferences with ArUco targets, builds DEM, orthophoto and model. It goes in a separate folder (needs internet, once).",
    "Pronto: le sessioni si elaborano anche con PyArchInit Photogrammetry.": "Ready: sessions can also be processed with PyArchInit Photogrammetry.",
    "Motore PyArchInit: %s": "PyArchInit engine: %s",
    "Installazione · riconoscimento oggetto (SAM2)": "Installation · object recognition (SAM2)",
    "Nessuna sessione ancora.": "No session yet.",
    "Senza licenza, per oggetti e reperti: COLMAP, OpenMVS e Open3D in una cartella a parte (circa 150 MB, serve internet una volta).":
        "No licence, for objects and finds: COLMAP, OpenMVS and Open3D in a folder of their own (about 150 MB, internet needed once).",
    "Pronto: gli oggetti si elaborano anche senza Metashape.": "Ready: objects are processed even without Metashape.",
    "Installazione non avviata: %s": "Installation not started: %s",
    "(QR non disponibile)": "(QR not available)",
    "Server avviato sulla porta %d, cartella %s": "Server started on port %d, folder %s",
    "Il server parte da solo all'apertura: «Ferma» lo spegne.": "The server starts by itself on opening: “Stop” shuts it down.",
    "Porta %d già occupata: chiudi l'altro programma che la usa, o cambia porta e premi Avvia.":
        "Port %d already in use: close the other program using it, or change the port and press Start.",
    "Avvio fallito: %s": "Start failed: %s",
    "Il server si è fermato: %s": "The server stopped: %s",
    "Dettagli nel file %s": "Details in the file %s",
    "Errore nell'interfaccia: %s": "Error in the window: %s",
    "Metashape: trovato (%s)": "Metashape: found (%s)",
    "Metashape: non trovato (percorso atteso %s; altro percorso: variabile PHOTO3D_METASHAPE)":
        "Metashape: not found (expected path %s; other path: PHOTO3D_METASHAPE variable)",
    "Riconoscimento oggetto (SAM2)": "Object recognition (SAM2)",
    "Scarica e installa (circa 500 MB)": "Download and install (about 500 MB)",
    "Installato: le foto degli oggetti si isolano dallo sfondo (maschere).":
        "Installed: object photos are isolated from the background (masks).",
    "Non incluso nell'eseguibile: le foto si usano intere. Con «Scarica e installa» torch e SAM2 vanno in una cartella a parte (serve internet, una volta sola).":
        "Not included in the executable: photos are used whole. “Download and install” puts torch and SAM2 in a folder of their own (internet needed, once).",
    "Riconoscimento oggetto (SAM2): %s": "Object recognition (SAM2): %s",
    "Server fermato.": "Server stopped.",
    "ODM: raggiungibile su %s": "ODM: reachable at %s",
    "ODM: non raggiungibile (docker non avviato?)": "ODM: not reachable (is Docker running?)",
    "Motore open: %s": "Open engine: %s",
    "installato": "installed",
    "non installato": "not installed",
    "Le richieste devono portare la parola d'ordine.": "Requests must carry the password.",
}


def lingua_sistema(ambiente: dict | None = None, sistema: str | None = None) -> str:
    """'it' se il sistema parla italiano, altrimenti 'en'. PHOTO3D_LINGUA forza la scelta;
    su Windows si chiede all'API di sistema, altrove alle variabili d'ambiente."""
    env = os.environ if ambiente is None else ambiente
    forzata = env.get("PHOTO3D_LINGUA")
    if forzata:
        return "it" if forzata.lower().startswith("it") else "en"
    if (sistema or platform.system()) == "Windows":
        try:
            import ctypes

            if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0xFF == 0x10:   # 0x10 = italiano
                return "it"
            return "en"
        except (AttributeError, OSError):
            pass
    for nome in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        valore = env.get(nome)
        if valore and valore not in ("C", "POSIX", "C.UTF-8"):
            return "it" if valore.lower().startswith("it") else "en"
    try:
        import locale

        locale_corrente = locale.getlocale()[0] or ""
        if locale_corrente:
            return "it" if locale_corrente.lower().startswith("it") else "en"
    except (ValueError, TypeError):
        pass
    return "en"


LINGUA = lingua_sistema()


def traduci(testo: str, lingua: str | None = None) -> str:
    """Il testo così com'è in italiano, la traduzione in inglese altrimenti."""
    if (lingua or LINGUA) == "it":
        return testo
    return TRADUZIONI.get(testo, testo)


_ = traduci
FILE_TOKEN = Path.home() / ".photo3d_token"


def indirizzi_locali() -> list[str]:
    """Gli IPv4 del computer, quelli che l'app può usare in rete locale."""
    trovati: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            trovati.append(s.getsockname()[0])
    except OSError:
        pass
    for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
        ip = info[4][0]
        if not ip.startswith("127.") and ip not in trovati:
            trovati.append(ip)
    return trovati


def cartella_strumenti() -> Path:
    """Gli strumenti che la finestra scarica da sé (cloudflared): accanto ai motori."""
    from .engines import registry

    return registry.radice().parent / "strumenti"


def eseguibile(nomi: list[str]) -> str | None:
    """Nel PATH, oppure fra gli strumenti scaricati da qui."""
    for nome in nomi:
        percorso = shutil.which(nome)
        if percorso:
            return percorso
    for nome in nomi:
        qui = cartella_strumenti() / nome
        if qui.is_file():
            return str(qui)
    return None


CLOUDFLARED_RELEASE = "https://github.com/cloudflare/cloudflared/releases/latest/download/"


def nome_cloudflared(sistema: str | None = None, macchina: str | None = None) -> str:
    """Il file di cloudflared per questa macchina, com'è pubblicato su GitHub."""
    sistema = (sistema or platform.system()).lower()
    arm = (macchina or platform.machine()).lower() in ("arm64", "aarch64")
    if sistema == "windows":
        # Cloudflare non pubblica un cloudflared per Windows ARM (c'è solo 386/amd64): su Windows
        # ARM — come dentro Parallels su un Mac Apple Silicon — gira quello amd64 in emulazione.
        # Chiedere «arm64» dava 404 (2026-10-07).
        return "cloudflared-windows-amd64.exe"
    if sistema == "darwin":
        return "cloudflared-darwin-arm64.tgz" if arm else "cloudflared-darwin-amd64.tgz"
    return "cloudflared-linux-arm64" if arm else "cloudflared-linux-amd64"


def scarica_cloudflared(scarica=None) -> str:
    """cloudflared dal suo sito (circa 60 MB), fra gli strumenti: torna il percorso dell'eseguibile.
    Il collegamento pubblico senza di lui non parte, e chiedere all'utente di cercarlo su GitHub
    era un muro (Windows, 2026-10-07)."""
    import tarfile
    import urllib.request

    nome = nome_cloudflared()
    dove = cartella_strumenti()
    dove.mkdir(parents=True, exist_ok=True)
    destinazione = dove / ("cloudflared.exe" if os.name == "nt" else "cloudflared")
    scaricato = dove / nome
    if scarica is None:
        def scarica(url: str, dest: Path) -> None:
            richiesta = urllib.request.Request(url, headers={"User-Agent": "Photo3D"})
            with urllib.request.urlopen(richiesta, timeout=120) as r, open(dest, "wb") as f:
                shutil.copyfileobj(r, f)
    scarica(CLOUDFLARED_RELEASE + nome, scaricato)
    if nome.endswith(".tgz"):
        with tarfile.open(scaricato) as t:
            t.extractall(dove)
        scaricato.unlink(missing_ok=True)
        dentro = dove / "cloudflared"
        if dentro != destinazione:
            dentro.replace(destinazione)
    elif scaricato != destinazione:
        scaricato.replace(destinazione)
    if not destinazione.is_file() or destinazione.stat().st_size < 1_000_000:
        destinazione.unlink(missing_ok=True)
        raise RuntimeError("file di cloudflared incompleto")
    destinazione.chmod(0o755)
    return str(destinazione)


def assicura_flussi(file_registro: Path) -> None:
    """Nell'eseguibile senza console (PyInstaller, Windows e Linux da icona) sys.stdout e
    sys.stderr sono None: uvicorn, configurando i log, chiama sys.stdout.isatty() e il server
    non parte mai. Qui i due flussi diventano il file di registro nella cartella delle foto."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        file_registro.parent.mkdir(parents=True, exist_ok=True)
        flusso = open(file_registro, "a", encoding="utf-8", buffering=1)
    except OSError:
        flusso = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = flusso
    if sys.stderr is None:
        sys.stderr = flusso


def configurazione_uvicorn(app, porta: int):
    """Senza la configurazione dei log di uvicorn (log_config=None): quella di serie vuole un
    terminale, e qui non c'è. Gli avvisi passano dal logging normale, che scrive su sys.stderr."""
    import uvicorn

    return uvicorn.Config(app, host="0.0.0.0", port=porta, log_level="warning", log_config=None, use_colors=False)


# I colori dello stato, gli stessi della pagina web: verde a posto, arancio da fare, rosso problema.
COLORI = {"ok": "#1b7f3b", "avviso": "#b26a00", "errore": "#b3261e", "corso": "#1e6fd9",
          "comando": "#4a5a66", "nota": "#566"}
_SEGNI_ERRORE = ("errore", "error", "traceback", "fallit", "failed", "exception", "problema", "non riuscit", "non avviat", "rifiut")
_SEGNI_AVVISO = ("non trovat", "non raggiungibil", "non installat", "attenzione", "warning", "not found", "not installed")
_SEGNI_OK = ("installato in", ": installato", "avviato", "pronto", "fatto", "started", "done", "installed", "ready", "riuscit", "completat")


def classifica_riga(riga: str) -> str:
    """Il colore di una riga di registro: si guarda che cosa dice, non chi l'ha scritta."""
    r = riga.strip()
    basso = r.lower()
    if r.startswith("PROGRESS "):
        return "avanzamento"
    if r.startswith("COMANDO "):
        return "comando"
    if any(x in basso for x in _SEGNI_ERRORE):
        return "errore"
    if any(x in basso for x in _SEGNI_AVVISO):
        return "avviso"
    if any(x in basso for x in _SEGNI_OK):
        return "ok"
    return ""


def riassunto_installazione(stato: dict | None, installato: bool, t=lambda x: x) -> tuple[str, str]:
    """Che cosa dire accanto al bottone, e con che colore: (testo, tag)."""
    if stato and stato.get("stato") == "in corso":
        pct = int(round(float(stato.get("percentuale") or 0.0)))
        messaggio = (stato.get("messaggio") or "").strip()
        if messaggio.startswith(("INFO ", "COMANDO ")):
            messaggio = messaggio.split(" ", 1)[1]
        testo = "%s · %d%%" % (t("Installazione in corso"), pct)
        if messaggio:
            testo += " · " + (messaggio[:70] + "…" if len(messaggio) > 70 else messaggio)
        return testo, "corso"
    if stato and stato.get("stato") == "fallito" and not installato:
        return t("Problema: %s") % ((stato.get("messaggio") or "").strip()[:120] or "?"), "errore"
    if installato:
        return t("Installato"), "ok"
    return t("Non installato"), "avviso"


def colora_testo(widget: "tk.Text") -> None:
    """I tag dei colori su un riquadro di testo: una volta, poi ogni riga porta il suo."""
    for tag, colore in COLORI.items():
        widget.tag_configure(tag, foreground=colore)
    widget.tag_configure("errore", foreground=COLORI["errore"], font=("TkFixedFont", 10, "bold"))
    widget.tag_configure("avanzamento", foreground="#8a9399")


def inserisci_colorato(widget: "tk.Text", righe: list[str]) -> None:
    for riga in righe:
        widget.insert("end", riga + "\n", classifica_riga(riga))


class Finestra:
    def __init__(self) -> None:
        assicura_flussi(Path(resolve_root()) / "photo3d-finestra.log")
        self.radice = tk.Tk()
        self.radice.title("Photo3D Server")
        self.radice.minsize(680, 740)
        self._stili()

        self.cartella = tk.StringVar(value=str(resolve_root()))
        self.porta = tk.IntVar(value=DEFAULT_PORT)
        self.stato = tk.StringVar(value=_("Server spento"))
        self.token = tk.StringVar(value=self._leggi_token())
        self.usa_token = tk.BooleanVar(value=bool(self.token.get()))
        self.servizio = tk.StringVar(value=_("Cloudflare (subito)"))
        self.indirizzo_pubblico = tk.StringVar(value="")

        self._server_thread: threading.Thread | None = None
        self._uvicorn = None
        self._tunnel: subprocess.Popen | None = None
        self._righe: queue.Queue[str] = queue.Queue()
        self._foto_qr = None

        self._costruisci()
        # gli errori dei bottoni finiscono nel registro, non su un terminale che qui non c'è
        self.radice.report_callback_exception = self._errore_interfaccia
        self._motori()
        self.radice.after(300, self._pompa)
        # il server parte da solo: chi apre la finestra vuole il server acceso
        self.radice.after(500, self._avvio_automatico)
        self.radice.protocol("WM_DELETE_WINDOW", self._chiudi)

    # ---------- interfaccia

    def _stili(self) -> None:
        """Caratteri leggibili e colori che dicono lo stato: verde a posto, arancio da fare, rosso problema."""
        for nome in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
            try:
                tkfont.nametofont(nome).configure(size=10)
            except tk.TclError:
                pass
        try:
            tkfont.nametofont("TkFixedFont").configure(size=10)
        except tk.TclError:
            pass
        stile = ttk.Style(self.radice)
        if platform.system() == "Windows" and "vista" in stile.theme_names():
            stile.theme_use("vista")
        stile.configure("Titolo.TLabel", font=("", 16, "bold"))
        stile.configure("Acceso.TLabel", font=("", 16, "bold"), foreground=COLORI["ok"])
        stile.configure("Spento.TLabel", font=("", 16, "bold"), foreground=COLORI["errore"])
        for tag, colore in COLORI.items():
            stile.configure("%s.TLabel" % tag.capitalize(), foreground=colore, font=("", 10, "bold"))
        stile.configure("Nota.TLabel", foreground=COLORI["nota"])

    def _costruisci(self) -> None:
        pad = {"padx": 12, "pady": 6}
        testa = ttk.Frame(self.radice)
        testa.pack(fill="x", **pad)
        self.etichetta_stato = ttk.Label(testa, textvariable=self.stato, style="Spento.TLabel")
        self.etichetta_stato.pack(side="left")
        self.bottone = ttk.Button(testa, text=_("Avvia"), command=self._interruttore)
        self.bottone.pack(side="right")

        cartelle = ttk.LabelFrame(self.radice, text=_("Dove salvare le foto"))
        cartelle.pack(fill="x", **pad)
        riga = ttk.Frame(cartelle)
        riga.pack(fill="x", padx=8, pady=6)
        ttk.Entry(riga, textvariable=self.cartella).pack(side="left", fill="x", expand=True)
        ttk.Button(riga, text=_("Cambia…"), command=self._scegli_cartella).pack(side="left", padx=6)
        riga2 = ttk.Frame(cartelle)
        riga2.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Label(riga2, text=_("Porta")).pack(side="left")
        ttk.Entry(riga2, textvariable=self.porta, width=8).pack(side="left", padx=6)
        self.etichetta_indirizzi = ttk.Label(riga2, text="")
        self.etichetta_indirizzi.pack(side="left", padx=12)

        accesso = ttk.LabelFrame(self.radice, text=_("Accesso da fuori casa"))
        accesso.pack(fill="x", **pad)
        r1 = ttk.Frame(accesso)
        r1.pack(fill="x", padx=8, pady=6)
        ttk.Checkbutton(r1, text=_("Chiedi una parola d'ordine (token)"),
                        variable=self.usa_token, command=self._cambia_token).pack(side="left")
        ttk.Entry(r1, textvariable=self.token, state="readonly").pack(side="left", fill="x",
                                                                     expand=True, padx=8)
        ttk.Button(r1, text=_("Copia"), command=lambda: self._copia(self.token.get())).pack(side="left")
        r2 = ttk.Frame(accesso)
        r2.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Combobox(r2, textvariable=self.servizio, state="readonly", width=26,
                     values=[_("Cloudflare (subito)"), _("Tailscale (indirizzo fisso)")]).pack(side="left")
        self.bottone_tunnel = ttk.Button(r2, text=_("Apri al pubblico"), command=self._interruttore_tunnel)
        self.bottone_tunnel.pack(side="left", padx=8)
        ttk.Entry(r2, textvariable=self.indirizzo_pubblico, state="readonly").pack(
            side="left", fill="x", expand=True)
        ttk.Button(r2, text=_("Copia"), command=lambda: self._copia(self.indirizzo_pubblico.get())).pack(side="left")

        # Le due installazioni che il server fa da sé: ognuna col suo bottone, lo stato colorato,
        # la barra mentre lavora e «Dettagli» che porta al suo registro. Prima c'era solo un
        # bottone e un rimando a una scheda che non mostrava niente (Windows, 2026-10-07).
        self._installazioni: dict[str, dict] = {}
        self._riquadro_installazione(
            "open", _("Motore gratuito · COLMAP + OpenMVS"), _("Installa il motore gratuito"),
            _("Senza licenza, per oggetti e reperti: COLMAP, OpenMVS e Open3D in una cartella a parte (circa 150 MB, serve internet una volta)."),
            _("Pronto: gli oggetti si elaborano anche senza Metashape."), pad)
        self._riquadro_installazione(
            "sam2", _("Riconoscimento oggetto (SAM2)"), _("Scarica e installa (circa 500 MB)"),
            _("Non incluso nell'eseguibile: le foto si usano intere. Con «Scarica e installa» torch e SAM2 vanno in una cartella a parte (serve internet, una volta sola)."),
            _("Installato: le foto degli oggetti si isolano dallo sfondo (maschere)."), pad)
        self._riquadro_installazione(
            "ppg", _("Motore PyArchInit Photogrammetry"), _("Installa PyArchInit (circa 500 MB)"),
            _("Senza licenza, per scavi, oggetti e voli: allinea, georeferenzia coi target ArUco, fa DEM, ortofoto e modello. Va in una cartella a parte (serve internet, una volta sola)."),
            _("Pronto: le sessioni si elaborano anche con PyArchInit Photogrammetry."), pad)

        drone = ttk.LabelFrame(self.radice, text=_("Volo del drone"))
        drone.pack(fill="x", **pad)
        rd = ttk.Frame(drone)
        rd.pack(fill="x", padx=8, pady=6)
        ttk.Button(rd, text=_("Pianifica il volo…"), command=self._apri_pianificatore).pack(side="left")
        ttk.Button(rd, text=_("Punti di controllo (GCP)…"), command=self._apri_gcp).pack(side="left", padx=(6, 0))
        ttk.Label(rd, text=_("Griglie, anelli, tratte per batteria; KMZ e KML per l'app Android e per DJI Fly.")
                  ).pack(side="left", padx=10)

        quaderno = ttk.Notebook(self.radice)
        quaderno.pack(fill="both", expand=True, **pad)
        self.quaderno = quaderno

        scheda_server = ttk.Frame(quaderno)
        quaderno.add(scheda_server, text=_("Server"))
        self.etichetta_qr = ttk.Label(scheda_server)
        self.etichetta_qr.pack(side="left", padx=(0, 12))
        self.diario = tk.Text(scheda_server, height=12, wrap="word")
        self.diario.pack(side="left", fill="both", expand=True)
        colora_testo(self.diario)
        self.diario.configure(state="disabled")

        self.scheda_registro = ttk.Frame(quaderno)
        quaderno.add(self.scheda_registro, text=_("Registro"))
        self._scheda_registro(self.scheda_registro)

        self._aggiorna_indirizzi()
        self._pompa_installazioni()

    def _riquadro_installazione(self, nome: str, titolo: str, bottone: str, spiega: str, pronto: str, pad: dict) -> None:
        riquadro = ttk.LabelFrame(self.radice, text=titolo)
        riquadro.pack(fill="x", **pad)
        r1 = ttk.Frame(riquadro)
        r1.pack(fill="x", padx=8, pady=(6, 2))
        tasto = ttk.Button(r1, text=bottone, command=lambda: self._installa(nome))
        tasto.pack(side="left")
        stato = ttk.Label(r1, text="", style="Avviso.TLabel")
        stato.pack(side="left", padx=10)
        barra = ttk.Progressbar(r1, length=160, mode="determinate", maximum=100)
        dettagli = ttk.Button(r1, text=_("Dettagli"), command=lambda: self._apri_dettagli(nome))
        r2 = ttk.Frame(riquadro)
        r2.pack(fill="x", padx=8, pady=(0, 6))
        testo = ttk.Label(r2, wraplength=600, justify="left", style="Nota.TLabel")
        testo.pack(side="left", fill="x")
        self._installazioni[nome] = {"tasto": tasto, "stato": stato, "barra": barra, "dettagli": dettagli,
                                     "testo": testo, "spiega": spiega, "pronto": pronto, "ultimo": None}

    def _apri_pianificatore(self) -> None:
        """Il pianificatore è una pagina servita dal server stesso: serve il server acceso."""
        if self._uvicorn is None:
            messagebox.showinfo("Photo3D Server", _("Avvia prima il server: il pianificatore è una sua pagina."))
            return
        indirizzo = "http://127.0.0.1:%d/piano" % int(self.porta.get())
        if self.usa_token.get() and self.token.get():
            indirizzo += "?token=" + self.token.get()
        webbrowser.open(indirizzo)

    def _apri_gcp(self) -> None:
        """I punti di controllo si segnano sulle foto già arrivate: col mouse e lo schermo grande."""
        if self._uvicorn is None:
            messagebox.showinfo("Photo3D Server", _("Avvia prima il server: la pagina dei GCP è sua."))
            return
        indirizzo = "http://127.0.0.1:%d/gcp" % int(self.porta.get())
        if self.usa_token.get() and self.token.get():
            indirizzo += "?token=" + self.token.get()
        webbrowser.open(indirizzo)

    # ---------- token

    def _leggi_token(self) -> str:
        try:
            return FILE_TOKEN.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def _cambia_token(self) -> None:
        if self.usa_token.get():
            if not self.token.get():
                nuovo = str(uuid.uuid4())
                FILE_TOKEN.write_text(nuovo, encoding="utf-8")
                try:
                    os.chmod(FILE_TOKEN, 0o600)
                except OSError:
                    pass
                self.token.set(nuovo)
        else:
            FILE_TOKEN.unlink(missing_ok=True)
            self.token.set("")
        self._scrivi("Parola d'ordine %s: riavvia il server perché valga."
                     % ("attivata" if self.usa_token.get() else "rimossa"))
        self._aggiorna_qr()

    # ---------- server

    def _interruttore(self) -> None:
        if self._uvicorn is None:
            self._avvia()
        else:
            self._ferma()

    def _avvio_automatico(self) -> None:
        if self._uvicorn is None:
            self._scrivi(_("Il server parte da solo all'apertura: «Ferma» lo spegne."))
            self._avvia()

    def _file_errori(self) -> Path:
        return Path(self.cartella.get()).expanduser() / "photo3d-finestra.log"

    def _annota_errore(self, dove: str) -> None:
        """L'errore intero, con la pila, in un file nella cartella delle foto: nel registro
        della finestra va la riga che si capisce, qui quello che serve a chi ripara."""
        import datetime
        import traceback

        try:
            f = self._file_errori()
            f.parent.mkdir(parents=True, exist_ok=True)
            with f.open("a", encoding="utf-8") as out:
                out.write("\n=== %s · %s\n" % (datetime.datetime.now().isoformat(timespec="seconds"), dove))
                out.write(traceback.format_exc())
            self._scrivi(_("Dettagli nel file %s") % f)
        except OSError:
            pass

    def _errore_interfaccia(self, tipo, valore, pila) -> None:
        """Un bottone ha lanciato un'eccezione: Tk la stamperebbe su un terminale che non c'è."""
        import traceback

        self._scrivi(_("Errore nell'interfaccia: %s") % valore)
        try:
            f = self._file_errori()
            f.parent.mkdir(parents=True, exist_ok=True)
            with f.open("a", encoding="utf-8") as out:
                out.write("\n=== interfaccia\n" + "".join(traceback.format_exception(tipo, valore, pila)))
        except OSError:
            pass

    def _porta_libera(self, porta: int) -> bool:
        import socket

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("0.0.0.0", porta))
                return True
            except OSError:
                return False

    def _motori(self, impostazioni: "Settings | None" = None) -> None:
        """La stessa verità che mostra l'app Mac: i motori ci sono? Si scrive all'apertura e a ogni avvio."""
        if impostazioni is None:
            impostazioni = Settings(root=Path(self.cartella.get()).expanduser(), port=int(self.porta.get()))
        if impostazioni.metashape_available:
            self._scrivi(_("Metashape: trovato (%s)") % impostazioni.metashape_app)
        else:
            self._scrivi(_("Metashape: non trovato (percorso atteso %s; altro percorso: variabile PHOTO3D_METASHAPE)")
                         % impostazioni.metashape_app)
        try:
            import urllib.request as _u

            with _u.urlopen(impostazioni.odm_node.rstrip("/") + "/info", timeout=0.6):
                self._scrivi(_("ODM: raggiungibile su %s") % impostazioni.odm_node)
        except (OSError, ValueError):
            self._scrivi(_("ODM: non raggiungibile (docker non avviato?)"))
        try:
            from . import engines as _eng

            self._scrivi(_("Motore open: %s") % (_("installato") if _eng.available("open") else _("non installato")))
        except Exception as errore:  # noqa: BLE001 - un motore che non si legge non deve fermare la finestra
            self._scrivi(_("Motore open: %s") % errore)
        try:
            from .engines import sam2 as _sam2

            self._scrivi(_("Riconoscimento oggetto (SAM2): %s") % (_("installato") if _sam2.available() else _("non installato")))
        except Exception as errore:  # noqa: BLE001
            self._scrivi(_("Riconoscimento oggetto (SAM2): %s") % errore)
        try:
            from .engines import ppg as _ppg

            self._scrivi(_("Motore PyArchInit: %s") % (_ppg.descrizione() if _ppg.available() else _("non installato")))
        except Exception as errore:  # noqa: BLE001
            self._scrivi(_("Motore PyArchInit: %s") % errore)

    def _avvia(self) -> None:
        porta = int(self.porta.get())
        if not self._porta_libera(porta):
            self._scrivi(_("Porta %d già occupata: chiudi l'altro programma che la usa, o cambia porta e premi Avvia.") % porta)
            return
        try:
            import uvicorn

            from .api import create_app
            from .queue import ProcessingQueue
            from .storage import SessionStorage

            radice = Path(self.cartella.get()).expanduser()
            radice.mkdir(parents=True, exist_ok=True)
            impostazioni = Settings(root=radice, port=porta)
            archivio = SessionStorage(radice)
            coda = ProcessingQueue(archivio, impostazioni)
            coda.start()
            app = create_app(archivio, coda, impostazioni)
            self._uvicorn = uvicorn.Server(configurazione_uvicorn(app, impostazioni.port))
        except Exception as errore:  # noqa: BLE001 - qualunque cosa sia, deve finire nel registro
            self._uvicorn = None
            self._scrivi(_("Avvio fallito: %s") % errore)
            self._annota_errore("avvio del server")
            return

        server = self._uvicorn

        def gira() -> None:
            try:
                server.run()
            except Exception as errore:  # noqa: BLE001
                self._righe.put("__errore__" + str(errore))
            self._righe.put("__server_fermo__")

        self._server_thread = threading.Thread(target=gira, daemon=True)
        self._server_thread.start()
        self._mostra_stato(acceso=True)
        self._scrivi(_("Server avviato sulla porta %d, cartella %s") % (impostazioni.port, radice))
        self._motori(impostazioni)
        if impostazioni.token:
            self._scrivi(_("Le richieste devono portare la parola d'ordine."))
        self._aggiorna_indirizzi()
        self._aggiorna_qr()

    def _ferma(self) -> None:
        if self._uvicorn is not None:
            self._uvicorn.should_exit = True
            self._uvicorn = None
        self._mostra_stato(acceso=False)
        self._scrivi(_("Server fermato."))

    def _mostra_stato(self, acceso: bool) -> None:
        self.stato.set(_("Server acceso") if acceso else _("Server spento"))
        self.etichetta_stato.configure(style="Acceso.TLabel" if acceso else "Spento.TLabel")
        self.bottone.configure(text=_("Ferma") if acceso else _("Avvia"))

    # ---------- tunnel

    def _interruttore_tunnel(self) -> None:
        if self._tunnel is None:
            self._avvia_tunnel()
        else:
            self._ferma_tunnel()

    def _avvia_tunnel(self) -> None:
        if self._uvicorn is None:
            messagebox.showinfo("Photo3D", _("Avvia prima il server."))
            return
        if not self.usa_token.get():
            self.usa_token.set(True)
            self._cambia_token()      # su Internet non si esce senza lucchetto
        porta = int(self.porta.get())
        if self.servizio.get().startswith("Cloudflare"):
            exe = eseguibile(["cloudflared", "cloudflared.exe"])
            if not exe:
                self._scarica_cloudflared()
                return
            argomenti = [exe, "tunnel", "--url", "http://localhost:%d" % porta, "--no-autoupdate"]
        else:
            exe = eseguibile(["tailscale", "tailscale.exe"])
            if not exe:
                messagebox.showwarning("Photo3D", _("Installa Tailscale e accedi col tuo account."))
                return
            argomenti = [exe, "funnel", str(porta)]

        creazione = subprocess.CREATE_NO_WINDOW if platform.system() == "Windows" else 0
        self._tunnel = subprocess.Popen(argomenti, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, bufsize=1, creationflags=creazione)
        self.bottone_tunnel.configure(text=_("Chiudi"))
        self._scrivi(_("Collegamento pubblico in corso…"))

        def leggi() -> None:
            for riga in self._tunnel.stdout:      # type: ignore[union-attr]
                self._righe.put(riga.rstrip())
            self._righe.put("__tunnel_chiuso__")

        threading.Thread(target=leggi, daemon=True).start()

    def _scarica_cloudflared(self) -> None:
        """Lo scarica in un thread e, appena c'è, apre il collegamento da solo."""
        if getattr(self, "_scarico_cloudflared", False):
            return
        self._scarico_cloudflared = True
        self.bottone_tunnel.configure(state="disabled")
        self._scrivi(_("Scarico cloudflared (circa 60 MB): il collegamento pubblico parte da solo appena è pronto."), "corso")

        def lavora() -> None:
            try:
                scarica_cloudflared()
                self._righe.put("__cloudflared_pronto__")
            except Exception as exc:  # noqa: BLE001 - la ragione va nel diario
                self._righe.put("__cloudflared_errore__" + str(exc))

        threading.Thread(target=lavora, daemon=True).start()

    def _ferma_tunnel(self) -> None:
        if self._tunnel is not None:
            self._tunnel.terminate()
            self._tunnel = None
        self.indirizzo_pubblico.set("")
        self.bottone_tunnel.configure(text=_("Apri al pubblico"))
        self._scrivi(_("Collegamento pubblico chiuso."))
        self._aggiorna_qr()

    # ---------- le installazioni che fa il server (motore gratuito, SAM2)

    def _installato(self, nome: str) -> bool:
        try:
            if nome == "sam2":
                from .engines import sam2 as _sam2

                return _sam2.available()
            from . import engines as _eng

            return _eng.available(nome)
        except Exception:  # noqa: BLE001 - una cartella illeggibile non deve fermare la finestra
            return False

    def _installa(self, nome: str) -> None:
        """Lo fa il server in un suo thread: da qui si chiede, poi si guarda l'avanzamento ogni due secondi."""
        import json
        import urllib.error
        import urllib.request

        if self._uvicorn is None:
            self._scrivi(_("Serve il server acceso per installare."))
            return
        richiesta = self._url("/api/engines/%s/install" % nome)
        richiesta.data = json.dumps({"soloScarica": False}).encode()
        richiesta.add_header("Content-Type", "application/json")
        richiesta.method = "POST"
        try:
            urllib.request.urlopen(richiesta, timeout=5).read()
            self._scrivi(_("Installazione avviata: l'avanzamento è qui sotto e nella scheda Registro."))
        except urllib.error.HTTPError as exc:
            # il server dice perché (409: un'altra installazione in corso): lo si riporta com'è
            try:
                ragione = json.loads(exc.read().decode("utf-8", "replace")).get("detail", "")
            except ValueError:
                ragione = ""
            if exc.code == 409:
                self._scrivi(_("Un'altra installazione è in corso: aspetta che finisca."))
            else:
                self._scrivi(_("Installazione non avviata: %s") % (ragione or exc))
        except OSError as exc:
            self._scrivi(_("Installazione non avviata: %s") % exc)
        self._pompa_installazioni(subito=True)

    def _stato_installazione(self, nome: str) -> dict | None:
        """Lo stato che tiene il server; None a server spento o irraggiungibile."""
        import json
        import urllib.request

        if self._uvicorn is None:
            return None
        try:
            with urllib.request.urlopen(self._url("/api/engines/%s/install" % nome), timeout=2) as r:
                return json.load(r)
        except (OSError, ValueError):
            return None

    def _pompa_installazioni(self, subito: bool = False) -> None:
        """Ogni due secondi: per ogni riquadro, che cosa dice il server e che cosa c'è su disco."""
        try:
            for nome, w in self._installazioni.items():
                stato = self._stato_installazione(nome)
                installato = self._installato(nome)
                testo, tag = riassunto_installazione(stato, installato, _)
                w["stato"].configure(text=testo, style="%s.TLabel" % tag.capitalize())
                in_corso = bool(stato and stato.get("stato") == "in corso")
                if in_corso:
                    w["barra"]["value"] = float(stato.get("percentuale") or 0.0)
                    if not w["barra"].winfo_ismapped():
                        w["barra"].pack(side="left", padx=6)
                elif w["barra"].winfo_ismapped():
                    w["barra"].pack_forget()
                mostra_dettagli = bool(stato and stato.get("stato") in ("in corso", "fallito", "fatto"))
                if mostra_dettagli and not w["dettagli"].winfo_ismapped():
                    w["dettagli"].pack(side="left", padx=4)
                elif not mostra_dettagli and w["dettagli"].winfo_ismapped():
                    w["dettagli"].pack_forget()
                w["tasto"].configure(state="disabled" if (installato or in_corso) else "normal")
                w["testo"].configure(text=w["pronto"] if installato else w["spiega"],
                                     style="Ok.TLabel" if installato else "Nota.TLabel")
                # un esito nuovo (fatto o fallito) va detto anche nel diario, una volta
                esito = stato.get("stato") if stato else None
                if esito in ("fatto", "fallito") and w["ultimo"] != esito:
                    if esito == "fallito":
                        self._scrivi(_("Problema: %s") % (stato.get("messaggio") or ""), "errore")
                    w["ultimo"] = esito
                elif esito == "in corso":
                    w["ultimo"] = None
        except tk.TclError:
            return
        finally:
            if not subito:
                self.radice.after(2000, self._pompa_installazioni)

    def _apri_dettagli(self, nome: str) -> None:
        """La scheda Registro sulla voce di questa installazione."""
        self.quaderno.select(self.scheda_registro)
        for i, voce in enumerate(self._voci_registro):
            if voce[0] == "installazione" and voce[1] == nome:
                self._sessioni.current(i)
                self._cambia_sessione()
                return

    # ---------- QR e diario

    def _aggiorna_indirizzi(self) -> None:
        indirizzi = ", ".join("%s:%d" % (ip, int(self.porta.get())) for ip in indirizzi_locali())
        self.etichetta_indirizzi.configure(text=indirizzi or _("nessuna rete"))

    def _testo_qr(self) -> str:
        base = self.indirizzo_pubblico.get()
        if not base:
            ip = next(iter(indirizzi_locali()), "127.0.0.1")
            base = "http://%s:%d" % (ip, int(self.porta.get()))
        token = self.token.get()
        if token:
            base += ("&" if "?" in base else "?") + "t=" + token
        return base

    def _aggiorna_qr(self) -> None:
        try:
            import qrcode
            from PIL import ImageTk
        except ImportError:
            self.etichetta_qr.configure(text=_("(QR non disponibile)"))
            return
        immagine = qrcode.make(self._testo_qr()).resize((190, 190))
        buffer = io.BytesIO()
        immagine.save(buffer, format="PNG")
        buffer.seek(0)
        from PIL import Image

        self._foto_qr = ImageTk.PhotoImage(Image.open(buffer))
        self.etichetta_qr.configure(image=self._foto_qr, text="")

    def _scrivi(self, riga: str, tag: str | None = None) -> None:
        self.diario.configure(state="normal")
        self.diario.insert("end", riga + "\n", tag or classifica_riga(riga))
        self.diario.see("end")
        self.diario.configure(state="disabled")

    def _pompa(self) -> None:
        while True:
            try:
                riga = self._righe.get_nowait()
            except queue.Empty:
                break
            if riga == "__server_fermo__":
                self._uvicorn = None
                self._mostra_stato(acceso=False)
                continue
            if riga.startswith("__errore__"):
                self._scrivi(_("Il server si è fermato: %s") % riga[len("__errore__"):])
                continue
            if riga == "__tunnel_chiuso__":
                self._ferma_tunnel()
                continue
            if riga == "__cloudflared_pronto__":
                self._scarico_cloudflared = False
                self.bottone_tunnel.configure(state="normal")
                self._scrivi(_("cloudflared scaricato."), "ok")
                self._avvia_tunnel()
                continue
            if riga.startswith("__cloudflared_errore__"):
                self._scarico_cloudflared = False
                self.bottone_tunnel.configure(state="normal")
                self._scrivi(_("Non sono riuscito a scaricare cloudflared: %s") % riga[len("__cloudflared_errore__"):], "errore")
                self._scrivi(_("Manca cloudflared: scaricalo da\n"
                               "https://github.com/cloudflare/cloudflared/releases"))
                continue
            self._scrivi(riga)
            trovato = URL_PUBBLICO.search(riga)
            if trovato and not self.indirizzo_pubblico.get():
                self.indirizzo_pubblico.set(trovato.group(0))
                self._scrivi(_("Indirizzo pubblico pronto: inquadra il QR dall'app."))
                self._aggiorna_qr()
        self.radice.after(300, self._pompa)

    # ---------- registro

    def _url(self, percorso: str) -> urllib.request.Request:
        """Richiesta verso il server locale, con la parola d'ordine se impostata."""
        import urllib.request

        indirizzo = "http://127.0.0.1:%d%s" % (int(self.porta.get()), percorso)
        richiesta = urllib.request.Request(indirizzo)
        token = self.token.get().strip()
        if token:
            richiesta.add_header("Authorization", "Bearer %s" % token)
        return richiesta

    def _scheda_registro(self, genitore) -> None:
        """Registro: le due installazioni e poi le sessioni (stessa origine dell'app Mac, letta per offset)."""
        riga = ttk.Frame(genitore)
        riga.pack(fill="x", padx=8, pady=6)
        self._sessioni = ttk.Combobox(riga, state="readonly", width=40)
        self._sessioni.pack(side="left")
        self._sessioni.bind("<<ComboboxSelected>>", lambda _e: self._cambia_sessione())
        self._etichetta_motore = ttk.Label(riga, text="")
        self._etichetta_motore.pack(side="left", padx=8)
        ttk.Button(riga, text=_("Aggiorna"), command=self._carica_sessioni).pack(side="right")

        self._voci_registro: list[tuple] = []
        self._testo_registro = tk.Text(genitore, height=18, wrap="none", font="TkFixedFont")
        self._testo_registro.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        colora_testo(self._testo_registro)
        self._offset_registro = 0
        self._sessione_registro: str | None = None
        self._installazione_registro: str | None = None
        self._righe_installazione_viste = 0
        self._carica_sessioni()
        self._pompa_registro()

    def _carica_sessioni(self) -> None:
        import json
        import urllib.request

        try:
            with urllib.request.urlopen(self._url("/api/sessions"), timeout=3) as r:
                elenco = json.load(r)
        except (OSError, ValueError, tk.TclError):
            elenco = []
        scelta = self._sessioni.current()
        self._voci_registro = [("installazione", "open", _("Installazione · motore gratuito")),
                               ("installazione", "sam2", _("Installazione · riconoscimento oggetto (SAM2)")),
                               ("installazione", "ppg", _("Installazione · motore PyArchInit"))]
        self._voci_registro += [("sessione", s["id"], s["name"]) for s in elenco]
        self._sessioni["values"] = [v[2] for v in self._voci_registro]
        if scelta < 0:
            # all'apertura: la prima sessione se c'è, altrimenti si resta sulle installazioni
            self._sessioni.current(2 if elenco else 0)
            self._cambia_sessione()

    def _cambia_sessione(self) -> None:
        i = self._sessioni.current()
        if i < 0:
            return
        tipo, chiave, _nome = self._voci_registro[i]
        self._testo_registro.delete("1.0", "end")
        self._offset_registro = 0
        self._righe_installazione_viste = 0
        self._etichetta_motore.config(text="")
        if tipo == "installazione":
            self._installazione_registro, self._sessione_registro = chiave, None
        else:
            self._installazione_registro, self._sessione_registro = None, chiave
        self._pompa_registro(subito=True)

    def _pompa_registro(self, subito: bool = False) -> None:
        import json
        import urllib.request

        try:
            if self._installazione_registro:
                stato = self._stato_installazione(self._installazione_registro)
                if stato is not None:
                    righe = stato.get("righe") or []
                    # il server tiene le ultime trecento righe: se ne sono arrivate di nuove si aggiungono,
                    # se la coda è ripartita da capo (installazione nuova) si riscrive tutto
                    if len(righe) < self._righe_installazione_viste:
                        self._testo_registro.delete("1.0", "end")
                        self._righe_installazione_viste = 0
                    nuove = righe[self._righe_installazione_viste:]
                    if nuove:
                        inserisci_colorato(self._testo_registro, nuove)
                        self._testo_registro.see("end")
                        self._righe_installazione_viste = len(righe)
                    testo, _tag = riassunto_installazione(stato, self._installato(self._installazione_registro), _)
                    self._etichetta_motore.config(text=testo)
                else:
                    self._etichetta_motore.config(text=_("Serve il server acceso per installare."))
            elif self._sessione_registro:
                url = self._url("/api/sessions/%s/log?da=%d" % (self._sessione_registro,
                                                                self._offset_registro))
                with urllib.request.urlopen(url, timeout=3) as r:
                    dati = json.load(r)
                self._offset_registro = dati["prossimo"]
                if dati["righe"]:
                    inserisci_colorato(self._testo_registro, dati["righe"])
                    self._testo_registro.see("end")
                self._etichetta_motore.config(
                    text="%s · %s" % (dati["engine"], dati.get("fase") or "—"))
        except (OSError, ValueError, tk.TclError, IndexError):
            pass
        finally:
            # Il sondaggio deve sopravvivere a qualunque errore: senza questo after()
            # nel finally, un'eccezione ferma il ciclo per sempre e la scheda smette
            # di aggiornarsi senza che nulla lo mostri in una GUI impacchettata.
            if not subito:
                self.radice.after(1500, self._pompa_registro)

    def _copia(self, testo: str) -> None:
        if not testo:
            return
        self.radice.clipboard_clear()
        self.radice.clipboard_append(testo)

    def _scegli_cartella(self) -> None:
        scelta = filedialog.askdirectory(initialdir=self.cartella.get())
        if scelta:
            self.cartella.set(scelta)
            self._scrivi("Cartella: %s" % scelta)

    def _chiudi(self) -> None:
        self._ferma_tunnel()
        self._ferma()
        self.radice.destroy()

    def avvia(self) -> None:
        self.radice.mainloop()


def main() -> int:
    try:
        Finestra().avvia()
    except tk.TclError as errore:
        print("Interfaccia grafica non disponibile: %s" % errore, file=sys.stderr)
        print("Avvia il server da riga di comando con: photo3d-server", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
