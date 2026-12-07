"""Keyed hashing of addresses, so nothing stored can be read back as a real address."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from pathlib import Path

DEFAULT_KEY_PATH = Path(".idsc_key")  # git-ignored


def load_key(path: Path = DEFAULT_KEY_PATH) -> bytes:
    """Return the local hashing key, creating a random one on first use."""
    if path.exists():
        return bytes.fromhex(path.read_text().strip())
    key = secrets.token_bytes(32)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # never readable by others
        with os.fdopen(fd, "w") as f:
            f.write(key.hex())
    except OSError:
        pass  # read-only host: the key lives for this process only, which is still private
    return key


def hash_address(address: str, key: bytes) -> str:
    """Return h: plus 12 hex characters of an HMAC-SHA256 of the address."""
    return "h:" + hmac.new(key, address.encode(), hashlib.sha256).hexdigest()[:12]
