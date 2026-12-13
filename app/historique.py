"""Sauvegardes automatiques / manuelles de l'arbre et « Annuler la dernière action ».

Utilisation (dans Api.__init__) :
    self._hist = Historique(self._arbre, self._dir)
    self._hist.auto_backup()

Toutes les copies passent par l'API de sauvegarde de SQLite (Connection.backup) : copie
cohérente, sans fermer la connexion de l'objet Arbre, en respectant son verrou (arbre._lock).

Les fichiers photos/documents ne sont pas dans la base : ils ne sont jamais supprimés du
disque par l'application, donc annuler une suppression de média ou restaurer une ancienne
sauvegarde retrouve toujours ses fichiers.
"""
import functools
import hashlib
import re
import sqlite3
import threading
from datetime import datetime
from glob import escape as glob_escape
from pathlib import Path

from .arbre import FIELDS, SCHEMA, UNION_FIELDS

TABLES = ("persons", "unions", "events", "citations", "temoins", "taches", "media", "decisions", "settings")
MAX_AUTO = 10       # sauvegardes automatiques conservées
MAX_UNDO = 20       # états gardés pour « Annuler »
PREFIX_AUTO = "auto "
PREFIX_MANUELLE = "manuelle "
PREFIX_RESTAU = "avant restauration "
_STAMP = re.compile(r"(\d{4}-\d{2}-\d{2}) (\d{2})(\d{2})(\d{2})")


def _now_stamp():
    return datetime.now().strftime("%Y-%m-%d %H%M%S")


def _clean(label):
    """Libellé utilisable dans un nom de fichier (Windows et macOS)."""
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", str(label or "")).strip(" .")
    return re.sub(r"\s+", " ", s)[:60]


def _content_hash(con):
    """Empreinte du contenu des tables de l'arbre (pour savoir s'il a changé)."""
    h = hashlib.sha1()
    have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    for t in TABLES:
        if t not in have:
            continue
        h.update(t.encode())
        for row in con.execute(f"SELECT * FROM {t} ORDER BY rowid"):
            h.update(repr(tuple(row)).encode())
    return h.hexdigest()


class Historique:
    """Sauvegardes (dossier data_dir/sauvegardes) et pile d'annulation en mémoire."""

    def __init__(self, arbre, data_dir: Path):
        self.arbre = arbre
        self.dir = Path(data_dir) / "sauvegardes"
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = getattr(arbre, "_lock", None) or threading.RLock()
        self._undo = []   # [(libellé, sqlite3.Connection :memory:)]
        self._redo = []

    # ================================================================ outils
    def _copy_to(self, dest_con):
        """Copie cohérente de la base ouverte vers une autre connexion."""
        with self._lock:
            if self.arbre._db.in_transaction:
                self.arbre._db.commit()
            self.arbre._db.backup(dest_con)

    def _load_from(self, src_con):
        """Remplace tout le contenu de la base ouverte par celui de src_con (connexion gardée).
        Le schéma actuel (tables, colonnes, index) est conservé même si src_con est plus ancienne."""
        with self._lock:
            db = self.arbre._db
            if db.in_transaction:
                db.commit()
            ref = self._schema_of(db)
            src_con.backup(db)
            db.execute("PRAGMA foreign_keys = ON")
            self._ensure_schema(ref)

    @staticmethod
    def _schema_of(con):
        """{table: (sql de création, [(colonne, type, défaut)])} + index, pour la base ouverte."""
        tables, index = {}, []
        for name, typ, sql in con.execute(
                "SELECT name, type, sql FROM sqlite_master WHERE sql IS NOT NULL "
                "AND name NOT LIKE 'sqlite_%'").fetchall():
            if typ == "table":
                cols = [(r[1], r[2], r[4]) for r in con.execute(f'PRAGMA table_info("{name}")')]
                tables[name] = (sql, cols)
            elif typ == "index":
                index.append(sql)
        return tables, index

    def _ensure_schema(self, ref=None):
        """Remet les tables/colonnes/index actuels (après restauration d'une vieille sauvegarde)."""
        db = self.arbre._db
        db.executescript(SCHEMA)
        if ref:
            tables, index = ref
            for t, (sql, cols) in tables.items():
                have = {r[1] for r in db.execute(f'PRAGMA table_info("{t}")')}
                if not have:
                    db.execute(sql)
                    continue
                for name, typ, dflt in cols:
                    if name in have:
                        continue
                    if dflt is None or "CURRENT_" in str(dflt).upper():
                        dflt = "''" if "TEXT" in (typ or "").upper() or "CURRENT_" in str(dflt).upper() \
                            else None
                    db.execute(f'ALTER TABLE "{t}" ADD COLUMN "{name}" {typ or ""}'
                               + (f" DEFAULT {dflt}" if dflt is not None else ""))
            for sql in index:
                db.execute(sql.replace("CREATE INDEX ", "CREATE INDEX IF NOT EXISTS ", 1)
                           if "IF NOT EXISTS" not in sql.upper() else sql)
        cols = {r[1] for r in db.execute("PRAGMA table_info(persons)").fetchall()}
        if "photo" not in cols:
            db.execute("ALTER TABLE persons ADD COLUMN photo TEXT")
        for c in FIELDS:
            if c not in cols:
                db.execute(f"ALTER TABLE persons ADD COLUMN {c} TEXT DEFAULT ''")
        ucols = {r[1] for r in db.execute("PRAGMA table_info(unions)").fetchall()}
        for c in UNION_FIELDS:
            if c not in ucols:
                db.execute(f"ALTER TABLE unions ADD COLUMN {c} TEXT DEFAULT ''")
        db.commit()

    def _write_file(self, name):
        path = self.dir / f"{name}.sqlite"
        nums = [int(m.group(1)) for p in self.dir.glob(f"{glob_escape(name)} (*).sqlite")
                if (m := re.search(r"\((\d+)\)\.sqlite$", p.name))]
        if path.exists() or nums:  # même seconde : numéro croissant, jamais réutilisé
            path = self.dir / f"{name} ({max(nums, default=1) + 1}).sqlite"
        tmp = path.with_suffix(".tmp")
        bk = sqlite3.connect(str(tmp))
        try:
            self._copy_to(bk)
        finally:
            bk.close()
        tmp.replace(path)
        return path

    def _resolve(self, nom):
        """Chemin d'une sauvegarde à partir de son nom (sans sortir du dossier)."""
        nom = Path(str(nom)).name
        if not nom.endswith(".sqlite"):
            nom += ".sqlite"
        p = self.dir / nom
        if not p.is_file():
            raise ValueError("Sauvegarde introuvable")
        return p

    @staticmethod
    def _open_ro(path):
        return sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)

    def current_hash(self):
        with self._lock:
            return _content_hash(self.arbre._db)

    # ================================================================ sauvegardes
    def auto_backup(self):
        """Sauvegarde automatique (à appeler au démarrage).

        Créée seulement si l'arbre n'est pas vide et a changé depuis la dernière sauvegarde
        automatique (donc au plus une par jour quand rien ne bouge). Garde les 10 dernières
        sauvegardes « auto » ; les autres sauvegardes ne sont jamais supprimées.
        Renvoie le nom du fichier créé, ou None.
        """
        if not self.arbre._q("SELECT 1 FROM persons LIMIT 1"):
            return None
        autos = self._autos()
        cur = self.current_hash()
        if autos:
            try:
                con = self._open_ro(autos[-1])
                try:
                    if _content_hash(con) == cur:
                        return None
                finally:
                    con.close()
            except sqlite3.Error:
                pass  # dernière sauvegarde illisible : on en refait une
        path = self._write_file(PREFIX_AUTO + _now_stamp())
        self._rotate()
        return path.name

    def _autos(self):
        """Sauvegardes automatiques, de la plus ancienne à la plus récente."""
        def key(p):
            m = _STAMP.search(p.name)
            n = re.search(r"\((\d+)\)\.sqlite$", p.name)
            return (m.group(0) if m else "", int(n.group(1)) if n else 1, p.name)
        return sorted(self.dir.glob(PREFIX_AUTO + "*.sqlite"), key=key)

    def _rotate(self):
        autos = self._autos()
        for p in autos[:-MAX_AUTO] if len(autos) > MAX_AUTO else []:
            try:
                p.unlink()
            except OSError:
                pass

    def backup_now(self, label=""):
        """Sauvegarde manuelle (jamais supprimée automatiquement). Renvoie le nom du fichier."""
        lab = _clean(label)
        name = PREFIX_MANUELLE + _now_stamp() + (f" - {lab}" if lab else "")
        return self._write_file(name).name

    def list_backups(self):
        """Sauvegardes, plus récentes d'abord :
        [{nom, type (auto|manuelle|import|restauration|autre), date 'JJ/MM/AAAA HH:MM', iso, taille, personnes}]."""
        out = []
        for p in self.dir.glob("*.sqlite"):
            n = p.name
            kind = ("auto" if n.startswith(PREFIX_AUTO) else
                    "manuelle" if n.startswith(PREFIX_MANUELLE) else
                    "import" if n.startswith("arbre avant import") else
                    "restauration" if n.startswith(PREFIX_RESTAU) else "autre")
            m = _STAMP.search(n)
            if m:
                dt = datetime.strptime(f"{m.group(1)} {m.group(2)}{m.group(3)}{m.group(4)}",
                                       "%Y-%m-%d %H%M%S")
            else:
                dt = datetime.fromtimestamp(p.stat().st_mtime)
            nb = None
            try:
                con = self._open_ro(p)
                try:
                    nb = con.execute("SELECT count(*) FROM persons WHERE placeholder = 0 "
                                     "OR placeholder IS NULL").fetchone()[0]
                finally:
                    con.close()
            except sqlite3.Error:
                pass
            lab = n[:-7]
            if kind == "manuelle" and " - " in lab:
                lab = lab.split(" - ", 1)[1]
            else:
                lab = ""
            k = re.search(r"\((\d+)\)\.sqlite$", n)
            out.append({"_k": int(k.group(1)) if k else 1, "nom": n, "type": kind, "libelle": lab, "iso": dt.isoformat(timespec="seconds"),
                        "date": dt.strftime("%d/%m/%Y %H:%M"), "taille": p.stat().st_size,
                        "personnes": nb})
        out.sort(key=lambda b: (b["iso"], b.pop("_k")), reverse=True)
        return out

    def restore(self, nom):
        """Restaure une sauvegarde dans la base ouverte.

        Fait d'abord une sauvegarde « avant restauration … », et empile l'état actuel
        pour que « Annuler » puisse revenir en arrière. Renvoie {restaure, sauvegarde, personnes}.
        """
        path = self._resolve(nom)
        try:
            src = self._open_ro(path)
            ok = src.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='persons'").fetchone()
        except sqlite3.Error:
            raise ValueError("Ce fichier n'est pas une sauvegarde lisible")
        if not ok:
            src.close()
            raise ValueError("Ce fichier n'est pas une sauvegarde de l'arbre")
        try:
            with self._lock:
                before = self._write_file(PREFIX_RESTAU + _now_stamp()).name
                self.snapshot(f"Restauration de la sauvegarde du {self._label_date(path.name)}")
                self._load_from(src)
        finally:
            src.close()
        return {"restaure": path.name, "sauvegarde": before, "personnes": self.arbre.count()}

    @staticmethod
    def _label_date(name):
        m = _STAMP.search(name)
        if not m:
            return name[:-7]
        d = datetime.strptime(m.group(1), "%Y-%m-%d")
        return f"{d:%d/%m/%Y} à {m.group(2)}:{m.group(3)}"

    # ================================================================ annuler / rétablir
    def snapshot(self, label):
        """À appeler AVANT une action qui modifie l'arbre. Vide la pile « Rétablir »."""
        mem = sqlite3.connect(":memory:", check_same_thread=False)
        with self._lock:
            self._copy_to(mem)
            entry = (str(label or "Modification"), mem)
            self._undo.append(entry)
            while len(self._undo) > MAX_UNDO:
                self._undo.pop(0)[1].close()
            for _, c in self._redo:
                c.close()
            self._redo.clear()
            return entry

    def discard_snapshot(self, entry=None):
        """Retire un état empilé (par défaut le dernier) : action échouée, annulée ou sans effet."""
        with self._lock:
            if entry is None and self._undo:
                entry = self._undo[-1]
            if entry is not None and entry in self._undo:
                self._undo.remove(entry)
                entry[1].close()

    def _swap(self, src_stack, dst_stack):
        with self._lock:
            if not src_stack:
                return None
            label, mem = src_stack.pop()
            cur = sqlite3.connect(":memory:", check_same_thread=False)
            self._copy_to(cur)
            # les réglages (préférences) ne sont pas concernés par l'annulation
            settings = self.arbre._q("SELECT k, v FROM settings")
            self._load_from(mem)
            mem.close()
            db = self.arbre._db
            db.execute("DELETE FROM settings")
            db.executemany("INSERT INTO settings (k, v) VALUES (?, ?)",
                           [(s["k"], s["v"]) for s in settings])
            db.commit()
            dst_stack.append((label, cur))
            while len(dst_stack) > MAX_UNDO:
                dst_stack.pop(0)[1].close()
            return label

    def undo(self):
        """Revient à l'état d'avant la dernière action ; renvoie son libellé (ou None)."""
        return self._swap(self._undo, self._redo)

    def redo(self):
        """Refait la dernière action annulée ; renvoie son libellé (ou None)."""
        return self._swap(self._redo, self._undo)

    def can_undo(self):
        return self._undo[-1][0] if self._undo else None

    def can_redo(self):
        return self._redo[-1][0] if self._redo else None

    def etat(self):
        """{annuler: libellé|None, retablir: libellé|None, nb: taille de la pile}."""
        return {"annuler": self.can_undo(), "retablir": self.can_redo(), "nb": len(self._undo)}

    def run(self, label, fn, *args, **kwargs):
        """Prend un instantané, exécute fn ; l'instantané est retiré si fn échoue,
        est annulée par l'utilisateur ({"cancelled": True}) ou ne change rien."""
        # pas de verrou pendant fn : import_gedcom/add_media ouvrent une fenêtre de fichier
        with self._lock:
            before = self.arbre._db.total_changes
            entry = self.snapshot(label)
        try:
            res = fn(*args, **kwargs)
        except Exception:
            self.discard_snapshot(entry)
            raise
        if (isinstance(res, dict) and res.get("cancelled")) or \
                self.arbre._db.total_changes == before:
            self.discard_snapshot(entry)
        return res


# ==================================================================== libellés
def nom_de(arbre, pid):
    """« Jean Pierre LEFEBVRE » (ou « une personne »)."""
    try:
        p = arbre.raw(int(pid))
    except (TypeError, ValueError):
        p = None
    if not p:
        return "une personne"
    s = f"{(p.get('prenoms') or '').strip()} {(p.get('nom') or '').strip().upper()}".strip()
    return s or "une personne sans nom"


def _nom_form(form):
    form = form if isinstance(form, dict) else {}
    s = f"{(form.get('prenoms') or '').strip()} {(form.get('nom') or '').strip().upper()}".strip()
    return s or "une personne"


REL = {"pere": "du père", "mere": "de la mère", "conjoint": "d'un conjoint",
       "enfant": "d'un enfant", "frere_soeur": "d'un frère ou d'une sœur"}
REL_LIEN = {"pere": "père", "mere": "mère", "conjoint": "conjoint", "enfant": "enfant",
            "frere_soeur": "frère ou sœur"}
EV = {"profession": "profession", "domicile": "domicile"}
EV_UN = {"profession": "d'une profession", "domicile": "d'un domicile"}
EV_LE = {"profession": "de la profession", "domicile": "du domicile"}


def _row(arbre, table, rid):
    try:
        r = arbre._q(f"SELECT * FROM {table} WHERE id = ?", (int(rid),))
    except (TypeError, ValueError):
        return None
    return r[0] if r else None


def _lbl_save_person(a, form=None, *_):
    form = form if isinstance(form, dict) else {}
    if form.get("id"):
        return f"Modification de {nom_de(a, form['id'])}"
    return f"Ajout de {_nom_form(form)}"


def _lbl_add_relative(a, pid, rel, form=None, *_):
    qui = _nom_form(form)
    return f"Ajout {REL.get(rel, "d'un proche")} de {nom_de(a, pid)}" + \
        (f" ({qui})" if qui != "une personne" else "")


def _lbl_event(a, pid, form=None, *_):
    form = form if isinstance(form, dict) else {}
    t = EV_UN.get(form.get("type"), "d'un événement")
    verbe = "Modification" if form.get("id") else "Ajout"
    return f"{verbe} {t} de {nom_de(a, pid)}"


def _lbl_del_event(a, eid, *_):
    e = _row(a, "events", eid)
    if not e:
        return "Suppression d'un événement"
    v = f" « {e['valeur']} »" if e.get("valeur") else ""
    return f"Suppression {EV_LE.get(e['type'], "de l'événement")}{v} de {nom_de(a, e['person_id'])}"


def _lbl_cit(a, pid, form=None, *_):
    verbe = "Modification" if isinstance(form, dict) and form.get("id") else "Ajout"
    return f"{verbe} d'une source de {nom_de(a, pid)}"


def _lbl_del_cit(a, cid, *_):
    c = _row(a, "citations", cid)
    if not c:
        return "Suppression d'une source"
    t = f" « {c['titre']} »" if c.get("titre") else ""
    return f"Suppression de la source{t} de {nom_de(a, c['person_id'])}"


def _media_desc(a, mid):
    """(média, « de la photo « X » » / « du document « X » »)."""
    m = _row(a, "media", mid)
    if not m:
        return None, "d'un document"
    t = "de la photo" if m.get("type") == "photo" else "du document"
    return m, t + (f" « {m['titre']} »" if m.get("titre") else "")


def _lbl_upd_media(a, mid, *_):
    m, d = _media_desc(a, mid)
    return f"Modification {d}" + (f" de {nom_de(a, m['person_id'])}" if m else "")


def _lbl_del_media(a, mid, *_):
    m, d = _media_desc(a, mid)
    return f"Suppression {d}" + (f" de {nom_de(a, m['person_id'])}" if m else "")


def _lbl_main_photo(a, mid, *_):
    m = _row(a, "media", mid)
    return "Changement de photo principale" + (f" de {nom_de(a, m['person_id'])}" if m else "")


def _lbl_decide(a, pid, kind=None, rkey=None, action=None, *_):
    v = {"accepter": "acceptée", "rejeter": "rejetée", "plus_tard": "mise de côté"}.get(action, "traitée")
    return f"Proposition {v} pour {nom_de(a, pid)}"


#: nom de la méthode d'Api → fonction(arbre, *args) → libellé de l'action (calculé AVANT l'action)
MUTATIONS = {
    "saisie_appliquer": lambda a, plan, *_: "Saisie rapide d'un acte",
    "ajouter_temoins_ia": lambda a, pid, *_: f"Témoins lus par l'IA pour {nom_de(a, pid)}",
    "save_transcription": lambda a, mid, *_: "Transcription d'un document",
    "save_tache": lambda a, form, *_: f"Tâche « {(form or {}).get('titre', '')} »",
    "delete_tache": lambda a, tid, *_: "Suppression d'une tâche",
    "fusionner": lambda a, g, s, *_: f"Fusion de {nom_de(a, s)} dans {nom_de(a, g)}",
    "save_temoin": lambda a, pid, form, *_: f"Témoin ou parrain sur la fiche de {nom_de(a, pid)}",
    "delete_temoin": lambda a, tid, *_: "Suppression d'un témoin ou parrain",
    "save_person": _lbl_save_person,
    "delete_person": lambda a, pid, *_: f"Suppression de {nom_de(a, pid)}",
    "add_relative": _lbl_add_relative,
    "link_existing": lambda a, pid, rel, other, *_:
        f"Lien {REL_LIEN.get(rel, '')} : {nom_de(a, other)} avec {nom_de(a, pid)}".replace("Lien  :", "Lien :"),
    "unlink": lambda a, pid, rel, other, *_: f"Retrait du lien entre {nom_de(a, pid)} et {nom_de(a, other)}",
    "decide": _lbl_decide,
    "save_union": lambda a, pid, other, *_: f"Modification de l'union de {nom_de(a, pid)} et {nom_de(a, other)}",
    "save_event": _lbl_event,
    "delete_event": _lbl_del_event,
    "save_citation": _lbl_cit,
    "delete_citation": _lbl_del_cit,
    "add_media": lambda a, pid, kind="document", *_:
        f"Ajout d'{'une photo' if kind == 'photo' else 'un document'} à {nom_de(a, pid)}",
    "update_media": _lbl_upd_media,
    "delete_media": _lbl_del_media,
    "set_main_photo": _lbl_main_photo,
    "set_photo": lambda a, pid, *_: f"Changement de la photo de {nom_de(a, pid)}",
    "remove_photo": lambda a, pid, *_: f"Retrait de la photo de {nom_de(a, pid)}",
    "unlink_insee": lambda a, pid, *_: f"Détachement de la fiche INSEE de {nom_de(a, pid)}",
    "import_gedcom": lambda a, mode="ajouter", *_:
        "Import GEDCOM (remplacement de l'arbre)" if mode == "remplacer" else "Import GEDCOM",
}


def libelle(arbre, method, *args, **kwargs):
    fn = MUTATIONS.get(method)
    try:
        return fn(arbre, *args, **kwargs) if fn else "Modification"
    except Exception:
        return "Modification"


def annulable(fn):
    """Décorateur pour les méthodes mutantes d'Api (à placer SOUS @safe) :

        @safe
        @annulable
        def delete_person(self, pid): ...

    Prend l'instantané avant l'action avec un libellé lisible (MUTATIONS), et le retire si
    l'action échoue, est annulée ou ne modifie rien. Nécessite self._hist et self._arbre.
    """
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        hist = getattr(self, "_hist", None)
        if hist is None:
            return fn(self, *args, **kwargs)
        lab = libelle(self._arbre, fn.__name__, *args, **kwargs)
        return hist.run(lab, fn, self, *args, **kwargs)
    return wrapper
