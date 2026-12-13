"""Sources des fiches : état « sourcé ou non » par information, aide pour trouver l'acte,
et citation automatique du fichier INSEE quand une proposition est acceptée."""
import re
import urllib.parse
from datetime import date

from .textutil import dep_of, iso_to_display, titre, tokens, year_of

EVENEMENTS = [  # (champ de citation, libellé, préfixe des champs de la fiche, type d'acte)
    ("naissance", "Naissance", "naiss", "Acte de naissance"),
    ("bapteme", "Baptême", "bapt", "Acte de baptême"),
    ("mariage", "Mariage", None, "Acte de mariage"),
    ("deces", "Décès", "deces", "Acte de décès"),
    ("inhumation", "Inhumation", "inhum", "Acte de sépulture"),
]
LIB = {c: l for c, l, _, _ in EVENEMENTS}
TITRE_INSEE = "Fichier des personnes décédées (INSEE)"


def _dep(lieu, code):
    """Département d'un lieu : par le code INSEE, sinon « (62) » ou « (62170) »."""
    if code:
        return dep_of(code)
    m = re.search(r"\((\d{2,3}|2[AB])\)\s*$", lieu or "")
    if m:
        return m.group(1)
    m = re.search(r"\((\d{5})\)\s*$", lieu or "")
    if m:
        cp = m.group(1)
        return cp[:3] if cp.startswith("97") else ("" if cp.startswith("20") else cp[:2])
    return ""


def _commune(lieu):
    return (lieu or "").split(" (")[0].strip()


def evenements(arbre, pid):
    """Événements renseignés de la fiche, chacun avec date, lieu et s'il est sourcé."""
    p = arbre.raw(pid)
    cits = {}
    for c in arbre.citations(pid):
        cits.setdefault(c["champ"], []).append(c)
    out = []
    for champ, lib, pre, acte in EVENEMENTS:
        if champ == "mariage":
            for u in arbre._q("SELECT * FROM unions WHERE p1 = ? OR p2 = ?", (pid, pid)):
                if not (u["mariage_date"] or u["mariage_lieu"]):
                    continue
                autre = arbre.raw(u["p2"] if u["p1"] == pid else u["p1"])
                out.append({"champ": champ, "libelle": f"Mariage avec {(autre or {}).get('prenoms') or ''} "
                            f"{(autre or {}).get('nom') or ''}".strip(), "acte": acte,
                            "date": u["mariage_date"] or "", "lieu": u["mariage_lieu"] or "",
                            "code": u["mariage_code"] or "", "conjoint": (autre or {}).get("id"),
                            "sourcee": bool(cits.get("mariage"))})
            continue
        d, lieu, code = p.get(f"{pre}_date") or "", p.get(f"{pre}_lieu") or "", p.get(f"{pre}_code") or ""
        if d or lieu:
            out.append({"champ": champ, "libelle": lib, "acte": acte, "date": d, "lieu": lieu,
                        "code": code, "sourcee": bool(cits.get(champ))})
    for e in out:
        e["date_aff"] = iso_to_display(e["date"])
    return out


def manques(arbre, pid):
    """Libellés des événements renseignés mais sans source."""
    return [e["champ"] for e in evenements(arbre, pid) if not e["sourcee"]]


def filtre(arbre, mode):
    """Ids des personnes correspondant au filtre de la liste."""
    ids = []
    for (pid,) in arbre._db.execute("SELECT id FROM persons WHERE placeholder = 0"):
        evs = evenements(arbre, pid)
        nb_cit = arbre._db.execute("SELECT COUNT(*) FROM citations WHERE person_id = ?",
                                   (pid,)).fetchone()[0]
        if mode == "aucune":
            ok = nb_cit == 0
        elif mode == "incomplet":
            ok = any(not e["sourcee"] for e in evs)
        elif mode in LIB:
            ok = any(e["champ"] == mode and not e["sourcee"] for e in evs)
        else:
            ok = True
        if ok:
            ids.append(pid)
    return set(ids)


# -- aide « Chercher l'acte » ---------------------------------------------
def chercher_acte(arbre, extra, pid, champ, conjoint=None):
    p = arbre.raw(pid)
    ev = next((e for e in evenements(arbre, pid) if e["champ"] == champ
               and (conjoint is None or e.get("conjoint") == conjoint)), None)
    if ev is None:
        raise ValueError("Renseigne d'abord la date ou le lieu de cet événement")
    an = year_of(ev["date"])
    commune = _commune(ev["lieu"])
    dep = _dep(ev["lieu"], ev["code"])
    prenom = (tokens(p.get("prenoms")) or [""])[0]
    nom = titre(p.get("nom") or "")
    qui = f"{titre(prenom)} {nom}".strip()
    texte = f"{ev['acte']} de {(p.get('prenoms') or '').strip()} {nom}".replace("  ", " ") + (f", {commune}" if commune else "") + (f", {an}" if an else "")
    conseils = []
    aujourd_hui = date.today().year
    religieux = champ in ("bapteme", "inhumation")
    if an and an < 1793:
        fonds = "paroiss"
        conseils.append("Avant 1793, cherche dans les registres paroissiaux (baptêmes, mariages, "
                        "sépultures), aux archives départementales.")
    elif religieux:
        fonds = "paroiss"
        conseils.append("Après 1792, les baptêmes et sépultures religieuses sont dans les registres de "
                        "catholicité : archives diocésaines ou paroisse. L'acte civil correspondant "
                        "(naissance ou décès) est aux archives départementales.")
    else:
        fonds = "civil"
    delai = {"naissance": 75, "mariage": 75, "deces": 0}.get(champ, 0)
    if an and champ in ("naissance", "mariage") and an > aujourd_hui - 75:
        conseils.append(f"Un acte de {LIB[champ].lower()} de moins de 75 ans n'est pas en ligne : demande "
                        f"une copie intégrale ou un extrait à la mairie de {commune or 'la commune'} "
                        "(gratuit, en ligne sur service-public.fr pour la plupart des communes).")
    elif an and champ == "deces" and an > aujourd_hui - 100:
        conseils.append(f"Un acte de décès récent se demande à la mairie de {commune or 'la commune'} "
                        "(communicable à tous, gratuit). Les registres en ligne s'arrêtent souvent "
                        "vers 1920-1940 selon les départements.")
    if an and fonds == "civil" and an >= 1793:
        d0 = an - an % 10 + 3 if an % 10 >= 3 else an - an % 10 - 7
        conseils.append(f"Astuce : commence par la table décennale {d0}-{d0 + 9} de {commune or 'la commune'} "
                        "pour trouver la date exacte et le numéro de l'acte.")
    if delai == 0 and not conseils:
        conseils.append("Ouvre les registres de la commune pour l'année indiquée.")
    archives = []
    if dep and extra is not None and getattr(extra, "ready", False):
        for a in extra.archives(dep):
            t = (a["type"] or "").lower() + " " + (a["intitule"] or "").lower()
            if fonds in t or ("civil" in t and fonds == "paroiss" and an and an < 1793):
                archives.append(a)
        if not archives:
            archives = extra.archives(dep)[:3]
    fs = {"q.givenName": titre(prenom), "q.surname": nom}
    if an:
        cle = {"naissance": "birthLikeDate", "bapteme": "birthLikeDate", "mariage": "marriageLikeDate",
               "deces": "deathLikeDate", "inhumation": "deathLikeDate"}[champ]
        fs.update({f"q.{cle}.from": an - 1, f"q.{cle}.to": an + 1})
    if commune:
        cle_lieu = {"naissance": "birthLikePlace", "bapteme": "birthLikePlace", "mariage": "marriageLikePlace",
                    "deces": "deathLikePlace", "inhumation": "deathLikePlace"}[champ]
        fs[f"q.{cle_lieu}"] = commune
    liens = [{"titre": "FamilySearch (recherche pré-remplie)",
              "url": "https://www.familysearch.org/search/record/results?" + urllib.parse.urlencode(fs)},
             {"titre": "Geneanet (recherche pré-remplie)",
              "url": "https://www.geneanet.org/fonds/individus/?" + urllib.parse.urlencode(
                  {"go": 1, "nom": nom, "prenom": titre(prenom), "place__0__": commune})}]
    if champ == "mariage":
        liens.append({"titre": "Relevés collaboratifs Geneanet (mariages 1792-1946)",
                      "url": "https://www.geneanet.org/releves-collaboratifs/"})
    if champ in ("deces", "inhumation") and an and an >= 1970:
        liens.append({"titre": "matchID (décès depuis 1970)",
                      "url": "https://deces.matchid.io/search?q=" + urllib.parse.quote(qui)})
    return {"evenement": ev["libelle"], "acte": ev["acte"], "commune": commune, "dep": dep,
            "annee": an, "date": ev["date_aff"], "texte": texte, "conseils": conseils,
            "archives": archives[:6], "liens": liens}


# -- citation INSEE automatique ---------------------------------------------
def citation_insee(rec):
    """Citations « naissance » et « décès » tirées d'un enregistrement brut du fichier INSEE."""
    from .textutil import insee_to_iso
    k = (rec.get("rkey") or "").split("|")
    num = (k[2] if len(k) > 2 else "").strip()
    code_d = rec.get("cd") or (k[1] if len(k) > 1 else "")
    lieu_d = titre(rec.get("commune_deces") or "") or code_d
    d_deces = iso_to_display(insee_to_iso(rec.get("date_deces") or ""))
    qui = f"{titre((rec.get('prenoms') or '').split(',')[0])} {titre(rec.get('nom') or '')}".strip()
    url = "https://deces.matchid.io/search?q=" + urllib.parse.quote(qui)
    fichier = ""
    cote = (f"Décès du {d_deces} à {lieu_d} (code {code_d or '?'})"
            + (f", acte n° {num}" if num else "") + (f" — fichier {fichier}" if fichier else ""))
    note = "Ajoutée automatiquement à l'acceptation de la proposition. Copie de l'acte : mairie du lieu de décès."
    return [{"champ": "deces", "titre": TITRE_INSEE, "cote": cote, "url": url, "notes": note},
            {"champ": "naissance", "titre": TITRE_INSEE + " — mention de naissance",
             "cote": f"Naissance indiquée dans la déclaration de décès ({cote})", "url": url,
             "notes": "Information secondaire : à confirmer par l'acte de naissance."}]


def ajouter_citations_insee(arbre, pid, rec):
    deja = {(c["champ"], c["titre"]) for c in arbre.citations(pid)}
    n = 0
    for c in citation_insee(rec):
        if (c["champ"], c["titre"]) not in deja:
            arbre.save_citation(pid, c)
            n += 1
    return n
