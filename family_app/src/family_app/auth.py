"""Password hashing, users and the first-run setup token.

Hashing uses stdlib scrypt, so there is no native dependency to build per
architecture. Stored format: scrypt$<n>$<r>$<p>$<salt b64>$<hash b64>.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import sqlite3
from dataclasses import dataclass

MAX_USERS = 2
MIN_PASSWORD_LENGTH = 10

_N, _R, _P, _DKLEN = 2**14, 8, 1, 32


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=_DKLEN)
    b64 = base64.b64encode
    return f"scrypt${_N}${_R}${_P}${b64(salt).decode()}${b64(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, digest_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest_b64)
        actual = hashlib.scrypt(
            password.encode(),
            salt=base64.b64decode(salt_b64),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
    except ValueError, TypeError:
        return False
    return hmac.compare_digest(actual, expected)


# A valid hash of a random password, used so failed logins for unknown users take
# as long as failed logins for known ones.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


@dataclass(frozen=True)
class User:
    id: int
    username: str


def user_count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def get_user(conn: sqlite3.Connection, user_id: int) -> User | None:
    row = conn.execute("SELECT id, username FROM users WHERE id = ?", (user_id,)).fetchone()
    return User(row["id"], row["username"]) if row else None


def authenticate(conn: sqlite3.Connection, username: str, password: str) -> User | None:
    row = conn.execute(
        "SELECT id, username, password_hash FROM users WHERE username = ?", (username.strip(),)
    ).fetchone()
    if row is None:
        verify_password(password, _DUMMY_HASH)
        return None
    if not verify_password(password, row["password_hash"]):
        return None
    return User(row["id"], row["username"])


class SetupError(ValueError):
    pass


def validate_new_user(username: str, password: str) -> str:
    username = username.strip()
    if not 1 <= len(username) <= 32 or not username.replace("_", "").replace("-", "").isalnum():
        raise SetupError("Usernames are 1-32 letters, digits, '-' or '_'.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise SetupError(f"Passwords need at least {MIN_PASSWORD_LENGTH} characters.")
    return username


def create_initial_users(conn: sqlite3.Connection, users: list[tuple[str, str]]) -> None:
    """Create exactly MAX_USERS accounts. Only allowed while there are no users."""
    if len(users) != MAX_USERS:
        raise SetupError(f"Set up exactly {MAX_USERS} accounts.")
    cleaned = [(validate_new_user(u, p), p) for u, p in users]
    if cleaned[0][0].lower() == cleaned[1][0].lower():
        raise SetupError("The two usernames must be different.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if user_count(conn) != 0:
            raise SetupError("Setup has already been completed.")
        conn.executemany(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            [(u, hash_password(p)) for u, p in cleaned],
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


class SetupToken:
    """One-time token, printed to the app log, that unlocks /setup.

    It only exists in memory while the app has no users, so it changes on every
    restart until setup is done and is useless afterwards.
    """

    def __init__(self) -> None:
        self._token: str | None = None

    def issue(self) -> str:
        self._token = secrets.token_urlsafe(18)
        return self._token

    def check(self, candidate: str) -> bool:
        return self._token is not None and hmac.compare_digest(
            candidate.strip().encode(), self._token.encode()
        )

    def revoke(self) -> None:
        self._token = None

    @property
    def active(self) -> bool:
        return self._token is not None
