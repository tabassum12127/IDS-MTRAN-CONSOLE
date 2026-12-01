"""Altair charts in the console's colours. Altair ships with Streamlit."""

from __future__ import annotations

import altair as alt
import pandas as pd

from idsc.ui.theme import CLASS_COLOURS, tokens

FONT = "-apple-system, BlinkMacSystemFont, 'SF Pro Text', Inter, 'Segoe UI', Roboto, sans-serif"


def _style(chart: alt.Chart) -> alt.Chart:
    t = tokens()
    return (
        chart.configure(background="transparent", font=FONT)
        .configure_view(stroke=None)
        .configure_axis(
            labelColor=t["muted"],
            titleColor=t["muted"],
            gridColor=t["hairline"],
            domainColor=t["hairline"],
            tickColor=t["hairline"],
            labelFontSize=12,
            titleFontSize=12,
            titleFontWeight=500,
        )  # fmt: skip
        .configure_legend(labelColor=t["muted"], titleColor=t["muted"], orient="bottom")
    )


def class_bars(values: dict[str, float], title: str, fmt: str = ".2f") -> alt.Chart:
    """Return horizontal bars per class, coloured by class with the name on the axis."""
    df = pd.DataFrame(
        {"class": list(values), "value": [v if v is not None else 0 for v in values.values()]}
    )
    scale = alt.Scale(domain=list(CLASS_COLOURS), range=list(CLASS_COLOURS.values()))
    axis = alt.Axis(labelOverlap=False, labelPadding=6)
    base = alt.Chart(df).encode(y=alt.Y("class:N", sort=list(CLASS_COLOURS), title=None, axis=axis))
    bars = base.mark_bar(cornerRadiusEnd=3, height=14).encode(
        x=alt.X("value:Q", title=title, scale=alt.Scale(domain=[0, 1])),
        color=alt.Color("class:N", scale=scale, legend=None),
        tooltip=["class", alt.Tooltip("value:Q", format=fmt)],
    )
    text = base.mark_text(align="left", dx=4, color=tokens()["ink"], fontSize=12).encode(
        x="value:Q", text=alt.Text("value:Q", format=fmt)
    )
    return _style((bars + text).properties(height=170))


def confusion(matrix: list[list[int]], classes: list[str]) -> alt.Chart:
    """Return a confusion matrix heatmap with counts written in each cell."""
    t = tokens()
    df = pd.DataFrame(
        [
            {"true": classes[i], "predicted": classes[j], "count": v}
            for i, row in enumerate(matrix)
            for j, v in enumerate(row)
        ]
    )
    base = alt.Chart(df).encode(
        x=alt.X("predicted:N", sort=classes, title="Predicted"),
        y=alt.Y("true:N", sort=classes, title="True"),
    )
    cells = base.mark_rect(cornerRadius=3).encode(
        color=alt.Color("count:Q", scale=alt.Scale(range=[t["bar-bg"], t["teal"]]), legend=None),
        tooltip=["true", "predicted", "count"],
    )
    text = base.mark_text(fontSize=12).encode(text="count:Q", color=alt.value(t["ink"]))
    return _style((cells + text).properties(height=240))


def reliability(bins: list[dict[str, float]]) -> alt.Chart:
    """Return a reliability diagram: confidence against accuracy, with the ideal diagonal."""
    t = tokens()
    df = pd.DataFrame(bins)
    diagonal = (
        alt.Chart(pd.DataFrame({"x": [0, 1], "y": [0, 1]}))
        .mark_line(strokeDash=[3, 3], color=t["muted"])
        .encode(x="x:Q", y="y:Q")
    )
    line = (
        alt.Chart(df)
        .mark_line(point=True, color=t["teal"])
        .encode(
            x=alt.X("confidence:Q", scale=alt.Scale(domain=[0, 1]), title="Confidence"),
            y=alt.Y("accuracy:Q", scale=alt.Scale(domain=[0, 1]), title="Accuracy"),
            tooltip=[
                alt.Tooltip("confidence:Q", format=".2f"),
                alt.Tooltip("accuracy:Q", format=".2f"),
                "count",
            ],
        )
    )
    return _style((diagonal + line).properties(height=240))
