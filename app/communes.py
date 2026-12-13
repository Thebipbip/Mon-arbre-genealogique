"""Recherche de communes pour la saisie des lieux.

Source principale : l'API de géocodage de la Géoplateforme IGN (ex-API Adresse de la BAN),
https://data.geopf.fr/geocodage/search?type=municipality — orthographe officielle, code postal
et code INSEE. Libellé produit : « Montreuil-sur-Mer (62170) ».
Hors connexion, ou pour une commune disparue (fusionnée), on complète avec les communes
connues du fichier INSEE des décès : « Montreuil (62) ».
"""
import json
import threading
import time
import urllib.parse
import urllib.request
from collections import OrderedDict

from .textutil import norm
from .version import VERSION

URL = "https://data.geopf.fr/geocodage/search"


def _http(url, timeout=3):
    req = urllib.request.Request(url, headers={"User-Agent": f"ArbreGenealogique/{VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


class Communes:
    def __init__(self, insee, fetch=None):
        self.insee = insee
        self._fetch = fetch or _http
        self._cache = OrderedDict()
        self._hors_ligne_jusqu = 0.0
        self._lock = threading.Lock()

    def _api(self, q):
        key = norm(q)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
        if time.time() < self._hors_ligne_jusqu:
            return None
        url = URL + "?" + urllib.parse.urlencode(
            {"q": q, "type": "municipality", "autocomplete": 1, "limit": 10})
        try:
            data = self._fetch(url)
        except Exception:  # noqa: BLE001 — pas de réseau : on réessaiera dans une minute
            self._hors_ligne_jusqu = time.time() + 60
            return None
        out, vus = [], set()
        for f in data.get("features", []):
            p = f.get("properties", {})
            nom, cp, code = p.get("name") or p.get("city"), p.get("postcode", ""), p.get("citycode", "")
            if not nom or not code or code in vus:
                continue
            vus.add(code)
            ctx = (p.get("context") or "").split(",")
            out.append({"nom": nom, "code": code, "cp": cp, "dep": ctx[0].strip() if ctx else "",
                        "region": ctx[-1].strip() if len(ctx) > 2 else "",
                        "label": f"{nom} ({cp})" if cp else nom, "source": "api"})
        with self._lock:
            self._cache[key] = out
            if len(self._cache) > 300:
                self._cache.popitem(last=False)
        return out

    def search(self, q, limit=12):
        q = (q or "").strip()
        if len(norm(q)) < 2:
            return []
        api = self._api(q) if len(q) >= 3 else None
        res = list(api or [])
        codes = {r["code"] for r in res}
        try:
            local = self.insee.search_communes(q, limit) if self.insee else []
        except Exception:  # noqa: BLE001
            local = []
        for c in local:
            if c["code"] in codes:
                continue
            c = dict(c)
            c["source"] = "insee"
            if api:  # absente de l'API : commune fusionnée ou disparue
                c["detail"] = "ancienne commune"
            res.append(c)
        return res[:limit]
