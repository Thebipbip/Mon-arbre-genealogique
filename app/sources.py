"""Sources complémentaires : données téléchargées une fois, recherches en ligne et liens.

- Données locales (DuckDB extra.duckdb) : fichier des noms INSEE (1891-2000),
  fichier des prénoms INSEE (depuis 1900), catalogue des fonds numérisés des archives
  départementales (data.gouv.fr).
- Recherches en ligne à la demande : Open Archives (Belgique, Pays-Bas), Gallica (BnF),
  Wikidata.
- Liens de recherche pour les sources sans API.
"""
import csv
import io
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

from .textutil import dep_of, norm, titre, tokens, year_of

UA = "ArbreGenealogique/2.0 (application personnelle de genealogie)"

NOMS_URL = "https://www.insee.fr/fr/statistiques/fichier/3536630/noms2008dep_txt.zip"
PRENOMS_URL = "https://www.insee.fr/fr/statistiques/fichier/8595130/prenoms-2025-dpt_csv.zip"
CATALOGUE_RID = "2ace432e-02af-4f10-aa1a-eadb3833ea25"
CATALOGUE_TABULAR = f"https://tabular-api.data.gouv.fr/api/resources/{CATALOGUE_RID}/data/"
CATALOGUE_CSV = f"https://www.data.gouv.fr/api/1/datasets/r/{CATALOGUE_RID}"


# ---------------------------------------------------------------- réseau
def http_get(url, timeout=30, accept=None):
    headers = {"User-Agent": UA}
    if accept:
        headers["Accept"] = accept
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def http_json(url, timeout=20):
    return json.loads(http_get(url, timeout, accept="application/json").decode("utf-8"))


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _first_text_in_zip(raw: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = [n for n in z.namelist() if n.lower().endswith((".txt", ".csv"))]
        if not names:
            raise ValueError("archive sans fichier texte")
        names.sort(key=lambda n: z.getinfo(n).file_size, reverse=True)
        return _decode(z.read(names[0]))


def _sniff_delim(sample: str) -> str:
    first = sample.splitlines()[0] if sample else ""
    counts = {d: first.count(d) for d in ("\t", ";", ",")}
    return max(counts, key=counts.get)


def _find(cols, *candidates):
    up = {c.upper().strip(): c for c in cols}
    for cand in candidates:
        if cand in up:
            return up[cand]
    for cand in candidates:
        for k, v in up.items():
            if cand in k:
                return v
    return None


# ---------------------------------------------------------------- données locales
class ExtraData:
    def __init__(self, data_dir: Path, fetch=http_get):
        self.dir = Path(data_dir)
        self.db_path = self.dir / "complements.duckdb"
        self._fetch = fetch
        self._lock = threading.Lock()
        self._con = None
        self._worker = None
        self.state = {"phase": "absent", "message": "", "progress": None}
        self._open()

    def _open(self):
        if not self.db_path.exists():
            return
        try:
            self._con = duckdb.connect(str(self.db_path), read_only=True)
            meta = dict(self._con.execute("SELECT k, v FROM meta").fetchall())
            self.state = {"phase": "ready", "message": "", "progress": None,
                          "imported": meta.get("imported", ""), "parts": meta.get("parts", "")}
        except Exception as e:
            self._con = None
            self.state = {"phase": "absent", "message": f"Données illisibles : {e}",
                          "progress": None}

    @property
    def ready(self):
        return self._con is not None

    def status(self):
        return dict(self.state)

    def start_install(self):
        if self._worker and self._worker.is_alive():
            return self.status()
        self._worker = threading.Thread(target=self._install, daemon=True)
        self._worker.start()
        return self.status()

    def _install(self):
        try:
            self._build()
        except Exception as e:
            self.state = {"phase": "error", "message": str(e), "progress": None}

    def _step(self, msg, p):
        self.state = {"phase": "build", "message": msg, "progress": p}

    def _build(self):
        tmp = self.db_path.with_suffix(".building")
        if tmp.exists():
            tmp.unlink()
        con = duckdb.connect(str(tmp))
        parts, errors = [], []
        try:
            con.execute("CREATE TABLE meta (k VARCHAR, v VARCHAR)")
            # 1. noms
            try:
                self._step("Fichier des noms INSEE : téléchargement…", 0.05)
                self._load_noms(con, _first_text_in_zip(self._fetch(NOMS_URL, 120)))
                parts.append("noms")
            except Exception as e:
                errors.append(f"noms : {e}")
            # 2. prénoms
            try:
                self._step("Fichier des prénoms INSEE : téléchargement…", 0.35)
                self._load_prenoms(con, _first_text_in_zip(self._fetch(PRENOMS_URL, 180)))
                parts.append("prenoms")
            except Exception as e:
                errors.append(f"prénoms : {e}")
            # 3. catalogue des archives
            try:
                self._step("Catalogue des archives départementales…", 0.8)
                self._load_catalogue(con, self._fetch_catalogue())
                parts.append("catalogue")
            except Exception as e:
                errors.append(f"catalogue : {e}")
            if not parts:
                raise RuntimeError("aucune donnée récupérée (" + " ; ".join(errors) + ")")
            con.execute("INSERT INTO meta VALUES ('imported', ?), ('parts', ?), ('errors', ?)",
                        [time.strftime("%d/%m/%Y"), ",".join(parts), " ; ".join(errors)])
            con.execute("CHECKPOINT")
        finally:
            con.close()
        with self._lock:
            if self._con is not None:
                self._con.close()
                self._con = None
        os.replace(tmp, self.db_path)
        with self._lock:
            self._open()
        if errors:
            self.state["message"] = "Partiel : " + " ; ".join(errors)

    # -- chargeurs (testables sans réseau) ---------------------------------
    @staticmethod
    def _load_noms(con, text):
        delim = _sniff_delim(text)
        rows = csv.reader(io.StringIO(text), delimiter=delim)
        header = next(rows)
        c_nom = _find(header, "NOM")
        c_dep = _find(header, "DEP")
        if c_nom is None:
            raise ValueError("colonne NOM introuvable")
        i_nom = header.index(c_nom)
        i_dep = header.index(c_dep) if c_dep else None
        decades = []
        for i, h in enumerate(header):
            m = re.search(r"(1[89]\d\d)\D+(1[89]\d\d|20\d\d)", h)
            if m:
                decades.append((i, int(m.group(1))))
        if not decades:
            raise ValueError("colonnes de décennies introuvables")
        out = []
        for r in rows:
            if len(r) <= max(i for i, _ in decades):
                continue
            nom = norm(r[i_nom])
            if not nom or nom.startswith("AUTRES NOMS"):
                continue
            dep = (r[i_dep].strip() if i_dep is not None else "FR") or "FR"
            if dep.isdigit() and len(dep) == 1:
                dep = "0" + dep
            for i, dec in decades:
                v = r[i].strip()
                if v and v not in ("0",):
                    try:
                        n = int(float(v.replace(",", ".")))
                    except ValueError:
                        continue
                    if n:
                        out.append((nom, dep, dec, n))
        con.execute("CREATE TABLE noms (nom_n VARCHAR, dep VARCHAR, decennie INTEGER, n INTEGER)")
        _bulk(con, "noms", out)
        con.execute("CREATE TABLE noms_total AS SELECT nom_n, sum(n) AS n FROM noms GROUP BY nom_n")

    @staticmethod
    def _load_prenoms(con, text):
        delim = _sniff_delim(text)
        rows = csv.reader(io.StringIO(text), delimiter=delim)
        header = next(rows)
        c_sexe = _find(header, "SEXE")
        c_pre = _find(header, "PRENOM", "PREUSUEL")
        c_an = _find(header, "PERIODE", "ANNAIS")
        c_dep = _find(header, "DPT", "DEP")
        c_n = _find(header, "VALEUR", "NOMBRE")
        if not all((c_pre, c_an, c_n)):
            raise ValueError("colonnes du fichier des prénoms introuvables")
        idx = {k: (header.index(v) if v else None) for k, v in
               dict(sexe=c_sexe, pre=c_pre, an=c_an, dep=c_dep, n=c_n).items()}
        out = []
        for r in rows:
            try:
                pre = r[idx["pre"]]
                an = r[idx["an"]]
                if not an.isdigit() or pre.startswith("_"):
                    continue
                n = int(float(r[idx["n"]].replace(",", ".")))
            except (IndexError, ValueError):
                continue
            sexe = {"1": "M", "2": "F"}.get(r[idx["sexe"]].strip(), "") if idx["sexe"] is not None else ""
            dep = r[idx["dep"]].strip() if idx["dep"] is not None else "FR"
            if dep.isdigit() and len(dep) == 1:
                dep = "0" + dep
            out.append((norm(pre), sexe, int(an), dep, n))
        con.execute("CREATE TABLE prenoms (prenom_n VARCHAR, sexe VARCHAR, annee INTEGER, "
                    "dep VARCHAR, n INTEGER)")
        _bulk(con, "prenoms", out)

    def _fetch_catalogue(self):
        rows = []
        try:
            url = CATALOGUE_TABULAR + "?page_size=50&page=1"
            for _ in range(200):
                data = json.loads(self._fetch(url, 30).decode("utf-8"))
                rows.extend(data.get("data") or [])
                nxt = (data.get("links") or {}).get("next")
                if not nxt:
                    break
                url = nxt
            if rows:
                return rows
        except Exception:
            rows = []
        text = _decode(self._fetch(CATALOGUE_CSV, 60))
        return list(csv.DictReader(io.StringIO(text), delimiter=_sniff_delim(text)))

    @staticmethod
    def _load_catalogue(con, rows):
        out = []
        for r in rows:
            r = {str(k).strip().lower(): ("" if v is None else str(v).strip()) for k, v in r.items()}
            ident = r.get("id_institution", "")
            m = re.match(r"FRAD0?(\w+)", ident.upper())
            dep = m.group(1) if m else ""
            if dep.isdigit():
                dep = dep[-2:] if len(dep) == 3 and dep.startswith("0") else dep
            url = r.get("url_site", "")
            if url and not url.startswith("http"):
                url = "https://" + url
            out.append((dep, r.get("lieu", ""), r.get("institution", ""), r.get("intitule", ""),
                        r.get("type_document", ""), r.get("theme", ""), r.get("periode", ""), url))
        con.execute("CREATE TABLE catalogue (dep VARCHAR, lieu VARCHAR, institution VARCHAR, "
                    "intitule VARCHAR, type_document VARCHAR, theme VARCHAR, periode VARCHAR, "
                    "url VARCHAR)")
        if out:
            con.executemany("INSERT INTO catalogue VALUES (?, ?, ?, ?, ?, ?, ?, ?)", out)

    # -- requêtes ------------------------------------------------------
    def _q(self, sql, params=()):
        if not self.ready:
            return []
        with self._lock:
            try:
                return self._con.cursor().execute(sql, list(params)).fetchall()
            except duckdb.CatalogException:
                return []  # partie non installée

    def nom_total(self, nom):
        """Naissances 1891-2000 portant ce nom (None si le fichier est absent, 0 si < 30)."""
        if not self.ready or "noms" not in self.state.get("parts", ""):
            return None
        r = self._q("SELECT n FROM noms_total WHERE nom_n = ?", [norm(nom)])
        return int(r[0][0]) if r else 0

    def nom_origine(self, nom, limit=6):
        nn = norm(nom)
        tot = self.nom_total(nom)
        if tot is None:
            return None
        if tot == 0:
            return {"nom": titre(nom), "total": 0, "deps": [], "periodes": []}
        deps = self._q("SELECT dep, sum(n) s FROM noms WHERE nom_n = ? AND dep <> 'XX' "
                       "GROUP BY dep ORDER BY s DESC LIMIT ?", [nn, limit])
        early = self._q("SELECT dep, sum(n) s FROM noms WHERE nom_n = ? AND dep <> 'XX' "
                        "AND decennie < 1921 GROUP BY dep ORDER BY s DESC LIMIT 3", [nn])
        periodes = self._q("SELECT decennie, sum(n) FROM noms WHERE nom_n = ? "
                           "GROUP BY decennie ORDER BY decennie", [nn])
        return {
            "nom": titre(nom), "total": tot,
            "deps": [{"dep": d, "n": int(s), "part": round(100 * s / tot, 1)} for d, s in deps],
            "berceau": [{"dep": d, "n": int(s)} for d, s in early],
            "periodes": [{"decennie": int(d), "n": int(s)} for d, s in periodes],
        }

    def prenom_freq(self, prenom, annee, sexe=""):
        """Naissances par an en France pour ce prénom autour d'une année (None si absent)."""
        if not self.ready or "prenoms" not in self.state.get("parts", "") or not annee:
            return None
        sql = ("SELECT coalesce(sum(n), 0) FROM prenoms WHERE prenom_n = ? "
               "AND annee BETWEEN ? AND ?")
        params = [norm(prenom), annee - 2, annee + 2]
        if sexe in ("M", "F"):
            sql += " AND sexe = ?"
            params.append(sexe)
        r = self._q(sql, params)
        return (int(r[0][0]) / 5) if r else 0

    def departements(self):
        rows = self._q("SELECT dep, any_value(lieu), any_value(institution), any_value(url), "
                       "count(*), string_agg(DISTINCT type_document, ' | ') FROM catalogue "
                       "GROUP BY dep ORDER BY dep")
        return [{"dep": a, "lieu": b, "institution": c, "url": d, "fonds": int(e),
                 "types": f or ""} for a, b, c, d, e, f in rows]

    def parts_info(self):
        out = {}
        for part, table in (("noms", "noms_total"), ("prenoms", "prenoms"), ("catalogue", "catalogue")):
            r = self._q(f"SELECT count(*) FROM {table}")
            out[part] = int(r[0][0]) if r else None
        return out

    def archives(self, dep):
        rows = self._q("SELECT intitule, type_document, periode, url, institution FROM catalogue "
                       "WHERE dep = ? ORDER BY type_document, intitule", [dep])
        ordre = ["civil", "paroiss", "recensement", "matricule", "notari", "cadastre"]

        def rang(t):
            t = (t or "").lower()
            return next((i for i, k in enumerate(ordre) if k in t), len(ordre))

        out = [{"intitule": a, "type": b, "periode": c.replace("|", ", "), "url": d,
                "institution": e} for a, b, c, d, e in rows]
        out.sort(key=lambda x: (rang(x["type"]), x["intitule"]))
        return out


def _bulk(con, table, rows):
    """Insertion rapide : écrit un fichier temporaire puis le charge avec DuckDB."""
    if not rows:
        return
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".tsv")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter="\t", quoting=csv.QUOTE_MINIMAL)
            w.writerows(rows)
        cols = [r[0] for r in con.execute(f"DESCRIBE {table}").fetchall()]
        types = [r[1] for r in con.execute(f"DESCRIBE {table}").fetchall()]
        spec = "{" + ", ".join(f"'{c}': '{t}'" for c, t in zip(cols, types)) + "}"
        con.execute(f"INSERT INTO {table} SELECT * FROM read_csv(?, delim='\t', header=false, "
                    f"quote='\"', columns={spec})", [path])
    finally:
        os.unlink(path)


# ---------------------------------------------------------------- recherches en ligne
def _person_terms(p):
    prenom = (tokens(p.get("prenoms")) or [""])[0]
    return titre(prenom), titre(p.get("nom") or ""), year_of(p.get("naiss_date")), \
        year_of(p.get("deces_date"))


def search_openarchives(p, get_json=http_json):
    prenom, nom, by, dy = _person_terms(p)
    if not nom:
        return {"items": [], "note": "Nom manquant."}
    q = f"{prenom} {nom}".strip()
    if by:
        q += f" {by - 2}-{by + 2}"
    url = ("https://api.openarchieven.nl/1.1/records/search.json?"
           + urllib.parse.urlencode({"name": q, "lang": "en", "number_show": 25}))
    data = get_json(url)
    resp = data.get("response") or {}
    items = []
    for d in resp.get("docs") or []:
        ev = d.get("eventdate") or {}
        date = "/".join(str(ev[k]) for k in ("day", "month", "year") if ev.get(k))
        items.append({
            "titre": d.get("personname") or "",
            "detail": " · ".join(x for x in (d.get("eventtype"), date, d.get("eventplace"),
                                              d.get("relationtype")) if x),
            "source": d.get("archive") or d.get("archive_org") or "",
            "url": d.get("url") or "",
        })
    return {"items": items, "total": resp.get("number_found", len(items)),
            "note": "" if items else "Aucun acte trouvé en Belgique ou aux Pays-Bas."}


def search_gallica(p, get=http_get):
    prenom, nom, by, dy = _person_terms(p)
    if not nom:
        return {"items": [], "note": "Nom manquant."}
    phrase = f"{prenom} {nom}".strip()
    query = f'(gallica adj "{phrase}")'
    lieu = (p.get("naiss_lieu") or p.get("deces_lieu") or "").split("(")[0].strip()
    if lieu:
        query += f' and (gallica all "{lieu}")'
    url = ("https://gallica.bnf.fr/SRU?" + urllib.parse.urlencode(
        {"operation": "searchRetrieve", "version": "1.2", "maximumRecords": 20,
         "startRecord": 1, "query": query, "collapsing": "false"}))
    root = ET.fromstring(get(url, 30))

    def local(tag):
        return tag.rsplit("}", 1)[-1]

    total = 0
    items = []
    for el in root.iter():
        if local(el.tag) == "numberOfRecords" and el.text:
            total = int(el.text)
        if local(el.tag) == "dc":
            fields = {}
            for c in el:
                fields.setdefault(local(c.tag), []).append((c.text or "").strip())
            ident = next((x for x in fields.get("identifier", []) if "gallica" in x), "")
            items.append({
                "titre": (fields.get("title") or [""])[0],
                "detail": " · ".join(x for x in ((fields.get("date") or [""])[0],
                                                  (fields.get("type") or [""])[0]) if x),
                "source": "Gallica",
                "url": ident,
            })
    web = "https://gallica.bnf.fr/services/engine/search/sru?" + urllib.parse.urlencode(
        {"operation": "searchRetrieve", "version": "1.2", "query": query})
    return {"items": items, "total": total, "web": web,
            "note": "" if items else "Aucun document trouvé dans Gallica."}


def search_wikidata(p, get_json=http_json):
    prenom, nom, by, dy = _person_terms(p)
    if not nom:
        return {"items": [], "note": "Nom manquant."}
    q = f"{prenom} {nom}".strip()
    found = get_json("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
        {"action": "wbsearchentities", "search": q, "language": "fr", "uselang": "fr",
         "type": "item", "limit": 20, "format": "json"}))
    ids = [x["id"] for x in found.get("search") or []][:20]
    if not ids:
        return {"items": [], "note": "Aucune personnalité trouvée dans Wikidata."}
    ents = get_json("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
        {"action": "wbgetentities", "ids": "|".join(ids), "props": "labels|descriptions|claims",
         "languages": "fr|en", "format": "json"})).get("entities") or {}

    def claim_year(e, prop):
        for c in (e.get("claims") or {}).get(prop, []):
            v = (((c.get("mainsnak") or {}).get("datavalue") or {}).get("value") or {})
            t = v.get("time") if isinstance(v, dict) else None
            if t:
                m = re.match(r"[+-](\d{4})", t)
                if m:
                    return int(m.group(1))
        return None

    def claim_ids(e, prop):
        out = []
        for c in (e.get("claims") or {}).get(prop, []):
            v = (((c.get("mainsnak") or {}).get("datavalue") or {}).get("value") or {})
            if isinstance(v, dict) and v.get("id"):
                out.append(v["id"])
        return out

    items = []
    for qid in ids:
        e = ents.get(qid) or {}
        if "Q5" not in claim_ids(e, "P31"):
            continue  # pas un être humain
        b, d = claim_year(e, "P569"), claim_year(e, "P570")
        if by and b and abs(b - by) > 3:
            continue
        label = ((e.get("labels") or {}).get("fr") or (e.get("labels") or {}).get("en") or {}).get("value", qid)
        desc = ((e.get("descriptions") or {}).get("fr") or (e.get("descriptions") or {}).get("en") or {}).get("value", "")
        parents = len(claim_ids(e, "P22")) + len(claim_ids(e, "P25"))
        detail = " · ".join(x for x in (f"{b or '?'} – {d or ''}".strip(" –") if (b or d) else "",
                                         desc, "parents connus" if parents else "") if x)
        items.append({"titre": label, "detail": detail, "source": "Wikidata",
                      "url": f"https://www.wikidata.org/wiki/{qid}"})
    return {"items": items,
            "note": "" if items else "Aucune personnalité correspondante dans Wikidata."}


# Catalogue de toutes les sources affichées sur la page « Sources »
CATALOGUE_SOURCES = [
    # id, nom, catégorie, contenu, période, accès, url, intérêt
    ("insee_deces", "Fichier des décès INSEE", "locale",
     "Décès depuis 1970 : nom, prénoms, sexe, dates et lieux (≈ 26 millions)", "1970 →",
     "Open data, licence ouverte", "https://www.data.gouv.fr/datasets/66d997ba09e4429d7f846249",
     "Identifications et propositions de parenté"),
    ("noms", "Fichier des noms INSEE", "locale",
     "Naissances par nom, décennie et département (noms donnés au moins 30 fois)", "1891-2000",
     "Open data", "https://www.insee.fr/fr/statistiques/3536630",
     "Origine du nom, rareté dans le score"),
    ("prenoms", "Fichier des prénoms INSEE", "locale",
     "Prénoms donnés par année et département", "1900 →", "Open data",
     "https://www.insee.fr/fr/statistiques/8595130", "Rareté des prénoms dans le score"),
    ("catalogue", "Catalogue des archives départementales", "locale",
     "Fonds numérisés en ligne par département (état civil, recensements, matricules…)", "—",
     "Open data (non officiel)", "https://www.data.gouv.fr/datasets/68ef546997d5b57ab7ab93f4",
     "Liens vers les archives à consulter"),
    ("openarchives", "Open Archives", "en_ligne",
     "Actes indexés d'archives belges et néerlandaises", "1582 →", "API gratuite, 4 requêtes/s",
     "https://www.openarchieven.nl/", "Familles frontalières Nord–Belgique"),
    ("gallica", "Gallica (BnF)", "en_ligne",
     "Presse, annuaires, Journal officiel en plein texte", "XVIIe-XXe s.", "API gratuite",
     "https://gallica.bnf.fr/", "Faire-part, avis, annuaires"),
    ("wikidata", "Wikidata", "en_ligne", "Personnalités avec leurs parents et enfants", "—",
     "API libre (CC0)", "https://www.wikidata.org/", "Ascendants connus de personnalités"),
    ("socface", "Recensements 1836-1936 (Socface, FranceArchives)", "lien",
     "Listes nominatives transcrites par IA, par ménage", "1836-1936", "Web gratuit",
     "https://francearchives.gouv.fr/basedenoms_recensement", "Relie les générations"),
    ("grand_memorial", "Grand Mémorial", "lien",
     "Registres matricules de 8,4 millions de soldats de 14-18", "Classes ≈ 1887-1921",
     "Web gratuit",
     "https://www.culture.gouv.fr/rechercher-une-publication-du-ministere-de-la-culture/bases-de-donnees/grand-memorial",
     "Hommes nés ≈ 1847-1902"),
    ("mdh", "Mémoire des hommes", "lien", "Morts pour la France et autres bases des conflits",
     "1914 →", "Web gratuit", "https://www.memoiredeshommes.sga.defense.gouv.fr/",
     "Décès avant 1970"),
    ("mgw", "MémorialGenWeb", "lien", "Noms relevés sur les monuments aux morts", "XXe s.",
     "Web gratuit", "https://www.memorialgenweb.org/", "Complète Mémoire des hommes"),
    ("leonore", "Léonore", "lien", "Dossiers de la Légion d'honneur (décédés avant 1977)",
     "1802-1977", "Web gratuit", "https://www.leonore.archives-nationales.culture.gouv.fr/",
     "Ciblé"),
    ("anom", "Archives nationales d'outre-mer", "lien",
     "État civil des colonies et d'Algérie, matricules", "1830 → ≈ 1920", "Web gratuit",
     "http://anom.archivesnationales.culture.gouv.fr/caomec2/", "Ancêtres outre-mer"),
    ("arch_be", "Archives de l'État en Belgique : Rechercher des personnes", "lien",
     "Base nominative de plus de 20 millions de noms, registres paroissiaux et d'état civil",
     "XVIe s. → 1912", "Web gratuit", "https://search.arch.be/fr/rechercher-des-personnes",
     "Familles du Nord et du Pas-de-Calais venues de Belgique"),
    ("releves_geneanet", "Relevés collaboratifs Geneanet (mariages 1792-1946)", "lien",
     "Relevés gratuits des tables de mariage par commune, avec les parents", "1792-1946",
     "Web gratuit", "https://www.geneanet.org/releves-collaboratifs/",
     "Un mariage donne les parents des deux époux"),
    ("fs_texte", "FamilySearch : recherche en texte intégral", "lien",
     "Documents non indexés lus par IA (actes, notaires…)", "—", "Compte gratuit",
     "https://www.familysearch.org/fr/search/full-text/", "Actes jamais indexés"),
    ("geneabank", "Geneabank", "lien", "Relevés des associations généalogiques participantes",
     "—", "Réservé aux adhérents d'une association", "https://www.geneabank.org/",
     "Relevés associatifs"),
    ("arolsen", "Arolsen Archives", "lien", "Victimes et survivants des persécutions nazies, déportés, travailleurs forcés",
     "1933-1950", "Web gratuit", "https://arolsen-archives.org/en/search-explore/search-online-archive",
     "Déportés, STO, déplacés"),
    ("familysearch", "FamilySearch", "lien", "Milliards d'actes indexés, dont la France", "—",
     "Compte gratuit", "https://www.familysearch.org/", "Recherche pré-remplie"),
    ("geneanet", "Geneanet", "lien", "Arbres et relevés collaboratifs", "—", "Gratuit / Premium",
     "https://www.geneanet.org/", "Recherche pré-remplie"),
    ("matchid", "matchID", "lien", "Recherche floue dans les décès INSEE", "1970 →", "Gratuit",
     "https://deces.matchid.io/", "Recoupement"),
    ("filae", "Filae", "lien", "Actes indexés (≈ 150 millions d'images)", "—", "Payant",
     "https://www.filae.com/", "Recherche manuelle"),
    ("retronews", "RetroNews", "lien", "Presse ancienne", "XVIIIe-XXe s.", "Payant",
     "https://www.retronews.fr/", "Recherche manuelle"),
]


def catalogue_sources():
    keys = ("id", "nom", "categorie", "contenu", "periode", "acces", "url", "interet")
    return [dict(zip(keys, s)) for s in CATALOGUE_SOURCES]


def test_online(key):
    """Requête minimale pour vérifier qu'un service répond."""
    import time as _t
    p = {"nom": "Martin", "prenoms": "Jean", "naiss_date": "1900"}
    t0 = _t.time()
    try:
        res = ONLINE[key][1](p)
        return {"ok": True, "ms": int(1000 * (_t.time() - t0)),
                "message": f"{len(res.get('items', []))} résultat(s) pour « Jean Martin »"}
    except Exception as e:
        return {"ok": False, "ms": int(1000 * (_t.time() - t0)),
                "message": f"Injoignable : {type(e).__name__}"}


ONLINE = {
    "openarchives": ("Open Archives (Belgique, Pays-Bas)", search_openarchives),
    "gallica": ("Gallica : presse et annuaires", search_gallica),
    "wikidata": ("Wikidata : personnalités", search_wikidata),
}


def search_online(p, which=None):
    which = which or list(ONLINE)
    out = {}

    def run(key):
        label, fn = ONLINE[key]
        try:
            res = fn(p)
        except Exception as e:
            res = {"items": [], "note": f"Service injoignable ({type(e).__name__})."}
        res["label"] = label
        return key, res

    with ThreadPoolExecutor(max_workers=len(which)) as ex:
        for key, res in ex.map(run, which):
            out[key] = res
    return out


# ---------------------------------------------------------------- liens
def links_for(p):
    """Sources sans API : lien de recherche et texte à copier, les plus pertinentes d'abord."""
    prenom, nom, by, dy = _person_terms(p)
    full = f"{prenom} {nom}".strip()
    homme = p.get("sexe") == "M"
    q = urllib.parse.quote
    L = []

    def add(source, url, why, pertinent, quoi):
        L.append({"source": source, "url": url, "pourquoi": why, "pertinent": pertinent,
                  "contenu": quoi, "copier": full})

    # recensements où la personne a pu être comptée (tous les 5 ans ; 1872 au lieu de 1871, pas de 1916)
    annees = [a for a in list(range(1836, 1867, 5)) + [1872] + list(range(1876, 1912, 5)) + [1921, 1926, 1931, 1936]
              if by and a >= by and (not dy or a <= dy)]
    lieu_r = (p.get("naiss_lieu") or p.get("deces_lieu") or "").split(" (")[0]
    if annees:
        detail = (f"À chercher : {', '.join(str(a) for a in annees[:8])}{'…' if len(annees) > 8 else ''}"
                  + (f" — commune de départ : {lieu_r}" if lieu_r else ""))
    else:
        detail = "Vivait en France entre 1836 et 1936" if (by and by <= 1936) else "Utile pour ses ascendants"
    add("Recensements 1836-1936 (Socface, FranceArchives)",
        "https://francearchives.gouv.fr/basedenoms_recensement", detail, bool(annees),
        "Ménages complets transcrits par IA : chef de famille, épouse, enfants avec âge et profession. "
        "Nom et prénom suffisent ; ajoute la commune pour affiner")
    add("Registres matricules (Grand Mémorial)",
        "https://www.culture.gouv.fr/rechercher-une-publication-du-ministere-de-la-culture/bases-de-donnees/grand-memorial",
        "Homme né entre 1847 et 1902" if homme and by and 1847 <= by <= 1902 else
        "Concerne les hommes nés vers 1847-1902",
        bool(homme and by and 1847 <= by <= 1902),
        "Fiche militaire : signalement, adresses, souvent noms des parents")
    add("Mémoire des hommes (morts pour la France)",
        "https://www.memoiredeshommes.sga.defense.gouv.fr/",
        "Âge de combattre en 1914-1918 ou 1939-1945" if homme and by and 1855 <= by <= 1927 else
        "Soldats et victimes des conflits depuis 1914",
        bool(homme and by and 1855 <= by <= 1927),
        "Fiches « Mort pour la France », date et lieu de décès")
    add("MémorialGenWeb (monuments aux morts)", "https://www.memorialgenweb.org/",
        "Complète Mémoire des hommes", bool(homme and by and 1855 <= by <= 1927),
        "Noms relevés sur les monuments, parfois avec biographie")
    add("Léonore (Légion d'honneur)",
        "https://www.leonore.archives-nationales.culture.gouv.fr/",
        "Décédé avant 1977" if dy and dy < 1977 else "Titulaires décédés avant 1977",
        bool(dy and dy < 1977), "Dossiers de décoration, souvent avec acte de naissance")
    add("Archives nationales d'outre-mer (ANOM)",
        "http://anom.archivesnationales.culture.gouv.fr/caomec2/",
        "Si la famille a vécu en Algérie ou dans les colonies", False,
        "État civil des colonies et d'Algérie")
    fs = {"q.givenName": prenom, "q.surname": nom}
    if by:
        fs.update({"q.birthLikeDate.from": by - 2, "q.birthLikeDate.to": by + 2})
    add("FamilySearch",
        "https://www.familysearch.org/search/record/results?" + urllib.parse.urlencode(fs),
        "Recherche pré-remplie (compte gratuit)", True, "Actes indexés du monde entier, dont la France")
    add("Geneanet",
        "https://www.geneanet.org/fonds/individus/?" + urllib.parse.urlencode(
            {"go": 1, "nom": nom, "prenom": prenom}),
        "Recherche pré-remplie", True, "Arbres et relevés de bénévoles")
    add("Relevés collaboratifs Geneanet (mariages)", "https://www.geneanet.org/releves-collaboratifs/",
        "Marié entre 1792 et 1946" if by and 1772 <= by <= 1930 else "Mariages 1792-1946",
        bool(by and 1772 <= by <= 1930), "Tables de mariage relevées par des bénévoles, avec les parents")
    # cimetières
    inhum = (p.get("inhum_lieu") or p.get("deces_lieu") or "").split(" (")[0]
    fg = {"firstname": prenom, "lastname": nom}
    if by:
        fg["birthyear"] = by
    if dy:
        fg["deathyear"] = dy
    add("Cimetières : tombes relevées (Geneanet, Sauvons nos tombes)", "https://www.geneanet.org/cimetieres/",
        (f"Inhumé(e) à {inhum} ?" if inhum else "Tombes photographiées et indexées") ,
        bool(dy or p.get("inhum_lieu")),
        "Photo de la tombe, noms et dates gravés, souvent toute la famille dans le même caveau")
    add("Find a Grave (tombes, recherche pré-remplie)",
        "https://www.findagrave.com/memorial/search?" + urllib.parse.urlencode(fg),
        "Base mondiale de tombes", bool(dy), "Photos de tombes, liens familiaux entre sépultures")
    add("Sépultures de guerre (Mémoire des hommes)",
        "https://www.memoiredeshommes.sga.defense.gouv.fr/",
        "Militaire mort pour la France et inhumé en nécropole nationale",
        bool(homme and by and 1855 <= by <= 1927), "Nécropole, carré, rang et tombe")
    add("Archives de l'État en Belgique", "https://search.arch.be/fr/rechercher-des-personnes",
        "Si la famille vient de Belgique (fréquent dans le Nord et le Pas-de-Calais)", False,
        "Plus de 20 millions de noms indexés")
    add("FamilySearch : texte intégral", "https://www.familysearch.org/fr/search/full-text/",
        "Documents non indexés lus par IA", bool(by and by < 1925), "Actes, registres notariés…")
    add("Geneabank", "https://www.geneabank.org/", "Réservé aux adhérents d'une association", False,
        "Relevés des associations généalogiques")
    add("Arolsen Archives", "https://arolsen-archives.org/en/search-explore/search-online-archive",
        "Déporté, travailleur forcé ou déplacé pendant la guerre",
        False, "Persécutions nazies, STO, personnes déplacées")
    add("Filae", "https://www.filae.com/", "Payant", False, "Actes indexés (abonnement)")
    add("RetroNews (presse ancienne)", "https://www.retronews.fr/", "Payant", False,
        "Presse ancienne en plein texte")
    add("matchID (décès depuis 1970)", f"https://deces.matchid.io/search?q={q(full)}",
        "Recoupe le fichier INSEE en ligne", bool(dy is None or dy >= 1970),
        "Recherche floue dans les décès INSEE")
    L.sort(key=lambda x: not x["pertinent"])
    return L
