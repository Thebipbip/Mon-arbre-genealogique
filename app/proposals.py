"""Calcul des propositions à partir du fichier des décès INSEE.

Le fichier ne contient aucun lien de parenté : chaque proposition est une hypothèse
fondée sur le nom, les lieux et les écarts d'âge, avec un score et ses raisons.
"""
from .insee import record_to_display
from .textutil import date_tuple, dep_of, insee_to_iso, norm, tokens, year_of

KINDS = ("identite", "pere", "mere", "fratrie", "enfants")


def _ctx(p):
    # à défaut de naissance, le baptême (souvent le jour même ou le lendemain)
    y, m, d = date_tuple(p["naiss_date"] or p.get("bapt_date") or "")
    return {
        "id": p["id"],
        "nom_n": norm(p["nom"]),
        "prenoms": tokens(p["prenoms"]),
        "sexe": p["sexe"] or "",
        "by": y, "bm": m, "bd": d,
        "dy": year_of(p["deces_date"]) or year_of(p.get("inhum_date") or ""),
        "ncode": p["naiss_code"] or "", "dcode": p["deces_code"] or "",
        "ndep": dep_of(p["naiss_code"]), "ddep": dep_of(p["deces_code"]),
        "insee_key": p["insee_key"],
        "placeholder": bool(p["placeholder"]),
    }


def _deps(*ctxs):
    out = set()
    for c in ctxs:
        out.update(x for x in (c["ndep"], c["ddep"]) if x)
    return sorted(out)


def _codes(*ctxs):
    out = set()
    for c in ctxs:
        out.update(x for x in (c["ncode"], c["dcode"]) if x)
    return out


def _nom_cond(nom_n, fuzzy, col="d.nom_n"):
    """Nom identique, ou à une lettre près (le tri par nom rend la plage rapide)."""
    if fuzzy and len(nom_n) >= 4:
        lo = nom_n[:2]
        hi = lo[:-1] + chr(ord(lo[-1]) + 1)
        return (f"({col} >= ? AND {col} < ? AND ({col} = ? OR levenshtein({col}, ?) <= 1))",
                [lo, hi, nom_n, nom_n])
    return f"{col} = ?", [nom_n]


def _in(col, values):
    return f"{col} IN ({', '.join('?' * len(values))})", list(values)


def _ecart_parent(g, why):
    """Points selon l'écart d'âge parent-enfant."""
    if 22 <= g <= 38:
        why.append(f"{g} ans d'écart")
        return 20
    if 18 <= g < 22 or 38 < g <= 45:
        why.append(f"{g} ans d'écart")
        return 10
    if 45 < g <= 50:
        why.append(f"{g} ans d'écart (rare)")
        return 2
    why.append(f"{g} ans d'écart (inhabituel)")
    return -10


class Proposer:
    def __init__(self, arbre, insee, extra=None):
        self._filtre = ""
        self.arbre = arbre
        self.insee = insee
        self.extra = extra  # fichiers des noms et prénoms INSEE (facultatif)

    def _settings(self):
        s = self.arbre.settings()
        return s.get("nom_flou", "1") == "1", int(s.get("max_props", "25") or 25)

    # -- point d'entrée --------------------------------------------------
    def _query(self, where, params, order=None, order_params=(), limit=3000):
        """Requête INSEE, restreinte au prénom cherché s'il y en a un (début d'un des prénoms)."""
        if self._filtre:
            where = f"({where}) AND (' ' || d.prenoms_n) LIKE ?"
            params = list(params) + [f"% {self._filtre}%"]
        return self.insee.query(where, params, order, order_params, limit)

    def compute(self, pid, kind, prenom=""):
        self._filtre = norm(prenom)
        if not self.insee.ready:
            return {"kind": kind, "items": [], "note": "Base INSEE non installée."}
        p = self.arbre.raw(pid)
        if not p:
            return {"kind": kind, "items": [], "note": "Personne introuvable."}
        c = _ctx(p)
        if not c["nom_n"]:
            return {"kind": kind, "items": [], "note": "Renseigne au moins le nom."}
        fn = getattr(self, f"_{kind}")
        res = fn(c)
        items, note = res if isinstance(res, tuple) else (res, "")
        self._rarete(kind, c, items)
        return self._finish(pid, kind, items, note)

    def _rarete(self, kind, c, items):
        """Un nom ou un prénom rare rend une correspondance plus probante."""
        if not self.extra or not self.extra.ready or not items:
            return
        cache = {}

        def total(nom):
            if nom not in cache:
                cache[nom] = self.extra.nom_total(nom)
            return cache[nom]

        poids = 0.5 if kind == "identite" else 1.0
        for it in items:
            rec = it["rec"]
            t = total(rec["nom"])
            if t is None:
                pass
            elif t == 0:
                it["score"] += 12 * poids
                it["raisons"].append("nom rare")
            elif t < 1000:
                it["score"] += 8 * poids
                it["raisons"].append(f"nom peu courant ({t} naissances 1891-2000)")
            elif t > 30000:
                it["score"] -= 5 * poids
                it["raisons"].append("nom très courant")
            # prénom rare partagé (identité) ou transmis (père, enfants)
            pre = (rec["prenoms"].split() or [""])[0]
            an = rec["naissance"][-4:]
            partage = norm(pre) in c["prenoms"]
            if pre and an.isdigit() and partage and kind in ("identite", "pere", "enfants"):
                f = self.extra.prenom_freq(pre, int(an), rec.get("sexe", ""))
                if f is not None and f < 20:
                    it["score"] += 6
                    it["raisons"].append("prénom rare")

    def _finish(self, pid, kind, items, note):
        fuzzy, maxn = self._settings()
        linked = self.arbre.linked_keys()
        own = self.arbre.raw(pid)["insee_key"]
        dec = self.arbre.decisions(pid, kind)
        out = []
        for it in items:
            age = it["rec"].get("age")
            if age is not None and (age < 0 or age > 110):
                continue
            k = it["rkey"]
            if k == own or k in linked or dec.get(k) == "rejete":
                continue
            it["reporte"] = dec.get(k) == "plus_tard"
            it["score"] = max(1, min(100, round(it["score"])))
            out.append(it)
        out.sort(key=lambda x: (x["reporte"], -x["score"]))
        actifs = [x for x in out if not x["reporte"]][:maxn]
        reportes = [x for x in out if x["reporte"]][:maxn]
        return {"kind": kind, "items": actifs + reportes, "note": note,
                "total": len(out)}

    @staticmethod
    def _item(r, score, raisons, **extra):
        d = {"rkey": r["rkey"], "score": score, "raisons": raisons,
             "rec": record_to_display(r)}
        d.update(extra)
        return d

    # -- est-ce cette personne ? ----------------------------------------
    def _identite(self, c):
        if c["insee_key"]:
            return [], "Déjà reliée à un enregistrement INSEE."
        if not (c["prenoms"] or c["by"] or c["dy"]):
            return [], "Ajoute un prénom ou une date pour chercher la personne."
        fuzzy, _ = self._settings()
        where, params = _nom_cond(c["nom_n"], fuzzy)
        if c["prenoms"]:
            where += (" AND (d.prenom1_n = ? OR list_has_any(string_split(d.prenoms_n, ' '), ?)"
                      " OR jaro_winkler_similarity(d.prenom1_n, ?) >= 0.88)")
            params += [c["prenoms"][0], c["prenoms"], c["prenoms"][0]]
        if c["sexe"]:
            where += " AND d.sexe = ?"
            params.append(c["sexe"])
        if c["by"]:
            where += " AND d.an_n BETWEEN ? AND ?"
            params += [c["by"] - 2, c["by"] + 2]
        if c["dy"]:
            where += " AND d.an_d BETWEEN ? AND ?"
            params += [c["dy"] - 1, c["dy"] + 1]
        order = "(d.nom_n = ?) DESC, (d.cn = ?) DESC, abs(coalesce(d.an_n, 0) - ?)"
        oparams = [c["nom_n"], c["ncode"], c["by"] or 0]
        items = []
        for r in self._query(where, params, order, oparams):
            s, why = 0, []
            if r["nom_n"] == c["nom_n"]:
                s += 25
            else:
                s += 15
                why.append(f"nom proche ({r['nom']})")
            if c["prenoms"]:
                rp = r["prenoms_n"].split()
                if r["prenom1_n"] == c["prenoms"][0]:
                    s += 30
                    why.append("même prénom")
                elif set(c["prenoms"]) & set(rp):
                    s += 20
                    why.append("prénom parmi ses prénoms")
                else:
                    s += 10
                    why.append("prénom proche")
            ry, rm, rd = date_tuple(insee_to_iso(r["date_naissance"]))
            if c["by"] and ry:
                if (ry, rm, rd) == (c["by"], c["bm"], c["bd"]) and c["bd"]:
                    s += 30
                    why.append("même date de naissance")
                elif ry == c["by"] and c["bm"] and rm == c["bm"]:
                    s += 22
                    why.append("même mois de naissance")
                elif ry == c["by"]:
                    s += 15
                    why.append("même année de naissance")
                else:
                    s += 4
                    why.append(f"naissance à {abs(ry - c['by'])} an(s) près")
            if c["ncode"]:
                if r["cn"] == c["ncode"]:
                    s += 15
                    why.append("même commune de naissance")
                elif r["dep_n"] == c["ndep"]:
                    s += 5
                    why.append("même département de naissance")
            if c["dy"] and r["an_d"]:
                if r["an_d"] == c["dy"]:
                    s += 12
                    why.append("même année de décès")
            if c["dcode"] and r["cd"] == c["dcode"]:
                s += 10
                why.append("même commune de décès")
            if c["sexe"] and r["sexe"] == c["sexe"]:
                s += 3
            items.append(self._item(r, s, why))
        note = ""
        if not items:
            note = ("Aucun décès correspondant depuis 1970. La personne est peut-être décédée "
                    "avant 1970, vivante, ou enregistrée sous un autre nom.")
        return items, note

    # -- père possible ---------------------------------------------------
    def _pere(self, c):
        pere, _ = self.arbre.parents(c["id"])
        if pere and not pere["placeholder"]:
            return [], "Père déjà renseigné."
        if not c["by"]:
            return [], "Renseigne au moins l'année de naissance pour chercher le père."
        fuzzy, _ = self._settings()
        where, params = _nom_cond(c["nom_n"], fuzzy)
        where += " AND d.sexe = 'M' AND d.an_n BETWEEN ? AND ? AND d.an_d >= ?"
        params += [c["by"] - 60, c["by"] - 16, c["by"]]
        deps = _deps(c)
        if deps:
            w1, p1 = _in("d.dep_n", deps)
            w2, p2 = _in("d.dep_d", deps)
            where += f" AND ({w1} OR {w2})"
            params += p1 + p2
        codes = _codes(c)
        order = "(d.cn = ?) DESC, (d.nom_n = ?) DESC, abs(? - d.an_n - 30)"
        oparams = [c["ncode"], c["nom_n"], c["by"]]
        items = []
        for r in self._query(where, params, order, oparams):
            s, why = 15, []
            if r["nom_n"] != c["nom_n"]:
                s -= 15
                why.append(f"nom proche ({r['nom']})")
            if c["ncode"] and r["cn"] == c["ncode"]:
                s += 35
                why.append("né dans la même commune")
            elif r["dep_n"] in deps:
                s += 12
                why.append("né dans le même département")
            if r["cd"] in codes:
                s += 15
                why.append("décédé dans une commune de la famille")
            elif r["dep_d"] in deps:
                s += 5
            g = c["by"] - r["an_n"]
            s += _ecart_parent(g, why)
            if r["prenom1_n"] and r["prenom1_n"] in c["prenoms"]:
                s += 8
                why.append("prénom transmis")
            items.append(self._item(r, s, why))
        return items, None

    # -- mère ------------------------------------------------------------
    def _mere(self, c):
        _, mere = self.arbre.parents(c["id"])
        if mere and mere["insee_key"]:
            return [], "Mère déjà identifiée dans le fichier INSEE."
        nom_m = norm(mere["nom"]) if mere else ""
        if not nom_m:
            return [], ("Le fichier INSEE enregistre les femmes sous leur nom de naissance : ajoute la mère "
                        "avec son nom de jeune fille (même sans prénom) pour recevoir des propositions.")
        if not c["by"]:
            return [], "Renseigne au moins l'année de naissance pour chercher la mère."
        fuzzy, _ = self._settings()
        where, params = _nom_cond(nom_m, fuzzy)
        where += " AND d.sexe = 'F' AND d.an_n BETWEEN ? AND ? AND d.an_d >= ?"
        params += [c["by"] - 50, c["by"] - 14, c["by"]]
        cm = _ctx(mere)
        deps = _deps(c, cm)
        if deps:
            w1, p1 = _in("d.dep_n", deps)
            w2, p2 = _in("d.dep_d", deps)
            where += f" AND ({w1} OR {w2})"
            params += p1 + p2
        codes = _codes(c, cm)
        order = "(d.cn = ?) DESC, (d.nom_n = ?) DESC, abs(? - d.an_n - 28)"
        oparams = [c["ncode"], nom_m, c["by"]]
        items = []
        for r in self._query(where, params, order, oparams):
            s, why = 15, []
            if r["nom_n"] != nom_m:
                s -= 15
                why.append(f"nom proche ({r['nom']})")
            if cm["prenoms"] and r["prenom1_n"] in cm["prenoms"]:
                s += 25
                why.append("prénom de la mère")
            if cm["by"] and abs(r["an_n"] - cm["by"]) <= 1:
                s += 20
                why.append("année de naissance de la mère")
            if c["ncode"] and r["cn"] == c["ncode"]:
                s += 30
                why.append("née dans la commune de l'enfant")
            elif r["dep_n"] in deps:
                s += 10
                why.append("née dans le même département")
            if r["cd"] in codes:
                s += 15
                why.append("décédée dans une commune de la famille")
            g = c["by"] - r["an_n"]
            s += _ecart_parent(g, why)
            items.append(self._item(r, s, why))
        return items, None

    # -- frères et sœurs -------------------------------------------------
    def _fratrie(self, c):
        if not c["by"]:
            return [], "Renseigne au moins l'année de naissance pour chercher la fratrie."
        fuzzy, _ = self._settings()
        where, params = _nom_cond(c["nom_n"], fuzzy)
        lo, hi = c["by"] - 22, c["by"] + 22
        pere, mere = self.arbre.parents(c["id"])
        if pere and year_of(pere["naiss_date"]):
            lo = max(lo, year_of(pere["naiss_date"]) + 16)
        if mere and year_of(mere["naiss_date"]):
            hi = min(hi, year_of(mere["naiss_date"]) + 50)
        where += " AND d.an_n BETWEEN ? AND ?"
        params += [lo, hi]
        deps = _deps(c)
        if deps:
            w1, p1 = _in("d.dep_n", deps)
            where += f" AND {w1}"
            params += p1
        codes = _codes(c)
        order = "(d.cn = ?) DESC, (d.nom_n = ?) DESC, abs(d.an_n - ?)"
        oparams = [c["ncode"], c["nom_n"], c["by"]]
        items = []
        for r in self._query(where, params, order, oparams):
            if (not c["insee_key"] and r["an_n"] == c["by"]
                    and r["prenom1_n"] in c["prenoms"]):
                continue  # sans doute la personne elle-même
            s, why = 15, []
            if r["nom_n"] != c["nom_n"]:
                s -= 15
                why.append(f"nom proche ({r['nom']})")
            if c["ncode"] and r["cn"] == c["ncode"]:
                s += 40
                why.append("né(e) dans la même commune")
            else:
                s += 12
                why.append("né(e) dans le même département")
            if r["cd"] in codes:
                s += 8
                why.append("décès dans une commune de la famille")
            ecart = abs(r["an_n"] - c["by"])
            if ecart <= 10:
                s += 15
            elif ecart <= 20:
                s += 6
            why.append(f"{ecart} an(s) d'écart")
            items.append(self._item(r, s, why))
        return items

    # -- enfants ---------------------------------------------------------
    def _enfants(self, c):
        if not c["by"]:
            return [], "Renseigne au moins l'année de naissance pour chercher les enfants."
        conjoints = [x for x in self.arbre.spouses(c["id"])]
        cc = [_ctx(x) for x in conjoints]
        if c["sexe"] == "F":
            familles = [(x, norm(x["nom"])) for x in conjoints if norm(x["nom"])]
            if not familles:
                return [], ("Les enfants portent en général le nom du père : "
                            "ajoute son conjoint pour chercher ses enfants.")
        else:
            autre = conjoints[0] if len(conjoints) == 1 else None
            familles = [(autre, c["nom_n"])]
        lo = c["by"] + (14 if c["sexe"] == "F" else 16)
        hi = c["by"] + (50 if c["sexe"] == "F" else 65)
        if c["dy"]:
            hi = min(hi, c["dy"] + (0 if c["sexe"] == "F" else 1))
        deps = _deps(c, *cc)
        codes = _codes(c, *cc)
        fuzzy, _ = self._settings()
        items, seen = [], set()
        for autre, nom_n in familles:
            alo, ahi = lo, hi
            if autre and year_of(autre["naiss_date"]):
                ay = year_of(autre["naiss_date"])
                if autre["sexe"] == "F":
                    alo, ahi = max(alo, ay + 14), min(ahi, ay + 50)
                else:
                    alo, ahi = max(alo, ay + 16), min(ahi, ay + 65)
            if alo > ahi:
                continue
            where, params = _nom_cond(nom_n, fuzzy)
            where += " AND d.an_n BETWEEN ? AND ?"
            params += [alo, ahi]
            if deps:
                w1, p1 = _in("d.dep_n", deps)
                w2, p2 = _in("d.dep_d", deps)
                where += f" AND ({w1} OR {w2})"
                params += p1 + p2
            if codes:
                wc, pc = _in("d.cn", sorted(codes))
                order, oparams = f"({wc}) DESC, (d.nom_n = ?) DESC, abs(d.an_n - ? - 30)", pc + [nom_n, c["by"]]
            else:
                order, oparams = "(d.nom_n = ?) DESC, abs(d.an_n - ? - 30)", [nom_n, c["by"]]
            for r in self._query(where, params, order, oparams):
                if r["rkey"] in seen:
                    continue
                seen.add(r["rkey"])
                s, why = 15, []
                if r["nom_n"] != nom_n:
                    s -= 15
                    why.append(f"nom proche ({r['nom']})")
                if r["cn"] in codes:
                    s += 35
                    why.append("né(e) dans une commune de la famille")
                elif r["dep_n"] in deps:
                    s += 12
                    why.append("né(e) dans le même département")
                g = r["an_n"] - c["by"]
                s += _ecart_parent(g, why)
                if c["prenoms"] and set(c["prenoms"]) & set(r["prenoms_n"].split()):
                    s += 8
                    why.append("prénom transmis")
                if autre:
                    why.append(f"autre parent : {autre['prenoms']} {autre['nom']}".strip())
                items.append(self._item(r, s, why,
                                        autre_parent_id=autre["id"] if autre else None))
        return items

