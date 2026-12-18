"""Recherches sur le terrain : coordonnées de la mairie (état civil) et des services d'archives
d'une commune, feuille de route imprimable et modèle de courrier de demande d'acte.

Sources ouvertes et gratuites :
- API Annuaire de l'administration (Service-public.gouv.fr, DILA) : mairies, adresses, téléphones,
  courriels, horaires — https://api-lannuaire.service-public.gouv.fr/api/explore/v2.1
- Annuaire des services d'archives publiques en France (ministère de la Culture) :
  https://data.culturecommunication.gouv.fr/api/explore/v2.1
Les réponses sont gardées en cache 30 jours dans le dossier des données (hors connexion ensuite).
"""
import html
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from .textutil import norm
from .version import VERSION

ANNUAIRE = "https://api-lannuaire.service-public.gouv.fr/api/explore/v2.1/catalog/datasets/api-lannuaire-administration/records"
ARCHIVES = ("https://data.culturecommunication.gouv.fr/api/explore/v2.1/catalog/datasets/"
            "annuaire-des-services-darchives-publiques-en-france/exports/json")
DUREE = 30 * 86400
JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]


def _http(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": f"ArbreGenealogique/{VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _js(v):
    """Les champs de l'annuaire sont souvent des listes JSON encodées en texte."""
    if isinstance(v, str) and v[:1] in "[{":
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def _premier(v, *cles):
    v = _js(v)
    if isinstance(v, list):
        v = v[0] if v else None
    if isinstance(v, dict):
        for c in cles:
            if v.get(c):
                return str(v[c])
        return ""
    return str(v or "")


def _heure(h):
    h = str(h or "")[:5]
    return h.replace(":", "h") if h else ""


def _horaires_annuaire(v):
    out = []
    for p in _js(v) or []:
        if not isinstance(p, dict):
            continue
        j1, j2 = p.get("nom_jour_debut") or "", p.get("nom_jour_fin") or ""
        jours = j1 if not j2 or j2 == j1 else f"{j1} au {j2.lower()}"
        plages = []
        for i in (1, 2, 3):
            d, f = _heure(p.get(f"valeur_heure_debut_{i}")), _heure(p.get(f"valeur_heure_fin_{i}"))
            if d and f:
                plages.append(f"{d}–{f}")
        txt = f"{jours} : {', '.join(plages)}" if plages else jours
        if p.get("commentaire"):
            txt += f" ({p['commentaire']})"
        if txt.strip(" :"):
            out.append(txt)
    return out


def _mairie_depuis(rec):
    adr = _js(rec.get("adresse")) or []
    a = next((x for x in adr if isinstance(x, dict) and "postale" not in (x.get("type_adresse") or "").lower()),
             adr[0] if adr and isinstance(adr[0], dict) else {})
    rue = " ".join(x for x in (a.get("numero_voie"), a.get("complement1"), a.get("complement2")) if x)
    return {
        "nom": rec.get("nom") or "Mairie",
        "adresse": rue, "code_postal": a.get("code_postal") or "", "ville": a.get("nom_commune") or "",
        "telephone": _premier(rec.get("telephone"), "valeur"),
        "courriel": _premier(rec.get("adresse_courriel"), "valeur") or (rec.get("adresse_courriel") or ""),
        "site": _premier(rec.get("site_internet"), "valeur"),
        "horaires": _horaires_annuaire(rec.get("plage_ouverture")),
        "lat": a.get("latitude"), "lon": a.get("longitude"),
        "source": "Annuaire de l'administration (service-public.gouv.fr)",
    }


def _archive_depuis(r):
    return {
        "nom": r.get("nom_du_service") or "", "adresse": r.get("adresse_du_service") or r.get("adresse_postale") or "",
        "code_postal": r.get("code_postal") or "", "ville": r.get("ville") or "",
        "courriel": r.get("courriel") or "", "site": r.get("site_internet") or "",
        "horaires": [h.strip() for h in re.split(r"[\n;]+", r.get("horaires_d_ouverture") or "") if h.strip()],
        "fiche": r.get("lien_francearchives") or "", "categorie": r.get("categorie_de_service") or r.get("categorie") or "",
        "lat": r.get("latitude"), "lon": r.get("longitude"),
        "source": "Annuaire des services d'archives (ministère de la Culture)",
    }


class Terrain:
    def __init__(self, data_dir, fetch=None):
        self._file = Path(data_dir) / "terrain_cache.json"
        self._fetch = fetch or _http
        self._lock = threading.Lock()
        try:
            self._cache = json.loads(self._file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._cache = {}
        self._cache.setdefault("mairies", {})

    def _save(self):
        try:
            self._file.write_text(json.dumps(self._cache, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    # -- mairies -----------------------------------------------------------------
    def mairie(self, code):
        if not code:
            return None
        with self._lock:
            c = self._cache["mairies"].get(code)
        if c and time.time() - c.get("ts", 0) < DUREE:
            return c.get("data")
        try:
            q = urllib.parse.urlencode({"where": f'code_insee_commune="{code}"', "limit": 50})
            recs = self._fetch(f"{ANNUAIRE}?{q}").get("results", [])
        except Exception:  # noqa: BLE001
            return c.get("data") if c else {"erreur": "Annuaire injoignable (pas de connexion ?)"}
        def est_mairie(r):
            piv = json.dumps(_js(r.get("pivot")) or "", ensure_ascii=False).lower()
            nom = (r.get("nom") or "").lower()
            return ('"mairie"' in piv or nom.startswith("mairie")) and "annexe" not in nom and "délégué" not in nom
        def de_la_commune(r):
            return code in str(r.get("code_insee_commune") or "") or code in json.dumps(_js(r.get("pivot")) or "")
        recs = [r for r in recs if de_la_commune(r)]
        mairies = [r for r in recs if est_mairie(r)] or [r for r in recs if "mairie" in (r.get("nom") or "").lower()]
        data = _mairie_depuis(mairies[0]) if mairies else None
        with self._lock:
            self._cache["mairies"][code] = {"ts": time.time(), "data": data}
            self._save()
        return data

    # -- archives ------------------------------------------------------------------
    def _archives(self):
        with self._lock:
            a = self._cache.get("archives")
        if a and time.time() - a.get("ts", 0) < DUREE:
            return a["data"]
        try:
            data = self._fetch(ARCHIVES, timeout=30)
            if isinstance(data, dict):
                data = data.get("results", [])
        except Exception:  # noqa: BLE001
            return a["data"] if a else []
        with self._lock:
            self._cache["archives"] = {"ts": time.time(), "data": data}
            self._save()
        return data

    def archives(self, code, dep):
        rows = self._archives()
        ad, com = [], None
        for r in rows:
            cat = norm(r.get("categorie_de_service") or r.get("categorie") or "").lower()
            ci = str(r.get("code_insee_commune") or "")
            cp = str(r.get("code_postal") or "")
            if dep and "departement" in cat and (ci.startswith(dep) or cp.startswith(dep)):
                ad.append(r)
            if code and ci == code and "communal" in cat:
                com = r
        ad.sort(key=lambda r: ("antenne" in norm(r.get("nom_du_service") or "").lower(), len(r.get("nom_du_service") or "")))
        return (_archive_depuis(ad[0]) if ad else None), (_archive_depuis(com) if com else None)

    # -- fiche complète --------------------------------------------------------------
    def fiche(self, code, commune, dep):
        m = self.mairie(code)
        ad, com = self.archives(code, dep)
        conseils = [
            "Actes de moins de 75 ans (naissance, mariage) et décès récents : à la mairie de la commune.",
            "Registres anciens : dans les communes de moins de 2 000 habitants, ils sont en principe déposés "
            "aux Archives départementales ; les plus grandes communes peuvent les garder.",
            "Avant 1793 : registres paroissiaux, aux Archives départementales (souvent en ligne).",
            "Téléphonez avant de vous déplacer : horaires d'état civil et de salle de lecture, réservation de place.",
        ]
        return {"commune": commune, "code": code, "dep": dep,
                "mairie": m if m and "erreur" not in m else None,
                "erreur_mairie": (m or {}).get("erreur") if m else None,
                "archives_departementales": ad, "archives_communales": com, "conseils": conseils}


# -- courrier de demande d'acte -----------------------------------------------------------
TYPES = {"naissance": "naissance", "bapteme": "naissance", "mariage": "mariage", "deces": "décès", "inhumation": "décès"}


def courrier(item, demandeur="", lien="", mairie=None):
    t = TYPES.get(item.get("champ"), "naissance")
    recent = item.get("ou") == "mairie"
    piece = "une copie intégrale"
    ville = (mairie or {}).get("ville") or item.get("commune") or ""
    date = item.get("date") or "(date à préciser)"
    lignes = [
        f"Objet : demande d'une copie intégrale d'acte de {t}",
        "",
        "Madame, Monsieur,",
        "",
        f"Dans le cadre de recherches généalogiques, je vous serais reconnaissant(e) de bien vouloir m'adresser {piece} "
        f"de l'acte de {t} de {item.get('personne', '')}, survenu(e) le {date} à {ville}.",
    ]
    if lien:
        lignes.append(f"Lien de parenté avec la personne concernée : {lien}.")
    if recent and t != "décès":
        lignes.append("Je joins une copie de ma pièce d'identité et, si nécessaire, les justificatifs de ma filiation "
                      "avec la personne concernée.")
    lignes += ["", "Je vous remercie par avance et vous prie d'agréer, Madame, Monsieur, mes salutations distinguées.",
               "", demandeur or "[Votre nom, adresse et téléphone]"]
    note = ("Pour un acte de naissance ou de mariage de moins de 75 ans, la copie intégrale n'est délivrée qu'à la personne "
            "elle-même, à ses ascendants, descendants, conjoint ou représentant légal ; sinon la mairie remet un extrait "
            "sans filiation. Les actes de décès sont délivrés à toute personne. Beaucoup de mairies acceptent aussi la "
            "demande en ligne sur service-public.gouv.fr.")
    return {"texte": "\n".join(lignes), "note": note, "objet": lignes[0].replace("Objet : ", ""),
            "courriel": (mairie or {}).get("courriel") or ""}


# -- feuille de route ------------------------------------------------------------------------
def _bloc_contact(titre, c):
    e = html.escape
    if not c:
        return ""
    lig = [f"<b>{e(titre)}</b> — {e(c.get('nom') or '')}",
           e(" ".join(x for x in (c.get("adresse"), c.get("code_postal"), c.get("ville")) if x))]
    tel = " · ".join(x for x in (c.get("telephone") and "Tél. " + c["telephone"], c.get("courriel"), c.get("site")) if x)
    if tel:
        lig.append(e(tel))
    if c.get("horaires"):
        lig.append("Horaires : " + e(" ; ".join(c["horaires"])))
    return "<div class='ct'>" + "<br>".join(x for x in lig if x) + "</div>"


def feuille_route(lieux, titre="Feuille de route"):
    """lieux = [{commune, dep, fiche, items:[...]}]"""
    e = html.escape
    corps = []
    for l in lieux:
        f = l.get("fiche") or {}
        rows = "".join(
            f"<tr><td class='cb'>☐</td><td>{e(i.get('date') or '?')}</td><td><b>{e(i.get('libelle') if i.get('champ') == 'mariage' else i.get('type', ''))}</b></td>"
            f"<td>{e(i.get('personne', ''))}</td><td class='cs'>{e(i.get('conseil', ''))}</td></tr>" for i in l["items"])
        corps.append(
            f"<section><h2>{e(l['commune'] or 'Commune non précisée')} <span>({e(l.get('dep') or '?')}) · {len(l['items'])} acte(s)</span></h2>"
            f"{_bloc_contact('Mairie', f.get('mairie'))}{_bloc_contact('Archives communales', f.get('archives_communales'))}"
            f"{_bloc_contact('Archives départementales', f.get('archives_departementales'))}"
            f"<table><thead><tr><th></th><th>Date</th><th>Acte</th><th>Personne</th><th>Où chercher</th></tr></thead><tbody>{rows}</tbody></table>"
            f"<div class='notes'>Notes : ............................................................................................................</div></section>")
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>{e(titre)}</title><style>
@page{{size:A4;margin:12mm}}body{{font:10pt/1.35 "Segoe UI",system-ui,sans-serif;color:#222;margin:0}}
h1{{font-size:17pt;color:#2f5d50;margin:0 0 1mm}}.sous{{color:#666;margin-bottom:4mm}}
section{{border:1px solid #ccc;border-radius:3mm;padding:3mm 4mm;margin-bottom:5mm;break-inside:avoid}}
h2{{font-size:13pt;margin:0 0 2mm}}h2 span{{font-size:9.5pt;color:#777;font-weight:400}}
.ct{{background:#f5f3ee;border-radius:2mm;padding:2mm 3mm;margin-bottom:2mm;font-size:9.5pt}}
table{{width:100%;border-collapse:collapse;table-layout:fixed;margin-top:2mm}}th{{text-align:left;font-size:8.5pt;color:#777;border-bottom:1px solid #ccc;padding:1mm}}
th:nth-child(1){{width:6mm}}th:nth-child(2){{width:22mm}}th:nth-child(3){{width:28mm}}th:nth-child(5){{width:38%}}
td{{padding:1.2mm 1mm;border-bottom:1px solid #eee;vertical-align:top}}td.cb{{font-size:12pt}}td.cs{{color:#555;font-size:8.5pt}}
.notes{{margin-top:3mm;color:#999}}.pied{{font-size:8pt;color:#888;margin-top:6mm}}</style></head><body>
<h1>{e(titre)}</h1><div class="sous">{sum(len(l['items']) for l in lieux)} acte(s) dans {len(lieux)} lieu(x) · {datetime.now().strftime('%d/%m/%Y')} · coordonnées : annuaire de service-public.gouv.fr et annuaire des services d'archives ; à vérifier par téléphone avant le déplacement</div>
{''.join(corps)}<div class="pied">Mon arbre généalogique · Créé par Aurélien Lefebvre</div></body></html>"""
