"""Learn: one defensive card per scenario in the catalogue."""

from __future__ import annotations

import streamlit as st

from idsc.auth.roles import REDTEAM, require_role
from idsc.service.range_hub import catalogue, learn
from idsc.ui import components, copy


def render() -> None:
    require_role(REDTEAM)
    st.title("Learn")
    components.banner(copy.SIMULATION_ONLY)
    components.about_page("learn")
    for family, scenarios in catalogue.by_family().items():
        st.markdown(f"### {catalogue.FAMILY_TITLES[family]}")
        cols = st.columns(2, gap="medium")
        for i, s in enumerate(scenarios):
            c = learn.CARDS[s.id]
            unseen = ' <span class="idsc-unseen">Unseen by the model</span>' if s.unseen else ""
            with cols[i % 2]:
                st.html(
                    f'<div class="idsc-card"><h4>{components.esc(s.title)}{unseen}</h4>'
                    f"<p><b>What it is.</b> {components.esc(c.what)}</p>"
                    f"<p><b>Footprint in the data.</b> {components.esc(c.footprint)}</p>"
                    f"<p><b>Why detection works or fails.</b> {components.esc(c.detection)}</p>"
                    f"<p><b>How to defend.</b> {components.esc(c.defend)}</p></div>"
                )
