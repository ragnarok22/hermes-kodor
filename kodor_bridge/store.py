"""Transactional profile-local grants and durable notifications."""

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID, uuid4


def device_id(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError("Invalid device UUID")
    return value


def digest(token):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise ValueError("Invalid credential")
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def secret():
    return secrets.token_urlsafe(32)


class Store:
    def __init__(self, home: Path, clock=time.time):
        self.clock = clock
        directory = Path(home) / "kodor"
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink() or directory.stat().st_mode & 0o077:
            raise ValueError("Kodor state directory must be private")
        self.path = directory / "state.sqlite3"
        fd = os.open(self.path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        os.close(fd)
        if self.path.stat().st_mode & 0o077:
            raise ValueError("Kodor database must be private")
        with self.tx() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS codes (
                  hash TEXT PRIMARY KEY, name TEXT NOT NULL, bound TEXT, expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS devices (
                  id TEXT PRIMARY KEY, name TEXT NOT NULL, session TEXT NOT NULL, seen REAL);
                CREATE TABLE IF NOT EXISTS grants (
                  hash TEXT PRIMARY KEY, device TEXT NOT NULL, active INTEGER NOT NULL,
                  expires REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS grants_device ON grants(device);
                CREATE TABLE IF NOT EXISTS attempts (at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS notifications (
                  id TEXT PRIMARY KEY, device TEXT NOT NULL, body TEXT NOT NULL, created REAL NOT NULL);
            """)

    @contextmanager
    def tx(self):
        db = sqlite3.connect(self.path, timeout=3, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def issue(self, name, bound=None):
        if not isinstance(name, str) or not name.strip() or len(name) > 80 or not name.isprintable():
            raise ValueError("Invalid display name")
        if bound is not None:
            device_id(bound)
        code = secret()
        with self.tx() as db:
            now = self.clock()
            db.execute("DELETE FROM codes WHERE expires <= ?", (now,))
            if db.execute("SELECT count(*) FROM codes").fetchone()[0] >= 100:
                raise ValueError("Too many outstanding codes")
            db.execute("INSERT INTO codes VALUES (?, ?, ?, ?)",
                       (digest(code), name.strip(), bound, now + 600))
        return code

    def pair(self, code, device):
        device_id(device)
        token = secret()
        now = self.clock()
        with self.tx() as db:
            db.execute("DELETE FROM attempts WHERE at <= ?", (now - 60,))
            if db.execute("SELECT count(*) FROM attempts").fetchone()[0] >= 30:
                return None
            db.execute("INSERT INTO attempts VALUES (?)", (now,))
            try:
                hashed = digest(code)
            except ValueError:
                return None
            row = db.execute("SELECT * FROM codes WHERE hash=?", (hashed,)).fetchone()
            if (row is None or not hmac.compare_digest(row["hash"], hashed)
                    or row["expires"] <= now or row["bound"] not in (None, device)):
                return None
            existing = db.execute("SELECT 1 FROM devices WHERE id=?", (device,)).fetchone()
            if existing and row["bound"] != device:
                return None
            db.execute("DELETE FROM codes WHERE hash=?", (hashed,))
            db.execute("INSERT OR IGNORE INTO devices VALUES (?, ?, ?, NULL)",
                       (device, row["name"], "kodor-" + uuid4().hex))
            # Keep the old grant until a real complete reply verifies the candidate.
            db.execute("DELETE FROM grants WHERE device=? AND active=0", (device,))
            db.execute("INSERT INTO grants VALUES (?, ?, 0, ?)",
                       (digest(token), device, now + 600))
        return token

    def authenticate(self, token, *, active_only=False):
        try:
            hashed = digest(token)
        except ValueError:
            return None
        with self.tx() as db:
            row = db.execute("""
                SELECT g.*, d.session FROM grants g JOIN devices d ON d.id=g.device
                WHERE g.hash=? AND (g.active=1 OR g.expires>?)
                """, (hashed, self.clock())).fetchone()
            if row and hmac.compare_digest(row["hash"], hashed) and (
                row["active"] or not active_only
            ):
                return dict(row)
            return None

    def complete(self, token):
        hashed = digest(token)
        with self.tx() as db:
            now = self.clock()
            row = db.execute("SELECT * FROM grants WHERE hash=? AND (active=1 OR expires>?)",
                             (hashed, now)).fetchone()
            if row is None:
                return False
            if not row["active"]:
                db.execute("DELETE FROM grants WHERE device=? AND hash<>?", (row["device"], hashed))
                db.execute("UPDATE grants SET active=1 WHERE hash=?", (hashed,))
            db.execute("UPDATE devices SET seen=? WHERE id=?", (now, row["device"]))
            return True

    def revoke(self, device, *, token=None):
        device_id(device)
        with self.tx() as db:
            if token is not None and not db.execute(
                "SELECT 1 FROM grants WHERE hash=? AND device=? AND active=1",
                (digest(token), device),
            ).fetchone():
                return False
            db.execute("DELETE FROM grants WHERE device=?", (device,))
            db.execute("DELETE FROM codes WHERE bound=?", (device,))
            db.execute("DELETE FROM notifications WHERE device=?", (device,))
            # New pairing starts a fresh Hermes conversation.
            db.execute("UPDATE devices SET session=?, seen=NULL WHERE id=?",
                       ("kodor-" + uuid4().hex, device))
            return True

    def list_devices(self):
        with self.tx() as db:
            return [dict(row) for row in db.execute("""
                SELECT d.id, d.name, d.seen,
                  EXISTS(SELECT 1 FROM grants g WHERE g.device=d.id AND g.active=1) AS active
                FROM devices d ORDER BY d.name, d.id
                """)]

    def device_name(self, device):
        return next((d["name"] for d in self.list_devices()
                     if d["id"] == device and d["active"]), None)

    def notify(self, device, body):
        device_id(device)
        if not isinstance(body, str) or not body.strip() or len(body) > 4000:
            raise ValueError("Invalid notification")
        with self.tx() as db:
            now = self.clock()
            if not db.execute("SELECT 1 FROM grants WHERE device=? AND active=1",
                              (device,)).fetchone():
                raise LookupError("Device unavailable")
            db.execute("DELETE FROM notifications WHERE created<=?", (now - 86400,))
            if db.execute("SELECT count(*) FROM notifications WHERE device=?",
                          (device,)).fetchone()[0] >= 100:
                raise ValueError("Queue full")
            delivery = str(uuid4())
            db.execute("INSERT INTO notifications VALUES (?, ?, ?, ?)",
                       (delivery, device, body, now))
            return delivery

    def notifications(self, token, ack=None):
        hashed = digest(token)
        with self.tx() as db:
            grant = db.execute("SELECT device FROM grants WHERE hash=? AND active=1",
                               (hashed,)).fetchone()
            if grant is None:
                raise LookupError("Unauthorized")
            device = grant["device"]
            now = self.clock()
            db.execute("DELETE FROM notifications WHERE created<=?", (now - 86400,))
            if ack is not None:
                db.execute("DELETE FROM notifications WHERE device=? AND id=?", (device, ack))
            db.execute("UPDATE devices SET seen=? WHERE id=?", (now, device))
            return [dict(row) | {"type": "notification", "title": "Hermes", "speak": False}
                    for row in db.execute(
                        "SELECT id, body FROM notifications WHERE device=? ORDER BY created LIMIT 20",
                        (device,))]
