"""Render every page with Streamlit's AppTest and fail on any exception.

python -m tools.smoke

Needs only requirements.txt, so CI runs it in a clean venv to prove the hosted install works.
"""

from __future__ import annotations

import sys

from streamlit.testing.v1 import AppTest

PAGES = ("live", "alerts", "drift", "model", "range_control", "about")
RED_PAGES = ("range_console", "learn")


def page_script(page: str, fill: bool, role: str = "admin") -> None:
    """Run app.py signed in with one role and navigation pinned to one page.

    With fill, replay data is scored first (admin pages) or a Range campaign runs (red team).
    """
    import runpy

    import streamlit as st

    from idsc.auth.roles import sign_in
    from idsc.service.pipeline import replay_source
    from idsc.ui import access
    from idsc.ui.pages import (
        about,
        alerts,
        drift,
        learn,
        live,
        login,
        model,
        range_console,
        range_control,
    )  # fmt: skip

    target = {
        "live": live, "alerts": alerts, "drift": drift, "model": model, "about": about,
        "range_control": range_control, "range_console": range_console, "learn": learn,
        "login": login,
    }[page]  # fmt: skip
    if role and page != "login":
        token = st.session_state.setdefault("_idsc_token", "test-token")
        if role == "redteam":
            from idsc.service.settings import Settings

            hub = access.range_hub(str(Settings.from_env().models_dir))
            hub.admin_configured, hub.config.mode = True, "open"
            actor = hub.join(token, "tester", "")
            sign_in("redteam", actor.name, token)
            if fill and not st.session_state.get("_filled"):
                hub.threaded = False
                hub.attackers[token].last_launch = -1e9
                hub.launch(actor, {"scenario": "port_scan", "target": "web server", "intensity": 3,
                                   "duration_s": 10, "stealth": "low"})  # fmt: skip
                import time

                now = hub.last_tick = time.monotonic()
                for i in range(1, 120):
                    hub.tick(now + i * 0.1)
                st.session_state._filled = True
        else:
            sign_in(role, "tester", token)

    class PinnedNav:
        url_path = page  # mirrors StreamlitPage, which app.py reads

        def run(self) -> None:
            if (
                fill
                and role != "redteam"
                and not st.session_state.get("_filled")
                and "runner" in st.session_state
            ):
                r = st.session_state.runner
                fs = st.session_state.bundle.preprocess["feature_set"]
                r.source, r.speed, r.source_name = (
                    replay_source(st.session_state.settings, fs),
                    1e9,
                    "replay",
                )
                for _ in range(20):  # the synchronous path; tests never rely on the thread
                    r.run_once(flush=True)
                st.session_state._filled = True
            target.render()

    original = st.navigation
    st.navigation = lambda pages, **kw: PinnedNav()
    try:
        runpy.run_path("app.py", run_name="__main__")
    finally:
        st.navigation = original


def run_page(page: str, fill: bool = True, role: str = "admin") -> AppTest:
    """Return a finished AppTest run of one page."""
    if page in RED_PAGES and role == "admin":
        role = "redteam"
    return AppTest.from_function(page_script, args=(page, fill, role), default_timeout=90).run()


def main() -> int:
    """Run every page empty and filled; return 1 if any raised."""
    failed = 0
    for page in PAGES + RED_PAGES:
        for fill in (False, True):
            at = run_page(page, fill)
            status = "ok" if not at.exception else f"FAILED: {at.exception[0].value}"
            failed += bool(at.exception)
            print(f"{page:7} {'with data' if fill else 'empty':9} {status}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
