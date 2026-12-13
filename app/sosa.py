"""Numérotation Sosa-Stradonitz : la personne de départ porte le n° 1, le père de N porte 2N, la mère 2N+1.
Un ancêtre présent plusieurs fois (implexe) a plusieurs numéros."""
import html
from datetime import datetime

from .textutil import iso_to_display, year_of

MAX_GEN = 40


def numeros(arbre, racine):
    """{person_id: [numéros triés]} pour la racine et tous ses ancêtres."""
    if not racine:
        return {}
    pers = {r["id"]: (r["pere_id"], r["mere_id"]) for r in arbre._q("SELECT id, pere_id, mere_id FROM persons")}
    if racine not in pers:
        return {}
    out, todo = {}, [(racine, 1, 0)]
    while todo:
        pid, n, g = todo.pop()
        out.setdefault(pid, []).append(n)
        if g >= MAX_GEN:
            continue
        pere, mere = pers.get(pid, (None, None))
        if pere in pers:
            todo.append((pere, 2 * n, g + 1))
        if mere in pers:
            todo.append((mere, 2 * n + 1, g + 1))
    return {k: sorted(v) for k, v in out.items()}


def generation(n):
    return n.bit_length()  # 1 → 1, 2-3 → 2, 4-7 → 3…


def chemin(n):
    """13 → « mère du père de la mère » (de l'ancêtre vers la personne de départ)."""
    if n <= 1:
        return "personne de départ"
    pas = ["père" if c == "0" else "mère" for c in bin(n)[3:]]  # de la racine vers l'ancêtre
    return pas[-1] + "".join(" du père" if w == "père" else " de la mère" for w in reversed(pas[:-1]))


def nom_gen(g):
    noms = {1: "Personne de départ", 2: "Parents", 3: "Grands-parents", 4: "Arrière-grands-parents"}
    return noms.get(g, f"{g - 1}e génération d'ancêtres" if g > 4 else "")


def liste(arbre, racine):
    """Ascendance classée par numéro Sosa, par génération, avec le nombre trouvé sur le nombre possible."""
    nums = numeros(arbre, racine)
    if not nums:
        return {"racine": None, "generations": [], "total": 0}
    pers = {r["id"]: r for r in arbre._q("SELECT * FROM persons WHERE id IN (%s)" % ",".join("?" * len(nums)),
                                         list(nums))}
    lignes = []
    for pid, ns in nums.items():
        for n in ns:
            lignes.append((n, pid))
    lignes.sort()
    gens = {}
    for n, pid in lignes:
        p = pers[pid]
        g = generation(n)
        def ev(pre):
            d, l = p.get(f"{pre}_date") or "", p.get(f"{pre}_lieu") or ""
            return " ".join(x for x in (iso_to_display(d), l and f"à {l}") if x)
        gens.setdefault(g, []).append({
            "n": n, "id": pid, "nom": f"{p['prenoms'] or ''} {(p['nom'] or '').upper()}".strip(),
            "naissance": ev("naiss") or ev("bapt"), "deces": ev("deces") or ev("inhum"),
            "autres": [x for x in nums[pid] if x != n], "implexe": len(nums[pid]) > 1,
            "annees": f"{year_of(p.get('naiss_date') or p.get('bapt_date') or '') or '?'}–{year_of(p.get('deces_date') or p.get('inhum_date') or '') or ''}"})
    out = []
    for g in sorted(gens):
        possibles = 1 << (g - 1)
        trouves = len(gens[g])
        out.append({"gen": g, "nom": nom_gen(g), "trouves": trouves, "possibles": possibles,
                    "pct": round(100 * trouves / possibles), "personnes": gens[g]})
    r = pers[racine]
    return {"racine": {"id": racine, "nom": f"{r['prenoms'] or ''} {(r['nom'] or '').upper()}".strip()},
            "generations": out, "total": len(nums)}


def page_html(res, gens_max=None):
    e = html.escape
    corps = []
    for g in res["generations"]:
        if gens_max and g["gen"] > gens_max:
            break
        lignes = "".join(
            f"<tr><td class='n'>{p['n']}</td><td><b>{e(p['nom'])}</b>"
            f"{'<br><span class=im>aussi n° ' + ', '.join(map(str, p['autres'])) + ' (implexe)</span>' if p['autres'] else ''}</td>"
            f"<td>{e(p['naissance'])}</td><td>{e(p['deces'])}</td></tr>" for p in g["personnes"])
        corps.append(f"<h2>Génération {g['gen']} — {e(g['nom'])} <span>{g['trouves']} / {g['possibles']} ({g['pct']} %)</span></h2>"
                     f"<table><thead><tr><th>Sosa</th><th>Nom</th><th>Naissance / baptême</th><th>Décès / inhumation</th></tr></thead>"
                     f"<tbody>{lignes}</tbody></table>")
    titre = f"Ascendance de {res['racine']['nom']}" if res["racine"] else "Ascendance"
    return titre, f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>{e(titre)}</title><style>
@page{{size:A4;margin:14mm 12mm}}body{{font:10.5pt/1.35 "Segoe UI",system-ui,sans-serif;color:#222;margin:0}}
h1{{font-size:18pt;margin:0 0 1mm;color:#2f5d50}}.sous{{color:#666;margin-bottom:4mm}}
h2{{font-size:12.5pt;margin:6mm 0 1.5mm;border-bottom:1.5px solid #2f5d50;padding-bottom:1mm;break-after:avoid}}h2 span{{font-size:9.5pt;color:#777;font-weight:400}}
table{{width:100%;border-collapse:collapse;table-layout:fixed}}th{{text-align:left;font-size:8.5pt;color:#777;font-weight:600;padding:1mm 1.5mm;border-bottom:1px solid #ccc}}
th:first-child{{width:14mm}}td{{padding:1.3mm 1.5mm;border-bottom:1px solid #e5e5e5;vertical-align:top}}tr{{break-inside:avoid}}
td.n{{font-weight:700;color:#2f5d50}}.im{{font-size:8.5pt;color:#a0522d}}.pied{{margin-top:8mm;font-size:8pt;color:#888}}</style></head><body>
<h1>{e(titre)}</h1><div class="sous">Numérotation Sosa-Stradonitz : père = 2 × n, mère = 2 × n + 1 · {res['total']} personne(s) · {datetime.now().strftime('%d/%m/%Y')}</div>
{''.join(corps)}<div class="pied">Mon arbre généalogique · Créé par Aurélien Lefebvre</div></body></html>"""
