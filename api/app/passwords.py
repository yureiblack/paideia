"""Passwords and session tokens (decision record 32).

Purpose
-------
The few rules that keep a password and a session safe, in one place, with no
database and no HTTP, so each can be tested on its own:

- A password is stored only as a scrypt hash with a salt of its own. scrypt
  is in Python's standard library, so no package is added for it. The
  settings are one of OWASP's recommended sets for scrypt (N=2^15, r=8, p=3),
  which take about 32 MiB and a tenth of a second per hash. The hash records
  its own settings, so a later change of them still checks the old hashes.
- A password has at least 6 characters, the project owner's choice, and at
  most 1024, so nobody can make the server hash a megabyte.
- A session's token is 32 random bytes. The browser keeps the token; the
  database keeps only its SHA-256, so a copy of the database signs nobody in.
"""

import base64
import binascii
import hashlib
import hmac
import secrets
from functools import cache

MIN_LENGTH = 6
MAX_LENGTH = 1024

# OWASP's scrypt settings with about 32 MiB of memory: cost N, block size r
# and parallelism p.
N = 2**15
R = 8
P = 3
KEY_BYTES = 32
SALT_BYTES = 16
# A stored hash may name a cost up to this, and no higher: it bounds the
# memory one check can take, whatever the database holds.
MAX_N = 2**20

SCHEME = "scrypt"


def password_problem(password: str) -> str | None:
    """Why a new password cannot be used, or None when it can."""
    if len(password) < MIN_LENGTH:
        return f"A password needs at least {MIN_LENGTH} characters."
    if len(password) > MAX_LENGTH:
        return f"A password may have at most {MAX_LENGTH} characters."
    return None


def hash_password(password: str) -> str:
    """The password as it is stored: scrypt$N$r$p$salt$key, in base64."""
    salt = secrets.token_bytes(SALT_BYTES)
    key = _derive(password, salt, N, R, P, KEY_BYTES)
    return "$".join((SCHEME, str(N), str(R), str(P), _encode(salt), _encode(key)))


def verify_password(password: str, stored: str) -> bool:
    """Whether the password is the one the stored hash was made from.

    Compared in constant time. A stored value this module did not write,
    or one asking for more than MAX_N, matches no password.
    """
    try:
        scheme, n, r, p, salt, key = stored.split("$")
        if scheme != SCHEME or not 1 < int(n) <= MAX_N:
            return False
        expected = _decode(key)
        actual = _derive(password, _decode(salt), int(n), int(r), int(p), len(expected))
    except (ValueError, binascii.Error):
        return False
    return hmac.compare_digest(actual, expected)


@cache
def unknown_account_hash() -> str:
    """A hash no password matches, checked when nobody has the email given,
    so a sign-in takes as long whether or not the account exists."""
    return hash_password(secrets.token_urlsafe(32))


def new_token() -> str:
    """A session's token, as the browser's cookie carries it."""
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """The token as the database keeps it."""
    return hashlib.sha256(token.encode()).hexdigest()


def _derive(password: str, salt: bytes, n: int, r: int, p: int, length: int) -> bytes:
    # scrypt needs about 128 * r * (n + p) bytes; the default ceiling, 32
    # MiB, is just short of what these settings use.
    maxmem = 128 * r * (n + p + 2) + 1024 * 1024
    return hashlib.scrypt(
        password.encode(), salt=salt, n=n, r=r, p=p, maxmem=maxmem, dklen=length
    )


def _encode(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _decode(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"), validate=True)
