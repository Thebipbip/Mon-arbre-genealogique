"""Mises à jour automatiques depuis les « releases » GitHub.

Principe :
- verifier() lit https://api.github.com/repos/<DEPOT>/releases/latest (au plus une fois par jour
  sauf demande explicite) et compare son numéro de version à VERSION ;
- telecharger() récupère l'archive de la plateforme et le fichier SHA256SUMS.txt, vérifie
  l'empreinte puis décompresse dans <données>/mise_a_jour/<version>/ ;
- installer() écrit un petit script (.bat sous Windows, .sh sous macOS) qui attend la fermeture
  de l'application, met l'ancienne version de côté, installe la nouvelle et la relance.
  Si la nouvelle version est absente ou ne se lance pas, l'ancienne est remise en place.

Les données (arbre, photos, base INSEE) sont dans un dossier à part : elles ne sont jamais touchées.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from .version import DEPOT, VERSION

API = f"https://api.github.com/repos/{DEPOT}/releases/latest"
PAGE = f"https://github.com/{DEPOT}/releases/latest"
UA = {"User-Agent": f"ArbreGenealogique/{VERSION}", "Accept": "application/vnd.github+json"}
import platform as _pf

ASSETS = {"win32": "ArbreGenealogique-windows.zip",
          "darwin": "ArbreGenealogique-macos-"
                    + ("arm64" if _pf.machine().lower() in ("arm64", "aarch64") else "intel") + ".zip"}


def vtuple(v):
    """« v4.10.2 » → (4, 10, 2). Les suffixes (-beta…) sont ignorés."""
    nums = re.findall(r"\d+", (v or "").split("-")[0])
    return tuple(int(n) for n in nums[:3]) + (0,) * (3 - len(nums[:3]))


def installation():
    """Dossier (Windows) ou paquet .app (macOS) à remplacer, ou None si lancé depuis les sources."""
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).resolve()
    if sys.platform == "darwin":
        for p in exe.parents:
            if p.suffix == ".app":
                return p
        return None
    if sys.platform == "win32":
        return exe.parent
    return None


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout)


class MiseAJour:
    def __init__(self, data_dir: Path, settings_get, settings_set, fetch=None):
        self.dir = Path(data_dir) / "mise_a_jour"
        self._get_s, self._set_s = settings_get, settings_set
        self._fetch = fetch or _get
        self.etat = {"phase": "repos", "fait": 0, "total": 0, "message": ""}
        self._info = None
        self._lock = threading.Lock()
        self._nettoyer_ancienne()

    # -- vérification -------------------------------------------------------
    def verifier(self, force=False):
        """{disponible, version, actuelle, notes, date, page, installable, raison?}"""
        base = {"disponible": False, "actuelle": VERSION, "page": PAGE,
                "installable": installation() is not None and sys.platform in ASSETS}
        if not force:
            if self._get_s("maj_auto", "1") != "1":
                return {**base, "raison": "désactivée"}
            last = float(self._get_s("maj_dernier", "0") or 0)
            if time.time() - last < 20 * 3600:
                cached = self._get_s("maj_cache", "")
                if cached:
                    return self._resultat(json.loads(cached), base)
                return {**base, "raison": "déjà vérifié aujourd'hui"}
        with self._fetch(API) as r:
            rel = json.loads(r.read().decode("utf-8"))
        info = {"tag": rel.get("tag_name", ""), "notes": rel.get("body") or "",
                "date": (rel.get("published_at") or "")[:10], "page": rel.get("html_url") or PAGE,
                "assets": {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}}
        self._set_s("maj_dernier", str(time.time()))
        self._set_s("maj_cache", json.dumps(info))
        return self._resultat(info, base)

    def _resultat(self, info, base):
        self._info = info
        v = info["tag"].lstrip("vV")
        dispo = vtuple(v) > vtuple(VERSION)
        ignoree = self._get_s("maj_ignoree", "") == v
        asset_ok = ASSETS.get(sys.platform) in info["assets"]
        return {**base, "disponible": dispo and not ignoree, "version": v, "notes": info["notes"],
                "date": info["date"], "page": info["page"],
                "installable": base["installable"] and asset_ok and "SHA256SUMS.txt" in info["assets"]}

    def ignorer(self, version):
        self._set_s("maj_ignoree", version)

    # -- téléchargement -----------------------------------------------------
    def demarrer(self):
        """Lance téléchargement + vérification en arrière-plan ; suivre avec self.etat."""
        with self._lock:
            if self.etat["phase"] in ("telechargement", "verification"):
                return self.etat
            self.etat = {"phase": "telechargement", "fait": 0, "total": 0, "message": ""}
        threading.Thread(target=self._telecharger, daemon=True).start()
        return self.etat

    def _telecharger(self):
        try:
            info = self._info or {}
            nom = ASSETS[sys.platform]
            v = info["tag"].lstrip("vV")
            dest = self.dir / v
            shutil.rmtree(dest, ignore_errors=True)
            dest.mkdir(parents=True)
            with self._fetch(info["assets"]["SHA256SUMS.txt"]) as r:
                sums = r.read().decode("utf-8")
            attendu = next((ln.split()[0].lower() for ln in sums.splitlines()
                            if ln.strip().endswith(nom)), None)
            if not attendu:
                raise ValueError("Empreinte de contrôle introuvable pour cette plateforme")
            zpath = dest / nom
            h = hashlib.sha256()
            with self._fetch(info["assets"][nom], timeout=60) as r, open(zpath, "wb") as f:
                self.etat["total"] = int(r.headers.get("Content-Length") or 0)
                while True:
                    bloc = r.read(1 << 16)
                    if not bloc:
                        break
                    f.write(bloc)
                    h.update(bloc)
                    self.etat["fait"] += len(bloc)
            self.etat["phase"] = "verification"
            if h.hexdigest().lower() != attendu:
                raise ValueError("Le fichier téléchargé est abîmé (empreinte différente). Réessaie plus tard.")
            extrait = dest / "nouvelle"
            if sys.platform == "darwin":
                subprocess.run(["/usr/bin/ditto", "-x", "-k", str(zpath), str(extrait)], check=True)
            else:
                with zipfile.ZipFile(zpath) as z:
                    z.extractall(extrait)
            zpath.unlink()
            racine = self._racine(extrait)
            if racine is None:
                raise ValueError("Archive de mise à jour inattendue")
            self.etat = {"phase": "pret", "fait": 1, "total": 1, "message": "", "version": v,
                         "chemin": str(racine)}
        except Exception as e:  # noqa: BLE001
            self.etat = {"phase": "erreur", "fait": 0, "total": 0, "message": str(e)}

    @staticmethod
    def _racine(extrait: Path):
        if sys.platform == "darwin":
            return next(extrait.glob("*.app"), None)
        exe = next(extrait.rglob("ArbreGenealogique.exe"), None)
        return exe.parent if exe else None

    # -- installation -------------------------------------------------------
    def installer(self):
        """Écrit et lance le script de remplacement. L'appelant doit ensuite fermer l'application."""
        if self.etat.get("phase") != "pret":
            raise ValueError("Aucune mise à jour prête à installer")
        cible = installation()
        if cible is None:
            raise ValueError("Installation automatique impossible : application lancée depuis les sources")
        nouvelle = Path(self.etat["chemin"])
        pid = os.getpid()
        if sys.platform == "win32":
            script = self.dir / "installer_maj.bat"
            script.write_text(_BAT.replace("{pid}", str(pid)), encoding="ascii")
            # chemins passés en arguments (Unicode) : pas de souci d'accents dans le .bat
            subprocess.Popen(["cmd", "/c", str(script), str(cible), str(nouvelle),
                              str(cible) + ".ancienne", str(self.dir / "installation.log")],
                             creationflags=0x08000000 | 0x00000200, close_fds=True,  # sans fenêtre
                             cwd=str(self.dir))  # pas dans le dossier à remplacer
        else:
            script = self.dir / "installer_maj.sh"
            script.write_text(_SH.format(pid=pid, cible=_q(cible), nouvelle=_q(nouvelle),
                                         ancienne=_q(str(cible) + ".ancienne"),
                                         log=_q(self.dir / "installation.log")), encoding="utf-8")
            script.chmod(0o755)
            subprocess.Popen(["/bin/bash", str(script)], start_new_session=True, close_fds=True,
                             cwd=str(self.dir))
        return True

    def _nettoyer_ancienne(self):
        """Au démarrage réussi d'une nouvelle version : supprime l'ancienne mise de côté."""
        cible = installation()
        if cible is None:
            return
        ancienne = Path(str(cible) + ".ancienne")

        def job():
            time.sleep(15)  # l'application a bien démarré
            shutil.rmtree(ancienne, ignore_errors=True)
            for d in self.dir.glob("*") if self.dir.exists() else []:
                if d.is_dir():
                    shutil.rmtree(d, ignore_errors=True)
        if ancienne.exists():
            threading.Thread(target=job, daemon=True).start()


def _q(p):
    return "'" + str(p).replace("'", "'\\''") + "'"


_BAT = r"""@echo off
setlocal
set "CIBLE=%~1"
set "NOUVELLE=%~2"
set "ANCIENNE=%~3"
set "LOG=%~4"
echo Mise a jour de Mon arbre genealogique > "%LOG%"
:: attend la fermeture de l'application (30 s au plus, puis fermeture forcee)
set /a N=0
:attente
"%SystemRoot%\System32\tasklist.exe" /FI "PID eq {pid}" /NH 2>nul | "%SystemRoot%\System32\find.exe" " {pid} " >nul
if errorlevel 1 goto fermee
set /a N+=1
if %N% GEQ 30 "%SystemRoot%\System32\taskkill.exe" /PID {pid} /T /F >> "%LOG%" 2>&1
if %N% GEQ 40 goto fermee
"%SystemRoot%\System32\ping.exe" -n 2 127.0.0.1 >nul
goto attente
:fermee
"%SystemRoot%\System32\ping.exe" -n 3 127.0.0.1 >nul
if exist "%ANCIENNE%" rmdir /s /q "%ANCIENNE%"
move "%CIBLE%" "%ANCIENNE%" >> "%LOG%" 2>&1
if errorlevel 1 goto echec_deplacement
move "%NOUVELLE%" "%CIBLE%" >> "%LOG%" 2>&1
if not exist "%CIBLE%\ArbreGenealogique.exe" goto retour
start "" "%CIBLE%\ArbreGenealogique.exe"
exit /b 0
:retour
echo Echec : retour a l'ancienne version >> "%LOG%"
if exist "%CIBLE%" rmdir /s /q "%CIBLE%"
move "%ANCIENNE%" "%CIBLE%" >> "%LOG%" 2>&1
:echec_deplacement
start "" "%CIBLE%\ArbreGenealogique.exe"
exit /b 1
"""

_SH = r"""#!/bin/bash
CIBLE={cible}
NOUVELLE={nouvelle}
ANCIENNE={ancienne}
LOG={log}
echo "Mise à jour de Mon arbre généalogique" > "$LOG"
n=0
while kill -0 {pid} 2>/dev/null; do
  n=$((n+1)); [ $n -ge 30 ] && kill -9 {pid} 2>/dev/null
  [ $n -ge 40 ] && break
  sleep 1
done
sleep 2
rm -rf "$ANCIENNE"
if ! mv "$CIBLE" "$ANCIENNE" >> "$LOG" 2>&1; then open "$CIBLE"; exit 1; fi
if mv "$NOUVELLE" "$CIBLE" >> "$LOG" 2>&1 && [ -d "$CIBLE/Contents/MacOS" ]; then
  xattr -dr com.apple.quarantine "$CIBLE" 2>/dev/null
  open "$CIBLE"
  exit 0
fi
echo "Échec : retour à l'ancienne version" >> "$LOG"
rm -rf "$CIBLE"
mv "$ANCIENNE" "$CIBLE"
open "$CIBLE"
exit 1
"""
