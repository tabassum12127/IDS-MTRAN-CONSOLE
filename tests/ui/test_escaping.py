"""Every dynamic string reaches the page escaped, even names a validator would refuse."""

from idsc.auth.roles import Actor
from idsc.ui import components


def test_status_bars_escape_names(monkeypatch):
    seen = []
    monkeypatch.setattr(components.st, "html", lambda h: seen.append(h))
    evil = '<script>alert(1)</script>"'
    components.range_status_bar(Actor("redteam", evil, "t"), "note")
    components.card("<b>x</b>", components.esc(evil))
    components.viewport_slot('live"><script>')
    html = " ".join(seen)
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_viewport_module_escapes_before_innerhtml():
    from pathlib import Path

    js = (Path(__file__).resolve().parents[2] / "idsc/ui/fx/viewport.js").read_text()
    describe = js[js.index("function describe") : js.index("stage.addEventListener")]
    for field in ("p.origin", "p.scen", "p.dst", "p.time"):
        assert f"esc({field}" in describe, field
    assert "textContent = name" in js  # origin chips never use innerHTML
