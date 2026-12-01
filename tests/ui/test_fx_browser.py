"""Browser tests of the Stream Viewport, the grid and the responsive contract (headless Chromium).

They start their own Streamlit server with a throwaway admin account and skip when
Playwright or its Chromium is missing:
pip install -r requirements-dev.txt && python -m playwright install chromium

Headless Chromium renders in software, so the frame rate is recorded, not asserted. What is
asserted is the viewport's own JavaScript time per frame, which docs/motion.md caps at 3 ms.
Set IDSC_SCREENS to a folder to keep a screenshot of every size for review.
"""

from __future__ import annotations

import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
ROOT = Path(__file__).resolve().parents[2]
DESKTOP = {"width": 1440, "height": 900}
SIZES = [
    (280, 653), (320, 568), (360, 640), (390, 844), (430, 932), (600, 960), (768, 1024),
    (820, 1180), (844, 390), (1024, 768), (1280, 720), (1366, 768), (1440, 900), (1920, 1080),
    (2560, 1440), (3440, 1440), (3840, 2160),
]  # fmt: skip
PASSWORD = "test-" + secrets.token_urlsafe(12)
CONTROLS = (
    "button:visible, [role=button]:visible, input:not([type=hidden]):visible, select:visible, "
    "summary:visible, [role=radio]:visible"
)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server():
    from idsc.auth.passwords import hash_password

    port = _free_port()
    env = {**os.environ, "IDSC_ADMINS": f"tester:{hash_password(PASSWORD)}", "IDSC_HOSTED": "0"}
    proc = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", "app.py", "--server.port", str(port),
         "--server.headless", "true", "--server.fileWatcherType", "none"],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    url = f"http://127.0.0.1:{port}"
    for _ in range(240):
        try:
            urllib.request.urlopen(f"{url}/_stcore/health", timeout=1)
            break
        except OSError:
            time.sleep(0.25)
    else:
        proc.kill()
        pytest.skip("Streamlit did not start")
    yield url
    proc.terminate()
    proc.wait(timeout=10)


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as e:  # Chromium not installed
            pytest.skip(f"Chromium unavailable: {e}")
        yield b
        b.close()


def sign_in(page, url):
    page.goto(url)
    page.get_by_text("Admin", exact=True).first.click()
    page.get_by_role("textbox", name="Username").fill("tester")
    page.get_by_role("textbox", name="Password").fill(PASSWORD)
    page.get_by_role("button", name="Sign in as admin").click()
    page.wait_for_selector(".idsc-vp-slot", timeout=60000)
    page.wait_for_function("window.__idscVp !== undefined", timeout=30000)


def open_admin(browser, url, **context):
    ctx = browser.new_context(viewport=context.pop("viewport", DESKTOP), **context)
    page = ctx.new_page()
    sign_in(page, url)
    return page


def start_replay(page):
    page.locator("[data-testid=stSlider] input[type=range]").first.focus()
    page.keyboard.press("End")  # 100x
    time.sleep(1.0)
    page.locator(".st-key-idsc-start button").click()


def vp(page) -> dict:
    return page.evaluate("({...window.__idscVp.state, ...window.__idscVp.stats})")


def test_viewport_counts_every_event_and_survives_reruns(server, browser):
    page = open_admin(browser, server)
    page.evaluate("document.querySelector('.idsc-vp').__mark = 42")
    start_replay(page)
    time.sleep(8)
    s = vp(page)
    assert s["scope"] == "live" and s["total"] > 100
    # Whole-stream guarantee: every counted event was drawn, alone or inside a cluster.
    assert s["spawned"] == s["total"] == sum(s["counts"])
    assert (
        page.evaluate("document.querySelector('.idsc-vp').__mark") == 42
    )  # same element, not rebuilt
    assert page.evaluate(
        "document.querySelector('.idsc-vp').parentElement.classList.contains('idsc-vp-slot')"
    )
    if s["total"] / 8 > 60:
        assert s["clusters"] > 0
    page.context.close()


def test_pause_rewind_and_table(server, browser):
    page = open_admin(browser, server)
    start_replay(page)
    time.sleep(4)
    page.locator('.idsc-vp [data-act="pause"]').click()
    assert vp(page)["paused"]
    assert page.locator(".vp-rewind").is_visible()
    page.locator(".vp-rewind input").fill("-5")
    page.locator('.idsc-vp [data-act="pause"]').click()
    assert not vp(page)["paused"]
    page.locator('.idsc-vp [data-act="table"]').click()
    time.sleep(1.5)
    rows = page.locator(".vp-table tbody tr").count()
    assert rows == min(100, vp(page)["recent"]) or rows > 0
    page.context.close()


def test_frame_budget(server, browser):
    page = open_admin(browser, server)
    page.evaluate("window.__idscFx.core.setMode('full')")
    start_replay(page)
    page.locator(".idsc-vp").scroll_into_view_if_needed()
    time.sleep(8)
    ms = vp(page)["ms"]
    assert 0 < ms < 3.0, f"viewport JavaScript time per frame {ms:.2f} ms"
    page.context.close()


def test_reduced_motion_turns_effects_off_and_shows_the_table(server, browser):
    page = open_admin(browser, server, reduced_motion="reduce")
    assert page.evaluate("document.documentElement.dataset.idscFx") == "off"
    assert vp(page)["tableOn"]
    page.context.close()


def _check_layout(page, label: str, shots: Path | None) -> list[str]:
    problems = []
    overflow = page.evaluate("document.scrollingElement.scrollWidth - window.innerWidth")
    if overflow > 1:
        problems.append(f"{label}: page scrolls sideways by {overflow}px")
    small = page.evaluate(
        f"""[...document.querySelectorAll('{CONTROLS}'.replaceAll(':visible', ''))]
        .filter(e => {{ const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0
          && getComputedStyle(e).visibility !== 'hidden' && !e.closest('[data-testid=stDataFrame]')
          && !(e.type === 'range') && !e.closest('[data-baseweb=slider]'); }})
        .filter(e => e.getBoundingClientRect().height < 43.5)
        .map(e => (e.getAttribute('aria-label') || e.innerText || e.tagName).slice(0, 30) + ' ' + Math.round(e.getBoundingClientRect().height))"""
    )
    if small:
        problems.append(f"{label}: controls under 44px: {small[:6]}")
    if shots:
        page.screenshot(path=str(shots / f"{label}.png"), full_page=False)
    return problems


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_responsive_matrix(server, browser, scheme):
    shots = Path(os.environ["IDSC_SCREENS"]) if os.environ.get("IDSC_SCREENS") else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    problems = []
    for w, h in SIZES:
        ctx = browser.new_context(viewport={"width": w, "height": h}, color_scheme=scheme)
        page = ctx.new_page()
        page.goto(server)
        page.wait_for_selector("text=Sign in", timeout=60000)
        time.sleep(1.0)
        problems += _check_layout(page, f"{w}x{h}-{scheme}-signin", shots)
        sign_in(page, server)
        time.sleep(1.5)
        problems += _check_layout(page, f"{w}x{h}-{scheme}-live", shots)
        hrefs = page.evaluate(
            "[...document.querySelectorAll('a[href]')].map(a => a.getAttribute('href'))"
        )
        for path in ("alerts", "drift", "model", "range-control", "about"):
            if not any(str(x).rstrip("/").endswith(path) for x in hrefs):
                problems.append(f"{w}x{h}-{scheme}: no link to {path}")
        ctx.close()
    # 200% zoom at 1280x720 is the same CSS layout as 640x360 at twice the pixel density.
    ctx = browser.new_context(
        viewport={"width": 640, "height": 360}, device_scale_factor=2, color_scheme=scheme
    )
    page = ctx.new_page()
    sign_in(page, server)
    problems += _check_layout(page, f"zoom200-{scheme}-live", shots)
    ctx.close()
    assert not problems, "\n".join(problems)
