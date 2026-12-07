"""Every page renders without an exception, empty and with scored replay data."""

from pathlib import Path

import pytest

from idsc.ui import copy
from tools.smoke import PAGES, run_page


def html_text(at) -> str:
    return " ".join(e.value for e in at.get("html"))


@pytest.mark.parametrize("fill", [False, True], ids=["empty", "with-data"])
@pytest.mark.parametrize("page", PAGES)
def test_page_renders(page, fill):
    at = run_page(page, fill)
    assert not at.exception, at.exception
    demo = at.session_state["bundle"].demo if "bundle" in at.session_state else True
    assert (copy.DEMO in html_text(at)) == demo  # the banner shows exactly when weights are demo


def test_demo_bundles_always_carry_the_banner(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[2] / "models"
    for name in ("full41-demo", "lite28-demo"):
        (tmp_path / name).symlink_to(root / name)
    monkeypatch.setenv("IDSC_MODELS", str(tmp_path))
    at = run_page("live", True)
    assert not at.exception and at.session_state["bundle"].demo
    assert copy.DEMO in html_text(at)


def test_empty_states_name_the_next_action():
    assert copy.FEED_EMPTY[1] in html_text(run_page("live", fill=False))
    assert copy.ALERTS_EMPTY[0] in html_text(run_page("alerts", fill=False))


def test_alert_detail_and_verdict_export():
    at = run_page("alerts")
    assert any(m.value == "**Why**" for m in at.markdown)
    at.button(key=next(b.key for b in at.button if b.key and b.key.startswith("ok-"))).click().run()
    assert not at.exception
    assert "confirmed" in at.session_state["store"].feedback_csv()


def test_drift_and_model_show_numbers_from_files():
    assert any("Top 10 features by PSI" in c.value for c in run_page("drift").caption)
    at = run_page("model")
    assert "Export parity" in html_text(at) and "Honest limits" in html_text(at)


def test_live_capture_is_disabled_on_the_hosted_copy(monkeypatch):
    monkeypatch.setenv("IDSC_HOSTED", "1")
    at = run_page("live", fill=False)
    at.button_group(key="source_kind").set_value("live").run()
    assert any(copy.HOSTED_LIVE in i.value for i in at.info)
    start = next(b for b in at.button if b.label == "Start")
    assert start.disabled


def test_model_toggle_and_source_change_keep_the_trained_bundle():
    at = run_page("live", fill=False)
    at.button_group(key="model_toggle").set_value("full41").run()
    assert at.session_state["bundle_name"] == "full41-1.0.0"
    at.button_group(key="source_kind").set_value("pcap").run()
    assert at.session_state["bundle_name"] == "lite28-1.0.0"
