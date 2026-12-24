"""Keeps the draft, the published content and its older versions, and writes the site's pages."""
import hashlib
import json
import os
import re
import tempfile
import threading
from datetime import datetime, timezone

from content import ContentError, asset_paths, clean
from render import render_site

HISTORY_LIMIT = 100


class Conflict(Exception):
    pass


class OutsideChanges(Exception):
    def __init__(self, files):
        super().__init__("changed outside the dashboard")
        self.files = files


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_atomic(path, data, mode=0o644):
    folder = os.path.dirname(path)
    handle, temporary = tempfile.mkstemp(dir=folder, prefix=".yasi-")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise


def to_json(value):
    return json.dumps(value, ensure_ascii=False, indent=1).encode("utf-8")


class Store:
    def __init__(self, site_dir, data_dir):
        self.site = os.path.realpath(site_dir)
        self.data = os.path.realpath(data_dir)
        self.history_dir = os.path.join(self.data, "history")
        self.lock = threading.RLock()
        os.makedirs(self.history_dir, mode=0o700, exist_ok=True)

    # files in the data folder

    def _path(self, name):
        return os.path.join(self.data, name)

    def _read(self, name, default=None):
        try:
            with open(self._path(name), encoding="utf-8") as source:
                return json.load(source)
        except FileNotFoundError:
            return default

    def _write(self, name, value):
        write_atomic(self._path(name), to_json(value), 0o600)

    # reading

    def published(self):
        return self._read("published.json")

    def manifest(self):
        return self._read("manifest.json", {})

    def draft(self):
        return self._read("draft.json")

    def meta(self):
        return self._read("meta.json", {"revision": 0, "publishedAt": None})

    def state(self):
        with self.lock:
            draft = self.draft()
            meta = self.meta()
            return {
                "content": draft or self.published(),
                "hasDraft": draft is not None,
                "revision": meta["revision"],
                "publishedAt": meta["publishedAt"],
            }

    def _occupied(self):
        """HTML files in the site folder that the dashboard did not write."""
        own = self.manifest()
        return [name for name in os.listdir(self.site) if name.lower().endswith(".html") and name not in own]

    # changing

    def _bump(self, **changes):
        meta = self.meta()
        meta["revision"] += 1
        meta.update(changes)
        self._write("meta.json", meta)
        return meta

    def _check(self, revision):
        if revision != self.meta()["revision"]:
            raise Conflict()

    def save_draft(self, raw, revision):
        with self.lock:
            self._check(revision)
            content = clean(raw, self._occupied())
            if content == self.published():
                self._drop_draft()
            else:
                self._write("draft.json", content)
            self._bump()
            return self.state()

    def _drop_draft(self):
        try:
            os.unlink(self._path("draft.json"))
        except FileNotFoundError:
            pass

    def discard_draft(self, revision):
        with self.lock:
            self._check(revision)
            self._drop_draft()
            self._bump()
            return self.state()

    def outside_changes(self):
        """Pages that someone edited or removed by hand since the dashboard last wrote them."""
        changed = []
        for name, known in self.manifest().items():
            try:
                with open(os.path.join(self.site, name), "rb") as source:
                    if digest(source.read()) != known:
                        changed.append(name)
            except FileNotFoundError:
                changed.append(name)
        return sorted(changed)

    def publish(self, revision, force=False):
        with self.lock:
            self._check(revision)
            content = self.draft() or self.published()
            missing = sorted(p for p in asset_paths(content) if not os.path.isfile(os.path.join(self.site, p)))
            if missing:
                raise ContentError("این فایل روی سرور پیدا نشد: %s" % missing[0])
            changed = self.outside_changes()
            if changed and not force:
                raise OutsideChanges(changed)
            stamp = datetime.now(timezone.utc)
            if changed:
                self._keep_overwritten(changed, stamp)

            files = {name: body.encode("utf-8") for name, body in render_site(content).items()}
            old = self.manifest()
            # Written first and covering old and new files, so an interrupted publish can simply be repeated.
            self._write("manifest.json", dict(old, **{name: digest(body) for name, body in files.items()}))
            for name, body in files.items():
                target = os.path.join(self.site, name)
                try:
                    with open(target, "rb") as current:
                        if current.read() == body:
                            continue
                except FileNotFoundError:
                    pass
                write_atomic(target, body)
            for name in set(old) - set(files):
                try:
                    os.unlink(os.path.join(self.site, name))
                except FileNotFoundError:
                    pass
            self._write("manifest.json", {name: digest(body) for name, body in files.items()})

            self._write("published.json", content)
            self._add_history(content, stamp)
            self._drop_draft()
            self._bump(publishedAt=stamp.isoformat(timespec="seconds"))
            return self.state()

    def _keep_overwritten(self, names, stamp):
        folder = os.path.join(self.data, "overwritten", stamp.strftime("%Y%m%dT%H%M%S%f"))
        os.makedirs(folder, mode=0o700)
        for name in names:
            try:
                with open(os.path.join(self.site, name), "rb") as source:
                    write_atomic(os.path.join(folder, name), source.read(), 0o600)
            except FileNotFoundError:
                pass

    # older versions

    def _add_history(self, content, stamp):
        name = stamp.strftime("%Y%m%dT%H%M%S%f") + ".json"
        write_atomic(os.path.join(self.history_dir, name), to_json(content), 0o600)
        names = sorted(n for n in os.listdir(self.history_dir) if n.endswith(".json"))
        # The first version is the site as it was before the dashboard; it is always kept.
        for old in names[1:-HISTORY_LIMIT]:
            os.unlink(os.path.join(self.history_dir, old))

    def history(self):
        out = []
        names = sorted(n for n in os.listdir(self.history_dir) if n.endswith(".json"))
        for position, name in enumerate(names):
            with open(os.path.join(self.history_dir, name), encoding="utf-8") as source:
                content = json.load(source)
            stamp = datetime.strptime(name[:-5], "%Y%m%dT%H%M%S%f").replace(tzinfo=timezone.utc)
            out.append(
                {
                    "id": name[:-5],
                    "at": stamp.isoformat(timespec="seconds"),
                    "series": len(content["series"]),
                    "works": sum(len(s["works"]) for s in content["series"]),
                    "news": len(content["news"]),
                    "original": position == 0,
                }
            )
        return out[::-1]

    def restore(self, version, revision):
        if not isinstance(version, str) or not re.match(r"\d{8}T\d{12}\Z", version):
            raise ContentError("این نسخه پیدا نشد.")
        with self.lock:
            try:
                with open(os.path.join(self.history_dir, version + ".json"), encoding="utf-8") as source:
                    content = json.load(source)
            except FileNotFoundError:
                raise ContentError("این نسخه پیدا نشد.")
            return self.save_draft(content, revision)

    # first run

    def seed(self, content, manifest):
        with self.lock:
            if self.published() is not None:
                return False
            self._write("manifest.json", manifest)
            # The pages in the manifest are ours, so their names count as free.
            content = clean(content, self._occupied())
            self._add_history(content, datetime.now(timezone.utc))
            self._write("meta.json", {"revision": 1, "publishedAt": None})
            self._write("published.json", content)
            return True
