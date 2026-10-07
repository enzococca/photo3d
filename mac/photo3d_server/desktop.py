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
from tkinter import filedialog, messagebox, ttk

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
    "Collegamento pubblico in corso…": "Opening the public link…",
    "Collegamento pubblico chiuso.": "Public link closed.",
    "Indirizzo pubblico pronto: inquadra il QR dall'app.": "Public address ready: scan the QR from the app.",
    "Installazione del motore avviata: guarda la scheda Registro": "Engine installation started: see the Log tab",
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
    "Installazione del riconoscimento oggetto avviata: guarda la scheda Registro":
        "Object recognition installation started: see the Log tab",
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


def eseguibile(nomi: list[str]) -> str | None:
    for nome in nomi:
        percorso = shutil.which(nome)
        if percorso:
            return percorso
    return None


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


class Finestra:
    def __init__(self) -> None:
        assicura_flussi(Path(resolve_root()) / "photo3d-finestra.log")
        self.radice = tk.Tk()
        self.radice.title("Photo3D Server")
        self.radice.minsize(620, 620)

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

    def _costruisci(self) -> None:
        pad = {"padx": 12, "pady": 6}
        testa = ttk.Frame(self.radice)
        testa.pack(fill="x", **pad)
        ttk.Label(testa, textvariable=self.stato, font=("", 15, "bold")).pack(side="left")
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

        motore = ttk.LabelFrame(self.radice, text=_("Motore gratuito · COLMAP + OpenMVS"))
        motore.pack(fill="x", **pad)
        ttk.Button(motore, text=_("Installa il motore gratuito"),
                   command=self._installa_motore).pack(anchor="w", pady=4, padx=8)

        maschere = ttk.LabelFrame(self.radice, text=_("Riconoscimento oggetto (SAM2)"))
        maschere.pack(fill="x", **pad)
        rm = ttk.Frame(maschere)
        rm.pack(fill="x", padx=8, pady=6)
        self.bottone_sam2 = ttk.Button(rm, text=_("Scarica e installa (circa 500 MB)"), command=self._installa_sam2)
        self.bottone_sam2.pack(side="left")
        self.etichetta_sam2 = ttk.Label(rm, wraplength=470, justify="left")
        self.etichetta_sam2.pack(side="left", padx=10)
        self._aggiorna_sam2()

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

        scheda_server = ttk.Frame(quaderno)
        quaderno.add(scheda_server, text=_("Server"))
        self.etichetta_qr = ttk.Label(scheda_server)
        self.etichetta_qr.pack(side="left", padx=(0, 12))
        self.diario = tk.Text(scheda_server, height=12, wrap="none")
        self.diario.pack(side="left", fill="both", expand=True)
        self.diario.configure(state="disabled")

        scheda_registro = ttk.Frame(quaderno)
        quaderno.add(scheda_registro, text=_("Registro"))
        self._scheda_registro(scheda_registro)

        self._aggiorna_indirizzi()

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
        self.stato.set(_("Server acceso"))
        self.bottone.configure(text=_("Ferma"))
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
        self.stato.set(_("Server spento"))
        self.bottone.configure(text=_("Avvia"))
        self._scrivi(_("Server fermato."))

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
                messagebox.showwarning("Photo3D", _("Manca cloudflared: scaricalo da\n"
                                                    "https://github.com/cloudflare/cloudflared/releases"))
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

    def _ferma_tunnel(self) -> None:
        if self._tunnel is not None:
            self._tunnel.terminate()
            self._tunnel = None
        self.indirizzo_pubblico.set("")
        self.bottone_tunnel.configure(text=_("Apri al pubblico"))
        self._scrivi(_("Collegamento pubblico chiuso."))
        self._aggiorna_qr()

    # ---------- motore gratuito

    def _installa_motore(self) -> None:
        """Lancia l'installazione sul server e lascia che il Registro mostri l'avanzamento."""
        import json
        import urllib.request

        # self._url() costruisce già la Request con la parola d'ordine (se impostata):
        # basta aggiungerci corpo, intestazione e metodo prima di inviarla.
        richiesta = self._url("/api/engines/open/install")
        richiesta.data = json.dumps({"soloScarica": False}).encode()
        richiesta.add_header("Content-Type", "application/json")
        richiesta.method = "POST"
        try:
            urllib.request.urlopen(richiesta, timeout=5).read()
            self._scrivi(_("Installazione del motore avviata: guarda la scheda Registro"))
        except OSError as exc:
            self._scrivi(_("Installazione non avviata: %s") % exc)

    def _aggiorna_sam2(self) -> None:
        from .engines import sam2 as _sam2

        pronto = _sam2.available()
        self.etichetta_sam2.configure(
            text=_("Installato: le foto degli oggetti si isolano dallo sfondo (maschere).") if pronto
            else _("Non incluso nell'eseguibile: le foto si usano intere. Con «Scarica e installa» torch e SAM2 vanno in una cartella a parte (serve internet, una volta sola)."))
        self.bottone_sam2.configure(state="disabled" if pronto else "normal")

    def _installa_sam2(self) -> None:
        """Come il motore open: lo fa il server, il Registro mostra l'avanzamento, la riga qui sopra si aggiorna."""
        import urllib.request

        if self._uvicorn is None:
            self._scrivi(_("Avvia prima il server."))
            return
        richiesta = self._url("/api/engines/sam2/install")
        richiesta.data = b"{}"
        richiesta.add_header("Content-Type", "application/json")
        richiesta.method = "POST"
        try:
            urllib.request.urlopen(richiesta, timeout=5).read()
            self._scrivi(_("Installazione del riconoscimento oggetto avviata: guarda la scheda Registro"))
            self._sam2_giri = 0
            self.radice.after(5000, self._sondaggio_sam2)
        except OSError as exc:
            self._scrivi(_("Installazione non avviata: %s") % exc)

    def _sondaggio_sam2(self) -> None:
        from .engines import sam2 as _sam2

        self._aggiorna_sam2()
        self._sam2_giri = getattr(self, "_sam2_giri", 0) + 1
        if not _sam2.available() and self._sam2_giri < 720:       # un'ora, poi si smette di guardare
            self.radice.after(5000, self._sondaggio_sam2)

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

    def _scrivi(self, riga: str) -> None:
        self.diario.configure(state="normal")
        self.diario.insert("end", riga + "\n")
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
                self.stato.set(_("Server spento"))
                self.bottone.configure(text=_("Avvia"))
                continue
            if riga.startswith("__errore__"):
                self._scrivi(_("Il server si è fermato: %s") % riga[len("__errore__"):])
                continue
            if riga == "__tunnel_chiuso__":
                self._ferma_tunnel()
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
        """Registro dell'elaborazione: stessa origine dell'app Mac, letta per offset."""
        riga = ttk.Frame(genitore)
        riga.pack(fill="x", padx=8, pady=6)
        self._sessioni = ttk.Combobox(riga, state="readonly", width=32)
        self._sessioni.pack(side="left")
        self._sessioni.bind("<<ComboboxSelected>>", lambda _e: self._cambia_sessione())
        self._etichetta_motore = ttk.Label(riga, text="")
        self._etichetta_motore.pack(side="left", padx=8)
        ttk.Button(riga, text=_("Aggiorna"), command=self._carica_sessioni).pack(side="right")

        self._elenco_sessioni: list[dict] = []
        self._testo_registro = tk.Text(genitore, height=18, wrap="none", font="TkFixedFont")
        self._testo_registro.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self._offset_registro = 0
        self._sessione_registro: str | None = None
        self._carica_sessioni()
        self._pompa_registro()

    def _carica_sessioni(self) -> None:
        import json
        import urllib.request

        try:
            with urllib.request.urlopen(self._url("/api/sessions"), timeout=3) as r:
                elenco = json.load(r)
        except (OSError, ValueError, tk.TclError):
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

        try:
            if self._sessione_registro:
                url = self._url("/api/sessions/%s/log?da=%d" % (self._sessione_registro,
                                                                self._offset_registro))
                with urllib.request.urlopen(url, timeout=3) as r:
                    dati = json.load(r)
                self._offset_registro = dati["prossimo"]
                if dati["righe"]:
                    self._testo_registro.insert("end", "\n".join(dati["righe"]) + "\n")
                    self._testo_registro.see("end")
                self._etichetta_motore.config(
                    text="%s · %s" % (dati["engine"], dati.get("fase") or "—"))
        except (OSError, ValueError, tk.TclError):
            pass
        finally:
            # Il sondaggio deve sopravvivere a qualunque errore: senza questo after()
            # nel finally, un'eccezione ferma il ciclo per sempre e la scheda smette
            # di aggiornarsi senza che nulla lo mostri in una GUI impacchettata.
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
