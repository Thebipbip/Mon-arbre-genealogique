#!/bin/bash
# Arbre généalogique : installation sur macOS (double-clic, ou « bash installer-mac.command »)
cd "$(dirname "$0")" || exit 1
echo ""
echo " =============================================="
echo "    Arbre généalogique : installation (macOS)"
echo " =============================================="
echo ""

PYVER="3.12.8"
PKG="python-${PYVER}-macos11.pkg"
FRAMEWORK_PY="/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12"

find_python() {
  PY=""
  for c in "$FRAMEWORK_PY" "$(command -v python3.12 2>/dev/null)" \
           "/opt/homebrew/bin/python3.12" "/usr/local/bin/python3.12"; do
    if [ -n "$c" ] && [ -x "$c" ]; then PY="$c"; return 0; fi
  done
  # un python3 récent convient aussi (3.10 à 3.12)
  if command -v python3 >/dev/null 2>&1; then
    v=$(python3 -c 'import sys;print("%d%02d"%sys.version_info[:2])' 2>/dev/null)
    if [ -n "$v" ] && [ "$v" -ge 310 ] && [ "$v" -le 312 ]; then PY="$(command -v python3)"; fi
  fi
}

# ---------- 1. Python ----------
find_python
if [ -z "$PY" ]; then
  echo "[1/4] Python 3.12 introuvable : installation…"
  if command -v brew >/dev/null 2>&1; then
    brew install python@3.12
  else
    echo "      Téléchargement de l'installateur officiel depuis python.org…"
    curl -fL -o "/tmp/${PKG}" "https://www.python.org/ftp/python/${PYVER}/${PKG}" || {
      echo "      Téléchargement impossible. Installe Python 3.12 depuis https://www.python.org/downloads/ puis relance ce script."
      read -r -p "Appuie sur Entrée pour fermer…"; exit 1; }
    echo "      Ton mot de passe Mac va être demandé pour installer Python."
    sudo installer -pkg "/tmp/${PKG}" -target / || {
      echo "      Installation refusée. Ouvre /tmp/${PKG} pour installer Python, puis relance ce script."
      open "/tmp/${PKG}"; read -r -p "Appuie sur Entrée pour fermer…"; exit 1; }
  fi
  find_python
fi
if [ -z "$PY" ]; then
  echo "Python 3.12 reste introuvable. Installe-le depuis https://www.python.org/downloads/ puis relance."
  read -r -p "Appuie sur Entrée pour fermer…"; exit 1
fi
echo "[1/4] Python trouvé : $PY"

# ---------- 2. Environnement ----------
echo "[2/4] Préparation de l'environnement…"
[ -x ".venv/bin/python" ] || "$PY" -m venv .venv || { echo "Échec de création de l'environnement."; read -r -p "Entrée…"; exit 1; }

# ---------- 3. Bibliothèques ----------
echo "[3/4] Installation des bibliothèques (DuckDB, pywebview, Pillow, PyInstaller)…"
.venv/bin/python -m pip install --upgrade pip --disable-pip-version-check -q
.venv/bin/python -m pip install -r requirements.txt --disable-pip-version-check -q || {
  echo "Une étape a échoué. Vérifie ta connexion internet puis relance."; read -r -p "Entrée…"; exit 1; }

# ---------- 4. Application ----------
echo "[4/4] Construction de l'application (1 à 3 minutes)…"
.venv/bin/python -m PyInstaller --noconfirm --clean --windowed \
  --name "Arbre genealogique" --add-data "ui:ui" \
  --collect-all duckdb --osx-bundle-identifier fr.arbre-genealogique.app \
  arbre_genealogique.py > build.log 2>&1

APP="dist/Arbre genealogique.app"
if [ -d "$APP" ]; then
  mkdir -p "$HOME/Applications"
  rm -rf "$HOME/Applications/Arbre genealogique.app"
  cp -R "$APP" "$HOME/Applications/"
  xattr -dr com.apple.quarantine "$HOME/Applications/Arbre genealogique.app" 2>/dev/null
  echo ""
  echo " Terminé ! L'application est dans le dossier Applications de ton compte (~/Applications)."
  read -r -p " Lancer l'application maintenant ? (o/n) " r
  [ "$r" = "o" ] || [ "$r" = "O" ] && open "$HOME/Applications/Arbre genealogique.app"
else
  echo ""
  echo " L'application n'a pas pu être construite (détails dans build.log)."
  echo " Elle reste utilisable avec lancer-mac.command."
  read -r -p "Appuie sur Entrée pour fermer…"
fi
