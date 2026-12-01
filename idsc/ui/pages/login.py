"""Sign in: admins with a password, red teamers with a codename and the range code."""

from __future__ import annotations

import math

import streamlit as st

from idsc.auth.passwords import dummy_hash, verify_password
from idsc.auth.roles import ADMIN, REDTEAM, VIEWER, sign_in
from idsc.ui import access, components, copy

SETUP = """No admin account is set up yet, so the Range stays closed.

To create one, run this in the project folder and follow the prompts:

    python -m idsc.auth.hash --username admin

Paste the two lines it prints into `.streamlit/secrets.toml` (on Streamlit Community Cloud:
Settings, then Secrets) and reload. HOW_TO_SETUP.md explains each step."""


def _password_form(role: str, accounts: dict[str, str]) -> None:
    label = "Admin" if role == ADMIN else "Viewer"
    with st.form(f"login-{role}", border=False):
        user = st.text_input("Username", max_chars=32, autocomplete="username")
        password = st.text_input(
            "Password", type="password", max_chars=256, autocomplete="current-password"
        )
        submitted = st.form_submit_button(f"Sign in as {label.lower()}", type="primary")
    if not submitted:
        return
    gate = access.gate()
    key = f"{role}:{user.strip().lower() or '?'}"
    wait = gate.throttle.wait_s(key)
    if wait > 0:
        st.error(f"Too many attempts. Wait {math.ceil(wait)} s and try again.")
        return
    stored = accounts.get(user.strip())
    ok = verify_password(password, stored or dummy_hash()) and stored is not None
    if not ok:
        gate.throttle.fail(key)
        st.error("That username and password do not match.")
        return
    gate.throttle.succeed(key)
    sign_in(role, user.strip(), access.token())
    st.rerun()


def _red_team_form() -> None:
    hub = access.hub()
    status = hub.config
    if not hub.admin_configured or status.mode == "closed" or status.paused:
        st.info("The Range is closed right now. Ask the organisers when it opens.")
        return
    with st.form("login-redteam", border=False):
        codename = st.text_input(
            "Codename",
            max_chars=16,
            help="3 to 16 letters, digits, _ or -. It is shown to others in the Range; do not use your real name.",
        )
        code = ""
        if status.mode == "invite":
            code = st.text_input("Range code", max_chars=12, type="password")
        submitted = st.form_submit_button("Join the Range", type="primary")
    st.caption(copy.SIMULATION_ONLY)
    if not submitted:
        return
    gate = access.gate()
    key = f"range:{codename.strip().lower() or '?'}"
    wait = gate.throttle.wait_s(key)
    if wait > 0:
        st.error(f"Too many attempts. Wait {math.ceil(wait)} s and try again.")
        return
    try:
        actor = hub.join(access.token(), codename.strip(), code)
    except (PermissionError, ValueError) as e:
        if "code" in str(e):
            gate.throttle.fail(key)
        st.error(str(e))
        return
    gate.throttle.succeed(key)
    sign_in(REDTEAM, actor.name, actor.token)
    st.rerun()


def render() -> None:
    """Draw the sign-in page. Nothing here needs a role."""
    st.title("Sign in")
    st.html(
        '<p class="idsc-lede">IDS-MTran Console watches network traffic with a multi-scale '
        "Transformer and explains what it flags. Admins run the console; red teamers join the "
        "simulated Range from any device.</p>"
    )
    admins = access.admins()
    tabs = ["Red team", "Admin"] + (["Viewer"] if access.viewer_role_enabled() else [])
    choice = st.segmented_control("I am", tabs, default=tabs[0], required=True, key="login_tab")
    with st.container(border=True, key="idsc-login"):
        if choice == "Admin":
            if not admins:
                st.info(SETUP)
            else:
                _password_form(ADMIN, admins)
        elif choice == "Viewer":
            _password_form(VIEWER, access.viewers())
        else:
            _red_team_form()
    st.caption(
        "No personal data is collected. Sign-ins last until you sign out, close the tab or stay idle for two hours."
    )
    components.card(
        "Rules and privacy",
        "<ul>" + "".join(f"<li>{components.esc(r)}</li>" for r in access.hub_rules()) + "</ul>",
    )
