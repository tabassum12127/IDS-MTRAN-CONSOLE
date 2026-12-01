"""Roles are enforced twice: by the navigation each role is given, and on the first line of
every page, so calling a page function directly as the wrong role raises PermissionError."""

import pytest
from streamlit.testing.v1 import AppTest

from tests.conftest import ROOT
from tools.smoke import run_page

ADMIN_PAGES = ("live", "alerts", "drift", "model", "range_control")
RED_PAGES = ("range_console", "learn")


def direct_call(page: str, role: str | None) -> None:
    import streamlit as st

    from idsc.auth.roles import sign_in
    from idsc.ui.pages import alerts, drift, learn, live, model, range_console, range_control

    target = {"live": live, "alerts": alerts, "drift": drift, "model": model,
              "range_control": range_control, "range_console": range_console, "learn": learn}[page]  # fmt: skip
    if role:
        sign_in(role, "intruder", "tok")
    try:
        target.render()
        st.text("RENDERED")
    except PermissionError as e:
        st.text(f"REFUSED: {e}")


@pytest.mark.parametrize("page", ADMIN_PAGES)
@pytest.mark.parametrize("role", [None, "redteam"])
def test_admin_pages_refuse_other_roles(page, role):
    at = AppTest.from_function(direct_call, args=(page, role)).run()
    assert at.text[-1].value.startswith("REFUSED"), at.text[-1].value


@pytest.mark.parametrize("page", RED_PAGES)
@pytest.mark.parametrize("role", [None, "admin", "viewer"])
def test_red_team_pages_refuse_other_roles(page, role):
    at = AppTest.from_function(direct_call, args=(page, role)).run()
    assert at.text[-1].value.startswith("REFUSED"), at.text[-1].value


def _titles(at) -> list[str]:
    return [t.value for t in at.title]


def test_navigation_for_a_visitor_is_sign_in_only():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    assert not at.exception
    assert _titles(at) == ["Sign in"]


def test_red_team_lands_on_the_console_with_the_simulation_notice():
    at = run_page("range_console", fill=False, role="redteam")
    assert not at.exception
    html = " ".join(e.value for e in at.get("html"))
    assert "Simulation only. Nothing is sent to any network." in html


def test_viewer_sees_admin_pages_with_actions_disabled():
    at = run_page("live", fill=False, role="viewer")
    assert not at.exception
    start = next(b for b in at.button if b.label == "Start")
    assert start.disabled
    rc = run_page("range_control", fill=False, role="viewer")
    assert not rc.exception
    pause = next(b for b in rc.button if b.label in ("Pause range", "Resume range"))
    assert pause.disabled
    assert "Range code" not in " ".join(e.value for e in rc.get("html"))
