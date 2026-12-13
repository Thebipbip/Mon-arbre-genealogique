"""Livre de famille : une page par personne (ascendance numérotée Sosa ou descendance
numérotée d'Aboville), avec photo, chronologie, famille, témoins, sources et notes."""
import html
from datetime import date

from .arbre import ROLES_TEMOIN
from .impression import ascendance
from .textutil import iso_to_display, year_of

CHAMPS = {"general": "Général", "identite": "Identité", "naissance": "Naissance", "bapteme": "Baptême",
          "mariage": "Mariage", "divorce": "Divorce", "deces": "Décès", "inhumation": "Inhumation",
          "profession": "Profession", "domicile": "Domicile"}


def _e(s):
    return html.escape(str(s or ""))


def _nom(p):
    return f"{p.get('prenoms') or ('(à identifier)' if p.get('placeholder') else '')} {(p.get('nom') or '').upper()}".strip()


def _ans(p):
    yn = year_of(p.get("naiss_date") or p.get("bapt_date") or "")
    yd = year_of(p.get("deces_date") or p.get("inhum_date") or "")
    return f"{yn or '?'} – {yd or ''}".strip() if (yn or yd) else ""


def personnes(arbre, pid, sens, gens):
    """[(numéro, personne)] dans l'ordre du livre."""
    if sens == "descendance":
        out = []

        def walk(p, num, depth):
            out.append((num, p))
            if depth >= gens:
                return
            for i, c in enumerate(arbre.children(p["id"]), 1):
                walk(c, f"{num}.{i}", depth + 1)
        walk(arbre.raw(pid), "1", 1)
        return out
    asc = ascendance(arbre, pid, gens)
    return [(str(n), asc[n]) for n in sorted(asc) if asc.get(n)]


def page_html_livre(arbre, pid, gens=4, sens="ascendance", for_pdf=False):
    from .frise import frise
    racine = arbre.raw(pid)
    if not racine:
        raise ValueError("Personne introuvable")
    gens = max(2, min(int(gens), 7))
    seul = sens == "fiche"
    liste = [("", racine)] if seul else personnes(arbre, pid, sens, gens)
    num_of = {p["id"]: n for n, p in liste}

    def ref(p):
        if not p:
            return ""
        n = num_of.get(p["id"])
        return f"{_e(_nom(p))} <span class='m'>{_e(_ans(p))}</span>" + (f" <span class='num'>→ n° {n}</span>" if n else "")

    titre = (f"Fiche individuelle — {_nom(racine)}" if seul else
             f"Livre de famille — {'ascendance' if sens != 'descendance' else 'descendance'} de {_nom(racine)}")
    pages = []
    # couverture
    photo = arbre.thumb_url(racine.get("photo")) if racine.get("photo") else None
    if not seul:
      pages.append(f"""<section class="couv"><div class="cadre">
      {f'<img class="cph" src="{photo}">' if photo else ''}
      <div class="t1">Livre de famille</div><div class="t2">{'Ascendance' if sens != 'descendance' else 'Descendance'} de</div>
      <div class="t3">{_e(_nom(racine))}</div><div class="t4">{_e(_ans(racine))}</div>
      <div class="t5">{len(liste)} personnes · {gens} générations</div>
      <div class="t6">Édité le {date.today().strftime('%d/%m/%Y')} avec Mon arbre généalogique</div></div></section>""")
    # sommaire par génération
    gen_of = (lambda n: int(n).bit_length() if n else 1) if sens != "descendance" else (lambda n: n.count(".") + 1)
    noms_gen = {1: "La personne", 2: "Parents", 3: "Grands-parents", 4: "Arrière-grands-parents"} if sens != "descendance" \
        else {1: "Ancêtre", 2: "Enfants", 3: "Petits-enfants", 4: "Arrière-petits-enfants"}
    som, g0 = [], None
    for n, p in liste:
        g = gen_of(n)
        if g != g0:
            som.append(f"<h3>Génération {g} — {noms_gen.get(g, f'{g - 1}e génération')}</h3>")
            g0 = g
        som.append(f"<div class='ligne'><span class='num'>{n}</span> {_e(_nom(p))} <span class='m'>{_e(_ans(p))}</span></div>")
    if not seul:
        pages.append(f"<section class='page'><h2>Sommaire</h2><div class='som'>{''.join(som)}</div></section>")
    # une page par personne
    for n, p in liste:
        d = arbre.detail(p["id"])
        f = d["fiche"]
        ph = arbre.thumb_url(f.get("photo")) if f.get("photo") else None
        ident = []
        for k, lib in (("nom_usage", "Nom d'usage"), ("autres_prenoms", "Autres prénoms"), ("surnom", "Surnom")):
            if f.get(k):
                ident.append(f"{lib} : {_e(f[k])}")
        try:
            fr = frise(arbre, p["id"])
            chrono = sorted(
                [(e["date"], e["date_aff"], e["age"], e["titre"], e["lieu"]) for e in fr["evenements"]] +
                [(str(x["debut"]), f"{x['debut']}{'–' + str(x['fin_aff']) if x['fin_aff'] else ''}", x["age"],
                  ("Domicile : " if x["type"] == "domicile" else "Profession : ") + x["titre"], x["lieu"])
                 for x in fr["periodes"]])
        except ValueError:
            chrono = []
        lignes = "".join(f"<tr><td class='d'>{_e(da)}</td><td class='a'>{'' if ag is None else str(ag) + ' ans'}</td>"
                         f"<td>{_e(t)}</td><td class='m'>{_e(li)}</td></tr>" for _, da, ag, t, li in chrono)
        fam = []
        if d["pere"] or d["mere"]:
            fam.append("<div><b>Parents :</b> " + " et ".join(ref(x) for x in (d["pere"], d["mere"]) if x) + "</div>")
        for u in d["unions"]:
            c = u["conjoint"]
            mar = " ".join(x for x in (f"mariage le {u['mariage_date_aff']}" if u.get("mariage_date_aff") else "",
                                       f"à {u['mariage_lieu']}" if u.get("mariage_lieu") else "",
                                       f"(divorce {u['divorce_date_aff']})" if u.get("divorce_date_aff") else "") if x)
            fam.append(f"<div><b>Union :</b> {ref(c)} {('— ' + _e(mar)) if mar else ''}</div>")
        if d["enfants"]:
            fam.append("<div><b>Enfants :</b><ul>" + "".join(f"<li>{ref(arbre.raw(e['id']))}</li>" for e in d["enfants"]) + "</ul></div>")
        tem = "".join(f"<li>{_e(ROLES_TEMOIN.get(t['role'], t['role']).split(' (')[0])} ({_e(CHAMPS.get(t['champ'], '').lower())}) : "
                      f"{_e((t['prenoms'] or '') + ' ' + (t['nom'] or ''))}{(', ' + _e(t['lien'])) if t['lien'] else ''}</li>"
                      for t in d.get("temoins", []))
        src = "".join(f"<li><b>{_e(CHAMPS.get(c['champ'], c['champ']))}</b> — {_e(c['titre'])}"
                      f"{(' · ' + _e(c['cote'])) if c['cote'] else ''}</li>" for c in d["citations"])
        pages.append(f"""<section class="page pers">
          <div class="tete">{f'<div class="nb">{n}</div>' if n else ''}<div><h2>{_e(_nom(f))}</h2><div class="m">{_e(_ans(f))}
          {(' · ' + ' · '.join(ident)) if ident else ''}</div></div>{f'<img class="ph" src="{ph}">' if ph else ''}</div>
          {f'<h4>Chronologie</h4><table class="chr">{lignes}</table>' if lignes else ''}
          {f'<h4>Famille</h4>{"".join(fam)}' if fam else ''}
          {f'<h4>Témoins, parrains et marraines</h4><ul>{tem}</ul>' if tem else ''}
          {f'<h4>Notes</h4><p class="notes">{_e(f.get("notes")).replace(chr(10), "<br>")}</p>' if f.get('notes') else ''}
          {f'<h4>Sources</h4><ul class="src">{src}</ul>' if src else '<p class="m">Aucune source enregistrée.</p>'}
        </section>""")
    css = """@page { size: A4 portrait; margin: 16mm 15mm 18mm; }
    body { font-family: Georgia, 'Times New Roman', serif; color: #2a2620; margin: 0; font-size: 11pt; }
    section { page-break-after: always; } section:last-child { page-break-after: auto; }
    .couv { height: 255mm; display: flex; align-items: center; justify-content: center; text-align: center; }
    .couv .cadre { border: 2px solid #2f5d50; padding: 26mm 18mm; border-radius: 6px; width: 140mm; }
    .t1 { font-size: 30pt; color: #2f5d50; letter-spacing: 1px; } .t2 { margin-top: 10mm; font-size: 13pt; color: #6b6458; }
    .t3 { font-size: 22pt; margin-top: 3mm; } .t4 { color: #6b6458; margin-top: 2mm; }
    .t5 { margin-top: 12mm; font-size: 10.5pt; } .t6 { margin-top: 3mm; font-size: 9pt; color: #8a8478; }
    .cph { width: 34mm; height: 34mm; object-fit: cover; border-radius: 50%; margin-bottom: 8mm; border: 2px solid #c9a35b; }
    h2 { font-size: 17pt; margin: 0; color: #2f5d50; font-weight: normal; }
    h3 { font-size: 11.5pt; color: #2f5d50; margin: 5mm 0 1.5mm; border-bottom: 1px solid #e2dccd; }
    h4 { font-size: 10pt; text-transform: uppercase; letter-spacing: .6px; color: #7a5a2f; margin: 6mm 0 2mm; }
    .som .ligne { padding: .6mm 0; font-size: 10.5pt; } .num { color: #7a5a2f; font-size: 9pt; }
    .m { color: #6b6458; font-size: 9.5pt; }
    .tete { display: flex; align-items: center; gap: 6mm; border-bottom: 2px solid #2f5d50; padding-bottom: 3mm; }
    .tete .nb { font-size: 20pt; color: #c9a35b; min-width: 14mm; } .tete > div:nth-child(2) { flex: 1; }
    .ph { width: 30mm; height: 30mm; object-fit: cover; border-radius: 4px; }
    table.chr { border-collapse: collapse; width: 100%; font-size: 10pt; }
    table.chr td { padding: 1.2mm 2mm; border-bottom: 1px solid #eee8dc; vertical-align: top; }
    td.d { white-space: nowrap; width: 26mm; } td.a { white-space: nowrap; color: #6b6458; width: 16mm; }
    ul { margin: 1mm 0; padding-left: 6mm; } li { margin: .6mm 0; } .notes { white-space: normal; }
    .src { font-size: 9.5pt; }
    @media screen { body { background: #ddd; } section { background: #fff; width: 180mm; margin: 8mm auto; padding: 14mm; box-shadow: 0 2px 8px rgba(0,0,0,.15); } }"""
    auto = "" if for_pdf else "<script>window.onload=()=>setTimeout(()=>window.print(),400)</script>"
    doc = f"<!DOCTYPE html><html lang='fr'><head><meta charset='utf-8'><title>{_e(titre)}</title><style>{css}</style>{auto}</head><body>{''.join(pages)}</body></html>"
    return titre, doc
