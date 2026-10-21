from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

import uvicorn

from . import VERSION
from .api import create_app
from .bonjour import BonjourAdvertiser, local_ip, local_ipv4_addresses
from .config import DEFAULT_METASHAPE, DEFAULT_PORT, Settings, default_service_name, resolve_root
from .queue import ProcessingQueue
from .storage import SessionStorage


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="photo3d-server", description="Riceve foto da Photo3D e le elabora in Metashape")
    p.add_argument("--root", help="cartella radice (default: SSD esterno o ~/Pictures/Photo3D; env PHOTO3D_ROOT)")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--metashape", default=str(DEFAULT_METASHAPE), help="eseguibile MetashapePro")
    p.add_argument("--name", default=None, help="nome mostrato nell'app (default: nome del Mac)")
    p.add_argument("--no-bonjour", action="store_true", help="non annunciare il servizio in rete")
    p.add_argument("--installa-motore", choices=["open", "sam2", "ppg"],
                   help="installa il motore gratuito (COLMAP + OpenMVS + Open3D), il riconoscimento oggetto "
                        "(SAM2) o il motore PyArchInit Photogrammetry (ppg)")
    p.add_argument("--solo-scarica", action="store_true",
                   help="riempi solo la cache, per preparare una macchina che andrà offline")
    p.add_argument("--rimuovi-motore", choices=["open", "ppg"], help="cancella il motore installato")
    return p


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    # Gestisce l'installazione/rimozione del motore prima di avviare il server
    if args.installa_motore:
        from .engines import install as engine_install
        from .engines import sam2

        try:
            if args.installa_motore == "sam2":
                sam2.installa(lambda r: print(r, flush=True))
            elif args.installa_motore == "ppg":
                from .engines import ppg

                ppg.installa(lambda r: print(r, flush=True))
            else:
                engine_install.installa(lambda r: print(r, flush=True),
                                        solo_scarica=args.solo_scarica)
        except RuntimeError as exc:
            print("ERRORE %s" % exc)
            return 1
        return 0
    if args.rimuovi_motore:
        from .engines import install as engine_install
        from .engines import ppg

        (ppg.rimuovi if args.rimuovi_motore == "ppg" else engine_install.rimuovi)()
        print("motore rimosso")
        return 0

    settings = Settings(
        root=resolve_root(args.root),
        port=args.port,
        metashape_app=Path(args.metashape),
        service_name=args.name or default_service_name(),
    )
    storage = SessionStorage(settings.root)
    queue = ProcessingQueue(storage, settings)
    app = create_app(storage, queue, settings)

    print(f"photo3d-server {VERSION}", flush=True)
    print(f"  cartella:  {settings.root}", flush=True)
    print(f"  metashape: {settings.metashape_app} ({'ok' if settings.metashape_available else 'NON TROVATO'})", flush=True)
    addresses = local_ipv4_addresses(primary=local_ip())
    print(f"  indirizzi: {', '.join(f'http://{ip}:{settings.port}' for ip in addresses)}", flush=True)
    print(f"  bonjour:   {'off' if args.no_bonjour else settings.service_name}", flush=True)
    if not settings.metashape_available:
        print("  ATTENZIONE: Metashape non trovato, le sessioni finiranno in stato failed", file=sys.stderr, flush=True)

    queue.start()
    bonjour = None
    if not args.no_bonjour:
        try:
            bonjour = BonjourAdvertiser(
                settings.service_name, settings.port, {"root": str(settings.root), "version": VERSION}
            ).start()
        except Exception as exc:  # noqa: BLE001 - il server deve restare utilizzabile via IP
            print(f"  ATTENZIONE: bonjour non attivo ({exc}); usa l'indirizzo IP nell'app", flush=True)
    try:
        uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    finally:
        if bonjour:
            bonjour.stop()
        queue.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
