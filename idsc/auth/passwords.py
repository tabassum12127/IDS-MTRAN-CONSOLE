"""Password hashing with scrypt from the standard library. No default passwords exist.

A stored hash looks like scrypt$16384$8$1$<salt>$<hash>, with base64 salt and hash.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

N, R, P, LENGTH = 2**14, 8, 1, 32
MIN_LENGTH = 12


def hash_password(password: str, *, n: int = N) -> str:
    """Return a scrypt string for a new password."""
    if len(password) < MIN_LENGTH:
        raise ValueError(f"Use at least {MIN_LENGTH} characters.")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=n, r=R, p=P, dklen=LENGTH)
    b64 = base64.b64encode
    return f"scrypt${n}${R}${P}${b64(salt).decode()}${b64(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    """Return True if the password matches; compares in constant time; never raises."""
    try:
        kind, n, r, p, salt, digest = stored.split("$")
        if kind != "scrypt":
            return False
        expected = base64.b64decode(digest)
        got = hashlib.scrypt(
            password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
            dklen=len(expected), maxmem=64 * 2**20,
        )  # fmt: skip
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, expected)


# Verifying an unknown username still costs one scrypt run, so timing does not reveal
# which usernames exist.
_DUMMY = None


def dummy_hash() -> str:
    """Return a fixed hash of a random password, made once per process."""
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_password(secrets.token_urlsafe(16))
    return _DUMMY
