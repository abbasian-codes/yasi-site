"""Turns uploaded photos into the light copies the site uses, and stores uploaded PDFs."""
import io
import os
import re
import secrets
import threading
import unicodedata
import warnings
from datetime import datetime, timezone

from PIL import Image, ImageCms, ImageOps

from content import ContentError
from store import write_atomic

LANCZOS = getattr(Image, "Resampling", Image).LANCZOS
# A photo larger than this many pixels could use up the server's memory.
MAX_PIXELS = 80_000_000
FORMATS = {"JPEG", "PNG", "WEBP", "GIF"}

# For each use: width of the large copy, its quality, width of the small copy.
SIZES = {
    "work": (1200, 80, 640),
    "page": (1200, 82, 640),
    "news": (1200, 80, 1000),
    "home": (2400, 84, 640),
}

one_at_a_time = threading.Lock()


def safe_stem(name):
    stem = os.path.splitext(os.path.basename(name.replace("\\", "/")))[0]
    stem = unicodedata.normalize("NFKD", stem).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", stem).strip("-").lower()[:60].strip("-") or "photo"


def upload_folder(site):
    folder = "uploads/%s" % datetime.now(timezone.utc).strftime("%Y-%m")
    for part in ("uploads", folder):
        full = os.path.join(site, part)
        if not os.path.isdir(full):
            os.mkdir(full)
            os.chmod(full, 0o755)
    return folder


def open_photo(data):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", Image.DecompressionBombWarning)
        try:
            photo = Image.open(io.BytesIO(data))
        except Exception:
            raise ContentError("این فایل عکس قابل خواندن نیست. عکس را به‌صورت JPG، PNG یا WebP بفرستید.")
        if photo.format not in FORMATS:
            raise ContentError("این نوع عکس پذیرفته نیست. عکس را به‌صورت JPG، PNG یا WebP بفرستید.")
        if photo.size[0] * photo.size[1] > MAX_PIXELS:
            raise ContentError("ابعاد این عکس خیلی بزرگ است. نسخهٔ کوچک‌تری بفرستید.")
        try:
            photo.draft("RGB", (4800, 4800))
            photo.load()
        except Exception:
            raise ContentError("این عکس خراب است یا کامل فرستاده نشده.")
    return photo


def to_srgb(photo):
    profile = photo.info.get("icc_profile")
    photo = ImageOps.exif_transpose(photo)
    if photo.mode in ("I", "I;16", "I;16B", "F"):
        raise ContentError("این عکس ۱۶ بیتی است. آن را به‌صورت JPG بفرستید.")
    transparent = photo.mode in ("RGBA", "LA", "PA") or "transparency" in photo.info
    if profile and photo.mode in ("RGB", "RGBA", "CMYK", "L"):
        try:
            source = ImageCms.ImageCmsProfile(io.BytesIO(profile))
            mode = "RGBA" if photo.mode == "RGBA" else "RGB"
            photo = ImageCms.profileToProfile(photo, source, ImageCms.createProfile("sRGB"), outputMode=mode)
        except (ImageCms.PyCMSError, OSError, ValueError):
            pass  # A broken colour profile should not stop the upload.
    return photo.convert("RGBA" if transparent else "RGB")


def copy_at(photo, width, quality):
    if photo.size[0] > width:
        height = max(1, round(photo.size[1] * width / photo.size[0]))
        photo = photo.resize((width, height), LANCZOS)
    out = io.BytesIO()
    photo.save(out, "WEBP", quality=quality, method=5)
    return out.getvalue()


def save_photo(site, name, data, kind):
    large, quality, small = SIZES[kind]
    with one_at_a_time:
        photo = to_srgb(open_photo(data))
        copies = {"image": (large, copy_at(photo, large, quality)), "thumb": (small, copy_at(photo, small, quality))}
    folder = upload_folder(site)
    # The random part keeps names unique, so Cloudflare never serves an old photo.
    stem = "%s/%s-%s" % (folder, safe_stem(name), secrets.token_hex(4))
    result = {}
    for key, (width, body) in copies.items():
        relative = "%s-%d.webp" % (stem, width)
        write_atomic(os.path.join(site, relative), body)
        result[key] = relative
    return result


def save_pdf(site, name, data):
    if not data.startswith(b"%PDF-"):
        raise ContentError("این فایل PDF نیست.")
    relative = "%s/%s-%s.pdf" % (upload_folder(site), safe_stem(name), secrets.token_hex(4))
    write_atomic(os.path.join(site, relative), data)
    return {"pdf": relative}
