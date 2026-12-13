"""Affiche grand format (A3 à A0) : arbre d'ascendance ou éventail, en un seul PDF pour un imprimeur."""
import html

from .textutil import year_of

FORMATS = {"A3": (420, 297), "A2": (594, 420), "A1": (841, 594), "A0": (1189, 841)}  # paysage, en mm
LIGNEES = ["#4a76a8", "#5e9a7e", "#b0657f", "#c08a3e", "#7a6aa8", "#3f8f9a", "#a8604a", "#8a8f3e"]


def _clair(hexa, k=0.82):
    r, g, b = (int(hexa[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(int(c + (255 - c) * k) for c in (r, g, b))


def _ancetres(arbre, racine, gens):
    pers = {r["id"]: r for r in arbre._q("SELECT * FROM persons")}
    slots = {}
    def go(pid, n, g):
        if not pid or pid not in pers or g > gens:
            return
        slots[n] = pers[pid]
        go(pers[pid]["pere_id"], 2 * n, g + 1)
        go(pers[pid]["mere_id"], 2 * n + 1, g + 1)
    go(racine, 1, 1)
    return slots


def _ajuste(texte, largeur, taille, mini):
    """Taille de police pour que le texte tienne (estimation 0,56 em par caractère)."""
    if not texte:
        return taille
    return max(mini, min(taille, largeur / (0.56 * len(texte))))


def _lignes(p):
    prenoms = (p["prenoms"] or "").strip()
    nom = (p["nom"] or "").upper()
    yn = year_of(p.get("naiss_date") or p.get("bapt_date") or "")
    yd = year_of(p.get("deces_date") or p.get("inhum_date") or "")
    dates = f"{yn or '?'} – {yd or ''}".strip() if (yn or yd) else ""
    lieu = (p.get("naiss_lieu") or p.get("bapt_lieu") or "").replace(" (", " (").strip()
    return prenoms, nom, dates, lieu


def svg_arbre(arbre, racine, gens, fmt, titre, sous_titre):
    W, H = FORMATS[fmt]
    m = 12
    slots = _ancetres(arbre, racine, gens)
    haut_titre = 26 if titre else 8
    zone_h = H - 2 * m - haut_titre
    rang = zone_h / gens
    e = html.escape
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{H}mm" viewBox="0 0 {W} {H}" '
           f'font-family="Segoe UI, Helvetica, Arial, sans-serif">',
           f'<rect width="{W}" height="{H}" fill="#fbf8f1"/>']
    if titre:
        out.append(f'<text x="{W / 2}" y="{m + 11}" text-anchor="middle" font-size="{min(16, W / 40):.1f}" '
                   f'font-weight="600" fill="#2f5d50">{e(titre)}</text>')
        if sous_titre:
            out.append(f'<text x="{W / 2}" y="{m + 19}" text-anchor="middle" font-size="{min(6.5, W / 95):.1f}" fill="#77726a">{e(sous_titre)}</text>')

    def boite(n):
        g = n.bit_length()
        rangee = 1 << (g - 1)
        i = n - rangee
        larg = (W - 2 * m) / rangee
        x = m + i * larg
        y = H - m - g * rang
        return x, y, larg, rang

    traits = []
    cadres = []
    for g in range(1, gens + 1):
        for n in range(1 << (g - 1), 1 << g):
            x, y, larg, h = boite(n)
            pad_x, pad_y = min(2.2, larg * 0.08), min(3.5, h * 0.12)
            bx, by, bw, bh = x + pad_x, y + pad_y, larg - 2 * pad_x, h - 2 * pad_y - (4 if g < gens else 0)
            # lignée : quart de l'arbre auquel appartient l'ancêtre (à partir de la 3e génération)
            lig = (n >> max(0, g - 3)) - 4 if g >= 3 else None
            coul = LIGNEES[lig % len(LIGNEES)] if lig is not None else "#2f5d50"
            p = slots.get(n)
            # traits vers les parents
            if g < gens and (slots.get(2 * n) or slots.get(2 * n + 1)) and p:
                px1 = boite(2 * n)[0] + boite(2 * n)[2] / 2
                px2 = boite(2 * n + 1)[0] + boite(2 * n + 1)[2] / 2
                cx, ytop = bx + bw / 2, by
                yb = ytop - pad_y - 0.5
                traits.append(f'<path d="M{cx:.2f},{ytop:.2f} V{yb:.2f} M{px1:.2f},{yb:.2f} H{px2:.2f}" />')
                for k, px in ((2 * n, px1), (2 * n + 1, px2)):
                    if slots.get(k):
                        pb = boite(k)
                        traits.append(f'<path d="M{px:.2f},{yb:.2f} V{pb[1] + pb[3] - (4 if k.bit_length() < gens else 0) - min(3.5, pb[3] * 0.12):.2f}" />')
            if not p:
                cadres.append(f'<rect x="{bx:.2f}" y="{by:.2f}" width="{bw:.2f}" height="{bh:.2f}" rx="1.5" fill="none" '
                              f'stroke="#d8d1c2" stroke-width="0.3" stroke-dasharray="1.2 1.2"/>')
                continue
            prenoms, nom, dates, lieu = _lignes(p)
            cadres.append(f'<rect x="{bx:.2f}" y="{by:.2f}" width="{bw:.2f}" height="{bh:.2f}" rx="1.8" fill="{_clair(coul, 0.86)}" '
                          f'stroke="{coul}" stroke-width="{0.5 if g < 5 else 0.35}"/>')
            vertical = bw < 30
            if vertical:  # cases étroites : texte tourné
                L, Ht = bh - 3, bw
                cx, cy = bx + bw / 2, by + bh / 2
                lignes = [x for x in (f"{prenoms} {nom}".strip(), dates, lieu) if x][: max(1, int(Ht // 4.2))]
                fs0 = min(5.2, Ht / (len(lignes) * 1.25 + 0.4))
                t = []
                for k, s in enumerate(lignes):
                    fs = _ajuste(s, L, fs0 * (1 if k == 0 else 0.82), 1.6)
                    dy = (k - (len(lignes) - 1) / 2) * fs0 * 1.2 + fs * 0.35
                    fw = ' font-weight="600"' if k == 0 else ""
                    t.append(f'<text x="0" y="{dy:.2f}" font-size="{fs:.2f}"{fw} '
                             f'fill="{"#222" if k == 0 else "#555"}" text-anchor="middle">{e(s)}</text>')
                cadres.append(f'<g transform="translate({cx:.2f},{cy:.2f}) rotate(-90)">{"".join(t)}</g>')
            else:
                lignes = [(prenoms, 0.95, "500", "#222"), (nom, 1.0, "700", "#222"), (dates, 0.8, "400", "#444"), (lieu, 0.72, "400", "#666")]
                lignes = [l for l in lignes if l[0]]
                fs0 = min(7.5 if g <= 2 else 6, bh / (len(lignes) * 1.3 + 0.6))
                tot = sum(fs0 * l[1] * 1.25 for l in lignes)
                yy = by + (bh - tot) / 2
                for s, k, w, c in lignes:
                    fs = _ajuste(s, bw - 3, fs0 * k, 1.6)
                    yy += fs0 * k * 1.25
                    cadres.append(f'<text x="{bx + bw / 2:.2f}" y="{yy - fs0 * k * 0.3:.2f}" text-anchor="middle" font-size="{fs:.2f}" '
                                  f'font-weight="{w}" fill="{c}">{e(s)}</text>')
    out.append(f'<g fill="none" stroke="#9a948a" stroke-width="0.4">{"".join(traits)}</g>')
    out += cadres
    out.append(f'<text x="{W - m}" y="{H - 4}" text-anchor="end" font-size="2.6" fill="#9a948a">Mon arbre généalogique · Créé par Aurélien Lefebvre</text>')
    out.append("</svg>")
    return "".join(out), sum(1 for _ in slots)


def page_html(arbre, racine, gens=5, fmt="A2", modele="arbre", titre=None, sous_titre=None):
    fmt = fmt if fmt in FORMATS else "A2"
    gens = max(3, min(int(gens), 8 if modele == "arbre" else 7))
    p = arbre.raw(int(racine))
    if not p:
        raise ValueError("Personne introuvable")
    nom = f"{p['prenoms'] or ''} {(p['nom'] or '').upper()}".strip()
    titre = titre if titre is not None else f"Les ancêtres de {nom}"
    sous_titre = sous_titre if sous_titre is not None else f"{gens} générations"
    W, H = FORMATS[fmt]
    if modele == "eventail":
        from .eventail import svg_eventail
        svg = svg_eventail(arbre, int(racine), gens, True, pour_impression=True)
        svg = svg if isinstance(svg, str) else svg.get("svg", "")
        corps = (f'<div class="t">{html.escape(titre)}</div><div class="s">{html.escape(sous_titre)}</div>'
                 f'<div class="ev">{svg}</div><div class="pied">Mon arbre généalogique · Créé par Aurélien Lefebvre</div>')
        n = None
    else:
        svg, n = svg_arbre(arbre, int(racine), gens, fmt, titre, sous_titre)
        corps = svg
    doc = f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>{html.escape(titre)}</title><style>
@page{{size:{W}mm {H}mm;margin:0}}html,body{{margin:0;padding:0;background:#fbf8f1}}
body>svg{{display:block;width:{W}mm;height:{H}mm}}
.t{{text-align:center;font:600 {min(16, W / 40) * 3.78:.0f}px 'Segoe UI',sans-serif;color:#2f5d50;padding-top:12mm}}
.s{{text-align:center;font:{min(6.5, W / 95) * 3.78:.0f}px 'Segoe UI',sans-serif;color:#77726a}}
.ev{{height:{H - 40}mm;display:flex;justify-content:center;align-items:center}}.ev svg{{max-width:{W - 24}mm;max-height:{H - 44}mm;width:100%;height:100%}}
.pied{{position:fixed;right:12mm;bottom:4mm;font:10px 'Segoe UI',sans-serif;color:#9a948a}}
</style></head><body>{corps}</body></html>"""
    return doc, n
