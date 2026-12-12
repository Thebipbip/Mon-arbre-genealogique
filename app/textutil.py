"""Normalisation des noms, formatage des dates et des lieux."""
import re
import unicodedata

_NON_ALPHA = re.compile(r"[^A-Z]+")
_PETITS_MOTS = {"sur", "sous", "les", "lès", "lez", "la", "le", "en", "de", "du",
                "des", "et", "aux", "au", "d", "l"}


def norm(s):
    """Même normalisation que la macro DuckDB norm() : majuscules sans accents."""
    if not s:
        return ""
    s = s.upper().replace("Œ", "OE").replace("Æ", "AE")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return _NON_ALPHA.sub(" ", s).strip()


def tokens(s):
    return [t for t in norm(s).split(" ") if t]


def titre(s):
    """MONTREUIL-SUR-MER -> Montreuil-sur-Mer ; JEAN,PIERRE -> Jean Pierre."""
    if not s:
        return ""
    s = s.replace(",", " ").strip().lower()
    out = []
    for i, mot in enumerate(re.split(r"(\s+|-|')", s)):
        if not mot or re.fullmatch(r"\s+|-|'", mot):
            out.append(mot)
            continue
        if i > 0 and mot in _PETITS_MOTS:
            out.append(mot)
        else:
            out.append(mot[:1].upper() + mot[1:])
    return "".join(out)


def dep_of(code):
    if not code:
        return ""
    if code.startswith(("97", "98")):
        return code[:3]
    return code[:2]


# --- Dates -----------------------------------------------------------------
# Stockage interne : ISO partiel « AAAA », « AAAA-MM » ou « AAAA-MM-JJ ».

def insee_to_iso(d):
    """'19210503' -> '1921-05-03' ; '19210500' -> '1921-05' ; '19210000' -> '1921'."""
    if not d or len(d) < 4 or not d[:4].isdigit() or d[:4] == "0000":
        return ""
    y, m, j = d[:4], d[4:6], d[6:8]
    if not m or m == "00":
        return y
    if not j or j == "00":
        return f"{y}-{m}"
    return f"{y}-{m}-{j}"


def parse_user_date(s):
    """Accepte 1921, 05/1921, 3/5/1921, 1921-05-03, 1921-05. Renvoie l'ISO partiel."""
    if s is None:
        return ""
    s = str(s).strip()
    if not s:
        return ""
    m = re.fullmatch(r"(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?", s)
    if m:
        y, mo, d = m.groups()
    else:
        parts = re.split(r"[/.]", s)
        ok = (1 <= len(parts) <= 3 and re.fullmatch(r"\d{4}", parts[-1])
              and all(re.fullmatch(r"\d{1,2}", p) for p in parts[:-1]))
        if not ok:
            raise ValueError(f"Date non reconnue : « {s} » (ex. 1921, 05/1921, 03/05/1921)")
        y = parts[-1]
        mo = parts[-2] if len(parts) >= 2 else None
        d = parts[-3] if len(parts) == 3 else None
    out = y
    if mo:
        if not 1 <= int(mo) <= 12:
            raise ValueError(f"Mois invalide dans « {s} »")
        out += f"-{int(mo):02d}"
        if d:
            if not 1 <= int(d) <= 31:
                raise ValueError(f"Jour invalide dans « {s} »")
            out += f"-{int(d):02d}"
    return out


def iso_to_display(iso):
    if not iso:
        return ""
    parts = iso.split("-")
    return "/".join(reversed(parts))


def year_of(iso):
    if iso and len(iso) >= 4 and iso[:4].isdigit():
        return int(iso[:4])
    return None


def date_tuple(iso):
    """'1921-05-03' -> (1921, 5, 3) ; parties manquantes à None."""
    if not iso:
        return (None, None, None)
    p = [int(x) for x in iso.split("-")] + [None, None]
    return (p[0], p[1], p[2])
