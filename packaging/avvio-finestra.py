"""Punto d'ingresso della finestra impacchettata (PyInstaller)."""
import multiprocessing
import sys

from photo3d_server.desktop import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
