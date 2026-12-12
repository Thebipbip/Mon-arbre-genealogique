"""Analyses de l'arbre : contrôle de cohérence, statistiques et calcul de parenté.

API publique (toutes reçoivent un objet ``Arbre``) :
- ``coherence(arbre)`` → liste d'alertes triées (erreurs d'abord) ;
- ``statistiques(arbre)`` → dictionnaire prêt à afficher ;
- ``parente(arbre, a, b)`` → lien de parenté de b vis-à-vis de a.

Les dates sont en ISO partiel ('AAAA', 'AAAA-MM', 'AAAA-MM-JJ'). Chaque date est
convertie en intervalle [plus tôt possible, plus tard possible] : une alerte n'est
émise que si l'incohérence est vraie pour toutes les valeurs possibles de cet intervalle.
"""
import calendar
import re
from collections import Counter, defaultdict, deque
from datetime import date

from .textutil import dep_of, norm, year_of

GRAVITES = ("erreur", "attention", "info")

# ---------------------------------------------------------------------------
# Dates partielles
# ---------------------------------------------------------------------------


def bornes(iso):
    """'1921' → (1921-01-01, 1921-12-31) ; '1921-05' → (1er, 31 mai) ; '' → None."""
    if not iso or not isinstance(iso, str):
        return None
    m = re.fullmatch(r"(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?", iso.strip())
    if not m:
        return None
    y, mo, d = (int(x) if x else None for x in m.groups())
    try:
        if mo is None:
            return date(y, 1, 1), date(y, 12, 31)
        if d is None:
            return date(y, mo, 1), date(y, mo, calendar.monthrange(y, mo)[1])
        x = date(y, mo, d)
        return x, x
    except ValueError:
        return None


def precise(iso):
    """Vrai si la date est connue au jour près."""
    b = bornes(iso)
    return bool(b) and b[0] == b[1]


def plus_ans(d, n):
    """Ajoute n années (le 29 février devient le 28 si besoin)."""
    try:
        return d.replace(year=d.year + n)
    except ValueError:
        return d.replace(year=d.year + n, day=28)


def plus_mois(d, n):
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def apres(a, b):
    """a est certainement postérieure à b (a, b : bornes)."""
    return bool(a and b) and a[0] > b[1]


def age_exact(d1, d2):
    """Âge révolu entre deux dates."""
    return d2.year - d1.year - ((d2.month, d2.day) < (d1.month, d1.day))


def age_certain(naiss, autre):
    """(âge minimal, âge maximal) possibles entre deux bornes, ou None."""
    if not naiss or not autre:
        return None
    return age_exact(naiss[1], autre[0]), age_exact(naiss[0], autre[1])


def ans_entre(a, b):
    """Âge approximatif en années décimales entre deux bornes (milieux des intervalles)."""
    ma = a[0] + (a[1] - a[0]) / 2
    mb = b[0] + (b[1] - b[0]) / 2
    return (mb - ma).days / 365.2425


# ---------------------------------------------------------------------------
# Chargement des données en mémoire
# ---------------------------------------------------------------------------


class Donnees:
    """Copie en mémoire de l'arbre (une seule lecture SQL par table)."""

    def __init__(self, arbre):
        self.arbre = arbre
        self.p = {r["id"]: r for r in arbre._q("SELECT * FROM persons")}
        self.unions = arbre._q("SELECT * FROM unions")
        self.events = arbre._q("SELECT * FROM events")
        self.n_citations = Counter(r["person_id"] for r in arbre._q("SELECT person_id FROM citations"))
        self.n_photos = Counter(r["person_id"] for r in arbre._q(
            "SELECT person_id FROM media WHERE type = 'photo'"))
        self.enfants = defaultdict(list)
        for p in self.p.values():
            for k in ("pere_id", "mere_id"):
                if p.get(k) in self.p:
                    self.enfants[p[k]].append(p["id"])
        self.conjoints = defaultdict(set)
        self.union_de = {}
        for u in self.unions:
            if u["p1"] in self.p and u["p2"] in self.p:
                self.conjoints[u["p1"]].add(u["p2"])
                self.conjoints[u["p2"]].add(u["p1"])
                self.union_de[frozenset((u["p1"], u["p2"]))] = u
        for p in self.p.values():  # parents d'un même enfant = conjoints implicites
            if p.get("pere_id") in self.p and p.get("mere_id") in self.p:
                self.conjoints[p["pere_id"]].add(p["mere_id"])
                self.conjoints[p["mere_id"]].add(p["pere_id"])

    def parents(self, pid):
        p = self.p.get(pid) or {}
        return [x for x in (p.get("pere_id"), p.get("mere_id")) if x in self.p]

    def b(self, pid, champ):
        p = self.p.get(pid)
        return bornes(p.get(champ) or "") if p else None

    def nom(self, pid):
        p = self.p.get(pid) or {}
        n = f"{(p.get('prenoms') or '').split(' ')[0]} {p.get('nom') or ''}".strip()
        return n or f"Personne n°{pid}"

    def resume(self, pid):
        p = self.p.get(pid)
        if not p:
            return None
        try:
            return self.arbre.summary(p)
        except Exception:  # noqa: BLE001
            return {"id": pid, "nom": p.get("nom"), "prenoms": p.get("prenoms"),
                    "sexe": p.get("sexe"), "dates": ""}


# ---------------------------------------------------------------------------
# 1) Contrôle de cohérence
# ---------------------------------------------------------------------------


def coherence(arbre, aujourd_hui=None):
    """Renvoie la liste des alertes {gravite, person_id, autre_id, message, champ}.

    Les alertes sont triées par gravité (erreur, attention, info) puis par nom.
    ``aujourd_hui`` (date) sert aux tests.
    """
    D = arbre if isinstance(arbre, Donnees) else Donnees(arbre)
    today = aujourd_hui or date.today()
    out = []

    def alerte(g, pid, msg, champ, autre=None):
        out.append({"gravite": g, "person_id": pid, "autre_id": autre, "message": msg,
                    "champ": champ, "nom": D.nom(pid), "autre_nom": D.nom(autre) if autre else None})

    for pid, p in D.p.items():
        n, d = D.b(pid, "naiss_date"), D.b(pid, "deces_date")
        bp, inh = D.b(pid, "bapt_date"), D.b(pid, "inhum_date")
        fin_vie = d or inh
        if apres(n, d):
            alerte("erreur", pid, "Naissance postérieure au décès.", "naiss_date")
        if apres(n, bp):
            alerte("erreur", pid, "Baptême antérieur à la naissance.", "bapt_date")
        elif n and bp and bp[0] > plus_ans(n[1], 10):
            alerte("attention", pid, f"Baptême plus de 10 ans après la naissance "
                   f"({age_exact(n[1], bp[0])} ans au moins).", "bapt_date")
        if apres(d, inh):
            alerte("erreur", pid, "Inhumation antérieure au décès.", "inhum_date")
        elif d and inh and precise(p["deces_date"]) and precise(p.get("inhum_date")):
            ecart = (inh[0] - d[0]).days
            if ecart > 30:
                alerte("attention", pid, f"Inhumation {ecart} jours après le décès.", "inhum_date")
        if n and fin_vie:
            a = age_certain(n, fin_vie)
            if a and a[0] > 110:
                alerte("attention", pid, f"Âge au décès supérieur à 110 ans ({a[0]} ans).", "deces_date")
        elif n and not fin_vie and n[1] < plus_ans(today, -120):
            e = {"F": "e", "M": ""}.get(p.get("sexe"), "(e)")
            alerte("info", pid, f"Né{e} il y a plus de 120 ans sans date de décès : probablement "
                   f"décédé{e} (à compléter).", "deces_date")

        # parents
        for role, age_min, age_max in (("pere_id", 13, 80), ("mere_id", 12, 55)):
            par = p.get(role)
            if par not in D.p:
                continue
            P = D.p[par]
            libelle = "Le père" if role == "pere_id" else "La mère"
            if role == "pere_id" and P.get("sexe") == "F":
                alerte("erreur", pid, f"Le père ({D.nom(par)}) est enregistré de sexe féminin.",
                       "pere_id", par)
            if role == "mere_id" and P.get("sexe") == "M":
                alerte("erreur", pid, f"La mère ({D.nom(par)}) est enregistrée de sexe masculin.",
                       "mere_id", par)
            pn, pd = D.b(par, "naiss_date"), D.b(par, "deces_date")
            if n and pn:
                if apres(pn, n):
                    alerte("erreur", pid, f"{libelle} ({D.nom(par)}) est né(e) après l'enfant.",
                           "naiss_date", par)
                elif n[1] < plus_ans(pn[0], age_min):
                    alerte("erreur", pid, f"{libelle} ({D.nom(par)}) avait moins de {age_min} ans "
                           f"à la naissance.", "naiss_date", par)
                elif n[0] > plus_ans(pn[1], age_max):
                    alerte("attention", pid, f"{libelle} ({D.nom(par)}) avait plus de {age_max} ans "
                           f"à la naissance ({age_exact(pn[1], n[0])} ans au moins).", "naiss_date", par)
            if n and pd:
                if role == "mere_id" and apres(n, pd):
                    alerte("erreur", pid, f"Naissance après le décès de la mère ({D.nom(par)}).",
                           "naiss_date", par)
                if role == "pere_id":
                    if n[0] > plus_ans(pd[1], 1):
                        alerte("erreur", pid, f"Naissance plus d'un an après le décès du père "
                               f"({D.nom(par)}).", "naiss_date", par)
                    elif n[0] > plus_mois(pd[1], 9):
                        alerte("attention", pid, f"Naissance plus de 9 mois après le décès du père "
                               f"({D.nom(par)}).", "naiss_date", par)

        # professions / domiciles
    for e in D.events:
        pid = e["person_id"]
        if pid not in D.p:
            continue
        lib = "Profession" if e["type"] == "profession" else "Domicile"
        quoi = f"{lib} « {e.get('valeur') or e.get('lieu') or ''} »"
        deb, fin = bornes(e.get("date_debut") or ""), bornes(e.get("date_fin") or "")
        if apres(deb, fin):
            alerte("erreur", pid, f"{quoi} : date de début postérieure à la date de fin.", e["type"])
        n, d = D.b(pid, "naiss_date"), D.b(pid, "deces_date") or D.b(pid, "inhum_date")
        if apres(deb or fin, d):
            alerte("attention", pid, f"{quoi} : date postérieure au décès.", e["type"])
        elif apres(n, fin or deb):
            alerte("attention", pid, f"{quoi} : date antérieure à la naissance.", e["type"])

    # unions
    for u in D.unions:
        a, b = u["p1"], u["p2"]
        if a not in D.p or b not in D.p:
            continue
        m, dv = bornes(u.get("mariage_date") or ""), bornes(u.get("divorce_date") or "")
        if apres(m, dv):
            alerte("erreur", a, f"Divorce antérieur au mariage avec {D.nom(b)}.", "divorce_date", b)
        for x, y in ((a, b), (b, a)):
            xn, xd = D.b(x, "naiss_date"), D.b(x, "deces_date")
            if m and xn and m[1] < plus_ans(xn[0], 14):
                alerte("attention", x, f"Mariage avec {D.nom(y)} avant l'âge de 14 ans.",
                       "mariage_date", y)
            if apres(m, xd):
                alerte("erreur", x, f"Mariage avec {D.nom(y)} postérieur à son décès.", "mariage_date", y)
            if apres(dv, xd):
                alerte("attention", x, f"Divorce d'avec {D.nom(y)} postérieur à son décès.",
                       "divorce_date", y)

    # fratries : naissances à moins de 9 mois d'écart (même mère)
    fratries = defaultdict(list)
    for pid, p in D.p.items():
        if p.get("mere_id") in D.p:
            fratries[("m", p["mere_id"])].append(pid)
        elif p.get("pere_id") in D.p:
            fratries[("p", p["pere_id"])].append(pid)
    for ids in fratries.values():
        dates = sorted((D.b(i, "naiss_date")[0], i) for i in ids if precise(D.p[i]["naiss_date"]))
        for (d1, i1), (d2, i2) in zip(dates, dates[1:]):
            ecart = (d2 - d1).days
            if 2 < ecart and d2 < plus_mois(d1, 9):
                alerte("attention", i2, f"Né(e) {ecart} jours seulement après {D.nom(i1)} "
                       f"(même fratrie).", "naiss_date", i1)

    # boucles généalogiques
    etat = {}
    for depart in D.p:
        if depart in etat:
            continue
        pile = [(depart, iter(D.parents(depart)))]
        etat[depart] = 1
        chemin = [depart]
        while pile:
            noeud, it = pile[-1]
            suivant = next(it, None)
            if suivant is None:
                etat[noeud] = 2
                pile.pop()
                chemin.pop()
                continue
            if etat.get(suivant) == 1:
                cycle = chemin[chemin.index(suivant):]
                noms = " → ".join(D.nom(i) for i in cycle + [suivant])
                alerte("erreur", suivant, f"Boucle généalogique : la personne est son propre "
                       f"ancêtre ({noms}).", "parents", cycle[-1] if len(cycle) > 1 else None)
            elif suivant not in etat:
                etat[suivant] = 1
                pile.append((suivant, iter(D.parents(suivant))))
                chemin.append(suivant)

    # doublons probables
    groupes = defaultdict(list)
    for pid, p in D.p.items():
        y = year_of(p.get("naiss_date") or "")
        prem = norm((p.get("prenoms") or "").split(" ")[0] if p.get("prenoms") else "")
        if y and p.get("nom") and prem:
            groupes[(norm(p["nom"]), prem)].append((y, pid))
    for lst in groupes.values():
        lst.sort()
        for i, (y1, i1) in enumerate(lst):
            proches = [(y2, i2) for y2, i2 in lst[i + 1:i + 12] if y2 - y1 <= 1]
            if len(proches) > 5:  # homonymes très fréquents : on ne signale pas
                continue
            for y2, i2 in proches:
                alerte("attention", i2, f"Doublon probable avec {D.nom(i1)} (même nom, même prénom, "
                       f"né(e) en {y1}).", "identite", i1)

    # lieux sans code INSEE
    noms_champs = {"naiss": "naissance", "bapt": "baptême", "deces": "décès", "inhum": "inhumation"}
    manquants = defaultdict(list)
    for pid, p in D.p.items():
        for k, lib in noms_champs.items():
            if (p.get(f"{k}_lieu") or "").strip() and not (p.get(f"{k}_code") or "").strip():
                manquants[pid].append(f"{lib} ({p[k + '_lieu']})")
    for u in D.unions:
        if (u.get("mariage_lieu") or "").strip() and not (u.get("mariage_code") or "").strip() \
                and u["p1"] in D.p:
            manquants[u["p1"]].append(f"mariage ({u['mariage_lieu']})")
    for e in D.events:
        if (e.get("lieu") or "").strip() and not (e.get("lieu_code") or "").strip() \
                and e["person_id"] in D.p:
            manquants[e["person_id"]].append(f"{e['type']} ({e['lieu']})")
    for pid, lst in manquants.items():
        alerte("info", pid, "Lieu saisi sans commune reconnue (code INSEE) : " + ", ".join(lst) + ".",
               "lieu")

    rang = {g: i for i, g in enumerate(GRAVITES)}
    out.sort(key=lambda a: (rang[a["gravite"]], norm(a["nom"]), a["person_id"]))
    return out


# ---------------------------------------------------------------------------
# 2) Statistiques
# ---------------------------------------------------------------------------

_MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.",
         "nov.", "déc."]
_RE_DEP = re.compile(r"\((\d{2,3}|2A|2B)\)\s*$")


def _siecle(y):
    s = (y - 1) // 100 + 1
    romain = ""
    for v, r in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
                 (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while s >= v:
            romain += r
            s -= v
    return f"{romain}e s."


def _top(counter, n=10):
    return [{"label": k, "n": v} for k, v in counter.most_common(n)]


def _moy(lst):
    return round(sum(lst) / len(lst), 1) if lst else None


def _pct(n, total):
    return round(100 * n / total) if total else 0


def statistiques(arbre):
    """Statistiques de l'arbre, prêtes à afficher (listes {label, n}, pourcentages…)."""
    D = arbre if isinstance(arbre, Donnees) else Donnees(arbre)
    P = [p for p in D.p.values()]
    total = len(P)
    sexes = Counter(p.get("sexe") if p.get("sexe") in ("M", "F") else "" for p in P)

    # générations : profondeur maximale d'ascendance (une personne seule = 1)
    prof = {}

    def profondeur(pid):
        pile, vus = [(pid, False)], set()
        while pile:
            x, fait = pile.pop()
            if x in prof:
                continue
            pars = [q for q in D.parents(x)]
            if fait:
                prof[x] = 1 + max((prof.get(q, 1) for q in pars), default=0)
                continue
            if x in vus:  # boucle : on coupe
                prof[x] = 1
                continue
            vus.add(x)
            pile.append((x, True))
            pile.extend((q, False) for q in pars if q not in prof and q not in vus)
        return prof[pid]

    generations = max((profondeur(i) for i in D.p), default=0)

    def a(p, k):
        return bool((p.get(k) or "").strip())

    complet = {
        "Date de naissance": _pct(sum(a(p, "naiss_date") for p in P), total),
        "Lieu de naissance": _pct(sum(a(p, "naiss_lieu") for p in P), total),
        "Date de décès": _pct(sum(a(p, "deces_date") for p in P), total),
        "Lieu de décès": _pct(sum(a(p, "deces_lieu") for p in P), total),
        "Photo": _pct(sum(bool(p.get("photo")) or D.n_photos[p["id"]] > 0 for p in P), total),
        "Sources": _pct(sum(D.n_citations[p["id"]] > 0 or (p.get("sources") not in (None, "", "{}"))
                            for p in P), total),
        "Deux parents connus": _pct(sum(len(D.parents(p["id"])) == 2 for p in P), total),
    }

    # espérance de vie (âge au décès) par siècle et par sexe
    vie = defaultdict(lambda: {"M": [], "F": [], "": []})
    ages = []
    for p in P:
        n, d = D.b(p["id"], "naiss_date"), D.b(p["id"], "deces_date") or D.b(p["id"], "inhum_date")
        if not n or not d or d[1] < n[0]:
            continue
        age = ans_entre(n, d)
        if 0 <= age <= 122:
            s = p.get("sexe") if p.get("sexe") in ("M", "F") else ""
            vie[n[0].year][s].append(age)
            ages.append((age, p["id"]))
    par_siecle = defaultdict(lambda: {"M": [], "F": [], "": []})
    for y, dct in vie.items():
        for s, lst in dct.items():
            par_siecle[(y - 1) // 100][s].extend(lst)
    esperance = []
    for s in sorted(par_siecle):
        d = par_siecle[s]
        tous = d["M"] + d["F"] + d[""]
        esperance.append({"label": _siecle(s * 100 + 1), "hommes": _moy(d["M"]), "femmes": _moy(d["F"]),
                          "ensemble": _moy(tous), "n": len(tous)})

    # âge au premier enfant
    premier = {"M": [], "F": []}
    for pid, enf in D.enfants.items():
        p = D.p[pid]
        n = D.b(pid, "naiss_date")
        dates = [D.b(e, "naiss_date") for e in enf]
        dates = [x for x in dates if x]
        if n and dates and p.get("sexe") in ("M", "F"):
            age = ans_entre(n, min(dates))
            if 10 <= age <= 90:
                premier[p["sexe"]].append(age)

    # âge au mariage
    mariage = {"M": [], "F": []}
    for u in D.unions:
        m = bornes(u.get("mariage_date") or "")
        if not m:
            continue
        for x in (u["p1"], u["p2"]):
            p, n = D.p.get(x), D.b(x, "naiss_date")
            if p and n and p.get("sexe") in ("M", "F"):
                age = ans_entre(n, m)
                if 10 <= age <= 100:
                    mariage[p["sexe"]].append(age)

    # nombre moyen d'enfants par couple
    couples = Counter()
    for u in D.unions:
        if u["p1"] in D.p and u["p2"] in D.p:
            couples[frozenset((u["p1"], u["p2"]))] += 0
    for p in P:
        if p.get("pere_id") in D.p and p.get("mere_id") in D.p:
            couples[frozenset((p["pere_id"], p["mere_id"]))] += 1
    enfants_couple = _moy(list(couples.values()))

    noms = Counter((p.get("nom") or "").strip().upper() for p in P if (p.get("nom") or "").strip())
    prenoms = {"M": Counter(), "F": Counter()}
    for p in P:
        pr = (p.get("prenoms") or "").replace(",", " ").split()
        if pr and p.get("sexe") in ("M", "F"):
            prenoms[p["sexe"]][pr[0].capitalize() if pr[0].isupper() else pr[0]] += 1
    professions = Counter()
    for e in D.events:
        if e["type"] == "profession" and (e.get("valeur") or "").strip() and e["person_id"] in D.p:
            v = e["valeur"].strip()
            professions[v[:1].upper() + v[1:].lower()] += 1
    communes, deps = Counter(), Counter()
    for p in P:
        lieu = (p.get("naiss_lieu") or "").strip()
        if lieu:
            communes[lieu] += 1
        dep = dep_of(p.get("naiss_code") or "")
        if not dep and lieu:
            m = _RE_DEP.search(lieu)
            dep = m.group(1) if m else ""
        if dep:
            deps[dep] += 1

    decennies = Counter()
    mois_n, mois_d = [0] * 12, [0] * 12
    for p in P:
        y = year_of(p.get("naiss_date") or "")
        if y:
            decennies[y // 10 * 10] += 1
        for champ, tab in (("naiss_date", mois_n), ("deces_date", mois_d)):
            v = p.get(champ) or ""
            if len(v) >= 7 and v[5:7].isdigit() and 1 <= int(v[5:7]) <= 12:
                tab[int(v[5:7]) - 1] += 1

    ages.sort(reverse=True)
    plus_ages = [dict(D.resume(pid) or {"id": pid}, age=int(age)) for age, pid in ages[:10]]

    return {
        "personnes": total,
        "hommes": sexes["M"], "femmes": sexes["F"], "inconnu": sexes[""],
        "generations": generations,
        "couples": len(couples),
        "completude": [{"label": k, "pct": v} for k, v in complet.items()],
        "esperance_vie": esperance,
        "age_moyen_deces": _moy([x for x, _ in ages]),
        "age_premier_enfant": {"pere": _moy(premier["M"]), "mere": _moy(premier["F"]),
                               "n_pere": len(premier["M"]), "n_mere": len(premier["F"])},
        "age_mariage": {"homme": _moy(mariage["M"]), "femme": _moy(mariage["F"]),
                        "n_homme": len(mariage["M"]), "n_femme": len(mariage["F"])},
        "enfants_par_couple": enfants_couple,
        "top_noms": _top(noms),
        "top_prenoms": {"M": _top(prenoms["M"]), "F": _top(prenoms["F"])},
        "top_professions": _top(professions),
        "top_communes": _top(communes),
        "top_departements": _top(deps),
        "naissances_decennie": [{"label": f"{k}", "n": decennies[k]}
                                for k in range(min(decennies, default=0), max(decennies, default=-10) + 10,
                                               10)] if decennies else [],
        "mois_naissance": [{"label": _MOIS[i], "n": v} for i, v in enumerate(mois_n)],
        "mois_deces": [{"label": _MOIS[i], "n": v} for i, v in enumerate(mois_d)],
        "plus_ages": plus_ages,
    }


# ---------------------------------------------------------------------------
# 3) Calcul de parenté
# ---------------------------------------------------------------------------


def _g(sexe, m, f, x=None):
    """Accord en genre : m si homme, f si femme, x (ou « m/f ») si inconnu."""
    if sexe == "M":
        return m
    if sexe == "F":
        return f
    return x if x is not None else f"{m} / {f}"


def _arriere(k):
    """k préfixes « arrière- » ; au-delà de 3 : « arrière (×k) »."""
    if k <= 0:
        return ""
    if k <= 3:
        return "arrière-" * k
    return f"arrière-(×{k})-"


def _cousin(n, s):
    """Cousins de même génération : n = générations jusqu'à l'ancêtre commun (≥ 2)."""
    if n == 2:
        return _g(s, "cousin germain", "cousine germaine", "cousin(e) germain(e)")
    if n == 3:
        return _g(s, "cousin issu de germain", "cousine issue de germain",
                  "cousin(e) issu(e) de germain")
    return _g(s, f"cousin au {n - 1}e degré", f"cousine au {n - 1}e degré",
              f"cousin(e) au {n - 1}e degré")


def _ascendant(k, s):
    if k == 1:
        return _g(s, "père", "mère", "parent")
    return _arriere(k - 2) + _g(s, "grand-père", "grand-mère", "grand-parent")


def _descendant(k, s):
    if k == 1:
        return _g(s, "fils", "fille", "enfant")
    return _arriere(k - 2) + _g(s, "petit-fils", "petite-fille", "petit-enfant")


def libelle_sang(ga, gb, s, demi=False, s_pivot=""):
    """Nom de ce qu'est b pour a (sexe s de b), ga/gb = générations jusqu'à l'ancêtre commun."""
    dm = "demi-" if demi else ""
    if ga == 0 and gb == 0:
        return "même personne"
    if ga == 0:
        return _descendant(gb, s)
    if gb == 0:
        return _ascendant(ga, s)
    if ga == 1 and gb == 1:
        return dm + _g(s, "frère", "sœur", "frère / sœur")
    if ga == 1:  # descendant d'un frère/sœur
        k = gb - 2
        if k == 0:
            return dm + _g(s, "neveu", "nièce", "neveu / nièce")
        return dm + _arriere(k - 1) + _g(s, "petit-neveu", "petite-nièce", "petit-neveu / petite-nièce")
    if gb == 1:  # frère/sœur d'un ascendant
        return dm + _arriere(ga - 3) + ("grand-" if ga >= 3 else "") + _g(s, "oncle", "tante", "oncle / tante")
    if ga == gb:
        return (dm if demi else "") + _cousin(ga, s)
    if ga == 3 and gb == 2:
        return dm + _g(s, "oncle", "tante", "oncle / tante") + " à la mode de Bretagne"
    if ga == 2 and gb == 3:
        return dm + _g(s, "neveu", "nièce", "neveu / nièce") + " à la mode de Bretagne"
    if gb == 2 and ga > 3:
        return dm + _arriere(ga - 4) + _g(s, "grand-oncle", "grand-tante", "grand-oncle / grand-tante") \
            + " à la mode de Bretagne"
    if ga == 2 and gb > 3:
        return dm + _arriere(gb - 4) + _g(s, "petit-neveu", "petite-nièce", "petit-neveu / petite-nièce") \
            + " à la mode de Bretagne"
    if ga > gb:  # b est cousin d'un ascendant de a
        anc = _ascendant(ga - gb, "")
        anc = {"parent": "d'un parent", "grand-parent": "d'un grand-parent"}.get(
            anc, f"d'un {anc}")
        return f"{dm}{_cousin(gb, s)} {anc}"
    # b est descendant d'un cousin de a
    return f"{dm}{_descendant(gb - ga, s)} d'un{'e' if s_pivot == 'F' else ''} {_cousin(ga, s_pivot)}"


def _ancetres(D, pid, limite=60):
    """{ancêtre: (distance, chemin depuis pid)} par parcours en largeur (pid inclus, distance 0)."""
    res = {pid: (0, [pid])}
    file = deque([pid])
    while file:
        x = file.popleft()
        dist, chemin = res[x]
        if dist >= limite:
            continue
        for q in D.parents(x):
            if q not in res:
                res[q] = (dist + 1, chemin + [q])
                file.append(q)
    return res


def _chemin_vers(D, depart, cible, eviter=frozenset(), limite=60):
    """Plus court chemin ascendant depart → cible (liste d'ids) sans passer par ``eviter``."""
    if depart == cible:
        return [depart]
    if depart in eviter:
        return None
    prec = {depart: None}
    file = deque([(depart, 0)])
    while file:
        x, dist = file.popleft()
        if dist >= limite:
            continue
        for q in D.parents(x):
            if q in prec or (q in eviter and q != cible):
                continue
            prec[q] = x
            if q == cible:
                ch = [q]
                while prec[ch[-1]] is not None:
                    ch.append(prec[ch[-1]])
                return ch[::-1]
            file.append((q, dist + 1))
    return None


def _liens_sang(D, a, b):
    """Liste des liens de sang entre a et b (le plus proche en premier).

    Un ancêtre commun C donne un lien distinct s'il existe un chemin a → C et un chemin b → C
    qui ne se croisent qu'en C (sinon le lien passe par un ancêtre commun plus proche).
    Deux ancêtres formant un couple au même endroit (père et mère) sont regroupés.
    """
    A, B = _ancetres(D, a), _ancetres(D, b)
    communs = set(A) & set(B)
    groupes = {}
    for c in communs:
        pa = A[c][1]
        pb = _chemin_vers(D, b, c, frozenset(pa[:-1]))
        if pb is None:
            pb = B[c][1]
            pa = _chemin_vers(D, a, c, frozenset(pb[:-1]))
            if pa is None:
                continue
        ga, gb = len(pa) - 1, len(pb) - 1
        xa = pa[-2] if ga else None
        xb = pb[-2] if gb else None
        groupes.setdefault((ga, gb, xa, xb), []).append((c, pa, pb))
    liens = []
    s = (D.p[b].get("sexe") or "")
    for (ga, gb, xa, xb), lst in groupes.items():
        lst.sort(key=lambda t: 0 if D.p[t[0]].get("sexe") == "M" else 1)
        c, pa, pb = lst[0]
        cs = [t[0] for t in lst]
        demi = False
        if ga and gb and len(cs) == 1:
            # demi-lien si les deux enfants de l'ancêtre ont chacun un autre parent connu, différent
            autre_a = [q for q in D.parents(xa) if q != c]
            autre_b = [q for q in D.parents(xb) if q != c]
            demi = bool(autre_a and autre_b and autre_a[0] != autre_b[0])
        pivot = pb[gb - ga] if 0 < ga < gb else None  # cousin de a dont b descend
        lib = libelle_sang(ga, gb, s, demi, D.p[pivot].get("sexe") if pivot else "")
        chemin = pa + list(reversed(pb))[1:]
        liens.append({"type": "sang", "lien": lib, "chemin": chemin, "ancetre_commun": cs,
                      "generations": [ga, gb], "degre": ga + gb, "demi": demi})
    liens.sort(key=lambda l: (l["degre"], max(l["generations"])))
    return liens


_ALLIANCE_VIA_CONJOINT_DE_B = {  # lien de sang de a vers le conjoint de b → lien de b
    "frère": ("beau-frère", "belle-sœur"), "sœur": ("beau-frère", "belle-sœur"),
    "demi-frère": ("beau-frère", "belle-sœur"), "demi-sœur": ("beau-frère", "belle-sœur"),
    "fils": ("gendre", "belle-fille"), "fille": ("gendre", "belle-fille"),
    "père": ("beau-père", "belle-mère"), "mère": ("beau-père", "belle-mère"),
    "petit-fils": ("petit-gendre", "petite-belle-fille"),
    "petite-fille": ("petit-gendre", "petite-belle-fille"),
    "oncle": ("oncle par alliance", "tante par alliance"),
    "tante": ("oncle par alliance", "tante par alliance"),
    "grand-oncle": ("grand-oncle par alliance", "grand-tante par alliance"),
    "grand-tante": ("grand-oncle par alliance", "grand-tante par alliance"),
    "neveu": ("neveu par alliance", "nièce par alliance"),
    "nièce": ("neveu par alliance", "nièce par alliance"),
}
_ALLIANCE_VIA_CONJOINT_DE_A = {  # lien de sang du conjoint de a vers b → lien de b
    "père": ("beau-père", "belle-mère"), "mère": ("beau-père", "belle-mère"),
    "frère": ("beau-frère", "belle-sœur"), "sœur": ("beau-frère", "belle-sœur"),
    "demi-frère": ("beau-frère", "belle-sœur"), "demi-sœur": ("beau-frère", "belle-sœur"),
    "fils": ("beau-fils", "belle-fille"), "fille": ("beau-fils", "belle-fille"),
    "grand-père": ("grand-père par alliance", "grand-mère par alliance"),
    "grand-mère": ("grand-père par alliance", "grand-mère par alliance"),
}


def _de(lien):
    """« du cousin germain », « de la sœur », « de l'oncle »."""
    if lien[:1].lower() in "aeiouyéèêh" and not lien.startswith("h"):
        return "de l'" + lien
    fem = lien.split(" ")[0] in ("mère", "sœur", "fille", "tante", "nièce", "cousine", "grand-mère",
                                 "petite-fille", "demi-sœur", "grand-tante", "petite-nièce") or \
        lien.startswith(("arrière-grand-mère", "cousine", "petite-", "belle-"))
    return ("de la " if fem else "du ") + lien


def _liens_alliance(D, a, b):
    s = D.p[b].get("sexe") or ""
    out = []
    if b in D.conjoints.get(a, ()):
        u = D.union_de.get(frozenset((a, b))) or {}
        ex = "ex-" if (u.get("divorce_date") or "").strip() else ""
        lib = ex + _g(s, "époux", "épouse", "conjoint(e)")
        out.append({"type": "alliance", "lien": lib, "chemin": [a, b], "ancetre_commun": [],
                    "generations": [0, 0], "degre": 0, "demi": False})
    # b est conjoint d'un parent de sang de a
    for cb in D.conjoints.get(b, ()):
        if cb == a:
            continue
        for l in _liens_sang(D, a, cb)[:1]:
            if l["degre"] > 8 or (l["generations"] == [1, 0] and b in D.parents(a)):
                continue
            if l["generations"] == [1, 0]:
                lib = _g(s, "beau-père", "belle-mère", "beau-parent") + f" (conjoint{'e' if s == 'F' else ''} {_de(l['lien'])})"
            elif l["lien"] in _ALLIANCE_VIA_CONJOINT_DE_B:
                lib = _g(s, *_ALLIANCE_VIA_CONJOINT_DE_B[l["lien"]])
            else:
                lib = f"{_g(s, 'conjoint', 'conjointe', 'conjoint(e)')} {_de(l['lien'])}"
            out.append(dict(l, type="alliance", lien=lib, chemin=l["chemin"] + [b], degre=l["degre"] + 1))
    # b est parent de sang du conjoint de a
    for ca in D.conjoints.get(a, ()):
        if ca == b:
            continue
        for l in _liens_sang(D, ca, b)[:1]:
            if l["degre"] > 8:
                continue
            if l["generations"] == [0, 1] and a in D.parents(b):
                continue  # c'est notre propre enfant
            if l["lien"] in _ALLIANCE_VIA_CONJOINT_DE_A:
                lib = _g(s, *_ALLIANCE_VIA_CONJOINT_DE_A[l["lien"]])
            else:
                sc = D.p[ca].get("sexe")
                lib = l["lien"] + (" de l'époux" if sc == "M" else " de l'épouse" if sc == "F"
                                   else " du conjoint")
            out.append(dict(l, type="alliance", lien=lib, chemin=[a] + l["chemin"], degre=l["degre"] + 1))
    out.sort(key=lambda l: l["degre"])
    return out


def parente(arbre, a, b):
    """Lien de parenté de b vis-à-vis de a.

    Renvoie {lien, phrase, chemin, ancetre_commun, generations, degre_civil, type,
    demi, consanguinite, autres: [...], personnes: {id: résumé}}.
    ``degre_civil`` : degré en droit civil français (générations jusqu'à l'ancêtre commun additionnées).
    """
    D = arbre if isinstance(arbre, Donnees) else Donnees(arbre)
    a, b = int(a), int(b)
    if a not in D.p or b not in D.p:
        raise ValueError("Personne introuvable")
    if a == b:
        return {"lien": "même personne", "phrase": "Il s'agit de la même personne.", "chemin": [a],
                "ancetre_commun": [], "generations": [0, 0], "degre_civil": 0, "type": "sang",
                "autres": [], "consanguinite": False, "personnes": {a: D.resume(a)}}
    sang = _liens_sang(D, a, b)
    alliance = _liens_alliance(D, a, b)
    epoux = [l for l in alliance if l["degre"] == 0]
    tous = epoux + sang + [l for l in alliance if l["degre"] > 0]
    if not tous:
        return {"lien": None, "phrase": "Pas de lien de parenté trouvé dans l'arbre", "chemin": [],
                "ancetre_commun": [], "generations": None, "degre_civil": None, "type": None,
                "demi": False, "autres": [], "consanguinite": False,
                "personnes": {a: D.resume(a), b: D.resume(b)}}
    princ, autres = tous[0], tous[1:]
    ids = set(princ["chemin"]) | set(princ["ancetre_commun"]) | {a, b}
    for l in autres:
        ids |= set(l["chemin"]) | set(l["ancetre_commun"])
    na = D.nom(a)
    de_a = ("d'" if norm(na[:1]) in tuple("AEIOUY") else "de ") + na
    phrase = f"{D.nom(b)} est {_article(princ['lien'], D.p[b].get('sexe'))} {de_a}."
    return {
        "lien": princ["lien"], "phrase": phrase, "type": princ["type"], "chemin": princ["chemin"],
        "ancetre_commun": princ["ancetre_commun"], "generations": princ["generations"],
        "degre_civil": princ["degre"] if princ["type"] == "sang" else None,
        "demi": princ["demi"],
        "consanguinite": len(sang) > 1,
        "etapes": _etapes(D, princ["chemin"]),
        "autres": [{"lien": l["lien"], "type": l["type"], "chemin": l["chemin"],
                    "etapes": _etapes(D, l["chemin"]),
                    "ancetre_commun": l["ancetre_commun"], "generations": l["generations"],
                    "degre_civil": l["degre"] if l["type"] == "sang" else None} for l in autres],
        "personnes": {i: D.resume(i) for i in ids},
    }


def _etapes(D, chemin):
    """Sens de chaque pas du chemin : 'up' (vers un parent), 'down' (vers un enfant), 'side' (conjoint)."""
    out = []
    for x, y in zip(chemin, chemin[1:]):
        out.append("up" if y in D.parents(x) else "down" if x in D.parents(y) else "side")
    return out


def _article(lien, sexe):
    if lien.startswith("même"):
        return lien
    if sexe == "F":
        return "la " + lien if lien[:1] not in "aeiouéè" else "l'" + lien
    return ("l'" if lien[:1] in "aeiouéè" else "le ") + lien
