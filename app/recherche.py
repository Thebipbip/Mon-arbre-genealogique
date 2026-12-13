"""Recherche avancée dans l'arbre et statistiques par branche."""
from collections import Counter

from .analyses import Donnees
from .textutil import dep_of, norm, year_of


def _yr(p, *cles):
    for k in cles:
        y = year_of(p.get(k) or "")
        if y:
            return y
    return None


def _commune(lieu):
    return (lieu or "").split(" (")[0].strip()


def recherche(arbre, c):
    """Critères (tous facultatifs) : nom, prenom, sexe, ne_min, ne_max, mort_min, mort_max, lieu,
    lieu_type (tout|naissance|deces|mariage|domicile|inhumation|bapteme), dep, profession,
    photo (oui|non), sources (aucune|incomplet), insee (oui|non), vivant (oui)."""
    D = Donnees(arbre)
    c = {k: (v.strip() if isinstance(v, str) else v) for k, v in (c or {}).items() if v not in (None, "")}
    ev_by = {}
    for e in D.events:
        ev_by.setdefault(e["person_id"], []).append(e)
    unions_by = {}
    for u in D.unions:
        unions_by.setdefault(u["p1"], []).append(u)
        unions_by.setdefault(u["p2"], []).append(u)
    sans_src = None
    if c.get("sources"):
        from .sourcage import filtre
        sans_src = filtre(arbre, "aucune" if c["sources"] == "aucune" else "incomplet")
    nom_q, pre_q = norm(c.get("nom", "")), norm(c.get("prenom", ""))
    lieu_q, prof_q = norm(c.get("lieu", "")), norm(c.get("profession", ""))
    lt = c.get("lieu_type", "tout")
    dep_q = (c.get("dep") or "").upper()
    out = []
    for p in D.p.values():
        if p.get("placeholder"):
            continue
        if nom_q and nom_q not in norm(f"{p['nom']} {p.get('nom_usage') or ''}"):
            continue
        if pre_q and not any(w.startswith(pre_q) for w in norm(f"{p['prenoms']} {p.get('autres_prenoms') or ''} {p.get('surnom') or ''}").split()):
            continue
        if c.get("sexe") and p.get("sexe") != c["sexe"]:
            continue
        yn = _yr(p, "naiss_date", "bapt_date")
        yd = _yr(p, "deces_date", "inhum_date")
        if c.get("ne_min") and not (yn and yn >= int(c["ne_min"])):
            continue
        if c.get("ne_max") and not (yn and yn <= int(c["ne_max"])):
            continue
        if c.get("mort_min") and not (yd and yd >= int(c["mort_min"])):
            continue
        if c.get("mort_max") and not (yd and yd <= int(c["mort_max"])):
            continue
        lieux = []
        if lt in ("tout", "naissance"):
            lieux.append((p.get("naiss_lieu"), p.get("naiss_code")))
        if lt in ("tout", "bapteme"):
            lieux.append((p.get("bapt_lieu"), p.get("bapt_code")))
        if lt in ("tout", "deces"):
            lieux.append((p.get("deces_lieu"), p.get("deces_code")))
        if lt in ("tout", "inhumation"):
            lieux.append((p.get("inhum_lieu"), p.get("inhum_code")))
        if lt in ("tout", "mariage"):
            lieux += [(u.get("mariage_lieu"), u.get("mariage_code")) for u in unions_by.get(p["id"], [])]
        if lt in ("tout", "domicile"):
            lieux += [(e["lieu"], e["lieu_code"]) for e in ev_by.get(p["id"], [])]
        lieux = [(l, cd) for l, cd in lieux if l]
        if lieu_q and not any(lieu_q in norm(l) for l, _ in lieux):
            continue
        if dep_q and not any((dep_of(cd) if cd else "") == dep_q or f"({dep_q}" in (l or "") for l, cd in lieux):
            continue
        profs = [e["valeur"] for e in ev_by.get(p["id"], []) if e["type"] == "profession" and e["valeur"]]
        if prof_q and not any(prof_q in norm(x) for x in profs):
            continue
        if c.get("photo") == "oui" and not D.n_photos.get(p["id"]):
            continue
        if c.get("photo") == "non" and D.n_photos.get(p["id"]):
            continue
        if sans_src is not None and p["id"] not in sans_src:
            continue
        if c.get("insee") == "oui" and not p.get("insee_key"):
            continue
        if c.get("insee") == "non" and p.get("insee_key"):
            continue
        out.append({"id": p["id"], "nom": p["nom"], "prenoms": p["prenoms"], "sexe": p.get("sexe") or "",
                    "naissance": yn, "deces": yd, "lieu": p.get("naiss_lieu") or p.get("deces_lieu") or "",
                    "professions": ", ".join(dict.fromkeys(profs))})
    out.sort(key=lambda r: (norm(r["nom"]), norm(r["prenoms"]), r["naissance"] or 0))
    return {"total": len(out), "resultats": out[:2000]}


def csv_resultats(res):
    lignes = ["Nom;Prénoms;Sexe;Naissance;Décès;Lieu;Professions"]
    for r in res["resultats"]:
        lignes.append(";".join(str(x or "").replace(";", ",") for x in
                               (r["nom"], r["prenoms"], r["sexe"], r["naissance"], r["deces"], r["lieu"], r["professions"])))
    return "﻿" + "\r\n".join(lignes) + "\r\n"


# -- statistiques par branche ------------------------------------------------
NOMS_BRANCHES = {
    2: [("pere", "Branche paternelle"), ("mere", "Branche maternelle")],
    4: [("pp", "Grand-père paternel"), ("pm", "Grand-mère paternelle"),
        ("mp", "Grand-père maternel"), ("mm", "Grand-mère maternelle")],
}


def stats_branches(arbre, pid, niveau=2):
    D = Donnees(arbre)
    pid = int(pid)
    if pid not in D.p:
        raise ValueError("Personne introuvable")
    p = D.p[pid]
    pere, mere = p.get("pere_id"), p.get("mere_id")
    if int(niveau) == 4:
        def gp(x, k):
            return (D.p.get(x) or {}).get(k) if x else None
        racines = [gp(pere, "pere_id"), gp(pere, "mere_id"), gp(mere, "pere_id"), gp(mere, "mere_id")]
        noms = NOMS_BRANCHES[4]
    else:
        racines, noms = [pere, mere], NOMS_BRANCHES[2]
    ev_by = {}
    for e in D.events:
        ev_by.setdefault(e["person_id"], []).append(e)
    branches = []
    for (cle, lib), r in zip(noms, racines):
        if not r or r not in D.p:
            branches.append({"cle": cle, "libelle": lib, "racine": None, "n": 0})
            continue
        # ancêtres de la racine (racine comprise), avec leur génération
        gen, pile = {r: 1}, [r]
        while pile:
            x = pile.pop()
            for q in D.parents(x):
                if q not in gen:
                    gen[q] = gen[x] + 1
                    pile.append(q)
        pers = [D.p[i] for i in gen]
        nes = [_yr(x, "naiss_date", "bapt_date") for x in pers]
        nes = [y for y in nes if y]
        communes = Counter(_commune(x.get("naiss_lieu") or x.get("bapt_lieu")) for x in pers
                           if x.get("naiss_lieu") or x.get("bapt_lieu"))
        deps = Counter()
        for x in pers:
            code, lieu = x.get("naiss_code") or x.get("bapt_code"), x.get("naiss_lieu") or x.get("bapt_lieu") or ""
            d = dep_of(code) if code else (lieu.rsplit("(", 1)[1].rstrip(")")[:2] if "(" in lieu else "")
            if d:
                deps[d] += 1
        noms_c = Counter((x.get("nom") or "").upper() for x in pers if x.get("nom"))
        profs = Counter(e["valeur"].strip().lower() for x in pers for e in ev_by.get(x["id"], [])
                        if e["type"] == "profession" and e["valeur"])
        ages = [yd - yn for x in pers for yn, yd in [(_yr(x, "naiss_date", "bapt_date"), _yr(x, "deces_date", "inhum_date"))]
                if yn and yd and 0 <= yd - yn <= 110]
        avec_src = sum(1 for x in pers if D.n_citations.get(x["id"]))
        top = lambda c, n=6: [{"label": k, "n": v} for k, v in c.most_common(n)]  # noqa: E731
        branches.append({
            "cle": cle, "libelle": lib, "racine": {"id": r, "nom": f"{D.p[r].get('prenoms') or ''} {D.p[r].get('nom') or ''}".strip()},
            "n": len(pers), "generations": max(gen.values()), "periode": [min(nes), max(nes)] if nes else None,
            "esperance": round(sum(ages) / len(ages)) if ages else None, "sources_pct": round(100 * avec_src / len(pers)),
            "communes": top(communes), "departements": top(deps), "noms": top(noms_c), "professions": top(profs),
            "plus_ancien": (lambda x: {"id": x["id"], "nom": f"{x.get('prenoms') or ''} {x.get('nom') or ''}".strip(),
                                       "annee": _yr(x, "naiss_date", "bapt_date")})(
                min(pers, key=lambda x: _yr(x, "naiss_date", "bapt_date") or 9999)) if nes else None,
        })
    return {"personne": {"id": pid, "nom": f"{p.get('prenoms') or ''} {p.get('nom') or ''}".strip()},
            "niveau": int(niveau), "branches": branches}
