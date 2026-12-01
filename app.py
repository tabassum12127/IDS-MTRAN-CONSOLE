"""IDS-MTran Console: settings, sign-in, navigation by role, store and runner.

Pages live in idsc/ui/pages. Each page checks the role on its first line as well, so the
navigation below is a convenience and never the only lock (docs/adr/0010).
"""

from __future__ import annotations

import streamlit as st

from idsc.auth.roles import ADMIN, REDTEAM, VIEWER, sign_out
from idsc.core.bundle import list_bundles
from idsc.core.schema import IdscError
from idsc.service.pipeline import Pipeline
from idsc.service.runner import Runner
from idsc.service.settings import Settings
from idsc.store.sqlite import Store
from idsc.ui import access, components, theme
from idsc.ui.copy import SIMULATION_ONLY, SOURCES
from idsc.ui.fx import fx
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
)

st.set_page_config(page_title="IDS-MTran Console", page_icon=":material/radar:", layout="wide")
settings = Settings.from_env()
st.session_state.settings = settings
theme.apply()
actor = access.actor()
hub = access.hub()

ABOUT = st.Page(about.render, title="About", icon=":material/info:", url_path="about")
if actor is None:
    pages = [
        st.Page(login.render, title="Sign in", icon=":material/login:", default=True),
        ABOUT,
    ]
elif actor.role == REDTEAM:
    pages = [
        st.Page(
            range_console.render, title="Range Console", icon=":material/target:", default=True
        ),
        st.Page(learn.render, title="Learn", icon=":material/school:", url_path="learn"),
        ABOUT,
    ]
else:
    paths = {p.name: p for p in list_bundles(settings.models_dir)}
    if not paths:
        st.error("No model bundle found under models/. Run: python -m tools.make_demo_assets")
        st.stop()
    if st.session_state.get("bundle_name") not in paths:
        st.session_state.bundle_name = access.preferred_bundle(paths, "lite28") or list(paths)[-1]
    try:
        bundle = components.cached_bundle(str(paths[st.session_state.bundle_name]))
    except IdscError as e:
        st.error(f"{e}. Re-export the bundle with training/export_bundle.py.")
        st.stop()
    if "runner" not in st.session_state:
        store = Store(settings.db, settings.store_max)  # in memory: each viewer sees only theirs
        st.session_state.store = store
        st.session_state.runner = Runner(Pipeline(bundle, store), settings)
    runner: Runner = st.session_state.runner
    if runner.running:
        bundle = runner.pipeline.bundle  # never swap the model under a running source
    else:
        runner.pipeline.bundle = bundle
    st.session_state.update(bundle=bundle, bundle_paths=paths)
    pages = [
        st.Page(live.render, title="Live", icon=":material/monitoring:", default=True),
        st.Page(alerts.render, title="Alerts", icon=":material/notifications:", url_path="alerts"),
        st.Page(drift.render, title="Drift", icon=":material/stacked_line_chart:", url_path="drift"),
        st.Page(model.render, title="Model", icon=":material/model_training:", url_path="model"),
        st.Page(range_control.render, title="Range Control", icon=":material/shield:", url_path="range-control"),
        ABOUT,
    ]  # fmt: skip
page = st.navigation(pages, position="top")
url = page.url_path or (
    "console" if actor and actor.role == REDTEAM else "live" if actor else "sign-in"
)

with st.container(key="idsc-status"):
    if actor is not None and actor.role in (ADMIN, VIEWER):

        @st.fragment(run_every=2.0)
        def status() -> None:
            r = st.session_state.runner
            components.status_bar(
                SOURCES.get(r.source_name, "not started"), r.pipeline.bundle, r.state, actor
            )

        status()
    elif actor is not None:
        components.range_status_bar(actor, SIMULATION_ONLY)
    else:
        components.public_status_bar()
    if actor is not None:
        bar = st.container(horizontal=True, horizontal_alignment="right", key="idsc-account")
        if bar.button("Log out", icon=":material/logout:", key="idsc-logout"):
            if actor.role == REDTEAM:
                try:
                    hub.leave(actor)
                except PermissionError:
                    pass
            sign_out()
            for k in ("runner", "store", "bundle", "fx_seq", "vp_scope"):
                if k == "runner" and k in st.session_state:
                    st.session_state.runner.stop()
                st.session_state.pop(k, None)
            st.rerun()

    @st.fragment(run_every=1.0)
    def effects() -> None:
        with st.container(key="idsc-fx"):
            fx.mount(url, actor, hub)

    effects()

page.run()
