"""python3 -m unittest discover admin/tests"""
import copy
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

ADMIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ADMIN, "app"), ADMIN]

from PIL import Image  # noqa: E402

import images  # noqa: E402
import webserver  # noqa: E402
from content import ContentError, asset_paths, clean  # noqa: E402
from render import render_site, rich  # noqa: E402
from store import Conflict, OutsideChanges, Store  # noqa: E402

with open(os.path.join(ADMIN, "seed-content.json"), encoding="utf-8") as source:
    SEED = json.load(source)


class ContentTest(unittest.TestCase):
    def test_seed_is_complete(self):
        content = clean(copy.deepcopy(SEED))
        self.assertEqual([s["file"] for s in content["series"]], [s["file"] for s in SEED["series"]])
        with open(os.path.join(ADMIN, "seed-manifest.json"), encoding="utf-8") as source:
            self.assertEqual(set(render_site(content)), set(json.load(source)))

    def test_markup_is_escaped(self):
        self.assertEqual(rich("a *b* <i> \\*c\\*"), "a <em>b</em> &lt;i&gt; *c*")
        self.assertNotIn("<a", rich("[x](javascript:alert(1))"))
        self.assertIn('href="https://a.b/?c=1&amp;d=2"', rich("[x](https://a.b/?c=1&d=2)"))

    def test_bad_values_are_refused(self):
        for change in (
            lambda c: c["home"].update(image="image-tools/../../etc/passwd.jpg"),
            lambda c: c["home"].update(image="/etc/x.jpg"),
            lambda c: c["series"][0].update(pdf="uploads/a.html"),
            lambda c: c["news"][0].update(link="javascript://alert"),
            lambda c: c["site"].update(email='a"b@c.de'),
            lambda c: c["series"][0].update(title=" "),
        ):
            content = copy.deepcopy(SEED)
            change(content)
            with self.assertRaises(ContentError):
                clean(content)

    def test_new_pages_get_free_names(self):
        content = copy.deepcopy(SEED)
        for file in ("", "../x.html", "index.html", "hum.html"):
            content["series"].insert(0, dict(content["series"][-1], file=file, title="The Hüm"))
        names = [s["file"] for s in clean(content, ["the-hum.html"])["series"]]
        self.assertEqual(len(set(names)), len(names))
        self.assertNotIn("the-hum.html", names)
        self.assertNotIn("index.html", names)


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.site = os.path.join(self.root, "site")
        for path in asset_paths(clean(copy.deepcopy(SEED))):
            os.makedirs(os.path.dirname(os.path.join(self.site, path)), exist_ok=True)
            open(os.path.join(self.site, path), "w").close()
        self.store = Store(self.site, os.path.join(self.root, "data"))
        self.store.seed(copy.deepcopy(SEED), {})

    def test_publish_hide_and_restore(self):
        self.store.publish(1)
        hum = os.path.join(self.site, "hum.html")
        self.assertTrue(os.path.isfile(hum))
        content = self.store.state()["content"]
        content["series"][5]["visible"] = False
        self.assertEqual(self.store.save_draft(content, 2)["hasDraft"], True)
        self.assertTrue(os.path.isfile(hum), "a draft must not change the site")
        self.store.publish(3)
        self.assertFalse(os.path.exists(hum))
        self.store.restore(self.store.history()[-1]["id"], 4)
        self.store.publish(5)
        self.assertTrue(os.path.isfile(hum))

    def test_old_revision_and_outside_edits_stop_publishing(self):
        self.store.publish(1)
        with self.assertRaises(Conflict):
            self.store.publish(1)
        with open(os.path.join(self.site, "about.html"), "a") as page:
            page.write("x")
        with self.assertRaises(OutsideChanges):
            self.store.publish(2)
        self.store.publish(2, force=True)
        self.assertEqual(self.store.outside_changes(), [])
        self.assertTrue(os.listdir(os.path.join(self.root, "data", "overwritten")))

    def test_missing_photo_stops_publishing(self):
        os.unlink(os.path.join(self.site, SEED["home"]["image"]))
        with self.assertRaises(ContentError):
            self.store.publish(1)
        self.assertFalse(os.path.exists(os.path.join(self.site, "index.html")))


class ImageTest(unittest.TestCase):
    def test_photo_is_turned_and_made_smaller(self):
        site = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, site)
        photo = Image.new("RGB", (3000, 2000), "red")
        exif = photo.getexif()
        exif[0x0112] = 6
        data = io.BytesIO()
        photo.save(data, "JPEG", exif=exif)
        saved = images.save_photo(site, "../نقاشی.jpg", data.getvalue(), "work")
        with Image.open(os.path.join(site, saved["image"])) as large:
            self.assertEqual(large.size, (1200, 1800))
            self.assertFalse(large.getexif())
        self.assertTrue(re.match(r"uploads/\d{4}-\d\d/photo-\w+-1200\.webp$", saved["image"]))


class WebServerTest(unittest.TestCase):
    def test_only_the_sites_blocks_are_found(self):
        nginx = "# server { server_name yasamannozari.com; }\nserver { server_name a.b; }\nserver {\n server_name x.y www.yasamannozari.com;\n location / { }\n}\nserver { root /srv/site; }"
        found = webserver.nginx_blocks(nginx, "/srv/site", "yasamannozari.com")
        self.assertEqual([nginx[:p].count("\n") for p in found], [2, 6])
        self.assertEqual(webserver.nginx_blocks("upstream s { server 1.2.3.4; }", "/srv", "yasamannozari.com"), [])
        caddy = "{\n email a@b.c\n}\nother.com {\n}\nyasamannozari.com, www.yasamannozari.com {\n file_server\n}\n"
        self.assertEqual(len(webserver.caddy_blocks(caddy, "/srv/site", "yasamannozari.com")), 1)


if __name__ == "__main__":
    unittest.main()
