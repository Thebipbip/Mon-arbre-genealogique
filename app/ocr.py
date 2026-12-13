"""Lecture automatique du texte d'un document (OCR), sans Internet, avec le moteur du système :
- Windows 10/11 : Windows.Media.Ocr (paquet de langue français requis, présent sur un Windows français) ;
- macOS 11+ : framework Vision (VNRecognizeTextRequest, mode précis, français).
Les PDF sont d'abord convertis en images (pypdfium2) ; s'ils contiennent déjà du texte, il est lu directement.
Fonctionne bien sur le texte imprimé ou dactylographié ; l'écriture manuscrite ancienne est mal reconnue.
"""
import sys
import tempfile
from pathlib import Path

MAX_COTE = 4000  # pixels : au-delà, l'image est réduite (limite du moteur Windows, vitesse)


def disponible():
    """(True, nom du moteur) ou (False, raison)."""
    if sys.platform == "win32":
        try:
            from winrt.windows.media.ocr import OcrEngine  # noqa: F401
            return True, "Windows (Windows.Media.Ocr)"
        except Exception as e:  # noqa: BLE001
            return False, f"Moteur OCR de Windows indisponible ({e})"
    if sys.platform == "darwin":
        try:
            import Vision  # noqa: F401
            return True, "macOS (Vision)"
        except Exception as e:  # noqa: BLE001
            return False, f"Moteur OCR de macOS indisponible ({e})"
    return False, "OCR disponible seulement sous Windows et macOS"


def _images(path: Path, dossier: Path):
    """Chemins d'images PNG à lire (pages d'un PDF, ou image normalisée)."""
    from PIL import Image
    if path.suffix.lower() == ".pdf":
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(str(path))
        out = []
        for i in range(min(len(pdf), 10)):
            img = pdf[i].render(scale=300 / 72).to_pil()
            p = dossier / f"page{i + 1}.png"
            _reduire(img).save(p)
            out.append(p)
        return out
    img = Image.open(path)
    img = img.convert("RGB")
    p = dossier / "image.png"
    _reduire(img).save(p)
    return [p]


def _reduire(img):
    w, h = img.size
    if max(w, h) > MAX_COTE:
        f = MAX_COTE / max(w, h)
        img = img.resize((int(w * f), int(h * f)))
    return img


def _texte_pdf(path: Path):
    """Texte déjà présent dans un PDF (PDF « texte » et non scanné)."""
    try:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(str(path))
        t = "\n\n".join(pdf[i].get_textpage().get_text_range() for i in range(min(len(pdf), 10)))
        return t.strip()
    except Exception:  # noqa: BLE001
        return ""


def _ocr_windows(png: Path):
    import asyncio
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage import FileAccessMode, StorageFile

    async def run():
        f = await StorageFile.get_file_from_path_async(str(png.resolve()))
        stream = await f.open_async(FileAccessMode.READ)
        dec = await BitmapDecoder.create_async(stream)
        bmp = await dec.get_software_bitmap_async()
        eng = None
        if OcrEngine.is_language_supported(Language("fr")):
            eng = OcrEngine.try_create_from_language(Language("fr"))
        eng = eng or OcrEngine.try_create_from_user_profile_languages()
        if eng is None:
            raise RuntimeError("Aucune langue OCR installée dans Windows (Paramètres > Heure et langue)")
        res = await eng.recognize_async(bmp)
        return "\n".join(line.text for line in res.lines)

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(run())
    finally:
        loop.close()


def _ocr_mac(png: Path):
    import Vision
    from Foundation import NSURL
    url = NSURL.fileURLWithPath_(str(png.resolve()))
    handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(url, None)
    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(0)  # VNRequestTextRecognitionLevelAccurate
    try:
        req.setRecognitionLanguages_(["fr-FR", "en-US"])
    except Exception:  # noqa: BLE001
        pass
    req.setUsesLanguageCorrection_(True)
    ok, err = handler.performRequests_error_([req], None)
    if not ok:
        raise RuntimeError(f"Vision : {err}")
    obs = list(req.results() or [])
    # ordre de lecture : de haut en bas (origine en bas à gauche), puis de gauche à droite
    obs.sort(key=lambda o: (-round(o.boundingBox().origin.y, 2), o.boundingBox().origin.x))
    return "\n".join(o.topCandidates_(1)[0].string() for o in obs if o.topCandidates_(1))


def lire(path, moteur=None):
    """Texte reconnu dans une image ou un PDF. `moteur` permet de remplacer le moteur (tests)."""
    path = Path(path)
    if path.suffix.lower() == ".pdf":
        t = _texte_pdf(path)
        if len(t) > 40:
            return {"texte": t, "moteur": "texte du PDF", "pages": None}
    if moteur is None:
        ok, nom = disponible()
        if not ok:
            raise RuntimeError(nom)
        moteur = _ocr_windows if sys.platform == "win32" else _ocr_mac
    else:
        nom = "test"
    with tempfile.TemporaryDirectory() as d:
        pages = _images(path, Path(d))
        textes = [moteur(p) for p in pages]
    texte = "\n\n".join(f"— Page {i + 1} —\n{t}" if len(textes) > 1 else t for i, t in enumerate(textes))
    return {"texte": texte.strip(), "moteur": nom, "pages": len(pages)}
