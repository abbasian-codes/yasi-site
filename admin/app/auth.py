"""The dashboard's password, sign-in sessions and the limit on wrong passwords."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time

from store import to_json, write_atomic

SESSION_DAYS = 30
WINDOW = 15 * 60
MAX_FAILURES = 8
MAX_FAILURES_ALL = 80
MIN_LENGTH = 10
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def scrypt(password, salt):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=32)


def token_id(token):
    return hashlib.sha256(token.encode("ascii", "replace")).hexdigest()


def new_password():
    return "-".join("".join(secrets.choice(ALPHABET) for _ in range(5)) for _ in range(4))


class Auth:
    def __init__(self, data_dir):
        self.password_file = os.path.join(data_dir, "password.json")
        self.session_file = os.path.join(data_dir, "sessions.json")
        self.lock = threading.RLock()
        self.hashing = threading.Semaphore(2)
        self.failures = []

    def _load(self, name, default):
        try:
            with open(name, encoding="utf-8") as source:
                return json.load(source)
        except FileNotFoundError:
            return default

    def has_password(self):
        return os.path.exists(self.password_file)

    def set_password(self, password):
        salt = secrets.token_bytes(16)
        stored = {"salt": base64.b64encode(salt).decode(), "hash": base64.b64encode(scrypt(password, salt)).decode()}
        with self.lock:
            write_atomic(self.password_file, to_json(stored), 0o600)
            write_atomic(self.session_file, to_json({}), 0o600)

    def check_password(self, password):
        stored = self._load(self.password_file, None)
        if stored is None:
            return False
        with self.hashing:
            given = scrypt(password, base64.b64decode(stored["salt"]))
        return hmac.compare_digest(given, base64.b64decode(stored["hash"]))

    def blocked(self, address):
        limit = time.time() - WINDOW
        with self.lock:
            self.failures = [f for f in self.failures if f[0] > limit]
            mine = sum(1 for f in self.failures if f[1] == address)
            return mine >= MAX_FAILURES or len(self.failures) >= MAX_FAILURES_ALL

    def failed(self, address):
        with self.lock:
            self.failures.append((time.time(), address))

    def sign_in(self):
        token = secrets.token_urlsafe(32)
        with self.lock:
            sessions = self._current()
            sessions[token_id(token)] = time.time() + SESSION_DAYS * 86400
            write_atomic(self.session_file, to_json(sessions), 0o600)
        return token

    def _current(self):
        now = time.time()
        return {key: end for key, end in self._load(self.session_file, {}).items() if end > now}

    def signed_in(self, token):
        return bool(token) and token_id(token) in self._current()

    def sign_out(self, token):
        with self.lock:
            sessions = self._current()
            sessions.pop(token_id(token), None)
            write_atomic(self.session_file, to_json(sessions), 0o600)
