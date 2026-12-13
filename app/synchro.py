"""Copie de sécurité dans un dossier synchronisé (OneDrive, Google Drive, Dropbox, iCloud…).

Le dossier reçoit : « Mon arbre généalogique/sauvegardes/ » (les 10 dernières copies de l'arbre)
et « Mon arbre généalogique/photos/ » (photos et documents, copiés seulement s'ils sont nouveaux).
"""
import shutil
import sqlite3
import time
from pathlib import Path

GARDER = 10


def cible(dossier):
    return Path(dossier) / "Mon arbre généalogique"


def copier(arbre, data_dir, dossier):
    if not dossier:
        raise ValueError("Aucun dossier de synchronisation choisi")
    base = Path(dossier)
    if not base.is_dir():
        raise ValueError(f"Dossier introuvable : {base}")
    c = cible(base)
    sv = c / "sauvegardes"
    sv.mkdir(parents=True, exist_ok=True)
    nom = time.strftime("arbre %Y-%m-%d %H%M%S.sqlite")
    tmp = sv / (nom + ".partiel")
    dst = sqlite3.connect(str(tmp))
    try:
        with arbre._lock:
            arbre._db.backup(dst)
    finally:
        dst.close()
    tmp.replace(sv / nom)
    anciens = sorted(sv.glob("arbre *.sqlite"))
    for f in anciens[:-GARDER]:
        try:
            f.unlink()
        except OSError:
            pass
    n_photos = 0
    src = Path(data_dir) / "photos"
    if src.is_dir():
        dph = c / "photos"
        dph.mkdir(exist_ok=True)
        for f in src.iterdir():
            if f.is_file() and not (dph / f.name).exists():
                shutil.copy2(f, dph / f.name)
                n_photos += 1
    (c / "LISEZMOI.txt").write_text(
        "Copies de sécurité de Mon arbre généalogique.\r\n"
        "Pour restaurer : copie le fichier arbre le plus récent de « sauvegardes » à la place de arbre.sqlite\r\n"
        "dans le dossier des données de l'application (bouton « Dossier des données »), et le contenu de\r\n"
        "« photos » dans son dossier photos. Ou utilise Outils > Sauvegardes > Restaurer.\r\n", encoding="utf-8")
    return {"fichier": str(sv / nom), "photos_copiees": n_photos, "copie_dans": str(c)}
