"""Export de l'arbre au format GEDCOM 5.5.1 (UTF-8), lu par la plupart des logiciels et sites de généalogie"""
import json
from datetime import datetime
from pathlib import Path

from .textutil import date_tuple, dep_of

MOIS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]

DEPS = {"01": "Ain", "02": "Aisne", "03": "Allier", "04": "Alpes-de-Haute-Provence", "05": "Hautes-Alpes",
        "06": "Alpes-Maritimes", "07": "Ardèche", "08": "Ardennes", "09": "Ariège", "10": "Aube", "11": "Aude",
        "12": "Aveyron", "13": "Bouches-du-Rhône", "14": "Calvados", "15": "Cantal", "16": "Charente",
        "17": "Charente-Maritime", "18": "Cher", "19": "Corrèze", "2A": "Corse-du-Sud", "2B": "Haute-Corse",
        "21": "Côte-d'Or", "22": "Côtes-d'Armor", "23": "Creuse", "24": "Dordogne", "25": "Doubs", "26": "Drôme",
        "27": "Eure", "28": "Eure-et-Loir", "29": "Finistère", "30": "Gard", "31": "Haute-Garonne", "32": "Gers",
        "33": "Gironde", "34": "Hérault", "35": "Ille-et-Vilaine", "36": "Indre", "37": "Indre-et-Loire",
        "38": "Isère", "39": "Jura", "40": "Landes", "41": "Loir-et-Cher", "42": "Loire", "43": "Haute-Loire",
        "44": "Loire-Atlantique", "45": "Loiret", "46": "Lot", "47": "Lot-et-Garonne", "48": "Lozère",
        "49": "Maine-et-Loire", "50": "Manche", "51": "Marne", "52": "Haute-Marne", "53": "Mayenne",
        "54": "Meurthe-et-Moselle", "55": "Meuse", "56": "Morbihan", "57": "Moselle", "58": "Nièvre", "59": "Nord",
        "60": "Oise", "61": "Orne", "62": "Pas-de-Calais", "63": "Puy-de-Dôme", "64": "Pyrénées-Atlantiques",
        "65": "Hautes-Pyrénées", "66": "Pyrénées-Orientales", "67": "Bas-Rhin", "68": "Haut-Rhin", "69": "Rhône",
        "70": "Haute-Saône", "71": "Saône-et-Loire", "72": "Sarthe", "73": "Savoie", "74": "Haute-Savoie",
        "75": "Paris", "76": "Seine-Maritime", "77": "Seine-et-Marne", "78": "Yvelines", "79": "Deux-Sèvres",
        "80": "Somme", "81": "Tarn", "82": "Tarn-et-Garonne", "83": "Var", "84": "Vaucluse", "85": "Vendée",
        "86": "Vienne", "87": "Haute-Vienne", "88": "Vosges", "89": "Yonne", "90": "Territoire de Belfort",
        "91": "Essonne", "92": "Hauts-de-Seine", "93": "Seine-Saint-Denis", "94": "Val-de-Marne",
        "95": "Val-d'Oise", "971": "Guadeloupe", "972": "Martinique", "973": "Guyane", "974": "La Réunion",
        "976": "Mayotte"}


def gdate(iso):
    y, m, d = date_tuple(iso)
    if not y:
        return ""
    if m and d:
        return f"{d} {MOIS[m - 1]} {y}"
    if m:
        return f"{MOIS[m - 1]} {y}"
    return str(y)


def gplace(lieu, code):
    """« Montreuil (62) » + 62588 → « Montreuil, 62588, Pas-de-Calais, France »."""
    if not lieu and not code:
        return ""
    commune = (lieu or "").split(" (")[0].strip()
    if code and code.startswith("99"):
        return f"{commune}, , , {commune}" if commune else ""
    dep = dep_of(code) if code else ""
    if not dep and lieu and "(" in lieu:
        dep = lieu.rsplit("(", 1)[1].rstrip(")").strip()
        if _re.fullmatch(r"\d{5}", dep):  # code postal
            dep = dep[:3] if dep.startswith("97") else dep[:2]
    return f"{commune}, {code or ''}, {DEPS.get(dep, dep)}, France"


def _text(level, tag, text, v7=False):
    """Ligne GEDCOM avec CONT (retours à la ligne) ; CONC en 5.5.1 pour les lignes longues."""
    out = []
    for i, line in enumerate((text or "").split("\n")):
        if v7 and line.startswith("@"):
            line = "@" + line
        chunks = [line] if v7 else ([line[j:j + 200] for j in range(0, len(line), 200)] or [""])
        for k, ch in enumerate(chunks):
            if i == 0 and k == 0:
                out.append(f"{level} {tag} {ch}".rstrip())
            elif k == 0:
                out.append(f"{level + 1} CONT {ch}".rstrip())
            else:
                out.append(f"{level + 1} CONC {ch}")
    return out


def _range(d1, d2):
    a, b = gdate(d1), gdate(d2)
    if a and b:
        return f"FROM {a} TO {b}"
    if a:
        return f"FROM {a}"
    if b:
        return f"TO {b}"
    return ""


EV_TAGS = {"naissance": "BIRT", "bapteme": "BAPM", "deces": "DEAT", "inhumation": "BURI"}


def export(arbre, submitter="Utilisateur", version="5.5.1", media_prefix="", photo_exists=None):
    """Renvoie (texte GEDCOM, [(fichier, chemin dans l'export)]).

    version : « 5.5.1 » (compatibilité maximale) ou « 7.0 ».
    media_prefix : dossier relatif des photos et documents (« media/ » dans un .gdz).
    """
    from .photos import MEDIA_TYPES
    v7 = version.startswith("7")
    persons = arbre._q("SELECT * FROM persons ORDER BY id")
    unions = arbre._q("SELECT * FROM unions")
    by_id = {p["id"]: p for p in persons}
    union_info = {(u["p1"], u["p2"]): u for u in unions}
    fams = {}
    for p in persons:
        if p["pere_id"] or p["mere_id"]:
            fams.setdefault((p["pere_id"], p["mere_id"]), []).append(p["id"])
    for u in unions:
        a, b = by_id.get(u["p1"]), by_id.get(u["p2"])
        if not a or not b:
            continue
        husb, wife = (a, b) if (a["sexe"] != "F" and b["sexe"] != "M") else (b, a)
        k = (husb["id"], wife["id"])
        if k not in fams and (wife["id"], husb["id"]) not in fams:
            fams[k] = []
    fam_ids = {k: f"@F{i}@" for i, k in enumerate(sorted(fams, key=lambda k: (k[0] or 0, k[1] or 0)), 1)}
    famc, fams_of = {}, {}
    for k, kids in fams.items():
        for c in kids:
            famc[c] = fam_ids[k]
        for parent in k:
            if parent:
                fams_of.setdefault(parent, []).append(fam_ids[k])

    # médias (photo principale en premier) et sources détaillées
    medias = {}
    for m in arbre._q("SELECT * FROM media ORDER BY person_id, id"):
        if photo_exists is None or photo_exists(m["fichier"]):
            medias.setdefault(m["person_id"], []).append(m)
    for pid, lst in medias.items():
        main = by_id.get(pid, {}).get("photo")
        lst.sort(key=lambda m: (m["fichier"] != main, m["type"] != "photo", m["id"]))
    media_files, obje_id = [], {}
    for lst in medias.values():
        for m in lst:
            rel = f"{media_prefix}{m['fichier']}"
            if (m["fichier"], rel) not in media_files:
                media_files.append((m["fichier"], rel))
            obje_id[m["id"]] = f"@O{m['id']}@"
    cits = {}
    for c in arbre._q("SELECT * FROM citations ORDER BY id"):
        cits.setdefault((c["person_id"], c["champ"]), []).append(c)
    temoins = {}
    try:
        for t in arbre._q("SELECT * FROM temoins ORDER BY id"):
            temoins.setdefault((t["person_id"], t["champ"]), []).append(t)
    except Exception:
        pass
    ROLE7 = {"parrain": "GODP", "marraine": "GODP", "temoin": "WITN", "officiant": "OFFICIATOR",
             "declarant": "OTHER"}
    ROLE_FR = {"parrain": "Parrain", "marraine": "Marraine", "temoin": "Témoin", "officiant": "Officiant",
               "declarant": "Déclarant"}
    asso_indiv = {}  # 5.5.1 : ASSO au niveau de l'individu

    def tem_lines(level, pid_, champ_, lst=None):
        out = []
        for t in (lst if lst is not None else temoins.get((pid_, champ_), [])):
            role = ROLE_FR.get(t["role"], "Témoin")
            if t["autre_id"] and t["autre_id"] in by_id:
                if v7:
                    out += [f"{level} ASSO @I{t['autre_id']}@", f"{level + 1} ROLE {ROLE7.get(t['role'], 'OTHER')}",
                            f"{level + 2} PHRASE {role}"]
                else:
                    asso_indiv.setdefault(pid_, []).append((t["autre_id"], f"{role} ({champ_})"))
            qui = " ".join(x for x in (t["prenoms"], t["nom"]) if x)
            det = ", ".join(x for x in (t["lien"], f"{t['age']} ans" if t["age"] else "", t["profession"],
                                        t["domicile"], t["notes"]) if x)
            if not (t["autre_id"] and v7):
                out += _text(level, "NOTE", f"{role} : {qui}" + (f" ({det})" if det else ""), v7)
        return out

    events = {}
    for e in arbre._q("SELECT * FROM events ORDER BY person_id, type, date_debut, id"):
        events.setdefault(e["person_id"], []).append(e)

    def cite(level, c):
        out = [f"{level} SOUR @C{c['id']}@"]
        if c["cote"]:
            out.extend(_text(level + 1, "PAGE", c["cote"], v7))
        note = "\n".join(x for x in (c["notes"], f"Lien : {c['url']}" if c["url"] else "") if x)
        if note:
            out.extend(_text(level + 1, "NOTE", note, v7))
        if v7 and c["media_id"] in obje_id:
            out.append(f"{level + 1} OBJE {obje_id[c['media_id']]}")
        return out

    now = datetime.now()
    date = f"{now.day} {MOIS[now.month - 1]} {now.year}"
    if v7:
        L = ["0 HEAD", "1 GEDC", "2 VERS 7.0", "1 SOUR ARBRE_GENEALOGIQUE", "2 VERS 3.0",
             "2 NAME Mon arbre généalogique", f"1 DATE {date}", "1 LANG fr", "1 PLAC",
             "2 FORM Commune, Code INSEE, Département, Pays"]
    else:
        L = ["0 HEAD", "1 SOUR ARBRE_GENEALOGIQUE", "2 NAME Mon arbre généalogique", "2 VERS 3.0",
             f"1 DATE {date}", "1 GEDC", "2 VERS 5.5.1", "2 FORM LINEAGE-LINKED", "1 CHAR UTF-8",
             "1 LANG French", "1 PLAC", "2 FORM Commune, Code INSEE, Département, Pays",
             "1 SUBM @U1@", "0 @U1@ SUBM", f"1 NAME {submitter}"]
    L += ["0 @S1@ SOUR", "1 TITL Fichier des personnes décédées", "1 AUTH INSEE",
          "1 PUBL data.gouv.fr, licence ouverte"]
    nt = (lambda t: t.upper()) if v7 else (lambda t: t.lower())
    for p in persons:
        pid = p["id"]
        L.append(f"0 @I{pid}@ INDI")
        given, surn = (p["prenoms"] or "").strip(), (p["nom"] or "").strip().upper()
        L.append(f"1 NAME {given} /{surn}/".replace("  ", " "))
        if given:
            L.append(f"2 GIVN {given}")
        if surn:
            L.append(f"2 SURN {surn}")
        if p.get("surnom"):
            L.append(f"2 NICK {p['surnom']}")
        for c in cits.get((pid, "identite"), []):
            L += cite(2, c)
        if p.get("nom_usage"):
            L += [f"1 NAME {given} /{p['nom_usage'].strip().upper()}/".replace("  ", " "),
                  f"2 TYPE {nt('married')}", f"2 SURN {p['nom_usage'].strip().upper()}"]
        if p.get("autres_prenoms"):
            L += [f"1 NAME {p['autres_prenoms'].strip()} /{surn}/", f"2 TYPE {nt('aka')}",
                  f"2 GIVN {p['autres_prenoms'].strip()}"]
        if p["sexe"] in ("M", "F"):
            L.append(f"1 SEX {p['sexe']}")
        elif v7:
            L.append("1 SEX U")
        src = json.loads(p["sources"] or "{}")
        for champ, tag, pre in (("naissance", "BIRT", "naiss"), ("bapteme", "BAPM", "bapt"),
                                ("deces", "DEAT", "deces"), ("inhumation", "BURI", "inhum")):
            d = gdate(p.get(f"{pre}_date") or "")
            pl = gplace(p.get(f"{pre}_lieu") or "", p.get(f"{pre}_code") or "")
            cl = cits.get((pid, champ), [])
            insee = (pre in ("naiss", "deces") and p["insee_key"]
                     and (src.get(f"{pre}_date") == "INSEE" or src.get(f"{pre}_lieu") == "INSEE"))
            tl = tem_lines(2, pid, champ)
            if not (d or pl or cl or tl):
                continue
            L.append(f"1 {tag}")
            if d:
                L.append(f"2 DATE {d}")
            if pl:
                L.append(f"2 PLAC {pl}")
            if insee:
                k = p["insee_key"].split("|")
                L.append("2 SOUR @S1@")
                L.append(f"3 PAGE Acte {k[2] or '?'}, décès du {gdate(p['deces_date'])} (code {k[1]})")
            for c in cl:
                L += cite(2, c)
            L += tl
        for e in events.get(pid, []):
            rng = _range(e["date_debut"], e["date_fin"])
            if e["type"] == "profession":
                L.append(f"1 OCCU {e['valeur']}".rstrip())
            elif v7:
                L.append(f"1 RESI {e['valeur']}".rstrip())
            else:
                L.append("1 RESI")
                if e["valeur"]:
                    L.append(f"2 ADDR {e['valeur']}")
            if rng:
                L.append(f"2 DATE {rng}")
            pl = gplace(e["lieu"], e["lieu_code"])
            if pl:
                L.append(f"2 PLAC {pl}")
            if e["notes"]:
                L += _text(2, "NOTE", e["notes"], v7)
            for c in cits.get((pid, e["type"]), []):
                L += cite(2, c)
        cits.pop((pid, "profession"), None)
        cits.pop((pid, "domicile"), None)
        for c in cits.get((pid, "general"), []):
            L += cite(1, c)
        notes = p["notes"] or ""
        if p["placeholder"]:
            notes = ("Personne à identifier (créée pour relier une fratrie).\n" + notes).strip()
        if notes:
            L.extend(_text(1, "NOTE", notes, v7))
        for m in medias.get(pid, []):
            rel = f"{media_prefix}{m['fichier']}"
            if v7:
                L.append(f"1 OBJE {obje_id[m['id']]}")
            else:
                ext = rel.rsplit(".", 1)[-1].lower().replace("jpeg", "jpg")
                L += ["1 OBJE", f"2 FILE {rel}", f"3 FORM {ext}",
                      f"4 TYPE {'photo' if m['type'] == 'photo' else 'document'}"]
                if m["titre"]:
                    L.append(f"3 TITL {m['titre']}")
        for autre, rela in asso_indiv.get(pid, []):
            L += [f"1 ASSO @I{autre}@", f"2 RELA {rela}"]
        if pid in famc:
            L.append(f"1 FAMC {famc[pid]}")
        for f in sorted(set(fams_of.get(pid, []))):
            L.append(f"1 FAMS {f}")
    for k, fid in fam_ids.items():
        L.append(f"0 {fid} FAM")
        if k[0]:
            L.append(f"1 HUSB @I{k[0]}@")
        if k[1]:
            L.append(f"1 WIFE @I{k[1]}@")
        if k[0] and k[1]:
            u = union_info.get(tuple(sorted(k))) or {}
            for champ, tag, pre in (("mariage", "MARR", "mariage"), ("divorce", "DIV", "divorce")):
                d = gdate(u.get(f"{pre}_date") or "")
                pl = gplace(u.get(f"{pre}_lieu") or "", u.get(f"{pre}_code") or "")
                cl = cits.get((k[0], champ), []) + cits.get((k[1], champ), [])
                tl = []
                if champ == "mariage":
                    lst = [t for who in k for t in temoins.get((who, "mariage"), [])
                           if not t["conjoint_id"] or t["conjoint_id"] in k]
                    if not v7:  # en 5.5.1 l'ASSO n'existe pas dans une famille : note seulement
                        lst = [dict(t, autre_id=None) for t in lst]
                    tl = tem_lines(2, k[0], "mariage", lst)
                if d or pl or cl or tl:
                    L.append(f"1 {tag}")
                    if d:
                        L.append(f"2 DATE {d}")
                    if pl:
                        L.append(f"2 PLAC {pl}")
                    for c in cl:
                        L += cite(2, c)
                    L += tl
            if u.get("notes"):
                L += _text(1, "NOTE", u["notes"], v7)
        for c in sorted(fams[k], key=lambda c: (by_id[c]["naiss_date"] or "9999", c)):
            L.append(f"1 CHIL @I{c}@")
    # une source par citation (titre de l'acte)
    for c in arbre._q("SELECT * FROM citations ORDER BY id"):
        L += [f"0 @C{c['id']}@ SOUR", f"1 TITL {c['titre'] or 'Source'}"]
    if v7:
        for lst in medias.values():
            for m in lst:
                rel = f"{media_prefix}{m['fichier']}"
                ext = "." + rel.rsplit(".", 1)[-1].lower()
                L += [f"0 {obje_id[m['id']]} OBJE", f"1 FILE {_pct(rel)}",
                      f"2 FORM {MEDIA_TYPES.get(ext, 'application/octet-stream')}"]
                L.append("3 MEDI PHOTO" if m["type"] == "photo" else "3 MEDI OTHER")
                if m["type"] != "photo":
                    L.append("4 PHRASE Document")
                if m["titre"]:
                    L.append(f"2 TITL {m['titre']}")
    L.append("0 TRLR")
    text = "\r\n".join(L) + "\r\n"
    if v7:
        text = "﻿" + text
    return text, media_files


def _pct(path):
    import urllib.parse
    return urllib.parse.quote(path, safe="/._-~")


def export_gdz(arbre, photos_dir, dest, submitter="Utilisateur"):
    """GEDZIP : gedcom.ged (GEDCOM 7) + photos dans media/."""
    import zipfile
    photos_dir = Path(photos_dir)
    text, media = export(arbre, submitter, "7.0", "media/",
                         photo_exists=lambda n: (photos_dir / n).exists())
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("gedcom.ged", text.encode("utf-8"))
        for name, rel in media:
            z.write(photos_dir / name, rel)
    return len(media)


# ================================================================ import
import re as _re

from .textutil import norm as _norm, titre as _titre

_MOIS_EN = {m: i for i, m in enumerate(MOIS, 1)}
_MOIS_FR = {"JANV": 1, "FEVR": 2, "FÉVR": 2, "MARS": 3, "AVRI": 4, "AVR": 4, "MAI": 5, "JUIN": 6,
            "JUIL": 7, "AOUT": 8, "AOÛT": 8, "SEPT": 9, "OCTO": 10, "NOVE": 11, "DECE": 12, "DÉCE": 12}
_QUALIF = {"ABT": "vers", "EST": "estimée", "CAL": "calculée", "BEF": "avant", "AFT": "après",
           "BET": "entre", "FROM": "de", "TO": "à", "INT": "interprétée"}
_DEP_BY_NAME = {_norm(v): k for k, v in DEPS.items()}


def _decode_ged(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", errors="replace")
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    head = raw[:3000].upper()
    for enc in ("utf-8", "cp1252"):
        try:
            if enc == "utf-8" and (b"CHAR ANSI" in head or b"CHAR WINDOWS" in head):
                continue
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _parse_tree(text):
    """Lignes GEDCOM → liste d'enregistrements de niveau 0, chacun un arbre de nœuds."""
    roots, stack = [], []
    for line in text.splitlines():
        line = line.strip("﻿ \t")
        m = _re.match(r"^(\d+)\s+(@[^@]+@\s+)?(\S+)(?:\s(.*))?$", line)
        if not m:
            continue
        lvl = int(m.group(1))
        node = {"xref": (m.group(2) or "").strip() or None, "tag": m.group(3).upper(),
                "value": m.group(4) or "", "kids": []}
        if node["tag"] in ("CONT", "CONC") and stack and lvl > 0:
            parent = stack[lvl - 1] if lvl - 1 < len(stack) else stack[-1]
            parent["value"] += ("\n" if node["tag"] == "CONT" else "") + node["value"]
            continue
        del stack[lvl:]
        if lvl == 0:
            roots.append(node)
        elif stack:
            stack[-1]["kids"].append(node)
        stack.append(node)
    return roots


def _kid(node, tag):
    return next((k for k in node["kids"] if k["tag"] == tag), None)


def _val(node, tag):
    k = _kid(node, tag)
    return k["value"].strip() if k else ""


def parse_date(s):
    """« 3 MAY 1948 » → ('1948-05-03', qualificatif) ; garde l'original si la date est approximative."""
    s = (s or "").strip().upper()
    if not s:
        return "", ""
    if (s.startswith("@#D") and "GREGORIAN" not in s and "JULIAN" not in s) or \
            _re.match(r"^(FRENCH_R|HEBREW|_\w+)\b", s):
        return "", s  # calendrier républicain ou autre : laissé en note
    s = _re.sub(r"^@#D[^@]*@\s*", "", s)
    s = _re.sub(r"^(GREGORIAN|JULIAN)\s+", "", s)
    s = _re.sub(r"\s+(BCE|B\.C\.)$", "", s)
    qual = ""
    m = _re.match(r"^(ABT|EST|CAL|BEF|AFT|BET|FROM|TO|INT)\s+(.*)$", s)
    if m:
        qual, s = m.group(1), m.group(2)
        s = _re.split(r"\s+(AND|TO)\s+", s)[0]
    toks = s.replace(".", " ").replace("/", " ").split()
    y = mo = d = None
    for t in toks:
        if t.isdigit() and len(t) >= 3:
            y = int(t)
        elif t.isdigit() and d is None and mo is None:
            d = int(t)
        elif t[:3] in _MOIS_EN:
            mo = _MOIS_EN[t[:3]]
        elif t[:4] in _MOIS_FR or t[:3] in _MOIS_FR:
            mo = _MOIS_FR.get(t[:4]) or _MOIS_FR.get(t[:3])
    if not y:
        return "", s
    iso = f"{y:04d}"
    if mo:
        iso += f"-{mo:02d}"
        if d and 1 <= d <= 31:
            iso += f"-{d:02d}"
    return iso, qual


def parse_place(s, communes=None):
    """« Montreuil, 62588, Pas-de-Calais, France » → (« Montreuil (62) », « 62588 »)."""
    s = (s or "").strip()
    if not s:
        return "", ""
    parts = [p.strip() for p in s.split(",")]
    commune = next((p for p in parts if p and not _re.fullmatch(r"\d{5}|2[AB]\d{3}", p)), parts[0])
    dep = ""
    code = ""
    for p in parts[1:]:
        if _re.fullmatch(r"\d{5}|2[AB]\d{3}", p):
            code = code or p
        elif _norm(p) in _DEP_BY_NAME:
            dep = dep or _DEP_BY_NAME[_norm(p)]
        elif _re.fullmatch(r"\d{2,3}|2[AB]", p):
            dep = dep or p
    if code and not dep:
        dep = dep_of(code)
    if communes is not None:
        # vérifie le code (ce peut être un code postal) et le complète si besoin
        found = communes(commune, dep)
        if code and found and code not in found:
            code = found[0] if len(found) == 1 else ""
        elif not code and len(found) == 1:
            code = found[0]
        if code and not dep:
            dep = dep_of(code)
    commune = _titre(commune) if commune.isupper() else commune
    lieu = f"{commune} ({dep})" if dep else (commune if len(parts) == 1 else s)
    return lieu, code


def _media_reader(raw, base_dir):
    """Renvoie (texte GEDCOM, fonction qui lit un fichier média par son chemin FILE)."""
    import io
    import urllib.parse
    import zipfile
    if raw[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(raw))
        names = z.namelist()
        if "gedcom.ged" not in names:
            cand = [n for n in names if n.lower().endswith(".ged")]
            if not cand:
                raise ValueError("Archive .gdz sans fichier gedcom.ged")
            main = cand[0]
        else:
            main = "gedcom.ged"
        index = {n: n for n in names}
        lower = {n.lower(): n for n in names}

        def read(path):
            p = urllib.parse.unquote(path).replace("\\", "/").lstrip("./")
            n = index.get(p) or lower.get(p.lower())
            if not n:  # dernier recours : même nom de fichier ailleurs dans l'archive
                base = p.rsplit("/", 1)[-1].lower()
                n = next((x for x in names if x.lower().rsplit("/", 1)[-1] == base), None)
            return z.read(n) if n else None
        return _decode_ged(z.read(main)), read

    def read_disk(path):
        p = urllib.parse.unquote(path)
        if p.lower().startswith("file:"):
            p = urllib.parse.urlparse(p).path
            if _re.match(r"^/[A-Za-z]:/", p):
                p = p[1:]
        cands = [Path(p)]
        if base_dir:
            cands += [Path(base_dir) / p.replace("\\", "/"),
                      Path(base_dir) / Path(p.replace("\\", "/")).name]
        for c in cands:
            try:
                if c.is_file():
                    return c.read_bytes()
            except OSError:
                continue
        return None
    return _decode_ged(raw), read_disk


def parse_range(s):
    """« FROM 1966 TO 1990 », « BET … AND … », « 1966 » → (début, fin) en ISO partiel."""
    s = (s or "").strip().upper()
    m = _re.match(r"^(?:FROM\s+(.+?))?\s*(?:TO\s+(.+))?$", s)
    if s.startswith(("FROM", "TO")) and m:
        return parse_date(m.group(1) or "")[0], parse_date(m.group(2) or "")[0]
    m = _re.match(r"^BET\s+(.+?)\s+AND\s+(.+)$", s)
    if m:
        return parse_date(m.group(1))[0], parse_date(m.group(2))[0]
    iso, q = parse_date(s)
    if q == "BEF":
        return "", iso
    return iso, ""


def import_gedcom(arbre, raw: bytes, communes=None, photos=None, base_dir=None):
    """Ajoute le contenu d'un fichier GEDCOM (5.5.1 ou 7.0) ou d'une archive .gdz à l'arbre."""
    text, read_media = _media_reader(raw, base_dir)
    roots = _parse_tree(text)
    if not roots or roots[0]["tag"] != "HEAD":
        raise ValueError("Ce fichier n'est pas un GEDCOM valide (en-tête HEAD absent)")
    notes = {r["xref"]: r["value"] for r in roots if r["tag"] in ("NOTE", "SNOTE") and r["xref"]}
    objes = {r["xref"]: r for r in roots if r["tag"] == "OBJE" and r["xref"]}
    sours = {r["xref"]: r for r in roots if r["tag"] == "SOUR" and r["xref"]}
    indis = [r for r in roots if r["tag"] == "INDI"]
    fams = [r for r in roots if r["tag"] == "FAM"]
    if not indis:
        raise ValueError("Aucune personne dans ce fichier")
    version = _val(_kid(roots[0], "GEDC") or {"kids": []}, "VERS")
    stats = {"dates": 0, "lieux": 0, "photos": 0, "documents": 0, "manquantes": 0, "sources": 0}
    ids = {}
    pending_cits = []  # (pid, champ, node SOUR)
    pending_tem = []   # (pid, champ, node ASSO|NOTE, conjoint xref)

    def note_text(n):
        v = n["value"].strip()
        if v.startswith("@") and not v.startswith("@@"):
            return notes.get(v, "")
        return v[1:] if v.startswith("@@") else v

    def media_of(node):
        """Fichiers liés (OBJE en lien ou en ligne) : [(données, extension, titre, est_photo)]."""
        from .photos import DOC_EXT, EXT_OK
        out = []
        for o in node["kids"]:
            if o["tag"] != "OBJE":
                continue
            ref = o["value"].strip()
            rec = objes.get(ref, o) if ref.startswith("@") else o
            for f in rec["kids"]:
                if f["tag"] != "FILE" or not f["value"].strip():
                    continue
                path = f["value"].strip()
                form = (_val(f, "FORM") or _val(rec, "FORM")).lower()
                ext = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
                if ext not in EXT_OK | DOC_EXT:
                    ext = {"application/pdf": ".pdf", "pdf": ".pdf", "image/png": ".png",
                           "png": ".png"}.get(form, ".jpg" if form.startswith("image/") or form in
                                              ("jpg", "jpeg") else "")
                if not ext:
                    continue
                data = read_media(path)
                if not data:
                    stats["manquantes"] += 1
                    continue
                titre = _val(f, "TITL") or _val(rec, "TITL") or _val(o, "TITL")
                medi = (_val(f, "FORM") and _val(_kid(f, "FORM") or {"kids": []}, "MEDI")) or ""
                typ = (_val(_kid(f, "FORM") or {"kids": []}, "TYPE") or medi).lower()
                is_photo = ext in EXT_OK and typ in ("", "photo")
                out.append((data, ext, titre, is_photo))
        return out

    def cits_of(node, champ, pid):
        for c in node["kids"]:
            if c["tag"] == "SOUR":
                pending_cits.append((pid, champ, c))

    for r in indis:
        names = [n for n in r["kids"] if n["tag"] == "NAME"]
        main = next((n for n in names if _val(n, "TYPE").lower() in ("", "birth", "maiden")), names[0] if names else None)

        def split(n):
            m = _re.match(r"^(.*?)/(.*?)/(.*)$", n["value"]) if n else None
            given = (_val(n, "GIVN") if n else "") or (m.group(1).strip() if m else (n["value"].strip() if n else ""))
            surn = (_val(n, "SURN") if n else "") or (m.group(2).strip() if m else "")
            return given, surn

        given, surn = split(main)
        fix = lambda t: _titre(t) if t.isupper() else t  # noqa: E731
        data = {"nom": fix(surn), "prenoms": fix(given)}
        sex = _val(r, "SEX").upper()[:1]
        data["sexe"] = sex if sex in ("M", "F") else ""
        for n in names:
            t = _val(n, "TYPE").lower()
            g, s_ = split(n)
            if n is not main and t == "married" and s_:
                data["nom_usage"] = fix(s_)
            elif n is not main and g and g != given:
                data["autres_prenoms"] = ", ".join(filter(None, [data.get("autres_prenoms"), fix(g)]))
            if _val(n, "NICK") and not data.get("surnom"):
                data["surnom"] = _val(n, "NICK")
        note_lines = []
        ev_nodes = {}
        for pre, tags, label in (("naiss", ("BIRT",), "Naissance"), ("bapt", ("BAPM", "CHR"), "Baptême"),
                                 ("deces", ("DEAT",), "Décès"), ("inhum", ("BURI", "CREM"), "Inhumation")):
            ev = next((_kid(r, t) for t in tags if _kid(r, t)), None)
            if not ev:
                continue
            ev_nodes[pre] = ev
            iso, qual = parse_date(_val(ev, "DATE"))
            data[f"{pre}_date"] = iso
            if qual:
                stats["dates"] += 1
                note_lines.append(f"{label} : date d'origine « {_val(ev, 'DATE')} »")
            if ev["tag"] == "CREM":
                note_lines.append("Crémation")
            lieu, code = parse_place(_val(ev, "PLAC"), communes)
            if _val(ev, "PLAC") and not code:
                stats["lieux"] += 1
            data[f"{pre}_lieu"], data[f"{pre}_code"] = lieu, code
        for n in r["kids"]:
            if n["tag"] in ("NOTE", "SNOTE"):
                note_lines.append(note_text(n))
        data["notes"] = "\n".join(x for x in note_lines if x)
        src = {k: "GEDCOM" for k, v in data.items() if v and k != "notes"}
        pid = arbre.create(data, sources=src)
        ids[r["xref"]] = pid
        champs = {"naiss": "naissance", "bapt": "bapteme", "deces": "deces", "inhum": "inhumation"}
        for pre, ev in ev_nodes.items():
            cits_of(ev, champs[pre], pid)
            for x in ev["kids"]:
                if x["tag"] in ("ASSO", "NOTE"):
                    pending_tem.append((pid, champs[pre], x, None))
        for x in r["kids"]:
            if x["tag"] == "ASSO":
                pending_tem.append((pid, None, x, None))
        if main:
            cits_of(main, "identite", pid)
        cits_of(r, "general", pid)
        for n in r["kids"]:
            if n["tag"] in ("OCCU", "RESI"):
                d1, d2 = parse_range(_val(n, "DATE"))
                lieu, code = parse_place(_val(n, "PLAC"), communes)
                val = n["value"].strip()
                if n["tag"] == "RESI" and not val:
                    addr = _kid(n, "ADDR")
                    if addr:
                        val = ", ".join(filter(None, [addr["value"].replace("\n", ", ")] +
                                               [_val(addr, t) for t in ("ADR1", "CITY")]))
                typ = "profession" if n["tag"] == "OCCU" else "domicile"
                try:
                    arbre.save_event(pid, {"type": typ, "valeur": val, "date_debut": d1, "date_fin": d2,
                                           "lieu": lieu, "lieu_code": code,
                                           "notes": "\n".join(note_text(x) for x in n["kids"] if x["tag"] in ("NOTE", "SNOTE"))})
                except ValueError:
                    pass
                cits_of(n, typ, pid)
        if photos is not None:
            for data_, ext, titre, is_photo in media_of(r):
                try:
                    name = photos.add_bytes(data_, ext)
                except Exception:
                    stats["manquantes"] += 1
                    continue
                if is_photo:
                    arbre.add_media(pid, name, "photo", titre or "Photo")
                    if not arbre.raw(pid).get("photo"):
                        arbre._x("UPDATE persons SET photo = ? WHERE id = ?", (name, pid))
                    stats["photos"] += 1
                else:
                    arbre.add_media(pid, name, "document", titre or "Document")
                    stats["documents"] += 1

    n_fam = 0
    for f in fams:
        h = ids.get(_val(f, "HUSB"))
        w = ids.get(_val(f, "WIFE"))
        if h and w:
            form = {}
            for pre, tag in (("mariage", "MARR"), ("divorce", "DIV")):
                ev = _kid(f, tag)
                if ev:
                    iso, _ = parse_date(_val(ev, "DATE"))
                    lieu, code = parse_place(_val(ev, "PLAC"), communes)
                    form.update({f"{pre}_date": iso, f"{pre}_lieu": lieu, f"{pre}_code": code})
                    cits_of(ev, pre, h)
                    if pre == "mariage":
                        for x in ev["kids"]:
                            if x["tag"] in ("ASSO", "NOTE"):
                                pending_tem.append((h, "mariage", x, w))
            form["notes"] = "\n".join(note_text(x) for x in f["kids"] if x["tag"] in ("NOTE", "SNOTE"))
            arbre.save_union(h, w, form)  # les dates ISO sont acceptées telles quelles
        for c in f["kids"]:
            if c["tag"] == "CHIL" and c["value"].strip() in ids:
                cid = ids[c["value"].strip()]
                if h:
                    arbre.set_parent(cid, h, "pere")
                if w:
                    arbre.set_parent(cid, w, "mere")
        n_fam += 1

    roles_fr = {"parrain": "parrain", "marraine": "marraine", "temoin": "temoin", "témoin": "temoin",
                "officiant": "officiant", "declarant": "declarant", "déclarant": "declarant"}
    champs_fr = {"naissance", "bapteme", "mariage", "deces", "inhumation"}
    n_tem = 0
    for pid, champ, x, conj in pending_tem:
        form = {"champ": champ or "bapteme", "conjoint_id": conj}
        if x["tag"] == "NOTE":
            m = _re.match(r"^\s*(\w+)\s*:\s*(.+?)(?:\s*\((.*)\))?\s*$", note_text(x), _re.S)
            if not m or m.group(1).lower() not in roles_fr:
                continue
            form["role"] = roles_fr[m.group(1).lower()]
            mots = m.group(2).split()
            nom = next((w for w in reversed(mots) if w.isupper() and len(w) > 1), mots[-1] if mots else "")
            form["nom"], form["prenoms"] = nom, " ".join(w for w in mots if w != nom)
            form["lien"] = m.group(3) or ""
        else:
            autre = ids.get(x["value"].strip())
            if not autre:
                continue
            phrase = (_val(_kid(x, "ROLE") or {"kids": []}, "PHRASE") or _val(x, "RELA") or "").strip()
            role7 = _val(x, "ROLE").upper()
            mot = phrase.split()[0].lower() if phrase else ""
            form["role"] = roles_fr.get(mot) or {"GODP": "parrain", "WITN": "temoin",
                                                   "OFFICIATOR": "officiant"}.get(role7, "temoin")
            mc = _re.search(r"\((\w+)\)", phrase)
            if champ is None and mc and mc.group(1) in champs_fr:
                form["champ"] = mc.group(1)
            form["autre_id"] = autre
            # en 5.5.1, la note du même témoin a déjà été lue : on relie au lieu de doublonner
            o = arbre.raw(autre)
            deja = arbre._q("SELECT id FROM temoins WHERE person_id = ? AND champ = ? AND autre_id IS NULL "
                            "AND nom = ? LIMIT 1", (pid, form["champ"], o["nom"]))
            if deja:
                arbre._x("UPDATE temoins SET autre_id = ?, role = ? WHERE id = ?",
                         (autre, form["role"], deja[0]["id"]))
                continue
        try:
            arbre.save_temoin(pid, form)
            n_tem += 1
        except Exception:  # noqa: BLE001
            pass

    for pid, champ, c in pending_cits:
        ref = c["value"].strip()
        rec = sours.get(ref)
        titre = (_val(rec, "TITL") if rec else "") or (ref if not ref.startswith("@") else "Source")
        if rec and _val(rec, "AUTH") == "INSEE":
            continue  # la source INSEE est déjà portée par le lien INSEE
        note = "\n".join(note_text(x) for x in c["kids"] if x["tag"] in ("NOTE", "SNOTE"))
        url = ""
        m = _re.search(r"https?://\S+", note)
        if m:
            url = m.group(0)
            note = _re.sub(r"\n?Lien : \S+", "", note).strip()
        try:
            arbre.save_citation(pid, {"champ": champ, "titre": titre, "cote": _val(c, "PAGE"),
                                      "url": url, "notes": note})
            stats["sources"] += 1
        except ValueError:
            pass

    return {"personnes": len(ids), "familles": n_fam, "premier": ids[indis[0]["xref"]],
            "dates_approx": stats["dates"], "lieux_sans_code": stats["lieux"],
            "photos": stats["photos"], "documents": stats["documents"],
            "photos_manquantes": stats["manquantes"], "sources": stats["sources"], "temoins": n_tem,
            "version": version or "?"}
