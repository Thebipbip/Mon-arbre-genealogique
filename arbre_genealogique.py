"""Point d'entrée : python arbre_genealogique.py"""
import multiprocessing

from app.main import run

if __name__ == "__main__":
    multiprocessing.freeze_support()
    run()
