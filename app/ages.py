"""Âges calculés à partir des dates (même partielles) : au mariage, au décès, à la naissance des enfants."""
import re


def _parts(d):
    m = re.match(r"^(\d{4})(?:-(\d\d))?(?:-(\d\d))?", d or "")
    return tuple(int(x) if x else None for x in m.groups()) if m else None


def age(d1, d2):
    """(âge en années, approximatif ?) entre deux dates ISO partielles, ou None."""
    a, b = _parts(d1), _parts(d2)
    if not a or not b:
        return None
    n = b[0] - a[0]
    if a[1] and b[1]:
        if (b[1], b[2] or 0) < (a[1], a[2] or 0) and (b[2] or a[2] or b[1] != a[1]):
            n -= 1
        approx = not (a[2] and b[2]) and b[1] == a[1]
    else:
        approx = True
    return (n, approx) if n >= 0 else None


def txt(r):
    if r is None:
        return ""
    n, approx = r
    s = "moins d'un an" if n == 0 else f"{n} an{'s' if n > 1 else ''}"
    return ("vers " if approx else "") + s


def naissance(p):
    return (p or {}).get("naiss_date") or (p or {}).get("bapt_date") or ""


def deces(p):
    return (p or {}).get("deces_date") or (p or {}).get("inhum_date") or ""


def reperes(arbre, d):
    p = arbre.raw(d["fiche"]["id"])
    n = naissance(p)
    out = {"deces": txt(age(n, deces(p))), "unions": [], "enfants": [], "alertes": []}
    for u in d.get("unions", []):
        c = arbre.raw(u["conjoint"]["id"]) if u.get("conjoint") else None
        md = u.get("mariage_date") or ""
        if md:
            a1, a2 = age(n, md), age(naissance(c), md)
            out["unions"].append({"conjoint": f"{(c or {}).get('prenoms') or ''} {(c or {}).get('nom') or ''}".strip(),
                                  "moi": txt(a1), "lui": txt(a2)})
            if a1 and a1[0] < 14:
                out["alertes"].append(f"Mariage à {txt(a1)}")
            if deces(p) and md > deces(p):
                out["alertes"].append("Mariage après le décès")
    for e in d.get("enfants", []):
        c = arbre.raw(e["id"])
        a = age(n, naissance(c))
        if a:
            out["enfants"].append({"id": e["id"], "prenoms": e.get("prenoms") or "", "age": txt(a)})
            if a[0] < 14 or (p.get("sexe") == "F" and a[0] > 50) or a[0] > 75:
                out["alertes"].append(f"Âge à la naissance de {e.get('prenoms') or 'un enfant'} : {txt(a)}")
        nc, dp = naissance(c), deces(p)
        if nc and dp and nc[:4] > dp[:4] and not (p.get("sexe") == "M" and int(nc[:4]) - int(dp[:4]) <= 1):
            out["alertes"].append(f"{e.get('prenoms') or 'Un enfant'} né(e) après le décès")
    return out
