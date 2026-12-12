"""Point d'entrée : python arbre_genealogique.py"""
import multiprocessing
import os
import sys


def _debloquer_windows():
    """Retire la marque « fichier venant d'Internet » (flux Zone.Identifier) des fichiers de
    l'application. Sans cela, quand le zip a été extrait avec l'Explorateur, .NET refuse de charger
    Python.Runtime.dll et l'application ne démarre pas. Doit s'exécuter avant d'importer pywebview."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    base = os.path.dirname(os.path.abspath(sys.executable))
    for racine, _dirs, fichiers in os.walk(base):
        for f in fichiers:
            try:
                os.remove(os.path.join(racine, f) + ":Zone.Identifier")
            except OSError:
                pass


if __name__ == "__main__":
    multiprocessing.freeze_support()
    _debloquer_windows()
    from app.main import run
    run()
