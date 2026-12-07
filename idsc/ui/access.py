"""Who may see what: accounts from secrets, the shared sign-in gate and the Range hub.

Admin and viewer accounts live in st.secrets (or IDSC_ADMINS / IDSC_VIEWERS on hosts without
a secrets file) as scrypt strings made by python -m idsc.auth.hash. There is no default
account. Without an admin the console explains how to add one and the Range stays closed.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import streamlit as st

from idsc.auth.roles import ADMIN, VIEWER, Actor, current
from idsc.auth.throttle import RateCap, Throttle
from idsc.core.bundle import list_bundles, load_bundle
from idsc.service.range_hub import RangeHub
from idsc.service.settings import Settings
from idsc.ui import copy

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def _secret(key: str, default: Any) -> Any:
    try:
        return st.secrets.get(key, default)
    except Exception:  # no secrets file at all: that is a normal first run
        return default


def _env_accounts(name: str) -> dict[str, str]:
    """Parse name:hash pairs separated by commas (scrypt hashes contain neither)."""
    out = {}
    for pair in os.environ.get(name, "").split(","):
        user, _, stored = pair.strip().partition(":")
        if user and stored:
            out[user] = stored
    return out


def admins() -> dict[str, str]:
    """Return username to scrypt hash for every configured admin."""
    return {**_env_accounts("IDSC_ADMINS"), **dict(_secret("admins", {}))}


def viewer_role_enabled() -> bool:
    """The read-only viewer role is off unless a setting turns it on."""
    flag = os.environ.get("IDSC_VIEWER_ROLE") == "1" or bool(_secret("viewer_role", False))
    return flag and bool(viewers())


def viewers() -> dict[str, str]:
    return {**_env_accounts("IDSC_VIEWERS"), **dict(_secret("viewers", {}))}


@dataclass
class Gate:
    """Process-wide sign-in state: failed-attempt back-off and the sign-up cap."""

    throttle: Throttle = field(default_factory=Throttle)
    signups: RateCap = field(default_factory=lambda: RateCap(limit=30, window_s=60))


@st.cache_resource
def gate() -> Gate:
    return Gate()


def token() -> str:
    """Return this browser tab's private session token; it never leaves the server."""
    return st.session_state.setdefault("_idsc_token", secrets.token_urlsafe(16))


def actor() -> Actor | None:
    return current()


def read_only() -> bool:
    """True for the viewer role: every control is drawn but disabled."""
    a = current()
    return a is not None and a.role == VIEWER


def staff(a: Actor | None) -> bool:
    return a is not None and a.role in (ADMIN, VIEWER)


def server_address() -> str:
    """Return the address the Streamlit server listens on; empty means every network."""
    return str(st.get_option("server.address") or "")


def live_capture_block(settings: Settings, a: Actor | None) -> str | None:
    """Return why the My laptop source is unavailable here, or None if it may be used.

    It needs all four: not hosted, the admin role, IDSC_LOCAL_CAPTURE=1 and a loopback
    server address, so only someone at this computer can see its traffic (docs/adr/0016).
    """
    if settings.hosted:
        return copy.HOSTED_LIVE
    if a is None or a.role != ADMIN:
        return copy.LIVE_ADMIN_ONLY
    if not settings.local_capture:
        return copy.LIVE_OFF
    if server_address() not in LOOPBACK:
        return copy.LIVE_NOT_LOOPBACK
    return None


def preferred_bundle(paths: dict[str, Path], prefix: str) -> str | None:
    """Return the bundle name to use for a feature set: trained bundles before demo ones."""
    names = [n for n in paths if n.startswith(prefix)]
    if not names:
        return None
    return sorted(names, key=lambda n: (n.endswith("-demo"), n))[0]


@st.cache_resource(show_spinner="Starting the Range")
def range_hub(models_dir: str) -> RangeHub:
    """The one Range hub of this server process, shared by every session (ADR 0009)."""
    paths = {p.name: p for p in list_bundles(models_dir)}
    bundles = {}
    for sensor, prefix in (("network", "lite28"), ("network_host", "full41")):
        name = preferred_bundle(paths, prefix)
        if name:
            bundles[sensor] = load_bundle(paths[name])
    return RangeHub(bundles)


def hub() -> RangeHub:
    h = range_hub(str(st.session_state.settings.models_dir))
    h.admin_configured = bool(admins())
    return h


def hub_rules() -> tuple[str, ...]:
    from idsc.service.range_hub import learn

    return learn.RULES
