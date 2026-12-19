"""Fonctions appelées par l'interface (pont JavaScript ↔ Python)."""
import functools
from datetime import datetime
import json
from pathlib import Path
import os
import subprocess
import sys
import threading
import time
import traceback

from .arbre import Arbre
from .historique import Historique, annulable
from .communes import Communes
from .sourcage import ajouter_citations_insee, chercher_acte, evenements, filtre as filtre_sources
from .miseajour import MiseAJour
from .version import VERSION
from .textutil import norm
from .textutil import year_of
from .insee import InseeBase, record_to_person
from .paths import data_dir
from .proposals import KINDS, Proposer
from .sources import (ONLINE, ExtraData, catalogue_sources, links_for, search_online,
                      test_online)


def safe(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return {"ok": True, "data": fn(*args, **kwargs)}
        except Exception as e:
            traceback.print_exc()
            return {"ok": False, "error": str(e)}
    return wrapper


class Api:
    """Toutes les méthodes publiques sont exposées à JavaScript."""

    def __init__(self, data_path=None):
        self._dir = data_path or data_dir()
        self._arbre = Arbre(self._dir / "arbre.sqlite")
        from .photos import Photos
        self._photos = Photos(self._dir)
        self._arbre.thumb_url = self._photos.data_url
        self._insee = InseeBase(self._dir)
        self._extra = ExtraData(self._dir)
        self._prop = Proposer(self._arbre, self._insee, self._extra)
        self._maj = MiseAJour(self._dir, lambda k, d="": self._arbre.settings().get(k, d),
                              self._arbre.set_setting)
        self._communes = Communes(self._insee)
        try:
            self._rattraper_citations_insee()
        except Exception:
            traceback.print_exc()
        self._hist = Historique(self._arbre, self._dir)
        try:
            self._hist.auto_backup()
        except Exception:
            traceback.print_exc()
        from .ia import IA
        self._ia = IA(self._dir)
        self._sync_etat = {}
        if self._arbre.settings().get("dossier_sync"):
            threading.Thread(target=self._sync_auto, daemon=True).start()

    # -- carte des lieux ---------------------------------------------------
    def _get_carte(self):
        if getattr(self, "_carte", None) is None:
            from .carte import Carte
            self._carte = Carte(self._arbre, self._dir)
        return self._carte

    @safe
    def carte_points(self, filtre="tout", annee_min=None, annee_max=None):
        return self._get_carte().points(filtre, annee_min, annee_max)

    @safe
    def carte_geocoder(self, lot=40):
        return self._get_carte().geocoder(lot)

    @safe
    def carte_trajectoire(self, pid):
        return self._get_carte().trajectoire(int(pid))

    # -- éventail ----------------------------------------------------------
    @safe
    def eventail_svg(self, pid, gens=5, demi=True, coloration="lignee"):
        from .eventail import svg_eventail
        return svg_eventail(self._arbre, int(pid), int(gens), bool(demi), coloration=coloration)

    # -- analyses (cohérence, statistiques, parenté) ------------------------
    @safe
    def coherence(self):
        from .analyses import coherence
        return coherence(self._arbre)

    @safe
    def statistiques(self):
        from .analyses import statistiques
        return statistiques(self._arbre)

    @safe
    def parente(self, a, b):
        from .analyses import parente
        return parente(self._arbre, int(a), int(b))

    def _rattraper_citations_insee(self):
        """Une fois : ajoute la source INSEE aux personnes liées avant la version 4.4."""
        a = self._arbre
        if a.settings().get("cit_insee_v1") == "1" or not self._insee.ready:
            return
        for (pid, key) in a._db.execute("SELECT id, insee_key FROM persons WHERE insee_key IS NOT NULL "
                                        "AND insee_key != ''").fetchall():
            rec = self._insee.get(key)
            if rec:
                ajouter_citations_insee(a, pid, rec)
        a.set_setting("cit_insee_v1", "1")

    # -- mises à jour --------------------------------------------------------
    @safe
    def check_update(self, force=False):
        return self._maj.verifier(bool(force))

    @safe
    def ignore_update(self, version):
        self._maj.ignorer(version)
        return True

    @safe
    def start_update(self):
        return self._maj.demarrer()

    @safe
    def update_status(self):
        return self._maj.etat

    @safe
    def install_update(self):
        try:
            self._hist.backup_now("avant mise à jour")
        except Exception:
            traceback.print_exc()
        self._maj.installer()
        win = getattr(self, "_window", None)
        if win is not None:
            threading.Timer(0.8, win.destroy).start()
        # quitte pour de bon : des tâches en arrière-plan ne doivent pas bloquer la mise à jour
        t = threading.Timer(3.0, lambda: os._exit(0))
        t.daemon = True
        t.start()
        return True

    # -- historique --------------------------------------------------------
    @safe
    def undo(self):
        return {"label": self._hist.undo(), **self._hist.etat()}

    @safe
    def redo(self):
        return {"label": self._hist.redo(), **self._hist.etat()}

    @safe
    def undo_state(self):
        return self._hist.etat()

    @safe
    def list_backups(self):
        return self._hist.list_backups()

    @safe
    def backup_now(self, label=""):
        return self._hist.backup_now(label)

    @safe
    def restore_backup(self, nom):
        return self._hist.restore(nom)

    # -- état ------------------------------------------------------------
    @safe
    def status(self):
        return {"version": VERSION, "insee": self._insee.status(), "complements": self._extra.status(),
                "personnes": self._arbre.count(),
                "dossier": str(self._dir), "reglages": self._arbre.settings()}

    @safe
    def install_insee(self):
        return self._insee.start_install()

    @safe
    def install_complements(self):
        return self._extra.start_install()

    # -- sources complémentaires ------------------------------------------
    @safe
    def sources_for(self, pid):
        """Origine du nom, archives à consulter et liens, sans appel réseau."""
        p = self._arbre.raw(int(pid))
        if not p:
            raise ValueError("Personne introuvable")
        from .textutil import year_of, dep_of
        archives = []
        seen = set()
        for lieu, code in (("naissance", p["naiss_code"]), ("décès", p["deces_code"])):
            dep = dep_of(code)
            if dep and dep not in seen and not dep.startswith("99"):
                seen.add(dep)
                archives.append({"lieu": lieu, "dep": dep, "fonds": self._extra.archives(dep)})
        return {
            "origine": self._extra.nom_origine(p["nom"]) if p["nom"] else None,
            "archives": archives,
            "liens": links_for(p),
            "complements": self._extra.status(),
            "en_ligne": self._arbre.settings().get("en_ligne", "1") == "1",
        }

    def _enabled_online(self):
        st = self._arbre.settings()
        if st.get("en_ligne", "1") != "1":
            return []
        return [k for k in ONLINE if st.get(f"src_{k}", "1") == "1"]

    @safe
    def search_online(self, pid):
        which = self._enabled_online()
        if not which:
            raise ValueError("Aucune recherche en ligne activée (page Sources)")
        p = self._arbre.raw(int(pid))
        if not p:
            raise ValueError("Personne introuvable")
        return search_online(p, which)

    @safe
    def sources_page(self):
        st = self._arbre.settings()
        ext = self._extra.status()
        parts = ext.get("parts", "").split(",") if ext.get("phase") == "ready" else []
        counts = self._extra.parts_info() if parts else {}
        ins = self._insee.status()
        out = []
        for src in catalogue_sources():
            k = src["id"]
            if k == "insee_deces":
                src["etat"] = ins["phase"]
                src["detail"] = (f"{int(ins.get('rows', 0)):,} décès, importés le {ins.get('imported', '')}"
                                 .replace(",", " ") if ins["phase"] == "ready" else ins.get("message", ""))
            elif src["categorie"] == "locale":
                if k in parts:
                    src["etat"] = "ready"
                    n = counts.get(k)
                    unit = {"noms": "noms", "prenoms": "lignes", "catalogue": "fonds"}[k]
                    src["detail"] = f"{n:,} {unit}, importés le {ext.get('imported', '')}".replace(",", " ") \
                        if n is not None else ""
                else:
                    src["etat"] = "build" if ext["phase"] == "build" else "absent"
                    src["detail"] = ext.get("message", "")
            elif src["categorie"] == "en_ligne":
                src["actif"] = st.get(f"src_{k}", "1") == "1"
            out.append(src)
        return {"sources": out, "en_ligne": st.get("en_ligne", "1") == "1",
                "complements": ext, "insee": ins,
                "departements": self._extra.departements() if "catalogue" in parts else []}

    @safe
    def test_source(self, key):
        if key not in ONLINE:
            raise ValueError("Source inconnue")
        return test_online(key)

    @safe
    def print_tree(self, pid, kind="ascendance", gens=5, fmt="A4", open_it=True):
        from .impression import write_print
        _, path = write_print(self._arbre, self._dir, int(pid), kind, gens, fmt)
        if open_it:
            import webbrowser
            webbrowser.open(path.as_uri())
        return {"path": str(path)}

    def _save_path(self, default_name, label, ext):
        """Fenêtre « Enregistrer sous » ; sans fenêtre (tests), dossier exports des données."""
        from pathlib import Path
        win = getattr(self, "_window", None)
        if win is not None:
            import webview
            try:
                docs = str(Path.home() / "Documents")
                res = win.create_file_dialog(webview.SAVE_DIALOG, directory=docs,
                                             save_filename=default_name,
                                             file_types=(f"{label} (*.{ext})",))
            except Exception:
                res = win.create_file_dialog(webview.SAVE_DIALOG, save_filename=default_name)
            if not res:
                return None
            path = Path(res[0] if isinstance(res, (list, tuple)) else res)
            if path.suffix.lower() != f".{ext}":
                path = path.with_suffix(f".{ext}")
            return path
        out = self._dir / "exports"
        out.mkdir(exist_ok=True)
        return out / default_name

    @staticmethod
    def _reveal(path):
        try:
            if os.name == "nt":
                os.startfile(str(path))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
        except Exception:
            pass

    @safe
    def export_pdf(self, pid, kind="ascendance", gens=5, fmt="A4", open_it=True):
        from .impression import html_to_pdf, slug_of, write_print
        title, html_path = write_print(self._arbre, self._dir, int(pid), kind, gens, fmt, for_pdf=True)
        dest = self._save_path(f"{slug_of(title)}.pdf", "PDF", "pdf")
        if dest is None:
            return {"cancelled": True}
        html_to_pdf(html_path, dest)
        if open_it:
            self._reveal(dest)
        return {"path": str(dest)}

    @safe
    @annulable
    def import_gedcom(self, mode="ajouter", content_b64=None):
        """Importe un GEDCOM : fenêtre de choix du fichier, ou contenu envoyé par la page (tests)."""
        import base64
        from datetime import datetime
        from .gedcom import import_gedcom
        base_dir = None
        if content_b64:
            raw = base64.b64decode(content_b64)
        else:
            win = getattr(self, "_window", None)
            if win is None:
                raise RuntimeError("Choix de fichier indisponible dans ce mode")
            import webview
            res = win.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=False, file_types=(
                "GEDCOM et GEDZIP (*.ged;*.GED;*.gdz;*.GDZ;*.zip)", "Tous les fichiers (*.*)"))
            if not res:
                return {"cancelled": True}
            from pathlib import Path
            base_dir = Path(res[0]).parent
            with open(res[0], "rb") as f:
                raw = f.read()
        backup = None
        if mode == "remplacer" and self._arbre.count():
            bdir = self._dir / "sauvegardes"
            bdir.mkdir(exist_ok=True)
            backup = bdir / f"arbre avant import {datetime.now().strftime('%Y-%m-%d %H%M%S')}.sqlite"
            self._arbre.backup(backup)
            self._arbre.clear()
        lookup = (lambda nom, dep: self._insee.commune_codes(nom, dep)) if self._insee.ready else None
        rep = import_gedcom(self._arbre, raw, lookup, self._photos, base_dir)
        rep["sauvegarde"] = str(backup) if backup else ""
        return rep

    @safe
    def export_gedcom(self, fmt="5.5.1"):
        """fmt : « 5.5.1 » (.ged + dossier photos), « 7.0 » (.ged + dossier photos) ou « gdz »."""
        import shutil
        from datetime import datetime
        from .gedcom import export, export_gdz
        if not self._arbre.count():
            raise ValueError("L'arbre est vide")
        try:
            who = os.getlogin()
        except Exception:
            who = "Utilisateur"
        base = f"Arbre genealogique {datetime.now().strftime('%Y-%m-%d')}"
        pdir = self._photos.dir
        if fmt == "gdz":
            dest = self._save_path(base + ".gdz", "GEDZIP", "gdz")
            if dest is None:
                return {"cancelled": True}
            n = export_gdz(self._arbre, pdir, dest, who)
            return {"path": str(dest), "personnes": self._arbre.count(), "photos": n}
        dest = self._save_path(base + ".ged", "GEDCOM", "ged")
        if dest is None:
            return {"cancelled": True}
        folder = dest.stem + " photos"
        text, media = export(self._arbre, who, "7.0" if fmt.startswith("7") else "5.5.1",
                             folder + "/", photo_exists=lambda n: (pdir / n).exists())
        dest.write_text(text, encoding="utf-8", newline="")
        if media:
            (dest.parent / folder).mkdir(exist_ok=True)
            for name, rel in media:
                shutil.copy(pdir / name, dest.parent / rel)
        return {"path": str(dest), "personnes": self._arbre.count(), "photos": len(media),
                "dossier_photos": str(dest.parent / folder) if media else ""}

    @safe
    def open_url(self, url):
        import webbrowser
        if not str(url).startswith(("http://", "https://", "mailto:")):
            raise ValueError("Adresse invalide")
        if str(url).startswith("mailto:") and sys.platform.startswith("win"):
            os.startfile(url)  # noqa: S606 — ouvre la messagerie par défaut
        else:
            webbrowser.open(url)
        return True

    @safe
    def install_from_file(self):
        """Choisir un deces.parquet déjà téléchargé (si le téléchargement est bloqué)."""
        win = getattr(self, "_window", None)
        if win is None:
            raise RuntimeError("Sélection de fichier indisponible dans ce mode")
        import webview
        paths = win.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=False,
                                       file_types=("Fichier Parquet (*.parquet)",))
        if not paths:
            return False
        self._insee.start_install(local_parquet=paths[0])
        return True

    @safe
    def set_setting(self, k, v):
        self._arbre.set_setting(k, v)
        return self._arbre.settings()

    @safe
    def open_data_folder(self):
        if os.name == "nt":
            os.startfile(self._dir)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(self._dir)])
        else:
            subprocess.Popen(["xdg-open", str(self._dir)])
        return True

    # -- personnes -------------------------------------------------------
    @safe
    def list_persons(self, q="", filtre=""):
        import re as _re
        from .sosa import numeros
        nums = numeros(self._arbre, self._sosa_racine())
        m = _re.fullmatch(r"\s*(?:sosa\s*|n°\s*|#)?(\d+)\s*", q or "", _re.I)
        if m and nums:
            n = int(m.group(1))
            ids = {pid for pid, ns in nums.items() if n in ns}
            rows = [r for r in self._arbre.list("") if r["id"] in ids]
        else:
            rows = self._arbre.list(q or "")
        fav = self._favoris()
        for r in rows:
            if r["id"] in nums:
                r["sosa"] = nums[r["id"]][0]
            if r["id"] in fav:
                r["favori"] = True
        if filtre:
            ids = filtre_sources(self._arbre, filtre)
            rows = [r for r in rows if r["id"] in ids]
        return rows

    @safe
    @annulable
    def save_temoin(self, pid, form):
        return self._arbre.save_temoin(int(pid), form or {})

    @safe
    @annulable
    def delete_temoin(self, tid):
        self._arbre.delete_temoin(int(tid))
        return True

    # -- doublons ------------------------------------------------------------
    @safe
    def comparer(self, a, b):
        from .fusion import comparer
        return comparer(self._arbre, int(a), int(b))

    @safe
    @annulable
    def fusionner(self, garder, supprimer, choix=None):
        from .fusion import fusionner
        return {"id": fusionner(self._arbre, int(garder), int(supprimer), choix or {})}

    # -- liste « à faire » ----------------------------------------------------
    @safe
    def taches(self, statut=""):
        return self._arbre.taches(None, statut or None)

    @safe
    @annulable
    def save_tache(self, form):
        return self._arbre.save_tache(form or {})

    @safe
    @annulable
    def delete_tache(self, tid):
        self._arbre.delete_tache(int(tid))
        return True

    @safe
    def arbre_complet(self, centre=None, mode="tout"):
        """Personnes et familles pour la vue « arbre complet ».
        mode : 'tout' ou 'lignee' (ancêtres et descendants de `centre`, avec leurs conjoints)."""
        a = self._arbre
        rows = {r["id"]: r for r in a._q("SELECT id, nom, prenoms, sexe, naiss_date, deces_date, bapt_date, inhum_date, "
                                         "naiss_lieu, pere_id, mere_id, photo, placeholder, insee_key FROM persons")}
        unions = a._q("SELECT p1, p2, mariage_date FROM unions")
        garder = set(rows)
        if mode == "lignee" and centre and int(centre) in rows:
            c = int(centre)
            enf = {}
            for r in rows.values():
                for par in (r["pere_id"], r["mere_id"]):
                    if par:
                        enf.setdefault(par, []).append(r["id"])
            garder, pile = {c}, [c]
            while pile:  # ancêtres
                x = rows[pile.pop()]
                for par in (x["pere_id"], x["mere_id"]):
                    if par in rows and par not in garder:
                        garder.add(par)
                        pile.append(par)
            pile = [c]
            while pile:  # descendants
                for e in enf.get(pile.pop(), []):
                    if e not in garder:
                        garder.add(e)
                        pile.append(e)
            for u in unions:  # conjoints des personnes retenues
                if u["p1"] in garder or u["p2"] in garder:
                    garder.update((u["p1"], u["p2"]))
            for r in rows.values():  # second parent des enfants retenus
                if r["id"] in garder:
                    garder.update(x for x in (r["pere_id"], r["mere_id"]) if x)
        familles = {}
        for r in rows.values():
            if r["id"] in garder and (r["pere_id"] or r["mere_id"]):
                k = (r["pere_id"] if r["pere_id"] in garder else None, r["mere_id"] if r["mere_id"] in garder else None)
                if k != (None, None):
                    familles.setdefault(k, []).append(r["id"])
        for u in unions:
            if u["p1"] in garder and u["p2"] in garder:
                k1 = (u["p1"], u["p2"]) if rows[u["p1"]]["sexe"] != "F" else (u["p2"], u["p1"])
                if k1 not in familles and (k1[1], k1[0]) not in familles:
                    familles[k1] = []
        personnes = []
        for i in garder:
            r = rows[i]
            yn = year_of(r["naiss_date"] or r["bapt_date"] or "")
            yd = year_of(r["deces_date"] or r["inhum_date"] or "")
            personnes.append({"id": i, "nom": r["nom"] or "", "prenoms": r["prenoms"] or ("(à identifier)" if r["placeholder"] else ""),
                              "sexe": r["sexe"] or "", "dates": f"{yn or '?'} – {yd or ''}".strip() if (yn or yd) else "",
                              "lieu": (r["naiss_lieu"] or "").split(" (")[0], "photo": bool(r["photo"]), "insee": bool(r["insee_key"])})
        fams = [{"id": f"F{n}", "parents": [x for x in k if x], "enfants": sorted(v, key=lambda e: rows[e]["naiss_date"] or "9999")}
                for n, (k, v) in enumerate(familles.items())]
        return {"personnes": personnes, "familles": fams, "total": len(rows)}

    @safe
    def save_text_file(self, nom, texte, libelle="Fichier", ext="txt"):
        dest = self._save_path(nom, libelle, ext)
        if dest is None:
            return {"cancelled": True}
        from pathlib import Path
        Path(dest).write_text(texte, encoding="utf-8")
        self._reveal(dest)
        return {"path": str(dest)}

    # -- recherche avancée et branches ---------------------------------------
    @safe
    def recherche_avancee(self, criteres):
        from .recherche import recherche
        return recherche(self._arbre, criteres or {})

    @safe
    def recherche_csv(self, criteres):
        from .recherche import csv_resultats, recherche
        dest = self._save_path("Recherche.csv", "Tableau CSV", "csv")
        if dest is None:
            return {"cancelled": True}
        from pathlib import Path
        Path(dest).write_text(csv_resultats(recherche(self._arbre, criteres or {})), encoding="utf-8")
        self._reveal(dest)
        return {"path": str(dest)}

    @safe
    def stats_branches(self, pid, niveau=2):
        from .recherche import stats_branches
        return stats_branches(self._arbre, int(pid), int(niveau))

    # -- lecture automatique (OCR) -------------------------------------------
    @safe
    def ocr_disponible(self):
        from .ocr import disponible
        ok, nom = disponible()
        return {"ok": ok, "moteur": nom}

    @safe
    def ocr_media(self, mid):
        from .ocr import lire
        m = self._arbre.media_item(int(mid))
        if not m:
            raise ValueError("Document introuvable")
        chemin = self._photos.path(m["fichier"])
        return {**lire(chemin), "notes": m.get("notes") or ""}

    @safe
    @annulable
    def save_transcription(self, mid, texte):
        self._arbre._x("UPDATE media SET notes = ? WHERE id = ?", (texte or "", int(mid)))
        return True

    # -- IA (Gemini) ------------------------------------------------------------
    @safe
    def ia_etat(self):
        return self._ia.etat()

    @safe
    def ia_enregistrer(self, cle):
        if not (cle or "").strip():
            return self._ia.enregistrer("", "")
        return self._ia.tester(cle)

    @safe
    def ia_transcrire(self, mid):
        m = self._arbre.media_item(int(mid))
        if not m:
            raise ValueError("Document introuvable")
        return {**self._ia.transcrire(self._photos.path(m["fichier"])), "notes": m.get("notes") or ""}

    @safe
    @annulable
    def ajouter_temoins_ia(self, pid, champ, personnes):
        n = 0
        for x in personnes or []:
            role = {"parrain": "parrain", "marraine": "marraine", "témoin": "temoin", "temoin": "temoin",
                    "déclarant": "declarant", "declarant": "declarant", "officiant": "officiant"}.get((x.get("role") or "").lower())
            if not role or not (x.get("nom") or x.get("prenoms")):
                continue
            self._arbre.save_temoin(int(pid), {"champ": champ, "role": role, "nom": x.get("nom", ""),
                                               "prenoms": x.get("prenoms", ""), "age": x.get("age", ""),
                                               "profession": x.get("profession", ""), "domicile": x.get("domicile", ""),
                                               "lien": x.get("lien", ""), "notes": "Lu par l'IA, à vérifier"})
            n += 1
        return {"ajoutes": n}

    # -- saisie rapide d'un acte (IA) ----------------------------------------
    @safe
    def saisie_analyser(self, texte="", media_id=None, sujet_id=None, content_b64=None, ext=".jpg"):
        from .saisie import extraire, proposer
        chemin = None
        if content_b64:
            import base64
            import tempfile
            ext = ext if str(ext).startswith(".") else "." + str(ext)
            fd, tmp = tempfile.mkstemp(suffix=ext.lower())
            with os.fdopen(fd, "wb") as f:
                f.write(base64.b64decode(content_b64))
            self._saisie_tmp = chemin = Path(tmp)
        elif media_id:
            m = self._arbre.media_item(int(media_id))
            if not m:
                raise ValueError("Document introuvable")
            chemin = self._photos.path(m["fichier"])
        if not (texte or "").strip() and not chemin:
            raise ValueError("Colle le texte de l'acte ou choisis un document")
        acte = extraire(self._ia, (texte or "").strip() or None, chemin)
        res = proposer(self._arbre, acte, sujet_id, self._communes)
        res["transcription"] = acte.get("transcription") or ""
        res["modele"] = acte.get("modele")
        return res

    @safe
    @annulable
    def saisie_appliquer(self, plan):
        from .saisie import appliquer
        r = appliquer(self._arbre, plan)
        tmp = getattr(self, "_saisie_tmp", None)
        if plan.get("joindre") and tmp and Path(tmp).exists() and r.get("sujet"):
            name = self._photos.add_file(str(tmp), allow_docs=True)
            t = (plan.get("acte") or {}).get("type_acte") or "acte"
            mid = self._arbre.add_media(r["sujet"], name, "document", f"Acte de {t}")
            cit = self._arbre._q("SELECT id FROM citations WHERE person_id = ? ORDER BY id DESC LIMIT 1", (r["sujet"],))
            if cit and plan.get("source"):
                self._arbre._x("UPDATE citations SET media_id = ? WHERE id = ?", (mid, cit[0]["id"]))
            self._saisie_tmp = None
        return r

    # -- favoris -----------------------------------------------------------------
    def _favoris(self):
        try:
            return [int(x) for x in json.loads(self._arbre.settings().get("favoris") or "[]")]
        except (ValueError, TypeError):
            return []

    @safe
    def favori_basculer(self, pid):
        pid, fav = int(pid), self._favoris()
        fav = [x for x in fav if x != pid] if pid in fav else fav + [pid]
        self._arbre.set_setting("favoris", json.dumps(fav))
        return {"favori": pid in fav}

    # -- page d'accueil ----------------------------------------------------------
    @safe
    def accueil(self):
        from .actes import actes_a_chercher
        from .anniversaires import anniversaires
        from .sosa import liste
        a = self._arbre
        n = a._q("SELECT COUNT(*) n FROM persons WHERE placeholder = 0")[0]["n"]
        src = a._q("SELECT COUNT(DISTINCT person_id) n FROM citations")[0]["n"]
        recents = a._q("SELECT id, nom, prenoms, sexe, created FROM persons WHERE placeholder = 0 ORDER BY created DESC, id DESC LIMIT 6")
        fav_ids = self._favoris()
        favs = [p for p in (a.raw(i) for i in fav_ids) if p]
        so = liste(a, self._sosa_racine())
        act = actes_a_chercher(a, None, {})
        lieux = a._q("SELECT COUNT(DISTINCT naiss_lieu) n FROM persons WHERE naiss_lieu <> ''")[0]["n"]
        ans = [int(r["y"]) for r in a._q("SELECT substr(COALESCE(NULLIF(naiss_date,''), NULLIF(bapt_date,'')),1,4) y FROM persons") if r["y"] and r["y"].isdigit()]
        court = lambda p: {"id": p["id"], "nom": f"{p['prenoms'] or ''} {p['nom'] or ''}".strip(), "sexe": p.get("sexe") or ""}
        return {"personnes": n, "sourcees": src, "pct_sources": round(100 * src / n) if n else 0,
                "actes": act["total"], "actes_mairie": act["par_ou"].get("mairie", 0), "communes": lieux,
                "periode": [min(ans), max(ans)] if ans else None,
                "recents": [court(p) for p in recents], "favoris": [court(p) for p in favs],
                "anniv": anniversaires(a, 7)[:6],
                "sosa": {"racine": so["racine"], "gens": [{k: g[k] for k in ("gen", "nom", "trouves", "possibles", "pct")} for g in so["generations"][1:8]]}
                if so["racine"] else None,
                "sauvegarde": self._derniere_sauvegarde()}

    def _derniere_sauvegarde(self):
        try:
            b = self._hist.list_backups()
            return b[0]["date"] if b else ""
        except Exception:  # noqa: BLE001
            return ""

    # -- affiche grand format ------------------------------------------------------
    @safe
    def affiche_pdf(self, pid, options=None):
        from datetime import datetime
        from .affiche import page_html
        from .impression import html_to_pdf
        o = options or {}
        doc, _ = page_html(self._arbre, int(pid), o.get("gens", 5), o.get("format", "A2"), o.get("modele", "arbre"),
                           o.get("titre"), o.get("sous_titre"))
        out = self._dir / "impressions"
        out.mkdir(exist_ok=True)
        h = out / f"Affiche {datetime.now().strftime('%Y-%m-%d %H%M%S')}.html"
        h.write_text(doc, encoding="utf-8")
        if o.get("apercu"):
            import webbrowser
            webbrowser.open(h.as_uri())
            return {"path": str(h)}
        dest = self._save_path(f"Affiche {o.get('format', 'A2')}.pdf", "PDF", "pdf")
        if dest is None:
            return {"cancelled": True}
        html_to_pdf(h, dest)
        self._reveal(dest)
        return {"path": str(dest)}

    @safe
    def affiche_apercu(self, pid, options=None):
        from .affiche import page_html
        o = options or {}
        doc, n = page_html(self._arbre, int(pid), o.get("gens", 5), o.get("format", "A2"), o.get("modele", "arbre"),
                           o.get("titre"), o.get("sous_titre"))
        return {"html": doc, "ancetres": n}

    # -- numéros Sosa ------------------------------------------------------------
    def _sosa_racine(self):
        v = self._arbre.settings().get("sosa_racine")
        try:
            v = int(v) if v else None
        except ValueError:
            return None
        return v if v and self._arbre.raw(v) else None

    @safe
    def sosa_definir(self, pid=None):
        self._arbre.set_setting("sosa_racine", str(int(pid)) if pid else "")
        return {"racine": self._sosa_racine()}

    @safe
    def sosa_liste(self):
        from .sosa import liste
        return liste(self._arbre, self._sosa_racine())

    def _sosa_html(self, gens_max=None):
        from datetime import datetime
        from .sosa import liste, page_html
        res = liste(self._arbre, self._sosa_racine())
        if not res["racine"]:
            raise ValueError("Choisis d'abord la personne n° 1 (sur sa fiche : « Définir comme Sosa 1 »)")
        _, doc = page_html(res, int(gens_max) if gens_max else None)
        out = self._dir / "impressions"
        out.mkdir(exist_ok=True)
        path = out / f"Ascendance Sosa {datetime.now().strftime('%Y-%m-%d %H%M%S')}.html"
        path.write_text(doc, encoding="utf-8")
        return path

    @safe
    def sosa_pdf(self, gens_max=None):
        from .impression import html_to_pdf
        html_path = self._sosa_html(gens_max)
        dest = self._save_path("Ascendance Sosa.pdf", "PDF", "pdf")
        if dest is None:
            return {"cancelled": True}
        html_to_pdf(html_path, dest)
        self._reveal(dest)
        return {"path": str(dest)}

    @safe
    def sosa_imprimer(self, gens_max=None):
        import webbrowser
        path = self._sosa_html(gens_max)
        webbrowser.open(path.as_uri())
        return {"path": str(path)}

    # -- recherches sur le terrain ------------------------------------------------
    def _terrain(self):
        if not hasattr(self, "_terrain_obj"):
            from .terrain import Terrain
            self._terrain_obj = Terrain(self._dir)
        return self._terrain_obj

    def _code_commune(self, code, commune, dep):
        if code:
            return code
        try:
            for c in self._communes.search(commune or "", 8):
                if (c.get("code") or "").startswith(dep or "") and norm(c.get("nom") or "") == norm(commune or ""):
                    return c["code"]
        except Exception:  # noqa: BLE001
            pass
        return ""

    @safe
    def terrain_fiche(self, code="", commune="", dep=""):
        return self._terrain().fiche(self._code_commune(code, commune, dep), commune, dep)

    @safe
    def terrain_courrier(self, item, lien=""):
        from .terrain import courrier
        code = self._code_commune(item.get("code"), item.get("commune"), item.get("dep"))
        m = self._terrain().mairie(code) if code else None
        nom = (self._arbre.settings().get("demandeur") or "").strip()
        return courrier(item, nom, lien, m if m and "erreur" not in m else None)

    @safe
    def terrain_feuille(self, filtres=None, communes=None):
        from .actes import actes_a_chercher
        from .impression import html_to_pdf
        from .terrain import feuille_route
        res = actes_a_chercher(self._arbre, self._extra, filtres)
        lieux = []
        for d in res["departements"]:
            for c in d["communes"]:
                if communes and c["commune"] not in communes:
                    continue
                it = c["items"]
                code = self._code_commune(next((i["code"] for i in it if i.get("code")), ""), c["commune"], d["dep"])
                lieux.append({"commune": c["commune"], "dep": d["dep"], "items": it,
                              "fiche": self._terrain().fiche(code, c["commune"], d["dep"]) if len(lieux) < 40 else None})
        if not lieux:
            raise ValueError("Aucun acte à chercher avec ces filtres")
        out = self._dir / "impressions"
        out.mkdir(exist_ok=True)
        h = out / f"Feuille de route {datetime.now().strftime('%Y-%m-%d %H%M%S')}.html"
        h.write_text(feuille_route(lieux, "Feuille de route — recherches sur le terrain"), encoding="utf-8")
        dest = self._save_path("Feuille de route.pdf", "PDF", "pdf")
        if dest is None:
            return {"cancelled": True}
        html_to_pdf(h, dest)
        self._reveal(dest)
        return {"path": str(dest), "lieux": len(lieux)}

    # -- actes à chercher ------------------------------------------------------
    @safe
    def actes_a_chercher(self, filtres=None):
        from .actes import actes_a_chercher
        return actes_a_chercher(self._arbre, self._extra, filtres)

    def _actes_html(self, filtres):
        from datetime import datetime
        from .actes import actes_a_chercher, page_html
        titre, doc = page_html(actes_a_chercher(self._arbre, self._extra, filtres), filtres)
        out = self._dir / "impressions"
        out.mkdir(exist_ok=True)
        path = out / f"Actes a chercher {datetime.now().strftime('%Y-%m-%d %H%M%S')}.html"
        path.write_text(doc, encoding="utf-8")
        return path

    @safe
    def actes_pdf(self, filtres=None):
        from .impression import html_to_pdf
        html_path = self._actes_html(filtres)
        dest = self._save_path("Actes a chercher.pdf", "PDF", "pdf")
        if dest is None:
            return {"cancelled": True}
        html_to_pdf(html_path, dest)
        self._reveal(dest)
        return {"path": str(dest)}

    @safe
    def actes_imprimer(self, filtres=None):
        import webbrowser
        path = self._actes_html(filtres)
        webbrowser.open(path.as_uri())
        return {"path": str(path)}

    # -- site web ---------------------------------------------------------------
    @safe
    def export_site(self, options=None):
        from .siteweb import generer
        from .sosa import numeros
        o = options or {}
        titre = (o.get("titre") or "").strip() or "Notre arbre généalogique"
        nom = "".join(c for c in titre if c.isalnum() or c in " -_").strip() or "Arbre"
        win = getattr(self, "_window", None)
        if win is not None:
            import webview
            res = win.create_file_dialog(webview.FOLDER_DIALOG)
            if not res:
                return {"cancelled": True}
            parent = Path(res[0] if isinstance(res, (list, tuple)) else res)
        else:
            parent = self._dir / "exports"
            parent.mkdir(exist_ok=True)
        r = generer(self._arbre, self._photos, parent / f"{nom} - site", titre, bool(o.get("notes", True)),
                    bool(o.get("sources", True)), bool(o.get("masquer_vivants")), o.get("racine"),
                    numeros(self._arbre, self._sosa_racine()))
        self._reveal(Path(r["dossier"]) / "index.html")
        return r

    # -- anniversaires ----------------------------------------------------------
    @safe
    def anniversaires(self, jours=7):
        from .anniversaires import anniversaires
        return anniversaires(self._arbre, int(jours))

    # -- dossier synchronisé ----------------------------------------------------
    def _sync_auto(self):
        from .synchro import copier
        try:
            time.sleep(5)
            self._sync_etat = {"ok": True, **copier(self._arbre, self._dir, self._arbre.settings().get("dossier_sync"))}
        except Exception as e:  # noqa: BLE001
            self._sync_etat = {"ok": False, "erreur": str(e)}

    @safe
    def sync_etat(self):
        return {"dossier": self._arbre.settings().get("dossier_sync", ""), **self._sync_etat}

    @safe
    def sync_choisir(self):
        win = getattr(self, "_window", None)
        if win is None:
            raise ValueError("Choix de dossier indisponible ici")
        import webview
        res = win.create_file_dialog(webview.FOLDER_DIALOG)
        if not res:
            return {"cancelled": True}
        dossier = res[0] if isinstance(res, (list, tuple)) else res
        self._arbre.set_setting("dossier_sync", str(dossier))
        return self.sync_maintenant()["data"]

    @safe
    def sync_definir(self, dossier):
        self._arbre.set_setting("dossier_sync", (dossier or "").strip())
        return True

    @safe
    def sync_maintenant(self):
        from .synchro import copier
        self._sync_etat = {"ok": True, **copier(self._arbre, self._dir, self._arbre.settings().get("dossier_sync"))}
        return self._sync_etat

    @safe
    def frise(self, pid):
        from .frise import frise
        return frise(self._arbre, int(pid))

    @safe
    def frise_arbre(self):
        from .frise import frise_arbre
        from .sosa import numeros
        return frise_arbre(self._arbre, numeros(self._arbre, self._sosa_racine()))

    @safe
    def chercher_acte(self, pid, champ, conjoint=None):
        return chercher_acte(self._arbre, self._extra, int(pid), champ,
                             int(conjoint) if conjoint else None)

    @safe
    def get_person(self, pid):
        d = self._arbre.detail(int(pid))
        if not d:
            raise ValueError("Personne introuvable")
        d["fiche"]["photo_url"] = self._photos.data_url(d["fiche"].get("photo"))
        d["evenements_sources"] = evenements(self._arbre, int(pid))
        from .ages import reperes
        d["reperes"] = reperes(self._arbre, d)
        d["favori"] = int(pid) in self._favoris()
        from .sosa import chemin, generation, numeros
        rac = self._sosa_racine()
        ns = numeros(self._arbre, rac).get(int(pid))
        d["sosa"] = {"racine": rac, "numeros": ns or [], "chemin": chemin(ns[0]) if ns else "",
                     "generation": generation(ns[0]) if ns else None,
                     "racine_nom": " ".join(x for x in ((self._arbre.raw(rac) or {}).get("prenoms"), (self._arbre.raw(rac) or {}).get("nom")) if x) if rac else ""}
        for m in d["medias"]:
            m["thumb"] = self._photos.data_url(m["fichier"])
            m["principal"] = d["fiche"].get("photo") == m["fichier"]
            m["image"] = self._photos.is_image(m["fichier"])
        return d

    @safe
    @annulable
    def set_photo(self, pid, content_b64=None, ext=".jpg"):
        """Choisit une photo (fenêtre de fichier, ou contenu envoyé par la page)."""
        import base64
        pid = int(pid)
        if content_b64:
            name = self._photos.add_bytes(base64.b64decode(content_b64), ext)
        else:
            win = getattr(self, "_window", None)
            if win is None:
                raise RuntimeError("Choix de fichier indisponible dans ce mode")
            import webview
            res = win.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=False, file_types=(
                "Images (*.jpg;*.jpeg;*.png;*.gif;*.webp;*.bmp;*.tif;*.tiff)",))
            if not res:
                return {"cancelled": True}
            name = self._photos.add_file(res[0])
        self._arbre.set_photo(pid, name)
        return {"photo_url": self._photos.data_url(name)}

    # -- fiche complète ----------------------------------------------------
    @safe
    @annulable
    def save_union(self, pid, other_id, form):
        self._arbre.save_union(int(pid), int(other_id), form or {})
        return True

    @safe
    @annulable
    def save_event(self, pid, form):
        return {"id": self._arbre.save_event(int(pid), form or {})}

    @safe
    @annulable
    def delete_event(self, eid):
        self._arbre.delete_event(int(eid))
        return True

    @safe
    @annulable
    def save_citation(self, pid, form):
        return {"id": self._arbre.save_citation(int(pid), form or {})}

    @safe
    @annulable
    def delete_citation(self, cid):
        self._arbre.delete_citation(int(cid))
        return True

    @safe
    def media_list(self, pid):
        out = []
        p = self._arbre.raw(int(pid))
        for m in self._arbre.media(int(pid)):
            m["thumb"] = self._photos.data_url(m["fichier"])
            m["principal"] = bool(p and p.get("photo") == m["fichier"])
            m["image"] = self._photos.is_image(m["fichier"])
            out.append(m)
        return out

    @safe
    @annulable
    def add_media(self, pid, kind="document", content_b64=None, ext=".jpg", titre=""):
        """Ajoute une photo ou un document (image ou PDF) : fenêtre de fichier ou contenu envoyé."""
        import base64
        from pathlib import Path
        pid = int(pid)
        if content_b64:
            name = self._photos.add_bytes(base64.b64decode(content_b64), ext)
            fname = titre
        else:
            win = getattr(self, "_window", None)
            if win is None:
                raise RuntimeError("Choix de fichier indisponible dans ce mode")
            import webview
            res = win.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=False, file_types=(
                "Images et PDF (*.jpg;*.jpeg;*.png;*.gif;*.webp;*.bmp;*.tif;*.tiff;*.pdf)",))
            if not res:
                return {"cancelled": True}
            name = self._photos.add_file(res[0], allow_docs=True)
            fname = Path(res[0]).stem
        kind = "photo" if kind == "photo" and self._photos.is_image(name) else "document"
        mid = self._arbre.add_media(pid, name, kind, titre or fname or ("Photo" if kind == "photo" else "Document"))
        p = self._arbre.raw(pid)
        if kind == "photo" and not p.get("photo"):
            self._arbre.set_photo(pid, name)
        return {"id": mid}

    @safe
    @annulable
    def update_media(self, mid, titre, kind):
        self._arbre.update_media(int(mid), titre or "", "photo" if kind == "photo" else "document")
        return True

    @safe
    @annulable
    def delete_media(self, mid):
        self._arbre.delete_media(int(mid))
        return True

    @safe
    @annulable
    def set_main_photo(self, mid):
        m = self._arbre.media_item(int(mid))
        if not m or not self._photos.is_image(m["fichier"]):
            raise ValueError("Ce média n'est pas une image")
        self._arbre.set_photo(m["person_id"], m["fichier"])
        return True

    @safe
    def open_media(self, mid):
        """Image : renvoyée pour affichage ; PDF : ouvert avec le lecteur du système."""
        m = self._arbre.media_item(int(mid))
        if not m:
            raise ValueError("Document introuvable")
        if self._photos.is_image(m["fichier"]):
            return {"image": self._photos.full_data_url(m["fichier"]), "titre": m["titre"]}
        path = self._photos.path(m["fichier"])
        if getattr(self, "_window", None) is not None:
            self._reveal(path)
        else:
            import webbrowser
            webbrowser.open(path.as_uri())
        return {"opened": True}

    @safe
    @annulable
    def remove_photo(self, pid):
        self._arbre.set_photo(int(pid), None)
        return True

    @safe
    def photo_full(self, pid):
        p = self._arbre.raw(int(pid))
        return self._photos.full_data_url(p.get("photo")) if p else None

    @safe
    @annulable
    def save_person(self, form):
        return {"id": self._arbre.save_from_form(form)}

    @safe
    @annulable
    def delete_person(self, pid):
        self._arbre.delete(int(pid))
        return True

    @safe
    @annulable
    def unlink_insee(self, pid):
        self._arbre.unlink_insee(int(pid))
        return True

    @safe
    def search_communes(self, q):
        return self._communes.search(q)

    # -- relations -------------------------------------------------------
    def _attach(self, pid, rel, other):
        """Relie la personne `other` à `pid` selon la relation `rel`."""
        a = self._arbre
        p = a.raw(pid)
        if rel in ("pere", "mere"):
            a.set_parent(pid, other, rel)
        elif rel == "conjoint":
            a.add_union(pid, other)
        elif rel == "enfant":
            role = "mere" if p["sexe"] == "F" else "pere"
            a.set_parent(other, pid, role)
            autre_id = getattr(self, "_autre_parent", None)
            if autre_id is None:
                conj = a.spouses(pid)
                autre_id = conj[0]["id"] if len(conj) == 1 else 0
            if autre_id:
                o = a.raw(autre_id)
                if o:
                    a.set_parent(other, autre_id, "pere" if role == "mere" else "mere")
            self._autre_parent = None
        elif rel == "frere_soeur":
            self._share_parents(pid, other)
        else:
            raise ValueError(f"Relation inconnue : {rel}")

    def _share_parents(self, pid, other):
        a = self._arbre
        p = a.raw(pid)
        pere_id, mere_id = p["pere_id"], p["mere_id"]
        if not pere_id and not mere_id:
            # aucun parent connu : un père « à identifier » relie la fratrie
            pere_id = a.create({"nom": p["nom"], "sexe": "M"}, placeholder=1)
            a.set_parent(pid, pere_id, "pere")
        if pere_id:
            a.set_parent(other, pere_id, "pere")
        if mere_id:
            a.set_parent(other, mere_id, "mere")

    @safe
    @annulable
    def add_relative(self, pid, rel, form, autre_parent=None):
        self._autre_parent = None if autre_parent is None else int(autre_parent or 0)
        pid = int(pid)
        a = self._arbre
        p = a.raw(pid)
        form = dict(form or {})
        if rel == "pere":
            form.setdefault("sexe", "M")
        if rel == "mere":
            form.setdefault("sexe", "F")
        # un parent « à identifier » est complété au lieu d'en créer un second
        if rel in ("pere", "mere") and p[f"{rel}_id"]:
            existing = a.raw(p[f"{rel}_id"])
            if existing and existing["placeholder"]:
                form["id"] = existing["id"]
                return {"id": a.save_from_form(form)}
        form.pop("id", None)
        new_id = a.save_from_form(form)
        self._attach(pid, rel, new_id)
        return {"id": new_id}

    @safe
    @annulable
    def link_existing(self, pid, rel, other_id, autre_parent=None):
        self._autre_parent = None if autre_parent is None else int(autre_parent or 0)
        if int(pid) == int(other_id):
            raise ValueError("Choisis une autre personne")
        self._attach(int(pid), rel, int(other_id))
        return True

    @safe
    @annulable
    def unlink(self, pid, rel, other_id):
        a = self._arbre
        pid, other_id = int(pid), int(other_id)
        if rel in ("pere", "mere"):
            a.set_parent(pid, None, rel)
        elif rel == "conjoint":
            a.remove_union(pid, other_id)
        elif rel == "enfant":
            c = a.raw(other_id)
            if c["pere_id"] == pid:
                a.set_parent(other_id, None, "pere")
            if c["mere_id"] == pid:
                a.set_parent(other_id, None, "mere")
        elif rel == "frere_soeur":
            a.set_parent(other_id, None, "pere")
            a.set_parent(other_id, None, "mere")
        return True

    # -- propositions ----------------------------------------------------
    @safe
    def proposals(self, pid, kind, prenom=""):
        if kind not in KINDS:
            raise ValueError("Type de proposition inconnu")
        return self._prop.compute(int(pid), kind, prenom or "")

    @safe
    @annulable
    def decide(self, pid, kind, rkey, action, autre_parent_id=None):
        pid = int(pid)
        a = self._arbre
        if action in ("rejeter", "plus_tard"):
            a.decide(pid, kind, rkey, "rejete" if action == "rejeter" else "plus_tard")
            return {"id": pid}
        if action != "accepter":
            raise ValueError("Action inconnue")
        rec = self._insee.get(rkey)
        if not rec:
            raise ValueError("Enregistrement INSEE introuvable")
        data = record_to_person(rec)
        src = {k: "INSEE" for k in data if k != "insee_key" and data[k]}
        a.decide(pid, kind, rkey, "accepte")
        res = self._accepter(pid, kind, data, src, autre_parent_id)
        try:
            ajouter_citations_insee(a, res["id"], rec)
        except Exception:
            traceback.print_exc()
        return res

    def _accepter(self, pid, kind, data, src, autre_parent_id):
        a = self._arbre

        if kind == "identite":
            p = a.raw(pid)
            if p["nom"]:
                data.pop("nom")  # on garde l'orthographe saisie
                src.pop("nom", None)
            a.update(pid, data, sources=src)
            return {"id": pid}

        if kind == "pere":
            p = a.raw(pid)
            if p["pere_id"] and a.raw(p["pere_id"])["placeholder"]:
                a.update(p["pere_id"], data, sources=src)
                return {"id": p["pere_id"]}
            new_id = a.create(data, sources=src)
            a.set_parent(pid, new_id, "pere")
            return {"id": new_id}

        if kind == "mere":
            p = a.raw(pid)
            if p["mere_id"] and not a.raw(p["mere_id"])["insee_key"]:
                m = a.raw(p["mere_id"])
                if m["nom"]:
                    data.pop("nom")
                    src.pop("nom", None)
                a.update(p["mere_id"], data, sources=src)
                return {"id": p["mere_id"]}
            new_id = a.create(data, sources=src)
            a.set_parent(pid, new_id, "mere")
            return {"id": new_id}

        if kind == "fratrie":
            new_id = a.create(data, sources=src)
            self._share_parents(pid, new_id)
            return {"id": new_id}

        if kind == "enfants":
            p = a.raw(pid)
            new_id = a.create(data, sources=src)
            role = "mere" if p["sexe"] == "F" else "pere"
            a.set_parent(new_id, pid, role)
            if autre_parent_id:
                a.set_parent(new_id, int(autre_parent_id), "pere" if role == "mere" else "mere")
            return {"id": new_id}

        raise ValueError("Type de proposition inconnu")
