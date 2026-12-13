"""Anniversaires de l'arbre : naissances, mariages et décès tombant aujourd'hui ou dans les jours à venir."""
from datetime import date, timedelta


def _jour(iso):
    if iso and len(iso) == 10:
        try:
            return date(int(iso[:4]), int(iso[5:7]), int(iso[8:10]))
        except ValueError:
            return None
    return None


def anniversaires(arbre, jours=7, debut=None):
    debut = debut or date.today()
    fenetre = {}
    for i in range(int(jours)):
        d = debut + timedelta(days=i)
        fenetre[(d.month, d.day)] = (i, d)
    out = []

    def ajouter(iso, type_, titre, pid, autre=None, lieu=""):
        d = _jour(iso)
        if not d or (d.month, d.day) not in fenetre:
            return
        i, jour = fenetre[(d.month, d.day)]
        ans = jour.year - d.year
        if ans <= 0:
            return
        out.append({"dans": i, "jour": jour.isoformat(), "jour_aff": jour.strftime("%d/%m"), "annee": d.year,
                    "ans": ans, "rond": ans % 50 == 0 or ans % 100 == 0 or ans % 25 == 0,
                    "type": type_, "titre": titre, "person_id": pid, "autre_id": autre, "lieu": lieu or ""})

    for p in arbre._q("SELECT id, nom, prenoms, sexe, naiss_date, naiss_lieu, deces_date, deces_lieu FROM persons"):
        nom = f"{p['prenoms'] or ''} {p['nom'] or ''}".strip()
        e = "e" if p["sexe"] == "F" else ""
        ajouter(p["naiss_date"], "naissance", f"Naissance de {nom}", p["id"], lieu=p["naiss_lieu"])
        ajouter(p["deces_date"], "deces", f"Décès de {nom}", p["id"], lieu=p["deces_lieu"])
    for u in arbre._q("SELECT u.*, a.prenoms ap, a.nom an, b.prenoms bp, b.nom bn FROM unions u "
                      "JOIN persons a ON a.id = u.p1 JOIN persons b ON b.id = u.p2"):
        ajouter(u["mariage_date"], "mariage",
                f"Mariage de {(u['ap'] or '')} {u['an'] or ''} et {(u['bp'] or '')} {u['bn'] or ''}".replace("  ", " "),
                u["p1"], u["p2"], u["mariage_lieu"])
    out.sort(key=lambda x: (x["dans"], x["type"] != "naissance", -x["ans"]))
    return out
