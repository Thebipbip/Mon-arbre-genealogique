"""Actes à chercher : tous les événements renseignés mais sans source, classés par département
et par commune, avec l'endroit où chercher. Affichage dans l'appli et export PDF."""
import html
from datetime import date, datetime

from .gedcom import DEPS
from .sourcage import _commune, _dep, evenements
from .textutil import norm, year_of

OU = {
    "ad_civil": "Archives départementales — état civil",
    "ad_paroissial": "Archives départementales — registres paroissiaux",
    "diocese": "Archives diocésaines / paroisse (catholicité)",
    "mairie": "Mairie (acte récent, non en ligne)",
    "inconnu": "Date inconnue — tables décennales ou relevés",
}
TYPES = {"naissance": "Naissance", "bapteme": "Baptême", "mariage": "Mariage", "deces": "Décès", "inhumation": "Inhumation"}


def _ou(champ, an, commune):
    auj = date.today().year
    c = commune or "la commune"
    if not an:
        return "inconnu", "Date à trouver d'abord : relevés (Geneanet, cercles généalogiques) ou tables décennales."
    if an < 1793:
        return "ad_paroissial", "Registres paroissiaux (baptêmes, mariages, sépultures)."
    if champ in ("bapteme", "inhumation"):
        return "diocese", "Registre de catholicité ; l'acte civil correspondant est aux archives départementales."
    if champ in ("naissance", "mariage") and an > auj - 75:
        return "mairie", f"Moins de 75 ans : copie intégrale à demander à la mairie de {c}."
    if champ == "deces" and an > 1940:
        return "mairie", f"Registres en ligne souvent arrêtés vers 1920-1940 : mairie de {c}."
    d0 = an - an % 10 + 3 if an % 10 >= 3 else an - an % 10 - 7
    return "ad_civil", f"Table décennale {d0}-{d0 + 9}, puis registre {an}."


def actes_a_chercher(arbre, extra=None, filtres=None):
    f = filtres or {}
    items = []
    for p in arbre._q("SELECT id, nom, prenoms, sexe FROM persons WHERE placeholder = 0"):
        for e in evenements(arbre, p["id"]):
            if e["sourcee"]:
                continue
            if e["champ"] == "mariage" and e.get("conjoint") and e["conjoint"] < p["id"]:
                continue  # un seul acte par couple
            an = year_of(e["date"]) or None
            commune = _commune(e["lieu"])
            dep = _dep(e["lieu"], e["code"])
            ou, conseil = _ou(e["champ"], an, commune)
            items.append({"pid": p["id"], "personne": f"{p['prenoms'] or ''} {(p['nom'] or '').upper()}".strip(),
                          "champ": e["champ"], "type": TYPES[e["champ"]], "libelle": e["libelle"],
                          "conjoint": e.get("conjoint"), "annee": an, "date": e["date_aff"], "commune": commune, "code": e["code"] or "",
                          "dep": dep, "ou": ou, "conseil": conseil})
    tous = items
    if f.get("dep"):
        items = [i for i in items if i["dep"] == f["dep"]]
    if f.get("type"):
        items = [i for i in items if i["champ"] == f["type"]]
    if f.get("ou"):
        items = [i for i in items if i["ou"] == f["ou"]]
    deps = {}
    for i in items:
        deps.setdefault(i["dep"], {}).setdefault(i["commune"] or "", []).append(i)
    archives = {}
    out = []
    for d in sorted(deps, key=lambda d: (d == "", -sum(len(v) for v in deps[d].values()), d)):
        if d and extra is not None and getattr(extra, "ready", False):
            try:
                a = extra.archives(d)
                civ = [x for x in a if "civil" in (x["type"] or "").lower()] or a
                archives[d] = civ[0]["url"] if civ else ""
            except Exception:  # noqa: BLE001
                archives[d] = ""
        out.append({"dep": d, "nom": (f"{DEPS.get(d, '')} ({d})" if d else "Lieu inconnu").strip(),
                    "archives": archives.get(d, ""), "nb": sum(len(v) for v in deps[d].values()),
                    "communes": [{"commune": c or "Commune non précisée",
                                  "items": sorted(deps[d][c], key=lambda i: (i["annee"] or 9999, i["personne"]))}
                                 for c in sorted(deps[d], key=lambda c: (c == "", norm(c)))]})
    return {"total": len(items), "total_tous": len(tous), "departements": out,
            "choix_deps": sorted({(i["dep"], DEPS.get(i["dep"], "")) for i in tous if i["dep"]}),
            "par_ou": {k: sum(1 for i in items if i["ou"] == k) for k in OU}, "ou": OU, "types": TYPES}


def page_html(res, filtres=None):
    f = filtres or {}
    e = html.escape
    crit = [x for x in (f.get("dep") and f"département {f['dep']}", f.get("type") and TYPES.get(f["type"]),
                        f.get("ou") and OU.get(f["ou"])) if x]
    corps = []
    for d in res["departements"]:
        corps.append(f"<h2>{e(d['nom'])} <span>{d['nb']} acte(s)</span></h2>"
                     + (f"<div class='ad'>Archives en ligne : {e(d['archives'])}</div>" if d["archives"] else ""))
        for c in d["communes"]:
            lignes = "".join(
                f"<tr><td class='cb'>☐</td><td class='an'>{e(i['date'] or '?')}</td><td><b>{e(i['libelle'] if i['champ'] == 'mariage' else i['type'])}</b>"
                f"</td><td>{e(i['personne'])}</td><td class='cs'>{e(i['conseil'])}</td></tr>"
                for i in c["items"])
            corps.append(f"<h3>{e(c['commune'])}</h3><table><thead><tr><th></th><th>Date</th><th>Acte</th><th>Personne</th>"
                         f"<th>Où chercher</th></tr></thead><tbody>{lignes}</tbody></table>")
    titre = "Actes à chercher"
    return titre, f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>{titre}</title><style>
@page{{size:A4;margin:14mm 12mm}}body{{font:10.5pt/1.35 "Segoe UI",system-ui,sans-serif;color:#222;margin:0}}
h1{{font-size:18pt;margin:0 0 2mm;color:#2f5d50}}.sous{{color:#666;margin-bottom:5mm}}
h2{{font-size:13pt;margin:7mm 0 1mm;border-bottom:1.5px solid #2f5d50;padding-bottom:1mm;break-after:avoid}}h2 span{{font-size:9.5pt;color:#777;font-weight:400}}
.ad{{font-size:8.5pt;color:#666;margin-bottom:2mm;word-break:break-all}}h3{{font-size:11pt;margin:4mm 0 1mm;color:#7a5a2f;break-after:avoid}}
table{{width:100%;border-collapse:collapse;table-layout:fixed}}th:nth-child(1){{width:6mm}}th:nth-child(2){{width:24mm}}th:nth-child(3){{width:26mm}}th:nth-child(5){{width:42%}}th{{text-align:left;font-size:8.5pt;color:#777;font-weight:600;padding:1mm 1.5mm;border-bottom:1px solid #ccc}}
td{{padding:1.3mm 1.5mm;border-bottom:1px solid #e5e5e5;vertical-align:top}}tr{{break-inside:avoid}}td.cb{{width:5mm;font-size:12pt}}
td.an{{white-space:nowrap}}td.cs{{color:#555;font-size:9pt}}
.pied{{margin-top:8mm;font-size:8pt;color:#888}}</style></head><body>
<h1>{titre}</h1><div class="sous">{res['total']} acte(s) sans source{' · ' + e(', '.join(crit)) if crit else ''} · classés par département, commune et date · {datetime.now().strftime('%d/%m/%Y')}</div>
{''.join(corps) or '<p>Aucun acte à chercher : tout est sourcé.</p>'}
<div class="pied">Mon arbre généalogique · Créé par Aurélien Lefebvre</div></body></html>"""
