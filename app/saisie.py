"""Saisie rapide d'un acte par IA : extraction des personnes (Gemini), recherche de celles qui
existent déjà dans l'arbre, puis création des nouvelles fiches, complément des fiches existantes
(seulement les champs vides) et création des liens (parents, union, témoins)."""
import json
import re

from .textutil import norm, parse_user_date as _pud, year_of

MOIS = {"janvier": 1, "fevrier": 2, "février": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "aout": 8,
        "août": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12, "décembre": 12}


def parse_user_date(s):
    """Date de l'IA → ISO partiel ; accepte « 8 mars 1767 », « 08/03/1767 », « 1767 » ; sinon vide."""
    s = (s or "").strip().lower().replace("1er", "1")
    try:
        return _pud(s)
    except ValueError:
        pass
    m = re.search(r"(?:(\d{1,2})\s+)?([a-zéû]+)\s+(\d{4})", s)
    if m and m.group(2) in MOIS:
        j, mo, y = m.group(1), MOIS[m.group(2)], m.group(3)
        return f"{y}-{mo:02d}" + (f"-{int(j):02d}" if j else "")
    m = re.search(r"\b(\d{4})\b", s)
    return m.group(1) if m else ""

ROLES = {
    "sujet": "Personne de l'acte", "pere": "Père", "mere": "Mère",
    "epoux": "Époux", "epouse": "Épouse",
    "pere_epoux": "Père de l'époux", "mere_epoux": "Mère de l'époux",
    "pere_epouse": "Père de l'épouse", "mere_epouse": "Mère de l'épouse",
    "conjoint": "Conjoint (veuf/veuve)", "parrain": "Parrain", "marraine": "Marraine",
    "temoin": "Témoin", "declarant": "Déclarant", "officiant": "Officiant", "autre": "Autre",
}
TEMOINS = {"parrain", "marraine", "temoin", "declarant", "officiant"}

CONSIGNE = """Tu es généalogiste. Voici un acte (texte ou image) d'état civil ou de registre paroissial français.
Extrais toutes les personnes citées. Réponds uniquement en JSON :
{"type_acte": "naissance|bapteme|mariage|deces|inhumation",
 "date_acte": "JJ/MM/AAAA (ou partielle)", "date_evenement": "date de la naissance ou du décès si différente de l'acte",
 "lieu": "commune ou paroisse de l'acte",
 "personnes": [{"role": "sujet|pere|mere|epoux|epouse|pere_epoux|mere_epoux|pere_epouse|mere_epouse|conjoint|parrain|marraine|temoin|declarant|officiant|autre",
   "nom": "nom de famille (de naissance pour les femmes)", "prenoms": "", "sexe": "M|F|",
   "age": "âge en années si indiqué", "profession": "", "domicile": "", "naissance_lieu": "",
   "decede": "oui si la personne est dite décédée (« feu », « défunt »)", "lien": "lien avec la personne principale si précisé"}],
 "transcription": "texte de l'acte (si image) ou vide"}
Règles : pour une naissance, un baptême, un décès ou une sépulture, « sujet » est la personne née ou décédée ;
pour un mariage, utilise epoux/epouse et les rôles pere_epoux… ; n'invente rien, laisse vide ce qui n'est pas écrit."""


def extraire(ia, texte=None, chemin=None):
    from .ia import _preparer
    r = ia.reglages()
    cle = r.get("gemini_cle", "")
    if not cle:
        raise ValueError("Ajoute ta clé Gemini dans les Réglages pour utiliser la saisie rapide")
    modele = r.get("gemini_modele") or ia.choisir_modele(cle)
    parts = [{"text": CONSIGNE}]
    if texte:
        parts.append({"text": "ACTE :\n" + texte})
    if chemin:
        mime, data = _preparer(chemin)
        parts.append({"inline_data": {"mime_type": mime, "data": data}})
    corps = {"contents": [{"role": "user", "parts": parts}],
             "generationConfig": {"response_mime_type": "application/json", "temperature": 0.1}}
    from .ia import API
    rep = ia._req(f"{API}/models/{modele}:generateContent", cle, corps)
    brut = "".join(p.get("text", "") for c in rep.get("candidates", [])[:1] for p in c.get("content", {}).get("parts", []))
    try:
        res = json.loads(re.sub(r"^```(?:json)?|```$", "", brut.strip()).strip())
    except ValueError:
        raise ValueError("Réponse de l'IA illisible, réessaie") from None
    res["modele"] = modele
    return res


def _commune(communes, lieu):
    """« Étaples » → « Étaples (62630) » quand la commune est trouvée sans ambiguïté."""
    try:
        res = communes.search(lieu, 5)
    except Exception:  # noqa: BLE001
        return lieu
    exact = [r for r in res if norm(r.get("nom", "")) == norm(lieu)]
    if len(exact) == 1:
        return exact[0].get("label") or lieu
    return lieu


def _annee_acte(acte):
    return year_of(parse_user_date(acte.get("date_evenement") or acte.get("date_acte") or "") or "") or None


def _naiss_estimee(x, an):
    try:
        return an - int(re.findall(r"\d+", str(x.get("age") or ""))[0]) if an and x.get("age") else None
    except (IndexError, ValueError):
        return None


def _candidats(arbre, x, an, sujet_type):
    """Fiches de l'arbre qui peuvent être cette personne, avec un score."""
    n, pr = norm(x.get("nom") or ""), norm(x.get("prenoms") or "").split()
    if not n or not pr:
        return []
    out = []
    rows = arbre._q("SELECT * FROM persons WHERE placeholder = 0")
    est = _naiss_estimee(x, an)
    role = x.get("role")
    for p in rows:
        noms = {norm(p["nom"] or ""), norm(p.get("nom_usage") or "")}
        if n not in noms:
            continue
        mp = norm(p["prenoms"] or "").split()
        if not mp:
            continue
        commun = len(set(pr) & set(mp))
        if commun == 0:
            continue
        s = 40 + 15 * commun + (10 if mp[0] == pr[0] else 0) + (15 if set(mp) == set(pr) else 0)
        if x.get("sexe") in ("M", "F") and p.get("sexe") in ("M", "F") and x["sexe"] != p["sexe"]:
            continue
        yn = year_of(p.get("naiss_date") or p.get("bapt_date") or "")
        yd = year_of(p.get("deces_date") or p.get("inhum_date") or "")
        if role == "sujet" and sujet_type in ("naissance", "bapteme") and yn and an:
            if abs(yn - an) > 1:
                continue
            s += 25
        if est and yn:
            if abs(est - yn) > 3:
                s -= 30
            else:
                s += 20
        if an and yn and yn > an and role != "sujet":
            continue  # né après l'acte
        if an and yd and yd < an - 1 and not x.get("decede") and role not in ("sujet",) and sujet_type not in ("deces", "inhumation"):
            s -= 25  # décédé avant l'acte alors qu'il y figure vivant
        out.append({"id": p["id"], "score": s, "nom": f"{p['prenoms'] or ''} {p['nom'] or ''}".strip(),
                    "dates": f"{yn or '?'} – {yd or ''}".strip()})
    out.sort(key=lambda c: -c["score"])
    return out[:4]


def _infos(x, acte, sujet=False):
    """Champs de fiche tirés de l'acte pour cette personne."""
    d = {}
    if x.get("nom"):
        d["nom"] = x["nom"].strip()
    if x.get("prenoms"):
        d["prenoms"] = x["prenoms"].strip()
    if x.get("sexe") in ("M", "F"):
        d["sexe"] = x["sexe"]
    if sujet:
        t = acte.get("type_acte", "")
        date_ev = parse_user_date(acte.get("date_evenement") or acte.get("date_acte") or "") or ""
        date_acte = parse_user_date(acte.get("date_acte") or "") or ""
        lieu = acte.get("lieu") or ""
        if t == "naissance":
            d.update(naiss_date=date_ev, naiss_lieu=lieu)
        elif t == "bapteme":
            d.update(bapt_date=date_acte, bapt_lieu=lieu)
            if acte.get("date_evenement"):
                d["naiss_date"] = parse_user_date(acte["date_evenement"]) or ""
        elif t == "deces":
            d.update(deces_date=date_ev, deces_lieu=lieu)
        elif t == "inhumation":
            d.update(inhum_date=date_acte, inhum_lieu=lieu)
            if acte.get("date_evenement"):
                d["deces_date"] = parse_user_date(acte["date_evenement"]) or ""
    if x.get("naissance_lieu"):
        d.setdefault("naiss_lieu", x["naissance_lieu"])
    return {k: v for k, v in d.items() if v}


def proposer(arbre, acte, sujet_id=None, communes=None):
    if communes and acte.get("lieu"):
        acte["lieu"] = _commune(communes, acte["lieu"])
    for x in acte.get("personnes", []):
        if communes and x.get("naissance_lieu"):
            x["naissance_lieu"] = _commune(communes, x["naissance_lieu"])
    an = _annee_acte(acte)
    t = acte.get("type_acte", "")
    lignes = []
    for i, x in enumerate(acte.get("personnes", [])):
        role = x.get("role") if x.get("role") in ROLES else "autre"
        x = {**x, "role": role}
        if role in ("pere", "pere_epoux", "pere_epouse", "epoux", "parrain") and not x.get("sexe"):
            x["sexe"] = "M"
        if role in ("mere", "mere_epoux", "mere_epouse", "epouse", "marraine") and not x.get("sexe"):
            x["sexe"] = "F"
        cands = _candidats(arbre, x, an, t)
        if sujet_id:  # la fiche ouverte est souvent l'une des personnes de l'acte
            for c in cands:
                if c["id"] == int(sujet_id):
                    c["score"] += 20
            cands.sort(key=lambda c: -c["score"])
        infos = _infos(x, acte, sujet=role in ("sujet", "epoux", "epouse") and t != "mariage" or role == "sujet")
        choix = cands[0]["id"] if cands and cands[0]["score"] >= 75 else None
        if role in TEMOINS:
            action = "temoin"
        elif role == "autre":
            action = "ignorer"
        else:
            action = "completer" if choix else "creer"
        lignes.append({"i": i, "role": role, "role_aff": ROLES[role], "personne": x, "infos": infos,
                       "candidats": cands, "choix": choix, "action": action, "complements": {}})
    # compléments : uniquement les champs vides de la fiche existante
    for l in lignes:
        for c in l["candidats"]:
            p = arbre.raw(c["id"])
            c["complements"] = {k: v for k, v in l["infos"].items() if not (p.get(k) or "")}
    # cohérence familiale : quand l'enfant est reconnu, ses parents déjà dans l'arbre sont les bons candidats
    liens = {"pere": ("sujet", "pere_id"), "mere": ("sujet", "mere_id"),
             "pere_epoux": ("epoux", "pere_id"), "mere_epoux": ("epoux", "mere_id"),
             "pere_epouse": ("epouse", "pere_id"), "mere_epouse": ("epouse", "mere_id")}
    par_role = {l["role"]: l for l in lignes}
    for l in lignes:
        if l["role"] not in liens:
            continue
        enf_role, col = liens[l["role"]]
        enf = par_role.get(enf_role)
        if not enf or not enf["choix"]:
            continue
        cible = arbre.raw(enf["choix"]).get(col)
        q = arbre.raw(cible) if cible else None
        if not q:
            continue
        noms_q = {norm(q["nom"] or ""), norm(q.get("nom_usage") or "")}
        if norm(l["personne"].get("nom") or "") not in noms_q:
            continue
        if all(c["id"] != cible for c in l["candidats"]):
            l["candidats"].insert(0, {"id": cible, "score": 100, "nom": f"{q['prenoms'] or ''} {q['nom'] or ''}".strip(),
                                      "dates": "", "famille": True,
                                      "complements": {k: v for k, v in l["infos"].items() if not (q.get(k) or "")}})
        else:
            for c in l["candidats"]:
                if c["id"] == cible:
                    c["score"], c["famille"] = max(c["score"], 100), True
            l["candidats"].sort(key=lambda c: -c["score"])
        l["choix"], l["action"] = cible, "completer"
    return {"acte": {k: acte.get(k) for k in ("type_acte", "date_acte", "date_evenement", "lieu")}, "lignes": lignes,
            "annee": an}


def appliquer(arbre, plan):
    """plan = {acte, lignes:[{role, action: creer|completer|lier|temoin|ignorer, choix, infos, personne, garder:[champs]}]}"""
    acte = plan.get("acte", {})
    t = acte.get("type_acte", "")
    an = _annee_acte(acte)
    ids, bilan = {}, {"crees": 0, "completes": 0, "liens": 0, "temoins": 0}
    for l in plan["lignes"]:
        act = l.get("action")
        if act in ("ignorer", "temoin"):
            continue
        infos = {k: v for k, v in (l.get("infos") or {}).items() if v}
        if act == "creer":
            notes = []
            x = l.get("personne", {})
            if x.get("age") and an:
                notes.append(f"Âge {x['age']} ans dans l'acte de {t} de {an}")
            infos["notes"] = "\n".join(notes)
            pid = arbre.create(infos, sources={k: "IA" for k in infos if k != "notes"})
            bilan["crees"] += 1
        else:
            pid = int(l["choix"])
            p = arbre.raw(pid)
            garder = set(l.get("garder") or infos.keys())
            maj = {k: v for k, v in infos.items() if k in garder and not (p.get(k) or "")}
            if maj and act == "completer":
                arbre._x(f"UPDATE persons SET {', '.join(f'{k} = ?' for k in maj)} WHERE id = ?", list(maj.values()) + [pid])
                bilan["completes"] += 1
        ids[l["role"]] = pid
        x = l.get("personne", {})
        for typ, val in (("profession", x.get("profession")), ("domicile", x.get("domicile"))):
            if val and an:
                deja = arbre._q("SELECT 1 FROM events WHERE person_id = ? AND type = ? AND lower(valeur) = lower(?)", (pid, typ, val))
                if not deja:
                    arbre.save_event(pid, {"type": typ, "valeur": val, "date_debut": str(an), "date_fin": str(an),
                                           "notes": f"D'après l'acte de {t} de {an}"})

    def parent(enf, par, r):
        if ids.get(enf) and ids.get(par):
            p = arbre.raw(ids[enf])
            if not p[f"{r}_id"]:
                arbre.set_parent(ids[enf], ids[par], r)
                bilan["liens"] += 1

    parent("sujet", "pere", "pere"); parent("sujet", "mere", "mere")
    parent("epoux", "pere_epoux", "pere"); parent("epoux", "mere_epoux", "mere")
    parent("epouse", "pere_epouse", "pere"); parent("epouse", "mere_epouse", "mere")
    for a, b in (("pere", "mere"), ("pere_epoux", "mere_epoux"), ("pere_epouse", "mere_epouse"), ("sujet", "conjoint")):
        if ids.get(a) and ids.get(b) and not arbre.union(ids[a], ids[b]):
            arbre.add_union(ids[a], ids[b])
            bilan["liens"] += 1
    if t == "mariage" and ids.get("epoux") and ids.get("epouse"):
        if not arbre.union(ids["epoux"], ids["epouse"]):
            arbre.add_union(ids["epoux"], ids["epouse"])
            bilan["liens"] += 1
        u = arbre.union(ids["epoux"], ids["epouse"]) or {}
        form = {k: u.get(k) or "" for k in ("mariage_date", "mariage_lieu", "mariage_code", "divorce_date", "divorce_lieu",
                                            "divorce_code", "notes")}
        form["mariage_date"] = form["mariage_date"] or (parse_user_date(acte.get("date_acte") or "") or "")
        form["mariage_lieu"] = form["mariage_lieu"] or acte.get("lieu") or ""
        arbre.save_union(ids["epoux"], ids["epouse"], form)
    # témoins, parrains… rattachés au sujet (ou à l'époux pour un mariage)
    porteur = ids.get("sujet") or ids.get("epoux") or ids.get("epouse")
    champ = {"naissance": "naissance", "bapteme": "bapteme", "mariage": "mariage", "deces": "deces",
             "inhumation": "inhumation"}.get(t, "general")
    for l in plan["lignes"]:
        if l.get("action") != "temoin" or not porteur:
            continue
        x = l.get("personne", {})
        arbre.save_temoin(porteur, {"champ": champ if champ != "general" else "bapteme", "role": l["role"],
                                    "nom": x.get("nom", ""), "prenoms": x.get("prenoms", ""), "age": x.get("age", ""),
                                    "profession": x.get("profession", ""), "domicile": x.get("domicile", ""),
                                    "lien": x.get("lien", ""), "autre_id": l.get("choix") or None,
                                    "conjoint_id": ids.get("epouse") if champ == "mariage" else None,
                                    "notes": "Saisie rapide par IA, à vérifier"})
        bilan["temoins"] += 1
    if porteur and plan.get("source"):
        s = plan["source"]
        arbre.save_citation(porteur, {"champ": champ, "titre": s.get("titre") or f"Acte de {t}", "cote": s.get("cote", ""),
                                      "url": s.get("url", ""), "notes": s.get("notes", ""), "media_id": s.get("media_id")})
    bilan["sujet"] = porteur
    return bilan
