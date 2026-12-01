# Design

IDS-MTran Console should feel like a calm, precise instrument: quiet mission control, or an aurora behind frosted glass. Closer to a well-made macOS utility than a security wall of neon. This page records the tokens and the reasons behind them. The values live in `idsc/ui/theme.py`, `idsc/ui/style.css` and `.streamlit/config.toml`; change all three together.

## Direction

- One job per page. Live answers "what is happening now", Alerts "what needs a decision", Drift "can I still trust the scores", Model "how good is this model and where does it fall short".
- Restraint. Generous space, hairline borders, one accent. Coral appears only where something needs attention: alerts, events above the threshold, the demo tag and warnings. Everything else is ink, muted ink and teal.
- Signature: the pulse strip under the KPI strip. It shows the attack score of the last 300 events as one smooth curve that scrolls with the events, teal below the alert threshold and coral at or above it, with the threshold drawn as a dashed line and a bright playhead where new events enter.
- The Field: one ambient layer behind the app, a faint grid with one particle per scored event (see [motion.md](motion.md)). It carries information too: lanes are destinations, so a flood piles into one lane and a scan sweeps across them.
- Avoided on purpose: neon magenta with cyan, glitch, scanlines, matrix rain, terminal green, hexagons, padlocks, HUD brackets, all-monospace text, heavy bloom and anything that flashes.

## Colour

| Token | Light | Dark | Use |
| --- | --- | --- | --- |
| bg | `#F3F1EB` | `#071A1D` | Page background: warm paper, and a deep ink-teal (a very dark blue-green, not black) |
| surface | `#FFFDF8` | `#0F2629` | Solid card fallback where `backdrop-filter` is missing or transparency is reduced |
| card | 72% of surface | 56% of surface | Glass cards, KPI strip and feed over the Field, with a 14 px blur |
| rim | white at 90% | mint at 7% | The 1 px inner highlight on the top edge of glass |
| ink | `#13292B` | `#E2EEEC` | Body text and numbers (13.5 and 15.1 to 1 against bg) |
| muted | `#566A6B` | `#8EA7A8` | Labels and captions (5.1 and 7.0 to 1 against bg) |
| hairline | `#DEDAD0` | `#1D373A` | 1 px borders and dividers |
| teal | `#0E5C61` | `#5CC8BF` | Primary colour, normal particles, bars below threshold, focus ring |
| coral | `#B23A26` | `#FF8F7A` | The one accent: alerts and warnings (5.3 and 8.1 to 1 against bg) |
| hl | `#0D8E82` | `#A8F0DF` | The luminous highlight: scoring line, pulse playhead, light on the grid. Graphics only, never text |
| grid | teal | hl | Grid lines at 6% at most |
| teal-soft, coral-soft, bar-bg | | | Quiet fills behind status dots, banners and bars |

Attack classes use the Okabe-Ito set, which stays distinguishable for the common colour-vision differences. A class colour never appears without the class name beside it.

| Class | Colour |
| --- | --- |
| normal | `#7A8F92` (neutral grey-teal) |
| dos | `#D55E00` |
| probe | `#E69F00` |
| r2l | `#0072B2` |
| u2r | `#CC79A7` |

## Type

System font stack only: `-apple-system, BlinkMacSystemFont, "SF Pro Text", Inter, "Segoe UI", Roboto, sans-serif` with `ui-monospace, "SF Mono", Menlo, monospace` for hashes, feature names and timestamps. Every number uses tabular figures (`font-variant-numeric: tabular-nums` on the body), so columns of figures line up and counters do not jitter as they change.

| Role | Size | Weight | Tracking |
| --- | --- | --- | --- |
| Page title | 28 px | 650 | -0.02em |
| KPI numeral | 34 px (28 px on phones) | 600 | -0.02em |
| Card heading | 15 px | 600 | -0.005em |
| Body | 14 px | 400 | 0 |
| Feed and tables | 13 px | 400 | 0 |
| Labels and captions | 12 px | 400 to 500 | +0.01em |
| Tags (UNVALIDATED, DEMO) | 11 to 12 px | 600 to 700 | +0.04em |

Large text is tightened and small text is opened slightly, following the platform's own tracking tables.

## Space, radius, motion

- Spacing follows an 8-point grid: 4, 8, 12, 16, 24, 32 and 48 px.
- Radius: 12 px for cards and the KPI strip, 10 px for widgets (Streamlit `baseRadius`), 6 px for tags, 3 px for bars and class swatches.
- Motion has its own document: [motion.md](motion.md) holds the principles, the tokens and one row per animation. In short: 120, 220 and 340 ms, a strong ease-out for anything entering, a strong ease-in-out for movement, one critically damped spring for settling bars, and nothing animated from the keyboard.
- `prefers-reduced-motion: reduce` turns movement into short fades and the Field into a static grid. `prefers-reduced-transparency: reduce` makes the glass solid.

## Structure

- The status bar is translucent (18 px blur, 160% saturation) and sticky under the top navigation, with a solid fallback where `backdrop-filter` is not supported. It shows source, bundle name and version, run state and, for demo bundles, DEMO DATA, NOT RESULTS.
- Focus is always visible: a 2 px teal outline with a 2 px offset, shown instantly.
- Glass: the status bar, top navigation, cards, KPI strip and feed are translucent over the Field with a solid fallback. Glass never sits on glass.
- The status bar ends with the Effects control (Auto, Full, Calm, Off) and a one-line legend for the Field. Without JavaScript it says "Effects limited" and a CSS grid stands in for the Field.
- At 390 px wide the KPI strip becomes two columns, the feed drops the bar and badge columns, and columns stack.
- Streamlit's toolbar is reduced with `toolbarMode = "minimal"`. Custom CSS is one file with few Streamlit selectors: the keyed status container and its layout wrapper, `.block-container`, `h1` and `body`.
- Charts use Altair (it ships with Streamlit) with transparent backgrounds and the tokens above.

## Review log

Screenshots were taken in the desktop app's built-in browser at 1440x900 and 390x844 in light and dark, with the demo bundle.

1. First pass: the pulse strip did not render because `st.html` strips inline SVG; it was rebuilt from plain elements. The class probability chart dropped two axis labels and feature names were cut off; label overlap and length limits were fixed. The status bar showed "vdemo"; it now reads "version demo".
2. Second pass: on a phone the status bar scrolled away because the sticky rule sat on a wrapper only as tall as itself; the rule moved to the parent layout wrapper. The product name is hidden below 640 px so the status bar fits in two lines. The Drift legend showed "baseline" before one existed; it now lists only references that have data.
3. Motion upgrade, first pass (dark, 1440x900, replay at 100x): particles passed behind feed text, so the feed became a glass card; the Alerts tile glow read as a hard selection box and became a soft inner glow; the legend wrapped the status bar and was shortened; unfamiliar halos grew too large and were reduced.
4. Motion upgrade, second pass (light, frame strips 60 ms apart): the status bar still wrapped, so the legend now truncates instead; alert flights ended behind the glass KPI tile and now travel on a small canvas above the cards; the detail panel was checked opening from the chosen row.
