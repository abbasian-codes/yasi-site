"""Builds the public pages of the site from the content edited in the dashboard."""
import html
import re
from urllib.parse import quote

BASE_URL = "https://yasamannozari.com/"

INLINE_LINK_STYLE = "font-size:inherit;letter-spacing:inherit;text-decoration:underline"

_MARKUP = re.compile(
    r"\\\*"
    r"|\*(?P<em>(?:[^*\\]|\\\*)+)\*"
    r"|\[(?P<text>[^\]\n]+)\]\((?P<url>(?:https?://|mailto:)[^\s)]+)\)"
)


def esc(text):
    return html.escape(text, quote=True)


def path(value):
    """A file path of the site as an attribute value."""
    return esc(quote(value, safe="/(),'!"))


def rich(text):
    """Escapes text and turns *words* into italics and [words](https://…) into a link."""
    out, last = [], 0
    for match in _MARKUP.finditer(text):
        out.append(esc(text[last:match.start()]))
        if match.group("em"):
            out.append("<em>%s</em>" % esc(match.group("em").replace("\\*", "*")))
        elif match.group("url"):
            out.append(
                '<a href="%s" style="%s">%s</a>'
                % (esc(match.group("url")), INLINE_LINK_STYLE, esc(match.group("text")))
            )
        else:
            out.append("*")
        last = match.end()
    out.append(esc(text[last:]))
    return "".join(out).replace("\n", "<br>")


def plain(text):
    text = re.sub(r"\[([^\]\n]+)\]\([^\s)]+\)", r"\1", text)
    text = re.sub(r"(?<!\\)\*", "", text).replace("\\*", "*")
    return re.sub(r"\s+", " ", text).strip()


def paragraphs(text, css_class=""):
    attr = ' class="%s"' % css_class if css_class else ""
    return "\n".join(
        "<p%s>%s</p>" % (attr, rich(part.strip()))
        for part in re.split(r"\n\s*\n", text)
        if part.strip()
    )


def summary(*candidates):
    for text in candidates:
        text = plain(text)
        if text:
            return text if len(text) <= 155 else text[:150].rsplit(" ", 1)[0].rstrip(",.;") + "…"
    return "Yasaman Nozari, painter and writer."


HEADER = """<header>
        <div class="mobile-topbar">
          <a href="index.html" class="logo">YASAMAN NOZARI</a>

          <button class="mobile_menu_btn" type="button" aria-label="Menu" onclick="toggleMenu()">
            <svg id="menuOpen" width="40" height="40" viewBox="0 0 50 50">
              <path d="M34 16H16V19H34V16ZM34 24H16V27H34V24ZM34 32H16V35H34V32Z" fill="#111" />
            </svg>
            <svg id="menuClose" width="40" height="40" viewBox="0 0 50 50">
              <path d="M18 18L32 32M32 18L18 32" stroke="#111" stroke-width="2" />
            </svg>
          </button>
        </div>

        <nav id="mobileMenu">
          <a href="paintings.html">WORKS</a>
          <a href="news.html">NEWS</a>
          <a href="about.html">ABOUT</a>
        </nav>
      </header>"""


def social(site):
    links = []
    if site["instagram"]:
        links.append('<a href="https://instagram.com/%s">Instagram</a>' % path(site["instagram"]))
    if site["email"]:
        links.append('<a href="mailto:%s">Email</a>' % esc(site["email"]))
    return '<div class="social">\n        %s\n      </div>' % "\n        ".join(links)


def page(content, title, description, main, viewer=False, body_class=""):
    return """<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <link rel="stylesheet" href="styles.css" />
%s
    <title>%s | Yasaman Nozari</title>
    <meta name="description" content="%s" />
  </head>

  <body%s>
    <div class="wrapper">
      %s

      %s
    </div>
    <footer class="site-footer">
      <a href="index.html" class="footer-logo">YASAMAN NOZARI</a>

      %s
    </footer>
    <script src="script.js"></script>
%s  </body>
</html>
""" % (
        '    <link rel="stylesheet" href="photo-viewer.css" />\n' if viewer else "",
        esc(title),
        esc(description),
        ' class="%s"' % body_class if body_class else "",
        HEADER,
        main,
        social(content["site"]),
        '    <script src="photo-viewer.js"></script>\n' if viewer else "",
    )


def home_page(content):
    home = content["home"]
    return """<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width,initial-scale=1.0" />
    <title>Yasaman Nozari</title>
    <meta name="description" content="%s" />

    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
    <link rel="stylesheet" href="styles.css" />

    <link
      href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@300;400;500&amp;family=Inter:wght@300;400&amp;display=swap"
      rel="stylesheet"
    />
  </head>

  <body class="index-hero">
    <div class="hero-bg">
      <img src="%s" alt="%s" />
    </div>

    %s

    <div class="caption"></div>

    <footer class="site-footer index-footer">
      <div></div>

      %s
    </footer>
    <script src="script.js"></script>
  </body>
</html>
""" % (
        esc(home["description"] or summary("")),
        path(home["image"]),
        esc(home["alt"] or "Yasaman Nozari"),
        HEADER,
        social(content["site"]),
    )


def works_page(content):
    sections = []
    for category in content["works"]["categories"]:
        cards = []
        for series in content["series"]:
            if not series["visible"] or series["category"] != category:
                continue
            year = "\n            <p>%s</p>" % esc(series["year"]) if series["year"] else ""
            cards.append(
                """          <a href="%s" class="card">
            <img loading="lazy" src="%s" class="size-ex" alt="%s" />
            <h2 class="text-style">%s</h2>%s
          </a>"""
                % (path(series["file"]), path(series["cover"]), esc(series["title"]), esc(series["title"]), year)
            )
        if cards:
            sections.append(
                """        <section class="gallery-section">
          <h2 class="gallery-title">%s</h2>
          <hr class="gallery-divider" />

          <div class="exhibitions">
%s
          </div>
        </section>"""
                % (esc(category), "\n".join(cards))
            )
    main = '<main class="cv-wrap-exhabition">\n%s\n      </main>' % "\n".join(sections)
    return page(content, "Works", content["works"]["description"] or summary(""), main)


def series_page(content, series):
    links = []
    if series["textPage"]:
        links.append('<div><a href="%s" class="read-more">Read More →</a></div>' % path(series["textPage"]["file"]))
    if series["pdf"]:
        links.append(
            '<div><a href="%s" class="pdf-link" target="_blank">Exhibition Text (PDF) ↘</a></div>' % path(series["pdf"])
        )
    heading = series["heading"] or series["title"]
    cards = []
    caption_class = ' class="text-style"' if series["softCaptions"] else ""
    for number, work in enumerate(series["works"], 1):
        alt = work["alt"] or work["caption"] or "%s, work %d" % (series["title"], number)
        cards.append(
            """          <a href="%s" class="card">
            <img loading="lazy" src="%s" alt="%s" />
            <h3%s>%s</h3>
          </a>"""
            % (path(work["image"]), path(work["thumb"]), esc(alt), caption_class, esc(work["caption"]))
        )
    main = """<main class="painting-gallery%s">
        <section class="artist-hero">
          <div class="gallery-info">
            <h1>%s</h1>
            %s
            %s
          </div>

          <div class="gallery-image">
            <img src="%s" alt="%s" />
          </div>
        </section>

        <section class="exhibitions">
%s
        </section>
      </main>""" % (
        " m-top" if series["topSpace"] else "",
        esc(heading),
        paragraphs(series["intro"]),
        '<div class="links-box">%s</div>' % "".join(links) if links else "",
        path(series["hero"]),
        esc(series["title"] + ", Yasaman Nozari"),
        "\n".join(cards),
    )
    description = series["description"] or summary(series["intro"], series["title"] + ", works by Yasaman Nozari.")
    return page(content, series["pageTitle"] or series["title"], description, main, viewer=True)


def text_page(content, text, intro=""):
    image = ""
    if text["image"]:
        image = """
          <div class="gallery-image">
            <img src="%s" alt="%s" />
          </div>""" % (path(text["image"]), esc(text["heading"] + ", Yasaman Nozari"))
    body = """
          <div class="gallery-info gallery-info-text">
            <div>
              <h1>%s</h1>
              %s
              %s
            </div>
          </div>""" % (esc(text["heading"]), intro, paragraphs(text["body"], "entry-text" if intro else ""))
    main = """<main class="painting-gallery">
        <section class="artist-hero flex-column m-top">%s
        </section>
      </main>""" % (
        '<div class="gallery-image">%s%s</div>' % (body, re.sub(r"</?div[^>]*>", "", image))
        if text["wideImage"]
        else image + body if text["imageFirst"] else body + image
    )
    description = text["description"] or summary(text["body"], text["heading"])
    return page(content, text["heading"] + ", text", description, main)


def news_page(content):
    entries = []
    visible = [item for item in content["news"] if item["visible"]]
    for number, item in enumerate(visible):
        image = ""
        if item["image"]:
            image = '<a href="%s"><img loading="lazy" src="%s" alt="%s" /></a>' % (
                path(item["image"]),
                path(item["thumb"]),
                esc(plain(item["title"])),
            )
        image = '      <div class="entry-image">%s</div>' % image
        body = ['      <div class="entry-body">']
        if item["tag"]:
            body.append('        <span class="entry-tag">%s</span>' % esc(item["tag"]))
        body.append('        <p class="entry-title">%s</p>' % rich(item["title"]))
        if item["venue"]:
            body.append('        <p class="entry-venue">%s</p>' % rich(item["venue"]))
        if item["text"]:
            body.append(paragraphs(item["text"], "entry-text"))
        if item["link"]:
            label = item["linkLabel"] or re.sub(r"^https?://(www\.)?|/.*$", "", item["link"])
            body.append('        <a class="entry-link" href="%s">%s ↗</a>' % (esc(item["link"]), esc(label)))
        if item["textPage"]:
            body.append('        <a href="%s" class="read-more">Read More →</a>' % path(item["textPage"]["file"]))
        body.append("      </div>")
        body = "\n".join(body)
        # The photo changes sides from one entry to the next.
        columns = [body, image] if number % 2 == 0 else [image, body]
        entries.append(
            """    <div class="entry">
      <div class="entry-date">%s <span class="year">%s</span></div>
%s
    </div>"""
            % (esc(item["date"]).replace("\n", "<br>"), esc(item["year"]), "\n".join(columns))
        )
    main = """<main class="cv-wrap">
  <div class="news-wrap">
    <p class="page-title">%s</p>
    <hr class="divider-top">

%s
  </div>
      </main>""" % (esc(content["newsPage"]["heading"]), "\n\n".join(entries))
    return page(
        content, "News", content["newsPage"]["description"] or summary(""), main, viewer=True, body_class="news-body"
    )


def news_text_page(content, item):
    intro = []
    if item["tag"]:
        intro.append('<span class="entry-tag">%s</span>' % esc(item["tag"]))
    intro.append('<p class="entry-title">%s</p>' % rich(item["title"]))
    if item["venue"]:
        intro.append('<p class="entry-venue">%s</p>' % rich(item["venue"]))
    return text_page(content, item["textPage"], "\n              ".join(intro))


def about_section(section):
    out = ['<p class="cv-section-title">%s</p>' % esc(section["title"])]
    for group in section["groups"]:
        if group["label"]:
            out.append('<p class="subsection-label">%s</p>' % esc(group["label"]))
        for entry in group["entries"]:
            if section["style"] == "education":
                out.append(
                    '<div class="edu-entry"><div class="degree">%s</div><div class="school">%s</div></div>'
                    % (rich(entry["title"]), rich(entry["detail"]))
                )
            else:
                venue = ' <span class="venue">— %s</span>' % rich(entry["detail"]) if entry["detail"] else ""
                out.append(
                    '<div class="cv-entry"><span class="year">%s</span><span class="detail">%s%s</span></div>'
                    % (esc(entry["year"]), rich(entry["title"]), venue)
                )
    return '<div class="cv-section">\n          %s\n        </div>\n        <hr class="cv-divider" />' % (
        "\n          ".join(out)
    )


def about_page(content):
    about, site = content["about"], content["site"]
    contact = []
    if site["email"]:
        contact.append(("Email", "mailto:" + site["email"], site["email"]))
    if site["instagram"]:
        contact.append(("Instagram", "https://instagram.com/" + quote(site["instagram"]), "@" + site["instagram"]))
    main = """<main class="cv-wrap">
        <section class="artist-hero cv-section">
          <div class="artist-text">
            <p class="cv-name">%s</p>
            %s
          </div>
          <div class="artist-image">
            <img src="%s" alt="Yasaman Nozari" />
          </div>
        </section>
        <hr class="cv-divider" />

        %s
        <section class="cv section">
          <div class="section-title text">Contact</div>
          %s
        </section>
      </main>""" % (
        esc(about["line"]),
        paragraphs(about["bio"], "cv-bio"),
        path(about["image"]),
        "\n        ".join(about_section(section) for section in about["sections"]),
        "\n          ".join(
            '<div class="row"><div class="year text subsection-label">%s : '
            '<span class="text"><a class="text" href="%s">%s</a></span></div></div>' % (label, esc(url), esc(text))
            for label, url, text in contact
        ),
    )
    return page(content, "About", about["description"] or summary(about["bio"]), main)


def sitemap(files):
    urls = [BASE_URL + ("" if name == "index.html" else quote(name)) for name in sorted(files, key=lambda n: (n != "index.html", n))]
    return '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n%s\n</urlset>\n' % (
        "\n".join("  <url><loc>%s</loc></url>" % esc(url) for url in urls)
    )


def render_site(content):
    """Returns every generated file as {name: text}."""
    files = {
        "index.html": home_page(content),
        "paintings.html": works_page(content),
        "news.html": news_page(content),
        "about.html": about_page(content),
    }
    for series in content["series"]:
        if series["visible"]:
            files[series["file"]] = series_page(content, series)
            if series["textPage"]:
                files[series["textPage"]["file"]] = text_page(content, series["textPage"])
    for item in content["news"]:
        if item["visible"] and item["textPage"]:
            files[item["textPage"]["file"]] = news_text_page(content, item)
    files["sitemap.xml"] = sitemap(files)
    return files
