# The service's own state, in SQLite: sessions and spent token ids. Nothing
# from the camera is ever stored.
import hashlib
import secrets
import sqlite3
import threading
import time


class Store:
    def __init__(self, path, clock=time.time):
        self.clock = clock
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.execute("pragma journal_mode=wal")
        self.db.execute("create table if not exists sessions (hash text primary key, sid text not null, user text not null, expires_at real not null)")
        self.db.execute("create table if not exists spent (jti text primary key, expires_at real not null)")

    @staticmethod
    def digest(token):
        # Only a hash of the cookie is kept, so a copy of the database signs nobody in.
        return hashlib.sha256(token.encode()).hexdigest()

    def spend(self, jti, expires_at):
        with self.lock:
            self.db.execute("delete from spent where expires_at < ?", (self.clock(),))
            try:
                self.db.execute("insert into spent values (?, ?)", (jti, expires_at))
                return True
            except sqlite3.IntegrityError:
                return False

    def open(self, sid, user, expires_at):
        """A new session; returns the cookie value."""
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.db.execute("delete from sessions where expires_at < ?", (self.clock(),))
            self.db.execute("insert into sessions values (?, ?, ?, ?)", (self.digest(token), sid, user, expires_at))
        return token

    def find(self, token):
        """(auth sid, user) of an unexpired session, else None."""
        if not token or len(token) > 100:
            return None
        with self.lock:
            row = self.db.execute("select sid, user, expires_at from sessions where hash = ?", (self.digest(token),)).fetchone()
        if not row or row[2] < self.clock():
            return None
        return row[0], row[1]

    def close(self, token):
        with self.lock:
            self.db.execute("delete from sessions where hash = ?", (self.digest(token or ""),))
