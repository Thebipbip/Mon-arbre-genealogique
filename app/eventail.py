"""Vue « éventail » de l'ascendance (roue Sosa) : SVG en arcs concentriques.

Fonctions publiques :
- svg_eventail(arbre, pid, gens=5, demi=True, pour_impression=False, coloration="lignee")
    -> chaîne SVG autonome (style intégré). Chaque case connue est un <g class="case" data-id="…"
    data-sosa="…">, chaque case vide un <g class="case vide" data-sosa="…">.
- page_html_eventail(arbre, pid, gens=5, fmt="A4", demi=True, for_pdf=False, coloration="lignee")
    -> (titre, document HTML) prêt à imprimer, même présentation que app/impression.py.

Géométrie : 1 au centre, puis 2 (père) / 3 (mère), etc. Le père et sa lignée sont à gauche,
la mère et sa lignée à droite. En demi-cercle les générations s'étalent sur 180°, en cercle complet
sur 360° (la lignée paternelle occupe la moitié gauche).
Les premières couronnes ont leurs textes courbés le long de l'arc ; dès que les cases deviennent
étroites, les textes sont tournés dans l'axe du rayon (toujours lisibles de gauche à droite).
"""
import html
import math
from datetime import datetime

from .textutil import year_of

# poids radial de chaque couronne (0 = disque central)
_POIDS = [1.05, 0.95, 0.95, 0.95, 1.30, 1.30, 1.25, 1.2]
_R = 1000.0  # rayon extérieur en unités SVG

PALETTE_GEN = ["#efe9dc", "#dfeae5", "#e4ebf5", "#f5eddc", "#f2e3e8", "#e6eedb", "#ebe5f3", "#f3e7dc"]


def _e(s):
    return html.escape(s or "", quote=True)


# ---------------------------------------------------------------- données
def _ascendance(arbre, pid, gens):
    out = {1: arbre.raw(pid)}
    for n in range(1, 2 ** (gens - 1)):
        p = out.get(n)
        if not p:
            continue
        if p.get("pere_id"):
            out[2 * n] = arbre.raw(p["pere_id"])
        if p.get("mere_id"):
            out[2 * n + 1] = arbre.raw(p["mere_id"])
    return {k: v for k, v in out.items() if v}


def _annees(p):
    yn = year_of(p.get("naiss_date") or "") or year_of(p.get("bapt_date") or "")
    yd = year_of(p.get("deces_date") or "") or year_of(p.get("inhum_date") or "")
    if not (yn or yd):
        return ""
    if yn and yd:
        return f"{yn} – {yd}"
    return f"° {yn}" if yn else f"† {yd}"


def _lignes_candidates(p):
    """Variantes de texte de la plus riche à la plus courte : [(texte, rôle)]."""
    nom = (p.get("nom") or "").upper() or "?"
    prenoms = (p.get("prenoms") or "").strip()
    if not prenoms and p.get("placeholder"):
        prenoms = "(à identifier)"
    p1 = prenoms.split(" ")[0] if prenoms else ""
    an = _annees(p)
    c = []
    if prenoms:
        c.append([(nom, "n"), (prenoms, "p")] + ([(an, "a")] if an else []))
        if p1 != prenoms:
            c.append([(nom, "n"), (p1, "p")] + ([(an, "a")] if an else []))
        c.append([(nom, "n"), (p1, "p")])
        c.append([(f"{nom} {p1}", "n")] + ([(an, "a")] if an else []))
        c.append([(f"{nom} {p1}", "n")])
    else:
        c.append([(nom, "n")] + ([(an, "a")] if an else []))
    c.append([(nom, "n")])
    return c


_TYPE = [[("DUPONT-LEROY", "n"), ("Jean-Pierre", "p"), ("1900 – 1980", "a")]]  # gabarit d'une case
_TAILLE = {"n": 1.0, "p": 0.9, "a": 0.78}
_LARG = {"n": 0.64, "p": 0.53, "a": 0.52}  # largeur moyenne d'un caractère / corps


def _ajuste(cands, longueur, epaisseur, fs_max, fs_min):
    """Choisit la variante et le corps de texte qui tiennent dans longueur × epaisseur."""
    best = None
    for lignes in cands:
        h = sum(_TAILLE[r] * 1.2 for _, r in lignes)
        fs = epaisseur / h
        for t, r in lignes:
            fs = min(fs, longueur / max(1, len(t) * _LARG[r] * _TAILLE[r]))
        fs = min(fs, fs_max)
        if fs >= fs_min:
            return lignes, fs
        if best is None or fs > best[1]:
            best = (lignes, fs)
    # rien ne tient : variante la plus courte au corps minimal, texte tronqué
    lignes = cands[-1]
    fs = max(fs_min * 0.85, min(fs_max, epaisseur / sum(_TAILLE[r] * 1.2 for _, r in lignes)))
    out = []
    for t, r in lignes:
        maxc = int(longueur / (fs * _LARG[r] * _TAILLE[r]))
        if len(t) > maxc:
            t = t[: max(1, maxc - 1)] + "…"
        out.append((t, r))
    return out, fs


# ---------------------------------------------------------------- géométrie
def _pt(cx, cy, r, a):
    return cx + r * math.cos(a), cy - r * math.sin(a)


def _secteur(cx, cy, r1, r2, a1, a2):
    """Couronne entre r1 et r2, de l'angle a1 à a2 (a1 > a2, sens horaire à l'écran)."""
    large = 1 if (a1 - a2) > math.pi else 0
    if r1 <= 0.01:  # disque / demi-disque central
        if a1 - a2 >= 2 * math.pi - 1e-6:
            return f"M{cx - r2:.1f},{cy:.1f} a{r2:.1f},{r2:.1f} 0 1 1 {2 * r2:.1f},0 a{r2:.1f},{r2:.1f} 0 1 1 {-2 * r2:.1f},0Z"
        x1, y1 = _pt(cx, cy, r2, a1)
        x2, y2 = _pt(cx, cy, r2, a2)
        return f"M{cx:.1f},{cy:.1f} L{x1:.1f},{y1:.1f} A{r2:.1f},{r2:.1f} 0 {large} 1 {x2:.1f},{y2:.1f}Z"
    x1, y1 = _pt(cx, cy, r2, a1)
    x2, y2 = _pt(cx, cy, r2, a2)
    x3, y3 = _pt(cx, cy, r1, a2)
    x4, y4 = _pt(cx, cy, r1, a1)
    return (f"M{x1:.1f},{y1:.1f} A{r2:.1f},{r2:.1f} 0 {large} 1 {x2:.1f},{y2:.1f} "
            f"L{x3:.1f},{y3:.1f} A{r1:.1f},{r1:.1f} 0 {large} 0 {x4:.1f},{y4:.1f}Z")


def _couleur(n, g, gens, coloration):
    if g == 0:
        return "#efe9dc"
    if coloration == "generation":
        return PALETTE_GEN[g % len(PALETTE_GEN)]
    pat = n >> (g - 1) == 2  # ancêtre du père
    t = (g - 1) / max(1, gens - 2)  # 0 → 1 en s'éloignant du centre
    if pat:
        return f"hsl(212, {38 - 12 * t:.0f}%, {84 + 9 * t:.0f}%)"
    return f"hsl(342, {40 - 12 * t:.0f}%, {86 + 8 * t:.0f}%)"


def svg_eventail(arbre, pid, gens=5, demi=True, pour_impression=False, coloration="lignee"):
    """SVG de l'éventail d'ascendance (3 à 7 générations, centre compris)."""
    p0 = arbre.raw(int(pid))
    if not p0:
        raise ValueError("Personne introuvable")
    gens = max(2, min(int(gens), 7))
    demi = bool(demi) and str(demi).lower() not in ("0", "false", "non")
    sosa = _ascendance(arbre, int(pid), gens)

    poids = _POIDS[:gens]
    if not demi:  # en cercle complet les couronnes extérieures sont plus larges en angle
        poids = [w * (0.9 if i == 0 else 1) for i, w in enumerate(poids)]
    poids[-1] *= 0.7 if gens >= 7 else (0.8 if gens == 6 else 0.92)  # la dernière couronne est limitée par l'angle, pas le rayon
    tot = sum(poids)
    radii = [0.0]
    for w in poids:
        radii.append(radii[-1] + w / tot * _R)

    marge = 14.0
    if demi:
        A0, span = math.pi, math.pi
        W, H = 2 * _R + 2 * marge, _R + 2 * marge + 18
        cx, cy = W / 2, _R + marge
    else:
        A0, span = 1.5 * math.pi, 2 * math.pi
        W = H = 2 * _R + 2 * marge
        cx, cy = W / 2, H / 2

    uid = f"ev{int(pid)}g{gens}{'d' if demi else 'c'}"
    fs_min = 10.5 if gens >= 7 else 12.0
    fonds, textes, defs = [], [], []

    for g in range(gens):
        r1, r2 = radii[g], radii[g + 1]
        nslots = 2 ** g
        da = span / nslots
        for i in range(nslots):
            n = nslots + i
            a1 = A0 - i * da
            a2 = a1 - da
            am = (a1 + a2) / 2
            p = sosa.get(n)
            d = _secteur(cx, cy, r1, r2, a1, a2) if g else _secteur(cx, cy, 0, r2, A0, A0 - span)
            if not p:
                enfant_connu = n // 2 in sosa
                if not enfant_connu and g >= 2:
                    fonds.append(f'<path d="{d}" class="fantome"/>')
                    continue
                fonds.append(f'<g class="case vide" data-sosa="{n}"><path d="{d}"/></g>')
                continue
            fill = _couleur(n, g, gens, coloration)
            fonds.append(f'<g class="case" data-id="{p["id"]}" data-sosa="{n}">'
                         f'<path d="{d}" fill="{fill}"/><title>{_e(_titre(p, n))}</title></g>')
            cands = _lignes_candidates(p)
            # ---- centre
            if g == 0:
                if demi:
                    lon, ep = r2 * 1.55, r2 * 0.62
                    lignes, fs = _ajuste(cands, lon, ep, 46, fs_min)
                    y = cy - r2 * 0.36 - _hauteur(lignes, fs) / 2
                else:
                    lon, ep = r2 * 1.6, r2 * 1.1
                    lignes, fs = _ajuste(cands, lon, ep, 46, fs_min)
                    y = cy - _hauteur(lignes, fs) / 2
                for t, r in lignes:
                    s = fs * _TAILLE[r]
                    y += s * 0.95
                    textes.append(f'<text x="{cx:.1f}" y="{y:.1f}" font-size="{s:.1f}" '
                                  f'class="t{r}" text-anchor="middle" data-sosa="{n}">{_e(t)}</text>')
                    y += s * 0.25
                continue
            larc = (r1 + (r2 - r1) * 0.2) * da  # longueur d'arc utile (côté intérieur)
            ring = r2 - r1
            fs_num = max(8.0, min(13.0, ring * 0.07))
            tangent = (r1 + r2) / 2 * da >= ring * 1.15
            if tangent:
                fs_g = _ajuste(_TYPE, larc * 0.9, ring * 0.78 - fs_num, 40, fs_min)[1]
                lignes, fs = _ajuste(cands, larc * 0.9, ring * 0.78 - fs_num, fs_g, fs_min)
                haut = math.sin(am) >= -1e-6  # texte au-dessus du centre : lu de gauche à droite
                u = 1 if haut else -1
                hb = _hauteur(lignes, fs)
                rc = (r1 + r2) / 2 + u * fs_num * 0.45
                cum = 0.0
                for k, (t, r) in enumerate(lignes):
                    s = fs * _TAILLE[r]
                    if haut:  # haut des lettres vers l'extérieur
                        rb = rc + hb / 2 - cum - s * 0.85
                    else:     # haut des lettres vers le centre
                        rb = rc - hb / 2 + cum + s * 0.85
                    cum += s * 1.2
                    pid_path = f"{uid}p{n}l{k}"
                    if haut:
                        xa, ya = _pt(cx, cy, rb, a1)
                        xb, yb = _pt(cx, cy, rb, a2)
                        defs.append(f'<path id="{pid_path}" d="M{xa:.1f},{ya:.1f} A{rb:.1f},{rb:.1f} 0 0 1 {xb:.1f},{yb:.1f}"/>')
                    else:
                        xa, ya = _pt(cx, cy, rb, a2)
                        xb, yb = _pt(cx, cy, rb, a1)
                        defs.append(f'<path id="{pid_path}" d="M{xa:.1f},{ya:.1f} A{rb:.1f},{rb:.1f} 0 0 0 {xb:.1f},{yb:.1f}"/>')
                    textes.append(f'<text font-size="{s:.1f}" class="t{r}" data-sosa="{n}"><textPath href="#{pid_path}" '
                                  f'startOffset="50%" text-anchor="middle">{_e(t)}</textPath></text>')
                # numéro Sosa au bord extérieur (ou intérieur en bas)
                rn = (r1 + fs_num * 1.15) if haut else (r2 - fs_num * 0.5)
                xn, yn = _pt(cx, cy, rn, am)
                rot = 90 - math.degrees(am) if haut else -90 - math.degrees(am)
                textes.append(f'<text x="{xn:.1f}" y="{yn:.1f}" font-size="{fs_num:.1f}" class="num" '
                              f'text-anchor="middle" transform="rotate({rot:.2f} {xn:.1f} {yn:.1f})">{n}</text>')
            else:
                epaisseur = r1 * da * 0.86
                longueur = ring * 0.92 - fs_num * 2.2
                fs_g = _ajuste(_TYPE, longueur, epaisseur, 30, fs_min)[1]
                lignes, fs = _ajuste(cands, longueur, epaisseur, fs_g, fs_min)
                droite = math.cos(am) > 1e-6
                rot = -math.degrees(am) if droite else 180 - math.degrees(am)
                rm = (r1 + r2) / 2 - fs_num * 0.75  # laisse la place du numéro côté extérieur
                xm, ym = _pt(cx, cy, rm, am)
                hb = _hauteur(lignes, fs)
                y = -hb / 2
                tsp = []
                for t, r in lignes:
                    s = fs * _TAILLE[r]
                    y += s * 0.95
                    tsp.append(f'<text x="0" y="{y:.1f}" font-size="{s:.1f}" class="t{r}" '
                               f'text-anchor="middle">{_e(t)}</text>')
                    y += s * 0.25
                textes.append(f'<g transform="translate({xm:.1f} {ym:.1f}) rotate({rot:.2f})" '
                              f'data-sosa="{n}">{"".join(tsp)}</g>')
                xn, yn = _pt(cx, cy, r2 - fs_num * 1.0, am)
                textes.append(f'<text x="{xn:.1f}" y="{yn:.1f}" font-size="{fs_num:.1f}" class="num" '
                              f'text-anchor="middle" dominant-baseline="central" '
                              f'transform="rotate({rot:.2f} {xn:.1f} {yn:.1f})">{n}</text>')

    style = (
        ".case path{stroke:#fff;stroke-width:2.2}"
        ".case.vide path{fill:#fbf9f4;stroke:#c9c1b1;stroke-width:1.4;stroke-dasharray:7 5}"
        ".fantome{fill:none;stroke:#e6e0d4;stroke-width:1;stroke-dasharray:3 6}"
        "text{font-family:'Segoe UI',-apple-system,'Helvetica Neue',Arial,sans-serif;fill:#2b2a27}"
        ".tn{font-weight:700;letter-spacing:.2px}.tp{fill:#3b3934}.ta{fill:#6f6a61}"
        ".num{fill:#9a9384;font-size-adjust:none}"
        "text{pointer-events:none}"
    )
    if not pour_impression:
        style += (".case{cursor:pointer}.case:not(.vide):hover path{filter:brightness(.94);"
                  "stroke:#2f5d50;stroke-width:3}")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {H:.0f}" class="eventail" '
            f'data-gens="{gens}" data-demi="{1 if demi else 0}">'
            f'<style>{style}</style><defs>{"".join(defs)}</defs>'
            f'<g class="fonds">{"".join(fonds)}</g><g class="textes">{"".join(textes)}</g></svg>')


def _hauteur(lignes, fs):
    return sum(fs * _TAILLE[r] * 1.2 for _, r in lignes)


def _titre(p, n):
    nom = f"{p.get('prenoms') or ''} {(p.get('nom') or '').upper()}".strip()
    an = _annees(p)
    lieu = p.get("naiss_lieu") or p.get("deces_lieu") or ""
    return " · ".join(x for x in (f"Sosa {n}", nom, an, lieu) if x)


# ---------------------------------------------------------------- page imprimable
def page_html_eventail(arbre, pid, gens=5, fmt="A4", demi=True, for_pdf=False, coloration="lignee"):
    """(titre, HTML) : page « Éventail » au même style que les autres impressions."""
    from .impression import CSS, FORMATS, _name
    p = arbre.raw(int(pid))
    if not p:
        raise ValueError("Personne introuvable")
    gens = max(2, min(int(gens), 7))
    fmt = fmt if fmt in FORMATS else "A4"
    w, h = FORMATS[fmt]
    pr, nom = _name(p)
    qui = f"{pr} {nom}".strip()
    title = f"Éventail généalogique de {qui}"
    today = datetime.now().strftime("%d/%m/%Y")
    n_connus = len(_ascendance(arbre, int(pid), gens))
    svg = svg_eventail(arbre, pid, gens, demi, pour_impression=True, coloration=coloration)
    svg = svg.replace('class="eventail"',
                      f'class="eventail" style="display:block;width:100%;max-height:{h - 20 - 30}mm"', 1)
    legende = ("<span style='color:#5b7fa8'>■</span> lignée paternelle &nbsp; "
               "<span style='color:#b0657f'>■</span> lignée maternelle &nbsp; " if coloration != "generation" else "")
    page = (f"<div class='page'><h1>{html.escape(title)}</h1><div class='sous'>{gens} générations · "
            f"{n_connus} personne(s) connue(s) sur {2 ** gens - 1} · {legende}numéro Sosa en petit "
            f"dans chaque case</div>"
            f"<div style='display:flex;justify-content:center'>{svg}"
            f"</div><div class='pied'><span>Mon arbre généalogique · imprimé le {today}</span>"
            f"<span>Données saisies et propositions INSEE acceptées</span></div></div>")
    css = CSS % {"fmt": fmt, "w": w, "h": h}
    doc = (f"<!DOCTYPE html><html lang='fr'><head><meta charset='utf-8'><title>{html.escape(title)}</title>"
           f"<style>{css}</style></head><body>"
           + ("" if for_pdf else
              f"<div class='barre'><button onclick='window.print()'>Imprimer</button> "
              f"<span style='color:#77726a'>Choisis {fmt} paysage dans la fenêtre d'impression.</span></div>")
           + page
           + ("" if for_pdf else
              "<script>window.addEventListener('load',()=>setTimeout(()=>window.print(),400));</script>")
           + "</body></html>")
    return title, doc
