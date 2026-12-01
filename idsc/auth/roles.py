"""Roles, the signed-in session and require_role(), the first line of every page.

The session lives only in the server-side session state of one browser tab. Nothing about
it goes into a URL, a cookie or a log. A refresh therefore signs the user out.
"""

from __future__ import annotations

import re
import time
from collections.abc import MutableMapping
from dataclasses import dataclass
from typing import Any

ADMIN, REDTEAM, VIEWER = "admin", "redteam", "viewer"
ROLES = (ADMIN, REDTEAM, VIEWER)
IDLE_TIMEOUT_S = 2 * 3600
CODENAME = re.compile(r"^[A-Za-z0-9_-]{3,16}$")
KEY = "_idsc_auth"


@dataclass(frozen=True)
class Actor:
    """Who is acting: a role, a display name and the browser session's private token."""

    role: str
    name: str
    token: str


def valid_codename(name: str) -> bool:
    """Return True for 3 to 16 letters, digits, underscores or hyphens."""
    return bool(CODENAME.fullmatch(name or ""))


def _state(state: MutableMapping[str, Any] | None) -> MutableMapping[str, Any]:
    if state is not None:
        return state
    import streamlit as st  # only when called from a page

    return st.session_state


def sign_in(
    role: str, name: str, token: str, state: MutableMapping[str, Any] | None = None
) -> Actor:
    """Record a successful sign-in for this browser session."""
    if role not in ROLES:
        raise ValueError(f"Unknown role {role!r}")
    actor = Actor(role, name, token)
    _state(state)[KEY] = {"actor": actor, "seen": time.monotonic()}
    return actor


def sign_out(state: MutableMapping[str, Any] | None = None) -> None:
    """Forget the signed-in user."""
    _state(state).pop(KEY, None)


def current(
    state: MutableMapping[str, Any] | None = None, now: float | None = None
) -> Actor | None:
    """Return the signed-in actor, signing out after two idle hours; refreshes activity."""
    s = _state(state)
    entry = s.get(KEY)
    if not entry:
        return None
    now = time.monotonic() if now is None else now
    if now - entry["seen"] > IDLE_TIMEOUT_S:
        s.pop(KEY, None)
        return None
    entry["seen"] = now
    return entry["actor"]


def require(actor: Actor | None, *roles: str) -> Actor:
    """Return the actor if it holds one of the roles, else raise PermissionError."""
    if actor is None or actor.role not in roles:
        raise PermissionError(f"This needs the {' or '.join(roles)} role.")
    return actor


def require_role(*roles: str, state: MutableMapping[str, Any] | None = None) -> Actor:
    """Raise PermissionError unless this session's user holds one of the roles."""
    return require(current(state), *roles)
