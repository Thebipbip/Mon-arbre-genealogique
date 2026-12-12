"""Photos des personnes : copie dans le dossier des données et miniature."""
import base64
import hashlib
import io
import shutil
from functools import lru_cache
from pathlib import Path

EXT_OK = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff"}
DOC_EXT = {".pdf"}
MEDIA_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif",
               ".webp": "image/webp", ".bmp": "image/bmp", ".tif": "image/tiff", ".tiff": "image/tiff",
               ".pdf": "application/pdf"}


class Photos:
    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir) / "photos"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.thumbs = self.dir / "miniatures"
        self.thumbs.mkdir(exist_ok=True)

    def path(self, name):
        return self.dir / name if name else None

    def add_bytes(self, raw: bytes, ext: str) -> str:
        ext = ext.lower() if ext.lower() in EXT_OK | DOC_EXT else ".jpg"
        name = hashlib.sha1(raw).hexdigest()[:16] + ext
        dest = self.dir / name
        if not dest.exists():
            dest.write_bytes(raw)
        if ext in EXT_OK:
            self._thumb(name)
        return name

    def add_file(self, src, allow_docs=False) -> str:
        src = Path(src)
        ok = EXT_OK | (DOC_EXT if allow_docs else set())
        if src.suffix.lower() not in ok:
            raise ValueError("Format de fichier non pris en charge")
        return self.add_bytes(src.read_bytes(), src.suffix)

    @staticmethod
    def is_image(name):
        return bool(name) and Path(name).suffix.lower() in EXT_OK

    def _thumb(self, name, size=240):
        t = self.thumbs / (Path(name).stem + ".jpg")
        if t.exists():
            return t
        try:
            from PIL import Image, ImageOps
            with Image.open(self.dir / name) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                w, h = im.size
                c = min(w, h)  # recadrage carré centré (haut du visage)
                im = im.crop(((w - c) // 2, max(0, (h - c) // 4), (w - c) // 2 + c, max(0, (h - c) // 4) + c))
                im.thumbnail((size, size))
                im.save(t, "JPEG", quality=82)
        except Exception:
            shutil.copy(self.dir / name, t)
        return t

    @lru_cache(maxsize=512)
    def data_url(self, name):
        if not name or not (self.dir / name).exists() or not self.is_image(name):
            return None
        t = self._thumb(name)
        mime = "image/jpeg" if t.suffix == ".jpg" else MEDIA_TYPES.get(t.suffix, "image/jpeg")
        return f"data:{mime};base64," + base64.b64encode(t.read_bytes()).decode()

    def full_data_url(self, name):
        p = self.path(name)
        if not p or not p.exists():
            return None
        return f"data:{MEDIA_TYPES.get(p.suffix.lower(), 'image/jpeg')};base64," + \
            base64.b64encode(p.read_bytes()).decode()
