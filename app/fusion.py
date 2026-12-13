"""Fusion de deux fiches qui décrivent la même personne (doublons)."""
from .arbre import FIELDS, UNION_FIELDS
from .textutil import iso_to_display

LIBELLES = {
    "nom": "Nom de naissance", "prenoms": "Prénoms", "sexe": "Sexe", "nom_usage": "Nom d'usage",
    "surnom": "Surnom", "autres_prenoms": "Autres prénoms",
    "naiss_date": "Date de naissance", "naiss_lieu": "Lieu de naissance",
    "bapt_date": "Date du baptême", "bapt_lieu": "Lieu du baptême",
    "deces_date": "Date de décès", "deces_lieu": "Lieu de décès",
    "inhum_date": "Date d'inhumation", "inhum_lieu": "Lieu d'inhumation", "notes": "Notes",
}
LIEU_CODE = {"naiss_lieu": "naiss_code", "bapt_lieu": "bapt_code", "deces_lieu": "deces_code",
             "inhum_lieu": "inhum_code"}


def comparer(arbre, a, b):
    """Champs des deux fiches côte à côte, avec une proposition de choix par champ."""
    pa, pb = arbre.raw(a), arbre.raw(b)
    if not pa or not pb:
        raise ValueError("Personne introuvable")
    if a == b:
        raise ValueError("Choisis deux fiches différentes")
    rows = []
    for f, lib in LIBELLES.items():
        va, vb = pa.get(f) or "", pb.get(f) or ""
        aff = (lambda v: iso_to_display(v)) if f.endswith("_date") else (lambda v: v)
        if f == "sexe":
            aff = lambda v: {"M": "Homme", "F": "Femme"}.get(v, "")  # noqa: E731
        choix = "a" if va or not vb else "b"
        if f.endswith("_date") and va and vb and len(vb) > len(va) and vb.startswith(va):
            choix = "b"  # date plus précise
        rows.append({"champ": f, "libelle": lib, "a": aff(va), "b": aff(vb), "choix": choix,
                     "different": (va or "") != (vb or "")})

    def liens(p):
        return {"parents": sum(1 for x in (p["pere_id"], p["mere_id"]) if x),
                "enfants": len(arbre.children(p["id"])), "conjoints": len(arbre.spouses(p["id"])),
                "sources": len(arbre.citations(p["id"])), "medias": len(arbre.media(p["id"])),
                "insee": bool(p["insee_key"])}
    return {"a": arbre.summary(pa), "b": arbre.summary(pb), "champs": rows,
            "liens_a": liens(pa), "liens_b": liens(pb),
            "conflit_parents": [r for r, x, y in (("père", pa["pere_id"], pb["pere_id"]),
                                                  ("mère", pa["mere_id"], pb["mere_id"])) if x and y and x != y]}


def fusionner(arbre, garder, supprimer, choix=None):
    """Garde la fiche `garder`, y reporte les champs choisis et tous les liens de `supprimer`,
    puis supprime `supprimer`. choix : {champ: 'a'|'b'} ('a' = garder, 'b' = supprimer)."""
    a, b = int(garder), int(supprimer)
    pa, pb = arbre.raw(a), arbre.raw(b)
    if not pa or not pb or a == b:
        raise ValueError("Fusion impossible")
    choix = choix or {}
    data = {}
    for f in FIELDS:
        if f.endswith("_code"):
            continue
        prend_b = choix.get(f) == "b" or (f not in choix and not pa.get(f) and pb.get(f))
        if prend_b:
            data[f] = pb.get(f) or ""
            if f in LIEU_CODE:
                data[LIEU_CODE[f]] = pb.get(LIEU_CODE[f]) or ""
    x = arbre._x
    if data:
        x(f"UPDATE persons SET {', '.join(f'{k} = ?' for k in data)} WHERE id = ?", list(data.values()) + [a])
    # identifiant INSEE, photo, parents manquants
    for col in ("insee_key", "photo", "pere_id", "mere_id"):
        if not pa.get(col) and pb.get(col) and not (col.endswith("_id") and pb[col] == a):
            x(f"UPDATE persons SET {col} = ? WHERE id = ?", (pb[col], a))
    if pa["placeholder"] and not pb["placeholder"]:
        x("UPDATE persons SET placeholder = 0 WHERE id = ?", (a,))
    # enfants
    x("UPDATE persons SET pere_id = ? WHERE pere_id = ? AND id <> ?", (a, b, a))
    x("UPDATE persons SET mere_id = ? WHERE mere_id = ? AND id <> ?", (a, b, a))
    # unions : on reporte, en fusionnant les informations si l'union existe déjà
    for u in arbre._q("SELECT * FROM unions WHERE p1 = ? OR p2 = ?", (b, b)):
        autre = u["p2"] if u["p1"] == b else u["p1"]
        x("DELETE FROM unions WHERE p1 = ? AND p2 = ?", (u["p1"], u["p2"]))
        if autre == a:
            continue
        arbre.add_union(a, autre)
        exist = arbre.union(a, autre)
        maj = {k: u[k] for k in UNION_FIELDS if u.get(k) and not exist.get(k)}
        if maj:
            p1, p2 = sorted((a, autre))
            x(f"UPDATE unions SET {', '.join(f'{k} = ?' for k in maj)} WHERE p1 = ? AND p2 = ?",
              list(maj.values()) + [p1, p2])
    # le reste suit la fiche gardée
    for table, col in (("events", "person_id"), ("citations", "person_id"), ("media", "person_id"),
                       ("temoins", "person_id"), ("temoins", "autre_id"), ("taches", "person_id")):
        try:
            x(f"UPDATE {table} SET {col} = ? WHERE {col} = ?", (a, b))
        except Exception:  # noqa: BLE001 — table absente d'une ancienne base
            pass
    x("UPDATE OR IGNORE decisions SET person_id = ? WHERE person_id = ?", (a, b))
    x("DELETE FROM decisions WHERE person_id = ?", (b,))
    arbre.delete(b)
    return a
