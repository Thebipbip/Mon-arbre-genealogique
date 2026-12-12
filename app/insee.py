"""Base locale du fichier des personnes décédées (INSEE), interrogée avec DuckDB."""
import os
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

import duckdb

from .textutil import dep_of, insee_to_iso, iso_to_display, norm, titre

# Fichier agrégé publié par data.gouv.fr (lien stable de la ressource, puis lien direct)
PARQUET_URLS = [
    "https://www.data.gouv.fr/fr/datasets/r/d7aed239-8dc1-46dd-bc66-3d18097cb7ea",
    "https://data-pipeline-open.s3.sbg.io.cloud.ovh.net/deces/deces.parquet",
]

COLS = """d.rkey, d.nom, d.prenoms, d.sexe, d.date_naissance, d.cn, d.commune_naissance,
          d.pays_naissance, d.date_deces, d.cd, d.nom_n, d.prenom1_n, d.prenoms_n,
          d.an_n, d.an_d, d.dep_n, d.dep_d, c.nom AS commune_deces"""

BUILD_SQL = """
CREATE OR REPLACE MACRO norm(s) AS
  trim(regexp_replace(strip_accents(replace(replace(upper(coalesce(s, '')), 'Œ', 'OE'), 'Æ', 'AE')),
                      '[^A-Z]+', ' ', 'g'));
CREATE OR REPLACE MACRO dep(c) AS
  CASE WHEN c LIKE '97%' OR c LIKE '98%' THEN substr(c, 1, 3) ELSE substr(c, 1, 2) END;

CREATE TABLE deces AS
SELECT
  coalesce(date_deces, '') || '|' || coalesce(code_insee_deces, '') || '|' ||
    coalesce(numero_acte_deces, '') || '|' || norm(nom) AS rkey,
  nom, prenoms, sexe, date_naissance,
  code_insee_naissance AS cn, commune_naissance, pays_naissance,
  date_deces, code_insee_deces AS cd,
  norm(nom) AS nom_n,
  norm(split_part(prenoms, ',', 1)) AS prenom1_n,
  norm(prenoms) AS prenoms_n,
  TRY_CAST(substr(date_naissance, 1, 4) AS INTEGER) AS an_n,
  TRY_CAST(substr(date_deces, 1, 4) AS INTEGER) AS an_d,
  dep(code_insee_naissance) AS dep_n,
  dep(code_insee_deces) AS dep_d
FROM read_parquet('{src}')
WHERE NOT coalesce(opposition, false)
ORDER BY nom_n, an_n;

CREATE TABLE communes AS
SELECT cn AS code, mode(commune_naissance) AS nom, norm(mode(commune_naissance)) AS nom_n,
       count(*) AS n
FROM deces
WHERE commune_naissance IS NOT NULL AND commune_naissance <> '' AND cn NOT LIKE '99%'
GROUP BY cn;

CREATE TABLE meta (k VARCHAR, v VARCHAR);
"""


class InseeBase:
    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir)
        self.db_path = self.dir / "deces.duckdb"
        self.parquet_path = self.dir / "deces.parquet"
        self._lock = threading.Lock()
        self._con = None
        self._worker = None
        self.state = {"phase": "absent", "message": "", "progress": None}
        self._open()

    # -- état -----------------------------------------------------------
    def _open(self):
        if self.db_path.exists():
            try:
                self._con = duckdb.connect(str(self.db_path), read_only=True)
                rows = dict(self._con.execute("SELECT k, v FROM meta").fetchall())
                self.state = {"phase": "ready", "message": "", "progress": None,
                              "rows": int(rows.get("rows", 0)),
                              "imported": rows.get("imported", "")}
            except Exception as e:  # base corrompue / import interrompu
                self._con = None
                self.state = {"phase": "absent", "message": f"Base illisible : {e}",
                              "progress": None}

    @property
    def ready(self):
        return self._con is not None

    def status(self):
        return dict(self.state)

    # -- installation ---------------------------------------------------
    def start_install(self, local_parquet=None):
        if self._worker and self._worker.is_alive():
            return self.status()
        self._worker = threading.Thread(target=self._install, args=(local_parquet,),
                                        daemon=True)
        self._worker.start()
        return self.status()

    def _install(self, local_parquet=None):
        try:
            src = Path(local_parquet) if local_parquet else self.parquet_path
            if not local_parquet and not src.exists():
                self._download(src)
            self._build(src)
            if not local_parquet:
                try:
                    src.unlink()
                except OSError:
                    pass
        except Exception as e:
            self.state = {"phase": "error", "message": str(e), "progress": None}

    def _download(self, dest: Path):
        part = dest.with_suffix(".part")
        last_err = None
        for url in PARQUET_URLS:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "ArbreGenealogique/1.0"})
                with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
                    total = int(r.headers.get("Content-Length") or 0)
                    done = 0
                    t0 = time.time()
                    while True:
                        chunk = r.read(1 << 20)
                        if not chunk:
                            break
                        f.write(chunk)
                        done += len(chunk)
                        speed = done / max(time.time() - t0, 0.1) / 1e6
                        self.state = {
                            "phase": "download",
                            "progress": (done / total) if total else None,
                            "message": f"Téléchargement : {done / 1e6:.0f} / {total / 1e6:.0f} Mo "
                                       f"({speed:.1f} Mo/s)",
                        }
                if total and done < total:
                    raise IOError("téléchargement incomplet")
                os.replace(part, dest)
                return
            except Exception as e:
                last_err = e
        raise RuntimeError(f"Téléchargement impossible : {last_err}")

    def _build(self, src: Path):
        self.state = {"phase": "build", "progress": None,
                      "message": "Préparation de la base (quelques minutes)…"}
        with self._lock:
            if self._con is not None:
                self._con.close()
                self._con = None
        tmp = self.db_path.with_suffix(".building")
        for p in (tmp, Path(str(tmp) + ".wal")):
            if p.exists():
                p.unlink()
        con = duckdb.connect(str(tmp))
        try:
            tmpdir = self.dir / "tmp_duckdb"
            tmpdir.mkdir(exist_ok=True)
            con.execute(f"SET temp_directory='{str(tmpdir).replace(chr(39), chr(39) * 2)}'")
            done = threading.Event()

            def watch():
                while not done.wait(1.0):
                    try:
                        pct = con.query_progress()
                        if pct and pct > 0:
                            self.state["progress"] = min(pct / 100, 0.99)
                    except Exception:
                        pass

            threading.Thread(target=watch, daemon=True).start()
            con.execute(BUILD_SQL.replace("{src}", str(src).replace("'", "''")))
            done.set()
            n = con.execute("SELECT count(*) FROM deces").fetchone()[0]
            con.execute("INSERT INTO meta VALUES ('rows', ?), ('imported', ?)",
                        [str(n), datetime.now().strftime("%d/%m/%Y")])
            con.execute("CHECKPOINT")
        finally:
            con.close()
        os.replace(tmp, self.db_path)
        with self._lock:
            self._open()

    # -- requêtes -------------------------------------------------------
    def query(self, where, params, order=None, order_params=(), limit=3000):
        """`order` classe grossièrement en SQL avant la limite ; le score fin vient après."""
        if not self.ready:
            return []
        sql = (f"SELECT {COLS} FROM deces d LEFT JOIN communes c ON c.code = d.cd "
               f"WHERE {where} " + (f"ORDER BY {order} " if order else "") +
               f"LIMIT {int(limit)}")
        with self._lock:
            cur = self._con.cursor()
            res = cur.execute(sql, list(params) + list(order_params))
            names = [x[0] for x in res.description]
            rows = [dict(zip(names, r)) for r in res.fetchall()]
        return dedup(rows)

    def get(self, rkey):
        # le nom normalisé termine la clé : il exploite le tri de la table (lecture rapide)
        rows = self.query("d.nom_n = ? AND d.rkey = ?", [rkey.rsplit("|", 1)[-1], rkey], limit=1)
        return rows[0] if rows else None

    def search_communes(self, q, limit=15):
        if not self.ready or not q or len(norm(q)) < 2:
            return []
        nq = norm(q)
        with self._lock:
            rows = self._con.cursor().execute(
                "SELECT code, nom, n FROM communes WHERE nom_n LIKE ? "
                "ORDER BY (nom_n = ?) DESC, n DESC LIMIT ?",
                [nq + "%", nq, limit]).fetchall()
        return [{"code": c, "nom": titre(n), "dep": dep_of(c),
                 "label": f"{titre(n)} ({dep_of(c)})"} for c, n, _ in rows]

    def commune_codes(self, nom, dep=""):
        """Codes INSEE des communes de ce nom (dans le département si connu)."""
        if not self.ready or not nom:
            return []
        sql, params = "SELECT code FROM communes WHERE nom_n = ?", [norm(nom)]
        if dep:
            sql += " AND (code LIKE ? )"
            params.append(dep + "%")
        with self._lock:
            return [r[0] for r in self._con.cursor().execute(sql + " ORDER BY n DESC LIMIT 5",
                                                              params).fetchall()]

    def commune_name(self, code):
        if not self.ready or not code:
            return ""
        with self._lock:
            r = self._con.cursor().execute("SELECT nom FROM communes WHERE code = ?",
                                           [code]).fetchone()
        return titre(r[0]) if r else ""


def dedup(rows):
    """Le fichier agrégé contient des doublons (même personne, acte légèrement différent)."""
    seen, out = set(), []
    for r in rows:
        k = (r["nom_n"], r["prenoms_n"], r["date_naissance"], r["cn"], r["date_deces"])
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out


def lieu_naissance(r):
    if r["cn"] and r["cn"].startswith("99"):
        return titre(r.get("commune_naissance") or "") or titre(r.get("pays_naissance") or "")
    if r.get("commune_naissance"):
        return f"{titre(r['commune_naissance'])} ({r['dep_n']})"
    return r["cn"] or ""


def lieu_deces(r):
    if r["cd"] and r["cd"].startswith("99"):
        return "Étranger"
    if r.get("commune_deces"):
        return f"{titre(r['commune_deces'])} ({r['dep_d']})"
    return r["cd"] or ""


def record_to_display(r):
    naiss = insee_to_iso(r["date_naissance"])
    deces = insee_to_iso(r["date_deces"])
    age = None
    if r["an_n"] and r["an_d"]:
        age = r["an_d"] - r["an_n"]
    return {
        "rkey": r["rkey"],
        "nom": titre(r["nom"]),
        "prenoms": titre(r["prenoms"]),
        "sexe": r["sexe"],
        "naissance": iso_to_display(naiss),
        "lieu_naissance": lieu_naissance(r),
        "deces": iso_to_display(deces),
        "lieu_deces": lieu_deces(r),
        "age": age,
    }


def record_to_person(r):
    """Champs d'une fiche de l'arbre remplis à partir d'un enregistrement INSEE."""
    return {
        "nom": titre(r["nom"]),
        "prenoms": titre(r["prenoms"]),
        "sexe": r["sexe"] or "",
        "naiss_date": insee_to_iso(r["date_naissance"]),
        "naiss_lieu": lieu_naissance(r),
        "naiss_code": r["cn"] or "",
        "deces_date": insee_to_iso(r["date_deces"]),
        "deces_lieu": lieu_deces(r),
        "deces_code": r["cd"] or "",
        "insee_key": r["rkey"],
    }
