#!/usr/bin/env python3
"""Dashboard of yasamannozari.com.

Listens on this machine only; the web server passes /admin/ on to it.

  server.py serve
  server.py seed CONTENT.json MANIFEST.json   first installation
  server.py new-password                      sets and prints a new password

YASI_SITE is the site's folder, YASI_DATA the folder for drafts, versions and the password.
"""
import json
import os
import sys
import traceback
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlsplit

import images
from auth import MIN_LENGTH, SESSION_DAYS, Auth, new_password
from content import ContentError
from render import render_site
from store import Conflict, OutsideChanges, Store

VERSION = "1.0.0"
PREFIX = "/admin"
STATIC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".woff2": "font/woff2",
    ".svg": "image/svg+xml",
}
MAX_JSON = 5 * 1024 * 1024
MAX_UPLOAD = 40 * 1024 * 1024
COOKIE = "yasi_admin"

APP_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; connect-src 'self'; "
    "img-src 'self' blob:; frame-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)
PREVIEW_POLICY = "frame-ancestors 'self'; form-action 'none'; base-uri 'none'"


class Refused(Exception):
    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status = status
        self.body = dict(extra, error=message)


class Handler(BaseHTTPRequestHandler):
    server_version = "yasi-admin"
    sys_version = ""
    timeout = 60

    def log_message(self, form, *args):
        # File names are in the query, so only the path is logged.
        path = getattr(self, "path", "-").split("?")[0]
        sys.stderr.write("%s %s %s\n" % (self.command, path[:200], args[1] if len(args) > 1 else ""))

    # answering

    def answer(self, status, body=b"", content_type="text/plain; charset=utf-8", headers=()):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.send_header("Referrer-Policy", "same-origin")
        sent = {name.lower() for name, _ in headers}
        if "cache-control" not in sent:
            self.send_header("Cache-Control", "no-store")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def answer_json(self, value, status=200, headers=()):
        self.answer(status, json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", headers)

    # reading the request

    def token(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
        except CookieError:
            return ""
        return cookie.value if cookie else ""

    def address(self):
        return self.headers.get("CF-Connecting-IP") or self.headers.get("X-Real-IP") or self.client_address[0]

    def require_sign_in(self):
        if not self.server.auth.signed_in(self.token()):
            raise Refused(401, "دوباره وارد شوید.")

    def body(self, limit):
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise Refused(411, "درخواست ناقص است.")
        if length < 0 or length > limit:
            raise Refused(413, "حجم فایل بیشتر از %d مگابایت است." % (limit // (1024 * 1024)))
        data = self.rfile.read(length)
        if len(data) != length:
            raise Refused(400, "فایل کامل نرسید. دوباره امتحان کنید.")
        return data

    def json_body(self):
        try:
            value = json.loads(self.body(MAX_JSON).decode("utf-8"))
        except (ValueError, RecursionError):
            raise Refused(400, "درخواست درست نیست.")
        if not isinstance(value, dict):
            raise Refused(400, "درخواست درست نیست.")
        return value

    # routing

    def do_GET(self):
        self.guard(self.get)

    do_HEAD = do_GET

    def do_POST(self):
        self.guard(self.post)

    def guard(self, action):
        try:
            parts = urlsplit(self.path)
            action(unquote(parts.path), parse_qs(parts.query))
        except Refused as refusal:
            self.answer_json(refusal.body, refusal.status)
        except ContentError as problem:
            self.answer_json({"error": str(problem)}, 422)
        except Conflict:
            self.answer_json(
                {"error": "این اطلاعات در پنجره یا دستگاه دیگری تغییر کرده است. صفحه را تازه کنید.", "code": "conflict"}, 409
            )
        except OutsideChanges as outside:
            self.answer_json(
                {"error": "بعضی صفحه‌ها بیرون از داشبورد تغییر کرده‌اند.", "code": "outside", "files": outside.files}, 409
            )
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except Exception:
            traceback.print_exc()
            self.answer_json({"error": "خطایی در سرور پیش آمد. چیزی روی سایت خراب نشده؛ دوباره امتحان کنید."}, 500)

    def get(self, path, query):
        store = self.server.store
        if path == PREFIX:
            return self.answer(301, headers=[("Location", PREFIX + "/")])
        if path == PREFIX + "/":
            return self.static("index.html", [("Content-Security-Policy", APP_POLICY), ("X-Frame-Options", "DENY")])
        if path.startswith(PREFIX + "/static/"):
            return self.static(path[len(PREFIX + "/static/"):])
        if path == PREFIX + "/api/health":
            return self.answer_json({"ok": True, "app": "yasi-admin", "version": VERSION})
        if path.startswith(PREFIX + "/preview/"):
            self.require_sign_in()
            return self.preview(path[len(PREFIX + "/preview/"):])
        if path == PREFIX + "/api/state":
            self.require_sign_in()
            return self.answer_json(store.state())
        if path == PREFIX + "/api/history":
            self.require_sign_in()
            return self.answer_json({"versions": store.history()})
        raise Refused(404, "پیدا نشد.")

    def post(self, path, query):
        # Other sites cannot send this header, so they cannot act with the person's session.
        if self.headers.get("X-Yasi-Admin") != "1" or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
            raise Refused(403, "درخواست پذیرفته نشد.")
        store, auth = self.server.store, self.server.auth
        api = path[len(PREFIX + "/api/"):] if path.startswith(PREFIX + "/api/") else ""

        if api == "login":
            return self.login()
        self.require_sign_in()

        if api == "logout":
            auth.sign_out(self.token())
            return self.answer_json({"ok": True}, headers=[self.cookie("", 0)])
        if api == "upload":
            return self.upload(query)
        if api not in ("draft", "discard", "publish", "restore", "password"):
            raise Refused(404, "پیدا نشد.")

        data = self.json_body()
        if api == "password":
            return self.change_password(data)
        revision = data.get("revision")
        if api == "draft":
            return self.answer_json(store.save_draft(data.get("content"), revision))
        if api == "discard":
            return self.answer_json(store.discard_draft(revision))
        if api == "publish":
            return self.answer_json(store.publish(revision, data.get("force") is True))
        return self.answer_json(store.restore(data.get("id"), revision))

    # actions

    def cookie(self, value, age):
        secure = "" if self.server.insecure else "; Secure"
        return ("Set-Cookie", "%s=%s; Path=%s; Max-Age=%d; HttpOnly; SameSite=Strict%s" % (COOKIE, value, PREFIX, age, secure))

    def try_password(self, password):
        auth, address = self.server.auth, self.address()
        if auth.blocked(address):
            raise Refused(429, "رمز چند بار اشتباه وارد شد. ۱۵ دقیقه دیگر امتحان کنید.")
        if not isinstance(password, str) or len(password) > 500 or not auth.check_password(password):
            auth.failed(address)
            return False
        return True

    def login(self):
        if not self.try_password(self.json_body().get("password")):
            raise Refused(403, "رمز درست نیست.")
        self.answer_json({"ok": True}, headers=[self.cookie(self.server.auth.sign_in(), SESSION_DAYS * 86400)])

    def change_password(self, data):
        new = data.get("new")
        if not isinstance(new, str) or not MIN_LENGTH <= len(new) <= 500:
            raise Refused(422, "رمز تازه باید دست‌کم %d نویسه باشد." % MIN_LENGTH)
        if not self.try_password(data.get("current")):
            raise Refused(403, "رمز فعلی درست نیست.")
        self.server.auth.set_password(new)
        self.answer_json({"ok": True}, headers=[self.cookie(self.server.auth.sign_in(), SESSION_DAYS * 86400)])

    def upload(self, query):
        kind = query.get("kind", [""])[0]
        name = query.get("name", ["file"])[0]
        if kind != "pdf" and kind not in images.SIZES:
            raise Refused(400, "درخواست درست نیست.")
        data = self.body(MAX_UPLOAD)
        site = self.server.store.site
        if kind == "pdf":
            return self.answer_json(images.save_pdf(site, name, data))
        self.answer_json(images.save_photo(site, name, data, kind))

    def static(self, name, headers=()):
        extension = os.path.splitext(name)[1]
        full = os.path.join(STATIC, name)
        if "/" in name or "\\" in name or name.startswith(".") or extension not in STATIC_TYPES or not os.path.isfile(full):
            raise Refused(404, "پیدا نشد.")
        with open(full, "rb") as source:
            body = source.read()
        headers = list(headers)
        if extension == ".woff2":
            headers.append(("Cache-Control", "public, max-age=2592000"))
        self.answer(200, body, STATIC_TYPES[extension], headers)

    def preview(self, name):
        if name and not name.endswith(".html"):
            # Styles and photos of the preview come from the site itself.
            return self.answer(302, headers=[("Location", "/" + quote(name.lstrip("/")))])
        store = self.server.store
        page = render_site(store.draft() or store.published()).get(name or "index.html")
        if page is None:
            message = '<!doctype html><html lang="fa" dir="rtl"><meta charset="utf-8"><p>این صفحه پنهان است و روی سایت دیده نمی‌شود.</p></html>'
            return self.answer(404, message.encode("utf-8"), STATIC_TYPES[".html"], [("Content-Security-Policy", PREVIEW_POLICY)])
        self.answer(200, page.encode("utf-8"), STATIC_TYPES[".html"], [("Content-Security-Policy", PREVIEW_POLICY)])


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, store, auth, insecure=False):
        super().__init__(("127.0.0.1", port), Handler)
        self.store, self.auth, self.insecure = store, auth, insecure


def main(arguments):
    os.umask(0o022)
    store = Store(os.environ["YASI_SITE"], os.environ["YASI_DATA"])
    auth = Auth(store.data)
    command = arguments[0] if arguments else ""
    if command == "serve":
        port = int(os.environ.get("YASI_PORT", "8791"))
        # YASI_INSECURE is for trying the dashboard on a computer without https.
        Server(port, store, auth, os.environ.get("YASI_INSECURE") == "1").serve_forever()
    elif command == "seed" and len(arguments) == 3:
        with open(arguments[1], encoding="utf-8") as content, open(arguments[2], encoding="utf-8") as manifest:
            print("seeded" if store.seed(json.load(content), json.load(manifest)) else "kept")
    elif command == "has-password":
        return 0 if auth.has_password() else 1
    elif command == "new-password":
        password = new_password()
        auth.set_password(password)
        print(password)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
