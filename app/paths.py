import os
import sys
from pathlib import Path


def data_dir() -> Path:
    override = os.environ.get("ARBRE_DATA_DIR")
    if override:
        p = Path(override)
    elif os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        p = Path(os.environ["LOCALAPPDATA"]) / "ArbreGenealogique"
    elif sys.platform == "darwin":
        p = Path.home() / "Library" / "Application Support" / "ArbreGenealogique"
    else:
        p = Path.home() / ".arbre_genealogique"
    p.mkdir(parents=True, exist_ok=True)
    return p


def ui_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "ui"
    return Path(__file__).resolve().parent.parent / "ui"
