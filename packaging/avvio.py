"""Punto d'ingresso per l'eseguibile impacchettato (PyInstaller)."""
import multiprocessing

from photo3d_server.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
