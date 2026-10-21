"""Lavoro di Photo3D per il motore PyArchInit Photogrammetry.

Gira DENTRO il motore, non nel server: con l'interprete del suo venv (`python ppg_job.py
SESSIONE PRESET`) o con l'app impacchettata (`PyArchInit Photogrammetry --run ppg_job.py
SESSIONE PRESET`). Per questo importa solo il motore e la libreria standard.
"""
import sys

from pyarchinit_photogrammetry.integrations.photo3d import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
