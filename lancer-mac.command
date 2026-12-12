#!/bin/bash
cd "$(dirname "$0")" || exit 1
if [ -d "$HOME/Applications/Arbre genealogique.app" ]; then
  open "$HOME/Applications/Arbre genealogique.app"; exit 0
fi
if [ ! -x ".venv/bin/python" ]; then
  echo "Lance d'abord installer-mac.command"; read -r -p "Entrée…"; exit 1
fi
# Sans application construite : lancement depuis les sources
.venv/bin/python arbre_genealogique.py
