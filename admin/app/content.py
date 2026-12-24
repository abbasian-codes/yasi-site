"""Checks and tidies the content sent by the dashboard before it is stored."""
import re
import unicodedata

RESERVED = {"index.html", "paintings.html", "news.html", "about.html", "admin.html", "404.html", "50x.html"}
FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,80}\.html\Z")
IMAGE_EXT = (".webp", ".jpg", ".jpeg", ".png", ".gif", ".avif")
ASSET_FOLDERS = ("image-tools/", "uploads/", "pdfs/")


class ContentError(ValueError):
    """The message is shown to the person, so it is in Persian."""


def text(source, key, limit=300, multiline=False):
    value = source.get(key, "") if isinstance(source, dict) else ""
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ContentError("مقدار «%s» درست نیست." % key)
    value = unicodedata.normalize("NFC", value).replace("\r\n", "\n").replace("\r", "\n")
    value = "".join(c for c in value if c == "\n" or unicodedata.category(c) != "Cc")
    if not multiline:
        value = re.sub(r"\s+", " ", value)
    value = value.strip()
    if len(value) > limit:
        raise ContentError("یکی از متن‌ها خیلی طولانی است (حداکثر %d نویسه): «%s…»" % (limit, value[:40]))
    return value


def flag(source, key, default=True):
    value = source.get(key, default)
    return value if isinstance(value, bool) else default


def items(source, key, limit):
    value = source.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ContentError("ساختار «%s» درست نیست." % key)
    if len(value) > limit:
        raise ContentError("تعداد موردها در «%s» بیشتر از حد مجاز است." % key)
    return value


def section(source, key):
    value = source.get(key)
    if not isinstance(value, dict):
        raise ContentError("بخش «%s» در اطلاعات نیست." % key)
    return value


def asset(source, key, extensions=IMAGE_EXT):
    # Not normalised: older files on the server have unusual names that must match exactly.
    value = source.get(key) or ""
    if not isinstance(value, str):
        raise ContentError("نشانی فایل درست نیست.")
    if not value:
        return ""
    parts = value.split("/")
    if (
        not value.startswith(ASSET_FOLDERS)
        or not value.lower().endswith(extensions)
        or any(part in ("", ".", "..") for part in parts)
        or "\\" in value
        or any(unicodedata.category(c) == "Cc" for c in value)
    ):
        raise ContentError("نشانی این فایل پذیرفته نیست: %s" % value[:80])
    return value


def url(source, key):
    value = text(source, key, 600)
    if value and "://" not in value:
        value = "https://" + value
    if value and not re.match(r"https?://[^\s\"<>]+\Z", value):
        raise ContentError("این لینک درست نیست: %s" % value[:80])
    return value


class Names:
    """Gives each page a file name that is free, and keeps the names already in use."""

    def __init__(self, occupied):
        self.used = {name.lower() for name in RESERVED}
        self.occupied = {name.lower() for name in occupied}

    def keep(self, name):
        if isinstance(name, str) and FILE_NAME.match(name) and name.lower() not in self.used | self.occupied:
            self.used.add(name.lower())
            return name
        return ""

    def new(self, title, suffix=""):
        ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
        stem = re.sub(r"[^A-Za-z0-9]+", "-", ascii_title).strip("-").lower()[:50].strip("-") or "page"
        number = 1
        while True:
            name = "%s%s%s.html" % (stem, "-%d" % number if number > 1 else "", suffix)
            if self.keep(name):
                return name
            number += 1


def text_page(source, fallback_title):
    page = source.get("textPage")
    if not isinstance(page, dict):
        return None
    return {
        "file": page.get("file"),
        "heading": text(page, "heading") or fallback_title,
        "description": text(page, "description", 400),
        "body": text(page, "body", 40000, multiline=True),
        "image": asset(page, "image"),
        "imageFirst": flag(page, "imageFirst", False),
        "wideImage": flag(page, "wideImage", False),
    }


def clean(raw, occupied=()):
    """Returns a complete, safe copy of the content. `occupied` holds file names the dashboard does not own."""
    if not isinstance(raw, dict):
        raise ContentError("اطلاعات فرستاده‌شده درست نیست.")

    site = section(raw, "site")
    email = text(site, "email", 200)
    if email and not re.match(r"[^@\s\"<>?&]+@[^@\s\"<>?&]+\.[^@\s\"<>?&]+\Z", email):
        raise ContentError("ایمیل درست نیست: %s" % email)
    instagram = re.sub(r"^(https?://)?(www\.)?instagram\.com/|^@", "", text(site, "instagram", 200)).split("?")[0].strip("/")
    if instagram and not re.match(r"[A-Za-z0-9._]+\Z", instagram):
        raise ContentError("شناسهٔ اینستاگرام درست نیست: %s" % instagram)

    home = section(raw, "home")
    if not home.get("image"):
        raise ContentError("صفحهٔ اول باید یک عکس داشته باشد.")

    works = section(raw, "works")
    categories = []
    for name in works.get("categories") or []:
        name = text({"name": name}, "name", 80)
        if name and name not in categories:
            categories.append(name)
    if not categories:
        raise ContentError("دست‌کم یک دسته برای مجموعه‌ها لازم است.")

    series_list = []
    for source in items(raw, "series", 200):
        title = text(source, "title")
        if not title:
            raise ContentError("یکی از مجموعه‌ها عنوان ندارد.")
        category = text(source, "category", 80)
        pictures = []
        for work in items(source, "works", 500):
            image = asset(work, "image")
            if not image:
                raise ContentError("یکی از آثار «%s» عکس ندارد." % title)
            pictures.append(
                {
                    "image": image,
                    "thumb": asset(work, "thumb") or image,
                    "caption": text(work, "caption", 500),
                    "alt": text(work, "alt", 500),
                }
            )
        first = pictures[0] if pictures else {"image": "", "thumb": ""}
        entry = {
            "file": source.get("file"),
            "category": category if category in categories else categories[0],
            "visible": flag(source, "visible"),
            "title": title,
            "year": text(source, "year", 40),
            "cover": asset(source, "cover") or first["thumb"],
            "heading": text(source, "heading"),
            "pageTitle": text(source, "pageTitle"),
            "description": text(source, "description", 400),
            "intro": text(source, "intro", 10000, multiline=True),
            "hero": asset(source, "hero") or first["image"],
            "topSpace": flag(source, "topSpace"),
            "softCaptions": flag(source, "softCaptions"),
            "pdf": asset(source, "pdf", (".pdf",)),
            "textPage": text_page(source, title),
            "works": pictures,
        }
        if entry["visible"] and not entry["cover"]:
            raise ContentError("مجموعهٔ «%s» هنوز عکسی ندارد. یک عکس اضافه کنید یا آن را پنهان کنید." % title)
        series_list.append(entry)

    news_page = section(raw, "newsPage")
    news = []
    for source in items(raw, "news", 1000):
        title = text(source, "title", 500)
        if not title:
            raise ContentError("یکی از خبرها عنوان ندارد.")
        image = asset(source, "image")
        news.append(
            {
                "visible": flag(source, "visible"),
                "date": text(source, "date", 80, multiline=True),
                "year": text(source, "year", 40),
                "tag": text(source, "tag", 80),
                "title": title,
                "venue": text(source, "venue", 500),
                "text": text(source, "text", 10000, multiline=True),
                "link": url(source, "link"),
                "linkLabel": text(source, "linkLabel", 120),
                "image": image,
                "thumb": (asset(source, "thumb") or image) if image else "",
                "textPage": text_page(source, re.sub(r"\*", "", title)),
            }
        )

    about = section(raw, "about")
    if not about.get("image"):
        raise ContentError("صفحهٔ دربارهٔ هنرمند باید یک عکس داشته باشد.")
    sections = []
    for source in items(about, "sections", 50):
        title = text(source, "title")
        if not title:
            raise ContentError("یکی از بخش‌های رزومه عنوان ندارد.")
        groups = []
        for group in items(source, "groups", 30):
            entries = []
            for line in items(group, "entries", 500):
                line = {
                    "year": text(line, "year", 40),
                    "title": text(line, "title", 600),
                    "detail": text(line, "detail", 600),
                }
                if any(line.values()):
                    entries.append(line)
            groups.append({"label": text(group, "label"), "entries": entries})
        sections.append(
            {"title": title, "style": "education" if source.get("style") == "education" else "list", "groups": groups}
        )

    # Names already in use are claimed first, so a new page can never take one.
    names = Names(occupied)
    pages = []
    for entry in series_list:
        pages.append((entry, entry["title"], ""))
    for entry in series_list:
        if entry["textPage"]:
            pages.append((entry["textPage"], entry["title"], "-text"))
    for entry in news:
        if entry["textPage"]:
            pages.append((entry["textPage"], "news " + entry["textPage"]["heading"], "-text"))
    for target, _, _ in pages:
        target["file"] = names.keep(target["file"])
    for target, title, suffix in pages:
        if not target["file"]:
            target["file"] = names.new(title, suffix)

    return {
        "site": {"email": email, "instagram": instagram},
        "home": {"image": asset(home, "image"), "alt": text(home, "alt"), "description": text(home, "description", 400)},
        "works": {"description": text(works, "description", 400), "categories": categories},
        "series": series_list,
        "newsPage": {
            "heading": text(news_page, "heading") or "News",
            "description": text(news_page, "description", 400),
        },
        "news": news,
        "about": {
            "line": text(about, "line"),
            "bio": text(about, "bio", 20000, multiline=True),
            "image": asset(about, "image"),
            "description": text(about, "description", 400),
            "sections": sections,
        },
    }


def asset_paths(content):
    """Every photo and PDF the content refers to."""
    found = {content["home"]["image"], content["about"]["image"]}
    for series in content["series"]:
        found.update((series["cover"], series["hero"], series["pdf"]))
        for work in series["works"]:
            found.update((work["image"], work["thumb"]))
    for entry in content["news"]:
        found.update((entry["image"], entry["thumb"]))
    for entry in content["series"] + content["news"]:
        if entry["textPage"]:
            found.add(entry["textPage"]["image"])
    found.discard("")
    return found
