"""Design tokens and the single stylesheet. Values are documented in docs/design.md."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

TOKENS = {
    "light": {
        "bg": "#F3F1EB", "surface": "#FFFDF8", "ink": "#13292B", "muted": "#566A6B",
        "hairline": "#DEDAD0", "teal": "#0E5C61", "teal-soft": "#E2EEEB", "coral": "#B23A26",
        "coral-soft": "#F8E6E0", "bar-bg": "#E7E4DB", "hl": "#0D8E82",
        "glass": "rgba(243, 241, 235, 0.74)", "card": "rgba(255, 253, 248, 0.72)",
        "rim": "rgba(255, 255, 255, 0.9)", "grid": "#0E5C61", "on-primary": "#FFFFFF",
    },
    "dark": {
        "bg": "#071A1D", "surface": "#0F2629", "ink": "#E2EEEC", "muted": "#8EA7A8",
        "hairline": "#1D373A", "teal": "#5CC8BF", "teal-soft": "#143537", "coral": "#FF8F7A",
        "coral-soft": "#3A211D", "bar-bg": "#16302F", "hl": "#A8F0DF",
        "glass": "rgba(7, 26, 29, 0.66)", "card": "rgba(15, 38, 41, 0.56)",
        "rim": "rgba(190, 255, 240, 0.07)", "grid": "#A8F0DF", "on-primary": "#071A1D",
    },
}  # fmt: skip

# Okabe-Ito colours stay distinguishable with the common colour-vision differences.
# They are always shown next to the class name, never alone.
CLASS_COLOURS = {
    "normal": "#7A8F92", "dos": "#D55E00", "probe": "#E69F00", "r2l": "#0072B2", "u2r": "#CC79A7",
}  # fmt: skip


def mode() -> str:
    """Return light or dark, following the theme Streamlit is showing."""
    try:
        return st.context.theme.type or "light"
    except Exception:  # bare mode (tests) has no browser context
        return "light"


def tokens() -> dict[str, str]:
    """Return the colour tokens for the current theme."""
    return TOKENS[mode()]


def apply() -> None:
    """Inject the stylesheet with the current theme's tokens as CSS variables."""
    css = (Path(__file__).parent / "style.css").read_text()
    variables = "".join(f"--idsc-{k}:{v};" for k, v in tokens().items())
    classes = "".join(f"--idsc-c-{k}:{v};" for k, v in CLASS_COLOURS.items())
    st.html(f"<style>:root{{{variables}{classes}}}\n{css}</style>")
