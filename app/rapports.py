"""Rapports imprimables : fiche familiale et liste détaillée des descendants."""
import html
from datetime import date

from .textutil import iso_to_display, year_of


def _e(s):
    return html.escape(str(s or ""))


def _nom(p):
    return f"{p.get('prenoms') or ''} {(p.get('nom') or '').upper()}".strip() if p else ""


def _evt(p, pre, mot):
    if not p:
        return ""
    d, l = iso_to_display(p.get(f"{pre}_date") or ""), p.get(f"{pre}_lieu") or ""
    return f"{mot} {('le ' + d) if d and len(p.get(f'{pre}_date') or '') == 10 else ('en ' + d) if d else ''}{(' à ' + l) if l else ''}".strip() if (d or l) else ""


def _profs(arbre, pid):
    return ", ".join(dict.fromkeys(e["valeur"] for e in arbre._q(
        "SELECT valeur FROM events WHERE person_id = ? AND type = 'profession' AND valeur != '' ORDER BY date_debut", (pid,))))


CSS = """@page { size: A4 portrait; margin: 15mm; }
body { font-family: Georgia, 'Times New Roman', serif; color: #2a2620; font-size: 10.5pt; margin: 0; }
h1 { font-size: 17pt; color: #2f5d50; font-weight: normal; margin: 0 0 1mm; }
.sous { color: #6b6458; font-size: 9.5pt; margin-bottom: 5mm; }
.couple { display: grid; grid-template-columns: 1fr 1fr; gap: 5mm; }
.carte { border: 1px solid #d9d2c3; border-radius: 4px; padding: 3mm 4mm; }
.carte h3 { margin: 0 0 1.5mm; font-size: 12pt; } .carte .r { font-size: 8.5pt; text-transform: uppercase; letter-spacing: .5px; color: #7a5a2f; }
.l { margin: .6mm 0; } .m { color: #6b6458; font-size: 9pt; }
h2 { font-size: 11pt; text-transform: uppercase; letter-spacing: .6px; color: #7a5a2f; margin: 6mm 0 2mm; border-bottom: 1px solid #e2dccd; }
table { width: 100%; border-collapse: collapse; font-size: 9.5pt; } td, th { border-bottom: 1px solid #eee8dc; padding: 1.4mm 2mm; text-align: left; vertical-align: top; }
th { font-weight: normal; color: #6b6458; font-size: 8.5pt; text-transform: uppercase; }
.desc div { margin: .8mm 0; } .num { color: #c9a35b; font-weight: bold; margin-right: 2mm; }
.cj { color: #6b6458; } .pied { margin-top: 8mm; font-size: 8.5pt; color: #8a8478; }
@media screen { body { background: #ddd; } .feuille { background: #fff; width: 180mm; margin: 8mm auto; padding: 14mm; } }"""


def _doc(titre, corps, for_pdf):
    auto = "" if for_pdf else "<script>window.onload=()=>setTimeout(()=>window.print(),400)</script>"
    return titre, (f"<!DOCTYPE html><html lang='fr'><head><meta charset='utf-8'><title>{_e(titre)}</title>"
                   f"<style>{CSS}</style>{auto}</head><body><div class='feuille'>{corps}"
                   f"<div class='pied'>Imprimé le {date.today().strftime('%d/%m/%Y')} avec Mon arbre généalogique</div></div></body></html>")


def fiche_familiale(arbre, pid, for_pdf=False):
    p = arbre.raw(pid)
    if not p:
        raise ValueError("Personne introuvable")
    blocs = []
    conjoints = arbre.spouses(pid) or [None]
    for c in conjoints:
        u = arbre.union(pid, c["id"]) if c else {}
        mar = ""
        if u and (u.get("mariage_date") or u.get("mariage_lieu")):
            mar = "Mariage " + " ".join(x for x in (("le " + iso_to_display(u["mariage_date"])) if u.get("mariage_date") else "",
                                                   ("à " + u["mariage_lieu"]) if u.get("mariage_lieu") else "") if x)
        if u and u.get("divorce_date"):
            mar += f" · divorce en {iso_to_display(u['divorce_date'])}"

        def carte(x, role):
            if not x:
                return f"<div class='carte'><div class='r'>{role}</div><p class='m'>Non renseigné</p></div>"
            pe, me = arbre.parents(x["id"])
            lignes = [_evt(x, "naiss", "Né(e)"), _evt(x, "bapt", "Baptisé(e)"), _evt(x, "deces", "Décédé(e)"),
                      _evt(x, "inhum", "Inhumé(e)")]
            pr = _profs(arbre, x["id"])
            return (f"<div class='carte'><div class='r'>{role}</div><h3>{_e(_nom(x))}</h3>"
                    + "".join(f"<div class='l'>{_e(l)}</div>" for l in lignes if l)
                    + (f"<div class='l'>Profession : {_e(pr)}</div>" if pr else "")
                    + (f"<div class='l m'>Père : {_e(_nom(pe))}</div>" if pe else "")
                    + (f"<div class='l m'>Mère : {_e(_nom(me))}</div>" if me else "") + "</div>")
        hom, fem = (p, c) if p.get("sexe") != "F" else (c, p)
        enfants = [e for e in arbre.children(pid) if (c is None and not (e["pere_id"] and e["mere_id"]))
                   or (c and c["id"] in (e["pere_id"], e["mere_id"]))]
        lignes = "".join(
            f"<tr><td>{i}</td><td><b>{_e(_nom(e))}</b><div class='m'>{_e(_profs(arbre, e['id']))}</div></td>"
            f"<td>{_e(_evt(e, 'naiss', ''))}</td><td>{_e(_evt(e, 'deces', ''))}</td>"
            f"<td>{_e(', '.join(_nom(s) for s in arbre.spouses(e['id'])))}</td></tr>"
            for i, e in enumerate(enfants, 1))
        blocs.append(f"""<h1>Fiche familiale</h1><div class="sous">{_e(_nom(hom) or '?')} et {_e(_nom(fem) or '?')}{(' — ' + _e(mar)) if mar else ''}</div>
          <div class="couple">{carte(hom, 'Époux / père')}{carte(fem, 'Épouse / mère')}</div>
          <h2>Enfants ({len(enfants)})</h2>
          {f'<table><tr><th>#</th><th>Enfant</th><th>Naissance</th><th>Décès</th><th>Conjoint(s)</th></tr>{lignes}</table>' if enfants else '<p class="m">Aucun enfant enregistré.</p>'}""")
    corps = "<div style='page-break-after:always'></div>".join(blocs)
    return _doc(f"Fiche familiale — {_nom(p)}", corps, for_pdf)


def liste_descendants(arbre, pid, gens=5, for_pdf=False):
    p = arbre.raw(pid)
    if not p:
        raise ValueError("Personne introuvable")
    lignes = []

    def walk(x, num, depth):
        det = "; ".join(v for v in (_evt(x, "naiss", "né(e)"), _evt(x, "deces", "décédé(e)"), _profs(arbre, x["id"])) if v)
        cj = []
        for c in arbre.spouses(x["id"]):
            u = arbre.union(x["id"], c["id"]) or {}
            m = (" (mariage " + " ".join(v for v in (iso_to_display(u.get("mariage_date") or ""),
                                                   ("à " + u["mariage_lieu"]) if u.get("mariage_lieu") else "") if v) + ")") \
                if (u.get("mariage_date") or u.get("mariage_lieu")) else ""
            yn, yd = year_of(c.get("naiss_date") or ""), year_of(c.get("deces_date") or "")
            cj.append(f"× {_nom(c)}{f' ({yn or chr(63)}–{yd or chr(32)})'.replace(' )', ')') if (yn or yd) else ''}{m}")
        lignes.append(f"<div style='margin-left:{(depth - 1) * 7}mm'><span class='num'>{num}</span><b>{_e(_nom(x))}</b>"
                      f"{(' — ' + _e(det)) if det else ''}{''.join(f'<div class=cj style=margin-left:9mm>{_e(t)}</div>' for t in cj)}</div>")
        if depth < gens:
            for i, c in enumerate(arbre.children(x["id"]), 1):
                walk(c, f"{num}.{i}", depth + 1)
    walk(p, "1", 1)
    corps = (f"<h1>Descendance de {_e(_nom(p))}</h1><div class='sous'>Liste détaillée sur {gens} générations, "
             f"numérotation d'Aboville — {len(lignes)} personnes</div><div class='desc'>{''.join(lignes)}</div>")
    return _doc(f"Descendants de {_nom(p)}", corps, for_pdf)
