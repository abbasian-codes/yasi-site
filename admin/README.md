# Dashboard of yasamannozari.com

A small Python program at `https://yasamannozari.com/admin/` for editing the site: series and
artworks, news, the About page, the home photo, contact details. Edits are kept as a draft;
"publish" writes plain HTML pages into the site's folder, so visitors still get a static site.

**After installation the server's copy is the truth.** Edit content in the dashboard, not in
`site/` here. `styles.css`, `script.js` and `photo-viewer.*` are not touched by the dashboard. If a
page is changed by hand on the server, the dashboard warns before replacing it and keeps a copy.

| Path | What it is |
| --- | --- |
| `app/server.py` | web program, only reachable through the web server |
| `app/content.py` | checks everything the browser sends |
| `app/render.py` | the HTML of every page |
| `app/store.py` | draft, publishing, older versions |
| `app/images.py` | makes the 1200px copy and the thumbnail of uploads |
| `static/` | the dashboard's own page (Persian, no build step) |
| `seed-content.json`, `seed-manifest.json` | the site's content on 2026-12-24 and its pages' checksums, used once |
| `install.sh`, `webserver.py` | installation; adds one `include` line to nginx, Apache or Caddy |

On the server: program in `/opt/yasi-admin`, content and versions in `/var/lib/yasi-admin`, settings in
`/etc/yasi-admin.env`, service `yasi-admin`, uploads in the site's `uploads/` folder.

- Tests: `python3 -m unittest admin/tests/test_admin.py` (needs Pillow)
- Package: `python3 admin/build.py yasi-admin.zip`
- Install or update: unpack on the server and run `bash install.sh` as root
- Forgotten password: `bash install.sh --new-password`

Fonts: Vazirmatn and Martian Mono, both under the SIL Open Font License 1.1.
