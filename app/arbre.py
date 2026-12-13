"""Stockage local de l'arbre (SQLite)."""
import json
import sqlite3
import threading
from pathlib import Path

from .textutil import iso_to_display, norm, parse_user_date, year_of

SCHEMA = """
CREATE TABLE IF NOT EXISTS persons (
  id INTEGER PRIMARY KEY,
  nom TEXT DEFAULT '', prenoms TEXT DEFAULT '', sexe TEXT DEFAULT '',
  naiss_date TEXT DEFAULT '', naiss_lieu TEXT DEFAULT '', naiss_code TEXT DEFAULT '',
  deces_date TEXT DEFAULT '', deces_lieu TEXT DEFAULT '', deces_code TEXT DEFAULT '',
  notes TEXT DEFAULT '', insee_key TEXT, placeholder INTEGER DEFAULT 0,
  pere_id INTEGER REFERENCES persons(id) ON DELETE SET NULL,
  mere_id INTEGER REFERENCES persons(id) ON DELETE SET NULL,
  sources TEXT DEFAULT '{}',
  created TEXT DEFAULT CURRENT_TIMESTAMP, updated TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS unions (
  p1 INTEGER REFERENCES persons(id) ON DELETE CASCADE,
  p2 INTEGER REFERENCES persons(id) ON DELETE CASCADE,
  PRIMARY KEY (p1, p2)
);
CREATE TABLE IF NOT EXISTS decisions (
  person_id INTEGER REFERENCES persons(id) ON DELETE CASCADE,
  kind TEXT, rkey TEXT, status TEXT,
  PRIMARY KEY (person_id, kind, rkey)
);
CREATE TABLE IF NOT EXISTS settings (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY,
  person_id INTEGER REFERENCES persons(id) ON DELETE CASCADE,
  type TEXT, valeur TEXT DEFAULT '', date_debut TEXT DEFAULT '', date_fin TEXT DEFAULT '',
  lieu TEXT DEFAULT '', lieu_code TEXT DEFAULT '', notes TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS citations (
  id INTEGER PRIMARY KEY,
  person_id INTEGER REFERENCES persons(id) ON DELETE CASCADE,
  champ TEXT DEFAULT 'general', titre TEXT DEFAULT '', cote TEXT DEFAULT '', url TEXT DEFAULT '',
  notes TEXT DEFAULT '', media_id INTEGER
);
CREATE TABLE IF NOT EXISTS temoins (
  id INTEGER PRIMARY KEY,
  person_id INTEGER REFERENCES persons(id) ON DELETE CASCADE,
  champ TEXT DEFAULT 'bapteme', role TEXT DEFAULT 'temoin', conjoint_id INTEGER,
  autre_id INTEGER REFERENCES persons(id) ON DELETE SET NULL,
  nom TEXT DEFAULT '', prenoms TEXT DEFAULT '', age TEXT DEFAULT '', profession TEXT DEFAULT '',
  domicile TEXT DEFAULT '', lien TEXT DEFAULT '', notes TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_tem ON temoins(person_id);
CREATE INDEX IF NOT EXISTS idx_tem_autre ON temoins(autre_id);
CREATE TABLE IF NOT EXISTS taches (
  id INTEGER PRIMARY KEY,
  person_id INTEGER REFERENCES persons(id) ON DELETE CASCADE,
  titre TEXT DEFAULT '', champ TEXT DEFAULT '', statut TEXT DEFAULT 'a_faire',
  priorite INTEGER DEFAULT 0, notes TEXT DEFAULT '', cree TEXT DEFAULT '', maj TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_taches ON taches(person_id);
CREATE TABLE IF NOT EXISTS media (
  id INTEGER PRIMARY KEY,
  person_id INTEGER REFERENCES persons(id) ON DELETE CASCADE,
  fichier TEXT, type TEXT DEFAULT 'photo', titre TEXT DEFAULT '', date TEXT DEFAULT '',
  notes TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_ev ON events(person_id);
CREATE INDEX IF NOT EXISTS idx_cit ON citations(person_id);
CREATE INDEX IF NOT EXISTS idx_media ON media(person_id);
CREATE INDEX IF NOT EXISTS idx_pere ON persons(pere_id);
CREATE INDEX IF NOT EXISTS idx_mere ON persons(mere_id);
CREATE INDEX IF NOT EXISTS idx_insee ON persons(insee_key);
"""

FIELDS = ["nom", "prenoms", "sexe", "naiss_date", "naiss_lieu", "naiss_code",
          "deces_date", "deces_lieu", "deces_code", "notes",
          "nom_usage", "surnom", "autres_prenoms",
          "bapt_date", "bapt_lieu", "bapt_code", "inhum_date", "inhum_lieu", "inhum_code"]
DATE_FIELDS = ("naiss_date", "deces_date", "bapt_date", "inhum_date")
UNION_FIELDS = ["mariage_date", "mariage_lieu", "mariage_code", "divorce_date", "divorce_lieu",
                "divorce_code", "notes"]
ROLES_TEMOIN = {"parrain": "Parrain", "marraine": "Marraine", "temoin": "Témoin",
                "declarant": "Déclarant", "officiant": "Officiant (prêtre, officier d'état civil)"}
STATUTS_TACHE = {"a_faire": "À faire", "demande": "Demandé / en attente", "trouve": "Trouvé",
                 "abandon": "Abandonné"}
EVENT_TYPES = {"profession": "Profession", "domicile": "Domicile"}
CHAMPS_SOURCE = {"general": "Général", "naissance": "Naissance", "bapteme": "Baptême",
                 "mariage": "Mariage", "divorce": "Divorce", "deces": "Décès",
                 "inhumation": "Inhumation", "profession": "Profession", "domicile": "Domicile",
                 "identite": "Nom et prénoms"}

DEFAULT_SETTINGS = {"nom_flou": "1", "max_props": "25", "en_ligne": "1"}


class Arbre:
    def __init__(self, path: Path):
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(SCHEMA)
        cols = {r[1] for r in self._db.execute("PRAGMA table_info(persons)").fetchall()}
        if "photo" not in cols:  # migration V2.4
            self._db.execute("ALTER TABLE persons ADD COLUMN photo TEXT")
        for c in FIELDS:  # migration V3 : champs de la fiche complète
            if c not in cols:
                self._db.execute(f"ALTER TABLE persons ADD COLUMN {c} TEXT DEFAULT ''")
        ucols = {r[1] for r in self._db.execute("PRAGMA table_info(unions)").fetchall()}
        for c in UNION_FIELDS:
            if c not in ucols:
                self._db.execute(f"ALTER TABLE unions ADD COLUMN {c} TEXT DEFAULT ''")
        # les photos d'avant la V3 deviennent des médias
        self._db.execute("INSERT INTO media (person_id, fichier, type, titre) "
                         "SELECT id, photo, 'photo', 'Photo' FROM persons p WHERE photo IS NOT NULL "
                         "AND NOT EXISTS (SELECT 1 FROM media m WHERE m.person_id = p.id "
                         "AND m.fichier = p.photo)")
        self._db.commit()

    # -- utilitaires -----------------------------------------------------
    def _q(self, sql, params=()):
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, params).fetchall()]

    def _x(self, sql, params=()):
        with self._lock:
            cur = self._db.execute(sql, params)
            self._db.commit()
            return cur

    def raw(self, pid):
        r = self._q("SELECT * FROM persons WHERE id = ?", (pid,))
        return r[0] if r else None

    # -- réglages --------------------------------------------------------
    def settings(self):
        s = dict(DEFAULT_SETTINGS)
        s.update({r["k"]: r["v"] for r in self._q("SELECT k, v FROM settings")})
        return s

    def set_setting(self, k, v):
        self._x("INSERT OR REPLACE INTO settings VALUES (?, ?)", (k, str(v)))

    # -- personnes -------------------------------------------------------
    def create(self, data, sources=None, placeholder=0):
        vals = {f: (data.get(f) or "") for f in FIELDS}  # noqa: C416
        cur = self._x(
            f"INSERT INTO persons ({', '.join(FIELDS)}, insee_key, placeholder, sources) "
            f"VALUES ({', '.join('?' * len(FIELDS))}, ?, ?, ?)",
            [vals[f] for f in FIELDS] + [data.get("insee_key"), placeholder,
                                         json.dumps(sources or {})])
        return cur.lastrowid

    def update(self, pid, data, sources=None, keep_placeholder=False):
        p = self.raw(pid)
        if not p:
            raise ValueError("Personne introuvable")
        sets = {f: data[f] for f in FIELDS if f in data}
        if "insee_key" in data:
            sets["insee_key"] = data["insee_key"]
        src = json.loads(p["sources"] or "{}")
        if sources is not None:
            src.update(sources)
        sets["sources"] = json.dumps(src)
        if not keep_placeholder:
            sets["placeholder"] = 0
        assign = ", ".join(f"{k} = ?" for k in sets)
        self._x(f"UPDATE persons SET {assign}, updated = CURRENT_TIMESTAMP WHERE id = ?",
                list(sets.values()) + [pid])

    def save_from_form(self, form):
        """Enregistre la fiche saisie à la main (dates au format utilisateur)."""
        data = {f: (form.get(f) or "").strip() for f in FIELDS if f in form}
        for f in DATE_FIELDS:
            if f in data:
                data[f] = parse_user_date(data[f])
        if "sexe" in data and data["sexe"] not in ("M", "F", ""):
            data["sexe"] = ""
        src = {f: "saisie" for f in data if f != "notes" and data[f]}
        pid = form.get("id")
        if pid:
            old = self.raw(pid)
            # un champ modifié à la main n'est plus « INSEE »
            src = {f: "saisie" for f in data
                   if f != "notes" and data[f] and data[f] != (old.get(f) or "")}
            self.update(pid, data, sources=src)
            return int(pid)
        return self.create(data, sources=src)

    def clear(self):
        with self._lock:
            self._db.execute("DELETE FROM decisions")
            self._db.execute("DELETE FROM unions")
            self._db.execute("UPDATE persons SET pere_id = NULL, mere_id = NULL")
            self._db.execute("DELETE FROM persons")
            self._db.commit()

    def backup(self, dest):
        with self._lock:
            bk = sqlite3.connect(str(dest))
            self._db.backup(bk)
            bk.close()

    def delete(self, pid):
        self._x("DELETE FROM persons WHERE id = ?", (pid,))

    def set_parent(self, child_id, parent_id, role):
        col = "pere_id" if role == "pere" else "mere_id"
        if parent_id is not None and int(parent_id) == int(child_id):
            raise ValueError("Une personne ne peut pas être son propre parent")
        self._x(f"UPDATE persons SET {col} = ? WHERE id = ?", (parent_id, child_id))

    def add_union(self, a, b):
        if int(a) == int(b):
            raise ValueError("Union impossible avec soi-même")
        a, b = sorted((int(a), int(b)))
        self._x("INSERT OR IGNORE INTO unions (p1, p2) VALUES (?, ?)", (a, b))

    def remove_union(self, a, b):
        a, b = sorted((int(a), int(b)))
        self._x("DELETE FROM unions WHERE p1 = ? AND p2 = ?", (a, b))

    def set_photo(self, pid, name):
        """Photo principale ; elle est aussi ajoutée aux médias de la personne."""
        self._x("UPDATE persons SET photo = ? WHERE id = ?", (name, pid))
        if name and not self._q("SELECT 1 FROM media WHERE person_id = ? AND fichier = ?", (pid, name)):
            self.add_media(pid, name, "photo", "Photo")

    # -- unions (mariage, divorce) ------------------------------------------
    def union(self, a, b):
        a, b = sorted((int(a), int(b)))
        r = self._q("SELECT * FROM unions WHERE p1 = ? AND p2 = ?", (a, b))
        return r[0] if r else None

    def save_union(self, a, b, form):
        self.add_union(a, b)
        a, b = sorted((int(a), int(b)))
        data = {f: (form.get(f) or "").strip() for f in UNION_FIELDS if f in form}
        for f in ("mariage_date", "divorce_date"):
            if f in data:
                data[f] = parse_user_date(data[f])
        if data:
            self._x(f"UPDATE unions SET {', '.join(f'{k} = ?' for k in data)} WHERE p1 = ? AND p2 = ?",
                    list(data.values()) + [a, b])

    # -- professions et domiciles ----------------------------------------
    def events(self, pid):
        return self._q("SELECT * FROM events WHERE person_id = ? "
                       "ORDER BY type, coalesce(nullif(date_debut, ''), '9999'), id", (pid,))

    def save_event(self, pid, form):
        if form.get("type") not in EVENT_TYPES:
            raise ValueError("Type inconnu")
        data = {k: (form.get(k) or "").strip() for k in
                ("type", "valeur", "date_debut", "date_fin", "lieu", "lieu_code", "notes")}
        if not data["valeur"] and not data["lieu"]:
            raise ValueError("Indique au moins l'intitulé ou le lieu")
        for f in ("date_debut", "date_fin"):
            data[f] = parse_user_date(data[f])
        if form.get("id"):
            self._x(f"UPDATE events SET {', '.join(f'{k} = ?' for k in data)} WHERE id = ? AND person_id = ?",
                    list(data.values()) + [int(form["id"]), pid])
            return int(form["id"])
        return self._x(f"INSERT INTO events (person_id, {', '.join(data)}) VALUES "
                       f"(?, {', '.join('?' * len(data))})", [pid] + list(data.values())).lastrowid

    def delete_event(self, eid):
        self._x("DELETE FROM events WHERE id = ?", (eid,))

    # -- sources détaillées ------------------------------------------------
    def citations(self, pid):
        return self._q("SELECT * FROM citations WHERE person_id = ? ORDER BY champ, id", (pid,))

    def save_citation(self, pid, form):
        data = {k: (form.get(k) or "").strip() for k in ("champ", "titre", "cote", "url", "notes")}
        if data["champ"] not in CHAMPS_SOURCE:
            data["champ"] = "general"
        if not (data["titre"] or data["cote"] or data["url"]):
            raise ValueError("Indique au moins un titre, une cote ou un lien")
        mid = form.get("media_id") or None
        if form.get("id"):
            self._x(f"UPDATE citations SET {', '.join(f'{k} = ?' for k in data)}, media_id = ? "
                    "WHERE id = ? AND person_id = ?", list(data.values()) + [mid, int(form["id"]), pid])
            return int(form["id"])
        return self._x("INSERT INTO citations (person_id, champ, titre, cote, url, notes, media_id) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?)", [pid] + list(data.values()) + [mid]).lastrowid

    def delete_citation(self, cid):
        self._x("DELETE FROM citations WHERE id = ?", (cid,))

    # -- liste « à faire » -------------------------------------------------
    def taches(self, pid=None, statut=None):
        sql, prm = "SELECT * FROM taches WHERE 1 = 1", []
        if pid is not None:
            sql += " AND person_id = ?"
            prm.append(pid)
        if statut:
            sql += " AND statut = ?"
            prm.append(statut)
        rows = self._q(sql + " ORDER BY statut = 'trouve', statut = 'abandon', priorite DESC, id", prm)
        for r in rows:
            r["personne"] = self.summary(self.raw(r["person_id"])) if r["person_id"] else None
        return rows

    def save_tache(self, form):
        from datetime import date as _d
        data = {k: (str(form.get(k) or "")).strip() for k in ("titre", "champ", "statut", "notes")}
        if not data["titre"]:
            raise ValueError("Indique ce qu'il faut faire")
        if data["statut"] not in STATUTS_TACHE:
            data["statut"] = "a_faire"
        data["priorite"] = 1 if form.get("priorite") in (1, "1", True, "true") else 0
        data["maj"] = _d.today().isoformat()
        pid = int(form["person_id"]) if form.get("person_id") else None
        if form.get("id"):
            self._x(f"UPDATE taches SET {', '.join(f'{k} = ?' for k in data)}, person_id = ? WHERE id = ?",
                    list(data.values()) + [pid, int(form["id"])])
            return int(form["id"])
        data["cree"] = data["maj"]
        return self._x(f"INSERT INTO taches (person_id, {', '.join(data)}) VALUES (?, {', '.join('?' * len(data))})",
                       [pid] + list(data.values())).lastrowid

    def delete_tache(self, tid):
        self._x("DELETE FROM taches WHERE id = ?", (int(tid),))

    def beaux_enfants(self, pid):
        """Enfants de ses conjoints nés d'une autre union."""
        out, vus = [], {c["id"] for c in self.children(pid)}
        for c in self.spouses(pid):
            for e in self.children(c["id"]):
                if e["id"] not in vus and e["id"] != pid:
                    vus.add(e["id"])
                    out.append(dict(self.summary(e), parent_id=c["id"],
                                    parent=f"{c.get('prenoms') or ''} {c.get('nom') or ''}".strip()))
        return out

    # -- témoins, parrains et marraines ------------------------------------
    def temoins(self, pid):
        rows = self._q("SELECT * FROM temoins WHERE person_id = ? ORDER BY champ, role, id", (pid,))
        for r in rows:
            r["autre"] = self.summary(self.raw(r["autre_id"])) if r["autre_id"] else None
        return rows

    def apparitions(self, pid):
        """Actes où la personne figure comme témoin, parrain, marraine ou déclarant."""
        rows = self._q("SELECT * FROM temoins WHERE autre_id = ? ORDER BY id", (pid,))
        for r in rows:
            r["sujet"] = self.summary(self.raw(r["person_id"]))
        return rows

    def save_temoin(self, pid, form):
        champs = ("champ", "role", "nom", "prenoms", "age", "profession", "domicile", "lien", "notes")
        data = {k: (str(form.get(k) or "")).strip() for k in champs}
        if data["champ"] not in CHAMPS_SOURCE:
            data["champ"] = "bapteme"
        if data["role"] not in ROLES_TEMOIN:
            data["role"] = "temoin"
        autre = int(form["autre_id"]) if form.get("autre_id") else None
        if autre:
            o = self.raw(autre)
            if not o:
                raise ValueError("Personne liée introuvable")
            if autre == pid:
                raise ValueError("Une personne ne peut pas être son propre témoin")
            data["nom"] = data["nom"] or o["nom"]
            data["prenoms"] = data["prenoms"] or o["prenoms"]
        if not (data["nom"] or data["prenoms"] or autre):
            raise ValueError("Indique au moins un nom ou relie une personne de l'arbre")
        conj = int(form["conjoint_id"]) if form.get("conjoint_id") else None
        if form.get("id"):
            self._x(f"UPDATE temoins SET {', '.join(f'{k} = ?' for k in data)}, autre_id = ?, conjoint_id = ? "
                    "WHERE id = ? AND person_id = ?", list(data.values()) + [autre, conj, int(form["id"]), pid])
            return int(form["id"])
        return self._x(f"INSERT INTO temoins (person_id, {', '.join(data)}, autre_id, conjoint_id) "
                       f"VALUES (?, {', '.join('?' * len(data))}, ?, ?)",
                       [pid] + list(data.values()) + [autre, conj]).lastrowid

    def delete_temoin(self, tid):
        self._x("DELETE FROM temoins WHERE id = ?", (int(tid),))

    # -- photos et documents -----------------------------------------------
    def media(self, pid):
        return self._q("SELECT * FROM media WHERE person_id = ? ORDER BY type DESC, id", (pid,))

    def media_item(self, mid):
        r = self._q("SELECT * FROM media WHERE id = ?", (mid,))
        return r[0] if r else None

    def add_media(self, pid, fichier, type_="photo", titre="", date="", notes=""):
        return self._x("INSERT INTO media (person_id, fichier, type, titre, date, notes) "
                       "VALUES (?, ?, ?, ?, ?, ?)", (pid, fichier, type_, titre, date, notes)).lastrowid

    def update_media(self, mid, titre, type_):
        self._x("UPDATE media SET titre = ?, type = ? WHERE id = ?", (titre, type_, mid))

    def delete_media(self, mid):
        m = self.media_item(mid)
        if not m:
            return
        self._x("DELETE FROM media WHERE id = ?", (mid,))
        self._x("UPDATE citations SET media_id = NULL WHERE media_id = ?", (mid,))
        p = self.raw(m["person_id"])
        if p and p.get("photo") == m["fichier"]:
            other = self._q("SELECT fichier FROM media WHERE person_id = ? AND type = 'photo' "
                            "ORDER BY id LIMIT 1", (m["person_id"],))
            self._x("UPDATE persons SET photo = ? WHERE id = ?",
                    (other[0]["fichier"] if other else None, m["person_id"]))

    def unlink_insee(self, pid):
        self._x("UPDATE persons SET insee_key = NULL WHERE id = ?", (pid,))

    # -- relations -------------------------------------------------------
    def parents(self, pid):
        p = self.raw(pid)
        return (self.raw(p["pere_id"]) if p and p["pere_id"] else None,
                self.raw(p["mere_id"]) if p and p["mere_id"] else None)

    def children(self, pid):
        return self._q("SELECT * FROM persons WHERE pere_id = ? OR mere_id = ? "
                       "ORDER BY naiss_date, prenoms", (pid, pid))

    def siblings(self, pid):
        p = self.raw(pid)
        if not p or (not p["pere_id"] and not p["mere_id"]):
            return []
        return self._q("SELECT * FROM persons WHERE id <> ? AND "
                       "((pere_id IS NOT NULL AND pere_id = ?) OR (mere_id IS NOT NULL AND mere_id = ?)) "
                       "ORDER BY naiss_date, prenoms", (pid, p["pere_id"], p["mere_id"]))

    def spouses(self, pid):
        ids = {r["o"] for r in self._q(
            "SELECT CASE WHEN p1 = ? THEN p2 ELSE p1 END AS o FROM unions WHERE p1 = ? OR p2 = ?",
            (pid, pid, pid))}
        for c in self.children(pid):
            other = c["mere_id"] if c["pere_id"] == pid else c["pere_id"]
            if other:
                ids.add(other)
        out = [self.raw(i) for i in ids if self.raw(i)]

        def cle(c):
            u = self.union(pid, c["id"]) or {}
            enf = [k["naiss_date"] for k in self.children(pid)
                   if c["id"] in (k["pere_id"], k["mere_id"]) and k["naiss_date"]]
            return (u.get("mariage_date") or (min(enf) if enf else "") or "9999", c["id"])
        return sorted(out, key=cle)

    def linked_keys(self):
        return {r["insee_key"] for r in self._q(
            "SELECT insee_key FROM persons WHERE insee_key IS NOT NULL")}

    def decisions(self, pid, kind):
        return {r["rkey"]: r["status"] for r in self._q(
            "SELECT rkey, status FROM decisions WHERE person_id = ? AND kind = ?", (pid, kind))}

    def decide(self, pid, kind, rkey, status):
        self._x("INSERT OR REPLACE INTO decisions VALUES (?, ?, ?, ?)", (pid, kind, rkey, status))

    # -- vues pour l'interface ------------------------------------------
    def summary(self, p):
        if not p:
            return None
        yn = year_of(p["naiss_date"]) or year_of(p.get("bapt_date") or "")
        yd = year_of(p["deces_date"]) or year_of(p.get("inhum_date") or "")
        if yn or yd:
            dates = f"{yn or '?'} – {yd or ''}".strip()
        else:
            dates = ""
        return {
            "id": p["id"], "nom": p["nom"], "prenoms": p["prenoms"], "sexe": p["sexe"],
            "dates": dates, "lieu": p["naiss_lieu"] or p["deces_lieu"],
            "insee": bool(p["insee_key"]), "placeholder": bool(p["placeholder"]),
            "photo": self.thumb_url(p.get("photo")),
        }

    thumb_url = staticmethod(lambda name: None)  # remplacé par l'API (miniatures)

    def list(self, q=""):
        rows = self._q("SELECT * FROM persons ORDER BY nom, prenoms")
        if q:
            toks = norm(q).split()
            rows = [r for r in rows
                    if all(t in norm(f"{r['nom']} {r['prenoms']}") for t in toks)]
        return [self.summary(r) for r in rows]

    def detail(self, pid):
        p = self.raw(pid)
        if not p:
            return None
        pere, mere = self.parents(pid)
        gp = {}
        for role, par in (("pere", pere), ("mere", mere)):
            if par:
                a, b = self.parents(par["id"])
                gp[role] = [self.summary(a), self.summary(b)]
            else:
                gp[role] = [None, None]
        fiche = dict(p)
        for f in DATE_FIELDS:
            fiche[f + "_aff"] = iso_to_display(p.get(f) or "")
        unions = [dict(self.union(pid, sp["id"]) or {}, conjoint=self.summary(sp))
                  for sp in self.spouses(pid)]
        for u in unions:
            for f in ("mariage_date", "divorce_date"):
                u[f + "_aff"] = iso_to_display(u.get(f) or "")
        events = self.events(pid)
        for e in events:
            e["date_debut_aff"] = iso_to_display(e["date_debut"])
            e["date_fin_aff"] = iso_to_display(e["date_fin"])
        fiche["sources"] = json.loads(p["sources"] or "{}")
        return {
            "fiche": fiche,
            "pere": self.summary(pere), "mere": self.summary(mere),
            "grands_parents": gp,
            "freres_soeurs": [dict(self.summary(s), demi=bool(
                (s["pere_id"] or None) != (p["pere_id"] or None) or (s["mere_id"] or None) != (p["mere_id"] or None)),
                parent_commun="pere" if s["pere_id"] and s["pere_id"] == p["pere_id"] else "mere")
                for s in self.siblings(pid)],
            "conjoints": [self.summary(s) for s in self.spouses(pid)],
            "unions": unions,
            "evenements": events,
            "citations": self.citations(pid),
            "temoins": self.temoins(pid),
            "taches": self.taches(pid),
            "beaux_enfants": self.beaux_enfants(pid),
            "apparitions": self.apparitions(pid),
            "medias": self.media(pid),
            "enfants": [dict(self.summary(c), autre_parent=(c["mere_id"] if c["pere_id"] == pid else c["pere_id"]))
                        for c in self.children(pid)],
        }

    def count(self):
        return self._q("SELECT count(*) AS n FROM persons")[0]["n"]
