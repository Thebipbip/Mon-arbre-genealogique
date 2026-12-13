"""Pages imprimables : arbre d'ascendance (numérotation Sosa) et liste de descendance."""
import html
import re
from datetime import datetime
from pathlib import Path

from .textutil import iso_to_display, year_of

FORMATS = {"A4": (297, 210), "A3": (420, 297)}  # paysage, en mm


def _e(s):
    return html.escape(s or "")


def _dates(p):
    n, d = iso_to_display(p["naiss_date"]), iso_to_display(p["deces_date"])
    parts = []
    if n:
        parts.append(f"° {n}")
    if d:
        parts.append(f"† {d}")
    return "  ".join(parts)


def _years(p):
    yn, yd = year_of(p["naiss_date"]), year_of(p["deces_date"])
    if not (yn or yd):
        return ""
    return f"{yn or '?'} – {yd or ''}".strip()


def _lieu(p):
    return (p["naiss_lieu"] or p["deces_lieu"] or "").replace(" (", " (")


def _name(p):
    pr = p["prenoms"] or ("(à identifier)" if p["placeholder"] else "")
    return pr, (p["nom"] or "").upper()


# ---------------------------------------------------------------- ascendance
def ascendance(arbre, pid, gens):
    """{numéro Sosa: personne} : 1 = la personne, 2n = père de n, 2n+1 = mère de n."""
    out = {1: arbre.raw(pid)}
    for n in range(1, 2 ** (gens - 1)):
        p = out.get(n)
        if not p:
            continue
        if p["pere_id"]:
            out[2 * n] = arbre.raw(p["pere_id"])
        if p["mere_id"]:
            out[2 * n + 1] = arbre.raw(p["mere_id"])
    return {k: v for k, v in out.items() if v}


def _svg_ascendance(sosa, gens, width, height):
    col_w = width / gens
    box_w = col_w - 6
    parts = []
    centers = {}
    for g in range(gens):
        slots = 2 ** g
        slot_h = height / slots
        box_h = min(slot_h - 2.5, 26)
        fs = max(2.2, min(4.2, box_h / 4.2))
        for i in range(slots):
            n = slots + i
            cx = g * col_w + 3
            cy = (i + 0.5) * slot_h
            centers[n] = (cx, cy, box_w, box_h)
            p = sosa.get(n)
            if not p:
                if n > 1 and sosa.get(n // 2):
                    parts.append(f'<rect x="{cx:.1f}" y="{cy - box_h / 2:.1f}" width="{box_w:.1f}" '
                                 f'height="{box_h:.1f}" rx="1.5" class="vide"/>')
                continue
            col = {"M": "#4a76a8", "F": "#b0657f"}.get(p["sexe"], "#b9b2a4")
            parts.append(f'<rect x="{cx:.1f}" y="{cy - box_h / 2:.1f}" width="{box_w:.1f}" '
                         f'height="{box_h:.1f}" rx="1.5" class="box"/>')
            parts.append(f'<rect x="{cx:.1f}" y="{cy - box_h / 2:.1f}" width="1.3" '
                         f'height="{box_h:.1f}" fill="{col}"/>')
            pr, nom = _name(p)
            lines = [(f"{nom} {pr}".strip(), "b", fs)]
            if box_h >= 9:
                lines.append((_dates(p) if box_h >= 13 else _years(p), "", fs * 0.85))
            if box_h >= 17 and _lieu(p):
                lines.append((_lieu(p), "g", fs * 0.8))
            total = sum(l[2] * 1.25 for l in lines)
            y = cy - total / 2 + lines[0][2]
            for text, cls, size in lines:
                max_chars = int((box_w - 4) / (size * (0.58 if cls == "b" else 0.48)))
                if len(text) > max_chars:
                    text = text[: max_chars - 1] + "…"
                parts.append(f'<text x="{cx + 3:.1f}" y="{y:.1f}" font-size="{size:.2f}" '
                             f'class="{cls}">{_e(text)}</text>')
                y += size * 1.25
            parts.append(f'<text x="{cx + box_w - 1.5:.1f}" y="{cy - box_h / 2 + fs * 0.8:.1f}" '
                         f'font-size="{fs * 0.6:.2f}" text-anchor="end" class="g">{n}</text>')
    # traits enfant → parents
    links = []
    for n, (cx, cy, bw, bh) in centers.items():
        if not sosa.get(n):
            continue
        for k in (2 * n, 2 * n + 1):
            if k in centers and (sosa.get(k) or sosa.get(n)):
                px, py, _, _ = centers[k]
                if not sosa.get(k) and not sosa.get(n):
                    continue
                mx = cx + bw + (px - cx - bw) / 2
                links.append(f'<path d="M{cx + bw:.1f},{cy:.1f} H{mx:.1f} V{py:.1f} H{px:.1f}"/>')
    return (f'<svg viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg" '
            f'class="arbre"><g class="links">{"".join(links)}</g>{"".join(parts)}</svg>')


def _liste_sosa(sosa):
    rows = []
    for n in sorted(sosa):
        p = sosa[n]
        pr, nom = _name(p)
        g = n.bit_length()
        lieux = " · ".join(x for x in (
            f"né(e) à {p['naiss_lieu']}" if p["naiss_lieu"] else "",
            f"décédé(e) à {p['deces_lieu']}" if p["deces_lieu"] else "") if x)
        rows.append(f"<tr><td>{n}</td><td>{g}</td><td><b>{_e(nom)}</b> {_e(pr)}</td>"
                    f"<td>{_e(_dates(p))}</td><td>{_e(lieux)}</td></tr>")
    return ("<table class='liste'><thead><tr><th>Sosa</th><th>Gén.</th><th>Nom</th>"
            "<th>Dates</th><th>Lieux</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>")


# ---------------------------------------------------------------- descendance
def _descendance_html(arbre, pid, gens):
    items = []

    def walk(p, num, depth):
        pr, nom = _name(p)
        conj = arbre.spouses(p["id"])
        def mar(c):
            u = arbre.union(p["id"], c["id"]) or {}
            parts = []
            if u.get("mariage_date") or u.get("mariage_lieu"):
                parts.append("mariés " + " à ".join(x for x in (iso_to_display(u.get("mariage_date") or ""),
                                                                u.get("mariage_lieu") or "") if x))
            if u.get("divorce_date") or u.get("divorce_lieu"):
                parts.append("divorcés " + iso_to_display(u.get("divorce_date") or ""))
            return (" · " + " · ".join(parts)) if parts else ""
        cj = "".join(f"<div class='cj'>× {_e((c['prenoms'] or '') + ' ' + (c['nom'] or '').upper())}"
                     f" <span class='m'>{_e(_years(c))}{_e(mar(c))}</span></div>" for c in conj)
        lieu = _lieu(p)
        items.append(f"<div class='d' style='margin-left:{depth * 7}mm'><span class='num'>{num}</span>"
                     f"<b>{_e(nom)}</b> {_e(pr)} <span class='m'>{_e(_dates(p))}"
                     f"{' · ' + _e(lieu) if lieu else ''}</span>{cj}</div>")
        if depth + 1 >= gens:
            return
        for i, c in enumerate(arbre.children(p["id"]), 1):
            walk(c, f"{num}.{i}", depth + 1)

    walk(arbre.raw(pid), "1", 0)
    return "".join(items)


# ---------------------------------------------------------------- page
CSS = """
@page { size: %(fmt)s landscape; margin: 10mm; }
* { box-sizing: border-box; }
body { font-family: "Segoe UI", -apple-system, "Helvetica Neue", Arial, sans-serif; color: #2b2a27; margin: 0; background: #f4f1ea; }
.page { width: %(w)smm; min-height: %(h)smm; margin: 12px auto; background: #fff; padding: 10mm;
        box-shadow: 0 2px 12px rgba(0,0,0,.12); }
h1 { font-size: 16pt; margin: 0; } .sous { color: #77726a; font-size: 9pt; margin: 2px 0 6mm; }
svg.arbre { width: 100%%; height: auto; display: block; }
.box { fill: #fffdf9; stroke: #cfc8ba; stroke-width: .35; }
.vide { fill: none; stroke: #d8d2c6; stroke-width: .3; stroke-dasharray: 1.2 1; }
.links path { fill: none; stroke: #a9a193; stroke-width: .35; }
svg text { fill: #2b2a27; } svg text.b { font-weight: 600; } svg text.g { fill: #77726a; }
table.liste { width: 100%%; border-collapse: collapse; font-size: 9pt; }
table.liste th, table.liste td { text-align: left; padding: 3px 6px; border-bottom: .3mm solid #e2dccf; vertical-align: top; }
table.liste th { background: #f3f0e9; }
.d { font-size: 10pt; padding: 2px 0 2px 3mm; border-left: .4mm solid #d8d2c6; margin-bottom: 1mm; break-inside: avoid; }
.d .num { display: inline-block; min-width: 14mm; color: #2f5d50; font-weight: 600; }
.cj { margin-left: 14mm; font-size: 9pt; color: #5d584f; } .d .m, .cj .m { color: #77726a; font-size: 9pt; }
.pied { margin-top: 6mm; font-size: 8pt; color: #77726a; display: flex; justify-content: space-between; }
.barre { text-align: center; margin: 14px; } .barre button { font-size: 12pt; padding: 8px 18px; cursor: pointer; }
@media print {
  body { background: #fff; } .page { box-shadow: none; margin: 0; padding: 0; width: auto; min-height: 0; }
  .page + .page { break-before: page; } .barre { display: none; }
}
"""


def build_html(arbre, pid, kind="ascendance", gens=5, fmt="A4", for_pdf=False):
    p = arbre.raw(pid)
    if not p:
        raise ValueError("Personne introuvable")
    gens = max(2, min(int(gens), 7))
    fmt = fmt if fmt in FORMATS else "A4"
    if kind == "fiche":
        from .livre import page_html_livre
        return page_html_livre(arbre, pid, gens, "fiche", for_pdf)
    if kind == "familiale":
        from .rapports import fiche_familiale
        return fiche_familiale(arbre, pid, for_pdf)
    if kind == "liste-desc":
        from .rapports import liste_descendants
        return liste_descendants(arbre, pid, gens, for_pdf)
    if str(kind).startswith("livre"):
        from .livre import page_html_livre
        return page_html_livre(arbre, pid, gens, "descendance" if kind == "livre-desc" else "ascendance", for_pdf)
    if str(kind).startswith("eventail"):
        from .eventail import page_html_eventail
        return page_html_eventail(arbre, pid, gens, fmt, demi="360" not in kind, for_pdf=for_pdf,
                                  coloration="generation" if kind.endswith("-gen") else "lignee")
    w, h = FORMATS[fmt]
    pr, nom = _name(p)
    qui = f"{pr} {nom}".strip()
    today = datetime.now().strftime("%d/%m/%Y")
    pied = (f"<div class='pied'><span>Mon arbre généalogique · imprimé le {today}</span>"
            f"<span>Données saisies et propositions INSEE acceptées</span></div>")
    pages = []
    if kind == "descendance":
        title = f"Descendance de {qui}"
        pages.append(f"<div class='page'><h1>{_e(title)}</h1><div class='sous'>{gens} générations · "
                     f"numérotation d'Aboville</div>{_descendance_html(arbre, pid, gens)}{pied}</div>")
    else:
        title = f"Ascendance de {qui}"
        sosa = ascendance(arbre, pid, gens)
        found = len(sosa)
        inner_w, inner_h = w - 20, h - 20 - 34
        svg = _svg_ascendance(sosa, gens, inner_w, inner_h)
        pages.append(f"<div class='page'><h1>{_e(title)}</h1><div class='sous'>{gens} générations · "
                     f"{found} ancêtre(s) connu(s) sur {2 ** gens - 1} · numéro Sosa en haut à droite "
                     f"de chaque case</div>{svg}{pied}</div>")
        pages.append(f"<div class='page'><h1>Liste d'ascendance</h1><div class='sous'>{_e(qui)} · "
                     f"numérotation Sosa : le père de n porte le numéro 2n, la mère 2n + 1</div>"
                     f"{_liste_sosa(sosa)}{pied}</div>")
    css = CSS % {"fmt": fmt, "w": w, "h": h}
    return title, (f"<!DOCTYPE html><html lang='fr'><head><meta charset='utf-8'><title>{_e(title)}</title>"
                   f"<style>{css}</style></head><body>"
                   + ("" if for_pdf else
                      f"<div class='barre'><button onclick='window.print()'>Imprimer</button> "
                      f"<span style='color:#77726a'>Choisis {fmt} paysage dans la fenêtre d'impression."
                      f"</span></div>")
                   + "".join(pages)
                   + ("" if for_pdf else
                      "<script>window.addEventListener('load',()=>setTimeout(()=>window.print(),400));</script>")
                   + "</body></html>")


def slug_of(title):
    import unicodedata
    t = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", " ", t).strip()[:60] or "Arbre"


def write_print(arbre, data_dir: Path, pid, kind, gens, fmt, for_pdf=False):
    title, doc = build_html(arbre, pid, kind, gens, fmt, for_pdf)
    out = Path(data_dir) / "impressions"
    out.mkdir(exist_ok=True)
    path = out / f"{slug_of(title)} {datetime.now().strftime('%Y-%m-%d %H%M%S%f')[:-3]}.html"
    path.write_text(doc, encoding="utf-8")
    return title, path


# ---------------------------------------------------------------- PDF
def _browsers():
    import os
    import shutil
    env = os.environ.get("ARBRE_PDF_BROWSER")
    cands = [env] if env else []
    for base in (os.environ.get("PROGRAMFILES(X86)"), os.environ.get("PROGRAMFILES"),
                 os.environ.get("LOCALAPPDATA")):
        if base:
            cands.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
            cands.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
    for app in ("Google Chrome", "Microsoft Edge", "Chromium", "Brave Browser"):  # macOS
        for root in ("/Applications", os.path.expanduser("~/Applications")):
            cands.append(os.path.join(root, f"{app}.app", "Contents", "MacOS", app))
    for name in ("msedge", "chrome", "google-chrome", "chromium", "chromium-browser"):
        w = shutil.which(name)
        if w:
            cands.append(w)
    return [c for c in cands if c and os.path.exists(c)]


def html_to_pdf(html_path: Path, pdf_path: Path):
    """PDF via Edge (présent sur Windows 10/11) ou Chrome en mode sans fenêtre."""
    import subprocess
    import tempfile
    browsers = _browsers()
    if not browsers:
        raise RuntimeError("Microsoft Edge ou Google Chrome introuvable pour créer le PDF. "
                           "Utilise « Aperçu et impression » puis « Enregistrer au format PDF » "
                           "(sur Mac : bouton PDF de la fenêtre d'impression).")
    last = ""
    for b in browsers:
        with tempfile.TemporaryDirectory() as prof:
            cmd = [b, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                   "--print-to-pdf-no-header", f"--user-data-dir={prof}",
                   f"--print-to-pdf={pdf_path}", Path(html_path).resolve().as_uri()]
            try:
                r = subprocess.run(cmd, capture_output=True, timeout=90,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if Path(pdf_path).exists() and Path(pdf_path).stat().st_size > 0:
                    return pdf_path
                last = (r.stderr or b"").decode(errors="ignore")[-300:]
            except Exception as e:
                last = str(e)
    raise RuntimeError(f"Création du PDF impossible ({last.strip() or 'raison inconnue'})")
