"""Transcription d'actes manuscrits par IA (Google Gemini, avec la clé de l'utilisateur).

La clé est rangée dans <données>/ia.json (pas dans l'arbre : elle ne part donc ni dans les
sauvegardes, ni dans le dossier synchronisé, ni dans les exports GEDCOM).
"""
import base64
import io
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

from .version import VERSION

API = "https://generativelanguage.googleapis.com/v1beta"
SECOURS = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-2.5-flash"]

CONSIGNE = """Tu es paléographe et généalogiste. L'image est un document d'archives français
(registre paroissial ou d'état civil, le plus souvent manuscrit, XVIe-XXe siècle).
1. Transcris le texte le plus fidèlement possible, ligne par ligne, en gardant l'orthographe et
   les abréviations d'époque. Mets entre crochets [?] chaque mot incertain et [illisible] ce que tu
   ne peux pas lire. N'invente rien.
2. Puis extrais les informations généalogiques.
Réponds uniquement en JSON avec cette forme :
{"transcription": "...",
 "type_acte": "naissance|baptême|mariage|décès|sépulture|autre",
 "date_acte": "JJ/MM/AAAA ou partielle", "date_evenement": "date de naissance/décès si différente",
 "lieu": "paroisse ou commune",
 "personnes": [{"role": "sujet|père|mère|époux|épouse|parrain|marraine|témoin|déclarant|officiant|autre",
                "nom": "", "prenoms": "", "age": "", "profession": "", "domicile": "", "lien": ""}],
 "remarques": "difficultés de lecture, passages douteux"}"""


class IA:
    def __init__(self, data_dir: Path, opener=None):
        self.fichier = Path(data_dir) / "ia.json"
        self._open = opener or urllib.request.urlopen

    # -- réglages -----------------------------------------------------------
    def reglages(self):
        try:
            return json.loads(self.fichier.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}

    def etat(self):
        r = self.reglages()
        cle = r.get("gemini_cle", "")
        return {"active": bool(cle), "cle_masquee": (cle[:4] + "…" + cle[-4:]) if len(cle) > 10 else ("…" if cle else ""),
                "modele": r.get("gemini_modele", "")}

    def enregistrer(self, cle=None, modele=None):
        r = self.reglages()
        if cle is not None:
            r["gemini_cle"] = cle.strip()
        if modele is not None:
            r["gemini_modele"] = modele.strip()
        self.fichier.write_text(json.dumps(r), encoding="utf-8")
        try:
            self.fichier.chmod(0o600)
        except OSError:
            pass
        return self.etat()

    # -- appels -------------------------------------------------------------
    def _req(self, url, cle, corps=None, timeout=120):
        req = urllib.request.Request(url, data=json.dumps(corps).encode() if corps is not None else None,
                                     headers={"x-goog-api-key": cle, "Content-Type": "application/json",
                                              "User-Agent": f"ArbreGenealogique/{VERSION}"})
        try:
            with self._open(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode("utf-8")).get("error", {}).get("message", "")
            except Exception:  # noqa: BLE001
                msg = ""
            if e.code in (400, 401, 403) and ("API key" in msg or "PERMISSION" in msg.upper() or e.code in (401, 403)):
                raise ValueError("Clé Gemini refusée : vérifie-la dans les Réglages") from None
            if e.code == 429:
                raise ValueError("Limite d'utilisation de Gemini atteinte (quota gratuit ?) : réessaie plus tard") from None
            raise ValueError(f"Gemini a répondu une erreur {e.code} : {msg[:200]}") from None
        except urllib.error.URLError as e:
            raise ValueError(f"Impossible de joindre Gemini (Internet ?) : {e.reason}") from None

    def choisir_modele(self, cle):
        """Meilleur modèle « Flash » stable qui accepte generateContent (le plus récent)."""
        data = self._req(f"{API}/models?pageSize=200", cle, timeout=20)
        noms = []
        for m in data.get("models", []):
            n = m.get("name", "").split("/")[-1]
            if "generateContent" not in m.get("supportedGenerationMethods", []):
                continue
            if not re.fullmatch(r"gemini-\d+(\.\d+)?-flash", n):  # stable, ni lite, ni preview, ni live
                continue
            noms.append(n)

        def version(n):
            return tuple(int(x) for x in re.findall(r"\d+", n.split("-")[1]))
        noms.sort(key=version, reverse=True)
        return noms[0] if noms else SECOURS[0]

    def tester(self, cle=None):
        cle = (cle or self.reglages().get("gemini_cle", "")).strip()
        if not cle:
            raise ValueError("Colle d'abord ta clé Gemini")
        modele = self.choisir_modele(cle)
        self.enregistrer(cle, modele)
        return {"ok": True, "modele": modele}

    def transcrire(self, chemin: Path):
        r = self.reglages()
        cle = r.get("gemini_cle", "")
        if not cle:
            raise ValueError("Ajoute ta clé Gemini dans les Réglages pour utiliser la transcription par IA")
        modele = r.get("gemini_modele") or SECOURS[0]
        mime, data = _preparer(Path(chemin))
        corps = {"contents": [{"role": "user", "parts": [{"text": CONSIGNE},
                                                         {"inline_data": {"mime_type": mime, "data": data}}]}],
                 "generationConfig": {"response_mime_type": "application/json", "temperature": 0.1}}
        try:
            rep = self._req(f"{API}/models/{modele}:generateContent", cle, corps)
        except ValueError as e:
            if "404" in str(e) or "not found" in str(e).lower():  # modèle retiré : on en choisit un autre
                modele = self.choisir_modele(cle)
                self.enregistrer(modele=modele)
                rep = self._req(f"{API}/models/{modele}:generateContent", cle, corps)
            else:
                raise
        texte = "".join(p.get("text", "") for c in rep.get("candidates", [])[:1]
                        for p in c.get("content", {}).get("parts", []))
        if not texte:
            raison = (rep.get("candidates") or [{}])[0].get("finishReason") or rep.get("promptFeedback", {}).get("blockReason")
            raise ValueError(f"Gemini n'a rien renvoyé ({raison or 'réponse vide'})")
        try:
            res = json.loads(re.sub(r"^```(?:json)?|```$", "", texte.strip()).strip())
        except ValueError:
            res = {"transcription": texte, "personnes": []}
        res.setdefault("personnes", [])
        res["modele"] = modele
        return res


def _preparer(path: Path):
    """(type MIME, base64) ; images réduites à 3000 px et en JPEG pour limiter le volume."""
    if path.suffix.lower() == ".pdf":
        return "application/pdf", base64.b64encode(path.read_bytes()).decode()
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        if max(im.size) > 3000:
            f = 3000 / max(im.size)
            im = im.resize((int(im.width * f), int(im.height * f)))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88)
    return "image/jpeg", base64.b64encode(buf.getvalue()).decode()
