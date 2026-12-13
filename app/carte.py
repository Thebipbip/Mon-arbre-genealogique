"""Carte des lieux : géocodage des communes (API officielle geo.api.gouv.fr) et points à afficher.

Usage :
    c = Carte(arbre, data_dir)
    c.geocoder(lot=40)          -> {"faits", "total", "hors_ligne"}  (à appeler jusqu'à faits == total)
    c.points("tout", 1800, 1950) -> {"points": [...], "non_localises": {...}, "a_geocoder": n}
    c.trajectoire(pid)          -> [{type, annee, lieu, lat, lon}, …] dans l'ordre chronologique

Cache permanent : data_dir/geo_cache.sqlite (table geo). Les échecs définitifs (commune introuvable)
sont aussi mémorisés et ne sont retentés qu'après 30 jours. Les erreurs réseau (hors ligne) ne sont
pas mémorisées : geocoder() s'arrête et renvoie hors_ligne=True.
Les lieux étrangers (« Bruxelles (Belgique) », « Gand, Belgique »…) sont ignorés sans appel réseau.
"""
import json
import re
import sqlite3
import threading
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from .textutil import norm, year_of

API = "https://geo.api.gouv.fr"
UA = "ArbreGenealogique"
TIMEOUT = 8
REESSAI_JOURS = 30
TYPES = ("naissance", "bapteme", "mariage", "deces", "inhumation", "domicile", "profession")
_ORDRE = {"naissance": 0, "bapteme": 1, "profession": 5, "domicile": 5, "mariage": 5,
          "deces": 8, "inhumation": 9}
_DEP = re.compile(r"^(\d{2}|2[AB]|97\d|98\d)$", re.I)
_PAYS = {"BELGIQUE", "SUISSE", "ALLEMAGNE", "ITALIE", "ESPAGNE", "LUXEMBOURG", "PAYS BAS",
         "HOLLANDE", "ANGLETERRE", "ROYAUME UNI", "ALGERIE", "MAROC", "TUNISIE", "POLOGNE",
         "PORTUGAL", "CANADA", "ETATS UNIS", "USA", "BELGIUM", "GERMANY", "ITALY", "SPAIN"}


class HorsLigne(Exception):
    """Erreur réseau : le résultat ne doit pas être mis en cache."""


def _http_json(url):
    """GET JSON ; None si 404 ; HorsLigne pour toute erreur réseau."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (400, 404):
            return None
        raise HorsLigne(str(e))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise HorsLigne(str(e))


def analyse_lieu(lieu, code=""):
    """→ (clé de cache, nom, département, code) ; clé None si lieu non géocodable (vide, étranger)."""
    lieu = (lieu or "").strip()
    code = (code or "").strip().upper()
    if re.fullmatch(r"(\d{5}|2[AB]\d{3})", code):
        nom, dep = _nom_dep(lieu)
        return f"c:{code}", nom, dep, code
    if not lieu:
        return None, "", "", ""
    nom, dep = _nom_dep(lieu)
    if dep is None or not nom:
        return None, nom, "", ""
    return f"n:{norm(nom)}|{dep}", nom, dep, ""


def _nom_dep(lieu):
    """« Montreuil (62) » → ('Montreuil', '62') ; étranger → (nom, None) ; sans dép. → (nom, '')."""
    m = re.match(r"^(.*?)\s*\(([^)]*)\)\s*$", lieu)
    if m:
        nom, inside = m.group(1).strip(), m.group(2).strip()
        if _DEP.match(inside):
            return nom, inside.upper()
        if re.fullmatch(r"\d{5}", inside):  # code postal
            return nom, inside[:3] if inside.startswith("97") else ("" if inside.startswith("20") else inside[:2])
        return nom, None if norm(inside) not in ("FRANCE", "") else ""
    parts = [x.strip() for x in lieu.split(",") if x.strip()]
    if len(parts) > 1:
        last = norm(parts[-1])
        if last in _PAYS:
            return parts[0], None
        if _DEP.match(parts[-1]):
            return parts[0], parts[-1].upper()
        return parts[0], ""
    return lieu, ""


class GeoCache:
    def __init__(self, data_dir):
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(Path(data_dir) / "geo_cache.sqlite"), check_same_thread=False)
        self._db.execute("CREATE TABLE IF NOT EXISTS geo (cle TEXT PRIMARY KEY, lat REAL, lon REAL, "
                         "ok INTEGER, date TEXT, nom TEXT DEFAULT '')")
        self._db.commit()

    def get_all(self):
        with self._lock:
            return {r[0]: (r[1], r[2], r[3], r[4]) for r in
                    self._db.execute("SELECT cle, lat, lon, ok, date FROM geo")}

    def put(self, cle, lat, lon, ok, nom=""):
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO geo VALUES (?, ?, ?, ?, ?, ?)",
                             (cle, lat, lon, 1 if ok else 0, datetime.now().strftime("%Y-%m-%d"), nom))
            self._db.commit()


def geocode(nom, dep, code, fetch=_http_json):
    """(lat, lon, nom officiel) ou None si introuvable. Lève HorsLigne en cas de souci réseau."""
    def centre(obj):
        c = (obj or {}).get("centre") or {}
        co = c.get("coordinates")
        if co and len(co) == 2:
            return co[1], co[0], obj.get("nom", "")
        return None
    if code:
        r = centre(fetch(f"{API}/communes/{code}?fields=nom,centre,codeDepartement"))
        if r:
            return r
        lst = fetch(f"{API}/communes?code={code}&type=commune-actuelle,arrondissement-municipal"
                    f"&fields=nom,centre")
        if lst:
            r = centre(lst[0])
            if r:
                return r
        if not dep:
            dep = code[:3] if code.startswith("97") else code[:2]
    if nom:
        q = {"nom": nom, "fields": "nom,centre", "boost": "population", "limit": "1"}
        if dep:
            q["codeDepartement"] = dep
        lst = fetch(f"{API}/communes?{urllib.parse.urlencode(q)}")
        if lst:
            return centre(lst[0])
    return None


class Carte:
    """Points géolocalisés de l'arbre, avec filtres (ascendance, descendance, personne, période)."""

    def __init__(self, arbre, data_dir, fetch=None):
        self.arbre = arbre
        self.cache = GeoCache(data_dir)
        self._fetch = fetch or _http_json

    # -- évènements bruts ------------------------------------------------
    def _personnes(self):
        return {p["id"]: p for p in self.arbre._q("SELECT * FROM persons")}

    def _evenements(self, persons):
        """Tous les évènements ayant un lieu : dicts sans coordonnées."""
        out = []

        def nom_de(p):
            return f"{p.get('prenoms') or ''} {(p.get('nom') or '').upper()}".strip() or "?"

        for p in persons.values():
            for t, pre in (("naissance", "naiss"), ("bapteme", "bapt"), ("deces", "deces"),
                           ("inhumation", "inhum")):
                lieu, code = p.get(f"{pre}_lieu") or "", p.get(f"{pre}_code") or ""
                if lieu or code:
                    out.append({"person_id": p["id"], "nom": nom_de(p), "type": t,
                                "annee": year_of(p.get(f"{pre}_date") or ""), "lieu": lieu, "code": code})
        for u in self.arbre._q("SELECT * FROM unions"):
            lieu, code = u.get("mariage_lieu") or "", u.get("mariage_code") or ""
            if not (lieu or code):
                continue
            for a, b in ((u["p1"], u["p2"]), (u["p2"], u["p1"])):
                if a in persons:
                    out.append({"person_id": a, "nom": nom_de(persons[a]), "type": "mariage",
                                "annee": year_of(u.get("mariage_date") or ""), "lieu": lieu, "code": code,
                                "conjoint": nom_de(persons[b]) if b in persons else ""})
        for e in self.arbre._q("SELECT * FROM events"):
            if e["type"] not in ("domicile", "profession") or e["person_id"] not in persons:
                continue
            if not (e["lieu"] or e["lieu_code"]):
                continue
            out.append({"person_id": e["person_id"], "nom": nom_de(persons[e["person_id"]]),
                        "type": e["type"], "annee": year_of(e["date_debut"] or e["date_fin"] or ""),
                        "lieu": e["lieu"], "code": e["lieu_code"], "valeur": e["valeur"] or ""})
        return out

    # -- filtres ----------------------------------------------------------
    @staticmethod
    def _ensemble(filtre, persons):
        filtre = (filtre or "tout").strip()
        if filtre == "tout":
            return None
        kind, _, pid = filtre.partition(":")
        pid = int(pid)
        if kind == "personne":
            return {pid}
        seen, todo = set(), [pid]
        if kind == "ascendance":
            while todo:
                x = todo.pop()
                if x in seen or x not in persons:
                    continue
                seen.add(x)
                todo += [persons[x]["pere_id"], persons[x]["mere_id"]]
            return seen
        if kind == "descendance":
            enfants = {}
            for p in persons.values():
                for par in (p["pere_id"], p["mere_id"]):
                    if par:
                        enfants.setdefault(par, []).append(p["id"])
            while todo:
                x = todo.pop()
                if x in seen:
                    continue
                seen.add(x)
                todo += enfants.get(x, [])
            return seen
        raise ValueError(f"Filtre inconnu : {filtre}")

    # -- géocodage --------------------------------------------------------
    def _a_faire(self, evts, cache):
        """Lieux distincts géocodables : {clé: (nom, dep, code)} et ceux encore à géocoder."""
        lieux = {}
        for e in evts:
            cle, nom, dep, code = analyse_lieu(e["lieu"], e["code"])
            if cle:
                lieux.setdefault(cle, (nom, dep, code))
        limite = (datetime.now() - timedelta(days=REESSAI_JOURS)).strftime("%Y-%m-%d")
        reste = {k: v for k, v in lieux.items()
                 if k not in cache or (not cache[k][2] and (cache[k][3] or "") < limite)}
        return lieux, reste

    def geocoder(self, lot=40):
        """Géocode un lot de communes pas encore en cache (4 requêtes en parallèle)."""
        evts = self._evenements(self._personnes())
        lieux, reste = self._a_faire(evts, self.cache.get_all())
        todo = list(reste.items())[: max(1, int(lot))]
        hors_ligne = False

        def un(item):
            cle, (nom, dep, code) = item
            r = geocode(nom, dep, code, self._fetch)
            if r:
                self.cache.put(cle, r[0], r[1], True, r[2])
            else:
                self.cache.put(cle, None, None, False)

        with ThreadPoolExecutor(4) as ex:
            for f in [ex.submit(un, it) for it in todo]:
                try:
                    f.result()
                except HorsLigne:
                    hors_ligne = True
        _, reste = self._a_faire(evts, self.cache.get_all())
        return {"faits": len(lieux) - len(reste), "total": len(lieux), "hors_ligne": hors_ligne}

    # -- points -----------------------------------------------------------
    def points(self, filtre="tout", annee_min=None, annee_max=None):
        persons = self._personnes()
        ens = self._ensemble(filtre, persons)
        cache = self.cache.get_all()
        evts = self._evenements(persons)
        _, reste = self._a_faire(evts, cache)
        amin = int(annee_min) if annee_min not in (None, "") else None
        amax = int(annee_max) if annee_max not in (None, "") else None
        pts, nl = [], {}
        for e in evts:
            if ens is not None and e["person_id"] not in ens:
                continue
            if amin is not None or amax is not None:
                if e["annee"] is None:
                    continue
                if (amin is not None and e["annee"] < amin) or (amax is not None and e["annee"] > amax):
                    continue
            cle = analyse_lieu(e["lieu"], e["code"])[0]
            c = cache.get(cle) if cle else None
            if c and c[2]:
                d = {k: v for k, v in e.items() if k != "code"}
                d.update(lat=c[0], lon=c[1])
                pts.append(d)
            else:
                lib = e["lieu"] or e["code"]
                nl[lib] = nl.get(lib, 0) + 1
        annees = [e["annee"] for e in evts if e["annee"]]
        return {"points": pts,
                "non_localises": {"n": sum(nl.values()),
                                  "lieux": [{"lieu": k, "n": v} for k, v in sorted(nl.items())]},
                "a_geocoder": len(reste),
                "annees": [min(annees), max(annees)] if annees else None}

    def trajectoire(self, pid):
        """Lieux successifs d'une personne (évènements localisés), du plus ancien au plus récent.
        Sans année, la naissance/le baptême vont au début et le décès/l'inhumation à la fin ;
        les autres évènements non datés sont écartés."""
        pts = self.points(f"personne:{int(pid)}")["points"]
        def cle(e):
            if e["annee"] is not None:
                return (1, e["annee"], _ORDRE[e["type"]])
            o = _ORDRE[e["type"]]
            return (0 if o < 5 else 2, 0, o)
        out = [e for e in pts if e["annee"] is not None or _ORDRE[e["type"]] != 5]
        out.sort(key=cle)
        return [{"type": e["type"], "annee": e["annee"], "lieu": e["lieu"], "lat": e["lat"], "lon": e["lon"]}
                for e in out]
