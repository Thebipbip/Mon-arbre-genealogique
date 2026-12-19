"""Frise chronologique d'une vie : événements personnels et familiaux, périodes (professions,
domiciles) et grands événements historiques de l'époque, avec l'âge de la personne."""
from datetime import date

from .textutil import date_tuple, iso_to_display, year_of

# Repères historiques (France). (début, fin, titre, détail)
HISTOIRE = [
    (1789, 1799, "Révolution française", "États généraux, abolition des privilèges, République en 1792"),
    (1792, 1792, "État civil laïc", "Les mairies tiennent les registres (fin des registres paroissiaux officiels)"),
    (1793, 1805, "Calendrier républicain", "Dates des actes en an I, an II… (vendémiaire, brumaire…)"),
    (1804, 1815, "Premier Empire", "Napoléon Ier ; guerres napoléoniennes, conscription"),
    (1815, 1830, "Restauration", "Retour des Bourbons (Louis XVIII, Charles X)"),
    (1830, 1848, "Monarchie de Juillet", "Louis-Philippe ; débuts de l'industrialisation"),
    (1832, 1832, "Choléra", "Grande épidémie de choléra"),
    (1846, 1847, "Crise des subsistances", "Mauvaises récoltes, disette"),
    (1848, 1852, "IIe République", "Suffrage universel masculin, abolition de l'esclavage"),
    (1852, 1870, "Second Empire", "Napoléon III ; chemins de fer, grands travaux"),
    (1870, 1871, "Guerre franco-prussienne", "Défaite, perte de l'Alsace-Moselle, Commune de Paris"),
    (1872, 1872, "Service militaire universel", "Registres matricules dans chaque département"),
    (1882, 1882, "École gratuite, laïque et obligatoire", "Lois Jules Ferry"),
    (1905, 1905, "Séparation des Églises et de l'État", ""),
    (1914, 1918, "Première Guerre mondiale", "Mobilisation générale le 2 août 1914"),
    (1918, 1919, "Grippe espagnole", "Pandémie très meurtrière"),
    (1936, 1936, "Front populaire", "Premiers congés payés"),
    (1939, 1945, "Seconde Guerre mondiale", "Occupation à partir de 1940 ; exode de mai-juin 1940"),
    (1944, 1945, "Libération", ""),
    (1945, 1945, "Sécurité sociale", ""),
    (1954, 1962, "Guerre d'Algérie", "Rappel des appelés du contingent"),
    (1958, 1958, "Ve République", ""),
    (1968, 1968, "Mai 68", ""),
    (1981, 1981, "Abolition de la peine de mort", ""),
    (2002, 2002, "Passage à l'euro", ""),
]


def _age(naiss, d):
    """Âge en années révolues entre deux dates ISO partielles (None si impossible)."""
    yn, mn, dn = date_tuple(naiss or "")
    y, m, dd = date_tuple(d or "")
    if not yn or not y:
        return None
    a = y - yn
    if mn and m and (m, dd or 0) < (mn, dn or 0):
        a -= 1
    return max(a, 0)


def _nom(p):
    return f"{p.get('prenoms') or ''} {p.get('nom') or ''}".strip()


def frise(arbre, pid):
    p = arbre.raw(pid)
    if not p:
        raise ValueError("Personne introuvable")
    naiss = p["naiss_date"] or p.get("bapt_date") or ""
    fem = p.get("sexe") == "F"
    e_ = "e" if fem else ""
    evs = []

    def ev(d, titre, cat, detail="", lien=None, lieu=""):
        if not d:
            return
        evs.append({"date": d, "date_aff": iso_to_display(d), "annee": year_of(d), "titre": titre,
                    "categorie": cat, "detail": detail, "lieu": lieu or "", "lien_id": lien,
                    "age": _age(naiss, d)})

    ev(p["naiss_date"], f"Naissance", "perso", lieu=p["naiss_lieu"])
    ev(p.get("bapt_date"), "Baptême", "perso", lieu=p.get("bapt_lieu"))
    pere, mere = arbre.parents(pid)
    for par, lib in ((pere, "père"), (mere, "mère")):
        if par:
            ev(par["deces_date"], f"Décès de son {lib}" if lib == "père" else "Décès de sa mère", "famille",
               _nom(par), par["id"], par["deces_lieu"])
    for u in arbre._q("SELECT * FROM unions WHERE p1 = ? OR p2 = ?", (pid, pid)):
        c = arbre.raw(u["p2"] if u["p1"] == pid else u["p1"])
        if not c:
            continue
        ev(u["mariage_date"], f"Mariage avec {_nom(c)}", "perso", lien=c["id"], lieu=u["mariage_lieu"])
        ev(u["divorce_date"], f"Divorce d'avec {_nom(c)}", "perso", lien=c["id"], lieu=u["divorce_lieu"])
        ev(c["deces_date"], f"Décès de {'son époux' if c.get('sexe') == 'M' else 'son épouse' if c.get('sexe') == 'F' else 'son conjoint'}",
           "famille", _nom(c), c["id"], c["deces_lieu"])
    for enf in arbre.children(pid):
        d = enf["naiss_date"] or enf.get("bapt_date")
        ev(d, f"Naissance de {'sa fille' if enf.get('sexe') == 'F' else 'son fils' if enf.get('sexe') == 'M' else 'son enfant'} "
           f"{enf.get('prenoms') or ''}".strip(), "famille", _nom(enf), enf["id"], enf["naiss_lieu"])
        if enf["deces_date"] and (not p["deces_date"] or enf["deces_date"] <= p["deces_date"]):
            ev(enf["deces_date"], f"Décès de {enf.get('prenoms') or 'son enfant'}", "famille", _nom(enf), enf["id"])
    for fr in arbre.siblings(pid):
        d = fr["naiss_date"]
        if d and naiss and d > naiss:
            demi = (fr["pere_id"] or None) != (p["pere_id"] or None) or (fr["mere_id"] or None) != (p["mere_id"] or None)
            ev(d, f"Naissance de {'sa ' + ('demi-' if demi else '') + 'sœur' if fr.get('sexe') == 'F' else 'son ' + ('demi-' if demi else '') + 'frère' if fr.get('sexe') == 'M' else ''} "
               f"{fr.get('prenoms') or ''}".strip(), "famille", _nom(fr), fr["id"], fr["naiss_lieu"])
    ev(p["deces_date"], "Décès", "perso", lieu=p["deces_lieu"])
    ev(p.get("inhum_date"), "Inhumation", "perso", lieu=p.get("inhum_lieu"))

    periodes = []
    for e in arbre._q("SELECT * FROM events WHERE person_id = ? ORDER BY date_debut", (pid,)):
        y1, y2 = year_of(e["date_debut"] or ""), year_of(e["date_fin"] or "")
        if not (y1 or y2):
            continue
        periodes.append({"type": e["type"], "titre": e["valeur"] or ("Domicile" if e["type"] == "domicile" else "Profession"),
                         "lieu": e["lieu"] or "", "debut": y1 or y2, "fin": y2, "age": _age(naiss, e["date_debut"])})

    evs.sort(key=lambda x: (x["date"], x["categorie"] != "perso"))
    yn = year_of(naiss)
    yd = year_of(p["deces_date"] or p.get("inhum_date") or "")
    annees = [x["annee"] for x in evs if x["annee"]] + [x["debut"] for x in periodes] + \
             [x["fin"] for x in periodes if x["fin"]]
    debut = yn or (min(annees) if annees else None)
    vivant_possible = not yd and yn and date.today().year - yn < 105
    fin = yd or (date.today().year if vivant_possible else (max(annees) if annees else None))
    if debut is None or fin is None:
        raise ValueError("Ajoute au moins une date (naissance, décès ou autre) pour afficher la frise")
    fin = max(fin, debut + 1)
    for i, x in enumerate(periodes):
        x["fin_aff"] = x["fin"]
        if not x["fin"]:  # « depuis » : jusqu'au suivant du même type, sinon jusqu'à la fin de vie
            suiv = [y["debut"] for y in periodes[i + 1:] if y["type"] == x["type"] and y["debut"] > (x["debut"] or 0)]
            x["fin"] = min(suiv) if suiv else fin
    hist = [{"debut": a, "fin": b, "titre": t, "detail": d, "age": (a - yn) if yn else None}
            for a, b, t, d in HISTOIRE if b >= debut and a <= fin]
    return {"personne": {"id": pid, "nom": _nom(p), "sexe": p.get("sexe") or "", "debut": debut, "fin": fin,
                         "vivant": bool(vivant_possible), "accord": e_},
            "evenements": evs, "periodes": periodes, "histoire": hist}


def frise_arbre(arbre, sosa=None):
    """Frise de tout l'arbre : une ligne de vie par personne datée, avec les mariages,
    la génération Sosa quand elle est connue et les repères historiques couvrant la période."""
    sosa = sosa or {}
    an_actuel = date.today().year
    mariages = {}
    for u in arbre._q("SELECT p1, p2, mariage_date FROM unions WHERE mariage_date IS NOT NULL AND mariage_date <> ''"):
        y = year_of(u["mariage_date"])
        if y:
            for q in (u["p1"], u["p2"]):
                if q:
                    mariages.setdefault(q, []).append(y)
    lignes, sans = [], 0
    for p in arbre._q("SELECT * FROM persons"):
        yn = year_of(p["naiss_date"] or p.get("bapt_date") or "")
        yd = year_of(p["deces_date"] or p.get("inhum_date") or "")
        if not yn and not yd:
            sans += 1
            continue
        debut_estime = fin_estimee = False
        vivant = False
        if not yn:
            yn, debut_estime = yd - 60, True
        if not yd:
            if an_actuel - yn < 105:
                yd, vivant = an_actuel, True
            else:
                yd, fin_estimee = yn + 60, True
        nums = sosa.get(p["id"]) or []
        lignes.append({"id": p["id"], "nom": p.get("nom") or "", "prenoms": p.get("prenoms") or "",
                       "sexe": p.get("sexe") or "", "debut": yn, "fin": max(yd, yn + 1),
                       "debut_estime": debut_estime, "fin_estimee": fin_estimee, "vivant": vivant,
                       "mariages": sorted(set(mariages.get(p["id"], []))),
                       "sosa": nums[0] if nums else None,
                       "generation": (nums[0].bit_length() if nums else None)})
    if not lignes:
        raise ValueError("Aucune personne n'a de date : ajoute au moins une naissance ou un décès")
    debut = min(x["debut"] for x in lignes)
    fin = max(x["fin"] for x in lignes)
    hist = [{"debut": a, "fin": b, "titre": t, "detail": d} for a, b, t, d in HISTOIRE if b >= debut and a <= fin]
    return {"lignes": lignes, "sans_date": sans, "debut": debut, "fin": fin, "histoire": hist}
