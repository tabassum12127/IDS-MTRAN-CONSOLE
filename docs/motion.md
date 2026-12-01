# Motion

How the console moves, and why. Read this before adding or changing any animation. The values live in `idsc/ui/style.css` (CSS custom properties) and `idsc/ui/fx/` (the grid, the Stream Viewport and the data-driven motion).

## Principles

1. **Motion answers a question or it does not exist.** Every animation names its purpose: feedback, state, origin or preventing a jarring change. "It looks nice" is not a purpose for anything the viewer sees often.
2. **Fast to respond, quiet to settle.** Input gets visible feedback within 100 ms. Things that enter ease out; things already on screen ease in and out. The browser's plain `ease` is used only for colour changes.
3. **Frequency decides volume.** Anything the viewer triggers hundreds of times, anything driven by the keyboard, and anything that updates many times a second gets no flourish. Rare moments (an alert landing, opening a detail) may be richer.
4. **The data is never decorated into a lie.** A particle is one real scored event. Nothing is invented to make the screen look busy. When the Field samples normal traffic, the legend says so.
5. **Every animation can be interrupted.** Web Animations and transitions start from what is on screen; nothing waits for a previous animation to finish.
6. **Transform and opacity** on the page itself, so motion stays on the compositor. The exceptions, each with a reason, are in the table below.
7. **Reduced motion means gentler, not broken.** Under `prefers-reduced-motion: reduce` movement becomes a short fade or nothing, and the Field shows the static grid only.

## Tokens

| Token | Value | Use |
| --- | --- | --- |
| `--idsc-dur-fast` | 120 ms | Press feedback, colour changes |
| `--idsc-dur-base` | 220 ms | Entrances, number tweens, the selector thumb, bar reveals |
| `--idsc-dur-slow` | 340 ms | The Model page draw-on (once per visit) |
| `--idsc-ease-out` | `cubic-bezier(0.23, 1, 0.32, 1)` | Entering and responding |
| `--idsc-ease-in-out` | `cubic-bezier(0.77, 0, 0.175, 1)` | Movement of something already on screen |
| `--idsc-spring` | a critically damped spring sampled into a CSS `linear()` curve; settles in about 400 ms with no overshoot | Settling bars to new values |
| `linear` | | Only for continuous things: the pulse strip scroll and the grid sweep |

## Release v2: the grid and the Stream Viewport

The full-page particle Field is gone (ADR 0012). The page background is only the grid; every particle now lives inside the framed Stream Viewport, where it is one scored event. Rows below marked v2 replace the Field rows for particles, tint, flights and motes.

## The Field in one paragraph (release 1, kept for history)

A canvas layer behind the whole app. A square grid (48 px cells, line opacity at most 0.06) is drawn once to its own canvas and only redrawn on resize or a theme change. Light moves across it: a soft sweep every 14 seconds, a ripple where an alert crosses the scoring line, a pulse from the Start button and a glow under a mouse pointer. Each scored event becomes one particle that enters at the left edge in its destination's lane (24 lanes, a hash of the hashed destination address), drifts right through a gentle flow, and takes its class colour as it crosses a faint scoring line at 35% of the width. An alert then arcs to the Alerts tile. While no source runs, 36 grey motes drift instead, and the legend says "ambient, not data".

## Animations

One row per animation. Gate is the answer to "should this animate at all?", decided before writing it.

| Element | Purpose | Frequency | Properties | Curve | Duration | Gate |
| --- | --- | --- | --- | --- | --- | --- |
| Grid | Structure for the Field | Static | none, drawn once | | | Yes, static |
| Grid sweep | Ambient life while idle and running | Every 14 s | light masked to grid lines (canvas) | sine envelope over a linear pass | 4.2 s | Yes: passive, dim, off under reduced motion |
| Pointer parallax | Depth | Continuous, fine pointers, Full mode | grid canvas `transform`, at most 6 px | exponential ease, time constant 300 ms | | Yes, decorative, fine pointers only |
| Pointer glow and repulsion | The field answers the hand | Continuous, fine pointers | canvas | eased force within 120 px | | Yes, fine pointers only |
| Particle | One scored event | Up to 30 a second for normal traffic, every alert, flag and attack | canvas, pre-rendered sprites | drag toward a smooth flow field | 6 to 9 s life | Yes: this is the data |
| Class tint at the scoring line | State: the model has scored it | Per particle | sprite cross-fade (canvas) | linear | 300 ms | Yes |
| Alert ripple | Marks an alert at the moment of scoring | Per alert | light on grid (canvas) | ease-out | 1.3 s | Yes, passive and faint |
| Unfamiliar halo | Flags novelty once | Per unfamiliar event | canvas | ease-out, one breath | 1.8 s | Yes, one breath only, never loops |
| Alert flight | Spatial: where the alert went | At most one per 150 ms | canvas above the cards | ease-out | 600 ms | Yes, rate limited |
| Alerts tile glow | Confirms the landing | Per flight; retargets instead of stacking | opacity of a pseudo-element | ease-out, peak at 15% | 600 ms | Yes, opacity only |
| Motes fade out | Shows the switch from ambience to data | Per source start | canvas alpha | exponential | under 600 ms | Yes |
| Page intensity | Live full, Alerts and Drift 35%, Model grid only | Per page change | canvas alpha | exponential, time constant 120 ms | about 360 ms | Yes |
| Start pulse | Feedback on Start, a pointer press | Rare | light ring on the grid | ease-out | 1.6 s | Yes, pointer only, never on the keyboard |
| Button press | Feedback | Tens a day | `transform: scale(0.97)` | ease-out | 120 ms | Yes, removed under reduced motion |
| Button state colours (Start and Stop swap) | State | Per start or stop | background, border and text colour | `ease` | 120 ms | Yes, colour only |
| Source selector thumb | Spatial: which source is chosen | Occasional | `transform` (FLIP) | ease-in-out | 220 ms | Yes for the pointer; instant from the keyboard |
| KPI numbers (events scored, unfamiliar, skipped) | State: how much changed | Once a second | text | ease-out | 220 ms | Yes, a plain count with no flourish |
| Events per second, median latency | | Once a second | none | | | No: rates jitter; tweening them is noise |
| Alerts counter | State, and it changes rarely | When alerts arrive | `transform` of changed digits only | ease-out, 30 ms right to left | 220 ms | Yes, odometer |
| Feed rows | Shows arrivals | Below 10 new rows a second only | `opacity`, `transform` (6 px) | ease-out, stagger 34 ms times square root of index | 220 ms | Yes while slow; above 10 a second rows just update |
| Alert row bloom | "This one needs a look" | At most 3 alerts per update | `opacity` of a pseudo-element with a 1 px coral edge | ease-out, peak at 15% | 600 ms | Yes, gated by count |
| Pulse strip | Signature: the score of the last 300 events | Scrolls during each one-second tick | canvas | linear (continuous) | one tick | Yes; jumps when more than 150 events arrive in a tick |
| Alert detail panel | Spatial: opens from the chosen row | Per selection | `opacity`, `transform` from the row's height | ease-out | 260 ms | Yes for the pointer; instant from the keyboard |
| Occlusion bars | Draw the explanation | Per selection | `clip-path` reveal | ease-out, 30 ms stagger | 220 ms | Yes; clip-path because a bar must not grow from zero scale |
| Drift bars | State: how far each feature moved | Every 5 s | `transform: scaleX` | spring | about 400 ms | Yes |
| Drift banner | Prevents a jarring change | Rare | `opacity`, `transform` (6 px) | ease-out | 220 ms in, 160 ms out | Yes; the exit uses a short-lived copy because Streamlit removes the node |
| Model draw-on (recall bars, reliability diagram) | Explanation, once per visit | Rare | `clip-path` reveal | ease-out | 340 ms | Yes, once per visit |
| Page change | Prevents a jarring change | Per navigation | `opacity`, `transform` (8 px) | ease-out | 240 ms | Yes for the pointer; instant from the keyboard |
| Card hover lift | | | | | | No: the cards are not clickable, so a lift would promise an action that does not exist |
| Focus ring | | Every Tab press | | | | No: it follows the keyboard, so it appears instantly and always stays visible |
| Loading | | Bounded waits | Streamlit's own calm skeleton blocks and the PCAP progress bar | | | No new spinners |

## Budgets and modes

- At most 3 ms of the layer's JavaScript per frame at 1440x900 with 600 particles. Measured in headless Chromium: 0.22 ms with live data and 0.31 ms near the 600 cap, at 60 frames a second.
- Device pixel ratio capped at 2. Typed arrays and object pools: the frame loop allocates nothing. Glow sprites are drawn once per class and theme.
- The loop stops on a hidden tab, when the layer is off screen and in Off mode.
- Adaptive quality: if the average of 30 frames is over 20 ms, links go first, then half the particles. Quality returns slowly once frames are fast again.
- Modes: Full; Calm (half the particles, no links, no parallax); Off (static grid only). Defaults: Full on fine pointers, Calm on touch and screens under 720 px, Off under reduced motion or Save-Data. The Effects control in the status bar overrides this and is remembered in the browser.
- The particles trail the numbers by about three seconds, because each one travels to the scoring line before it is tinted. The numbers are always the truth.

## Decisions where the first design and the motion rules disagree

- Focus rings: the first design had a subtle animated focus ring; keyboard-driven changes never animate. The ring appears instantly.
- Card hover lift: the first design had one; hover motion is gated on purpose, and these cards are not interactive. No lift.
- Occlusion bars: the first design had bars that grow; nothing grows from zero scale. They are revealed with a clip instead.
- Durations over 300 ms: the drift spring (about 400 ms), the Model draw-on (340 ms) and the two opacity-only highlights (600 ms) are kept, each for the reason in the table.
- The ambient Field follows the budgets above rather than the interface rules, because it is passive, cheap and dimmed away from the Live page.
- DOM motion uses transform and opacity, with `clip-path` for two reveals and a text tween for counts. Both are named in the table.

## Fixed on the way

- `pytest -q` failed outside `python -m pytest` because the repository root was not on the import path. `pyproject.toml` now sets `pythonpath = ["."]` for pytest.
- Feed rows were indented by Streamlit's default list margin, so the row dividers did not line up with the feed's top border. The rows now have no margin.
- White text on the dark theme's teal Start button was below 4.5 to 1. Primary buttons now use dark ink in the dark theme.
- The score bars in the feed had a `width` transition that never ran, because Streamlit rebuilds the rows every second. It was removed.


### Release v2 rows (gated with /animate)

| Element | Purpose | Frequency | Properties | Curve | Duration | Gate |
| --- | --- | --- | --- | --- | --- | --- |
| Grid luminance waves (v2) | Quiet sign the console is alive | Continuous, redrawn at most 15 times a second (8 in Calm) | grid canvas, light masked to the lines | smooth value noise, very slow | continuous | Yes: background only, faint, Off under reduced motion and in Off mode |
| Grid parallax (v2) | Depth | Continuous, fine pointers, Full only | canvas `transform`, at most 6 px | exponential, time constant 300 ms | | Yes, fine pointers only |
| Viewport edge glow (v2) | State: an alert landed | At most once a second | light on the grid around the viewport | sine rise, linear fall | 1.4 s | Yes, rate limited, none under reduced motion |
| Particle travel (v2) | The data itself: one scored event from origin to outcome | Up to 60 a second, then clusters | canvas sprites, position as a pure function of time | linear along the lane, ease-out into the bin | 4.2 s at 1x | Yes: this is the data; Off shows the table |
| Velocity trail (v2) | Direction of travel | Per particle, Full mode, quality 0 | two ghost sprites | | | Yes; first to go under load |
| Depth layers (v2) | Separates a dense stream | Per particle | size, alpha, up to 3 px pointer parallax | exponential | | Yes, Full and fine pointers only |
| Band colour transition (v2) | State: the model has scored it | Per particle | sprite cross-fade over 30 px past the band | linear | about 300 ms at 1x | Yes |
| Glow layer (v2) | Marks attacks | Attack and cluster particles | one additive sprite (dark theme) | | | Yes, one extra layer at most, dropped at quality 2 |
| Unfamiliar halo (v2) | Flags novelty | Per unfamiliar particle | dashed ring, one breath | ease-out | over 60% of the lane | Yes, never loops |
| Cluster particle (v2) | Keeps the whole stream visible above 60 a second | Per lane, bin and origin per tick | larger sprite and an x37 label | as a particle | as a particle | Yes |
| Lane heat (v2) | State: a burst is running along this lane | Per particle crossing the band | lane line width and alpha (canvas) | exponential decay, time constant 1.2 s | | Yes |
| Outcome bin settle (v2) | Feedback: an event landed here | At most once per 600 ms per bin | `transform: scale(1.02)` | ease-out | 200 ms | Yes, near-imperceptible because it is frequent; none under reduced motion |
| Outcome counters (v2) | State: how many | Every frame while changing | text | critically damped spring, no overshoot | about 450 ms | Yes; instant under reduced motion and Off |
| Origin launch pulse (v2) | Spatial: where the new stream starts | Per new origin (rare) | `opacity` and `transform` of a pseudo-element ring | ease-out | 600 ms | Yes, rare; none under reduced motion |
| Campaign fade (v2) | State: the origin went quiet | 8 s after its last event | chip `opacity` to 40% | `ease` | 340 ms | Yes, opacity only |
| Alert flight (v2) | Spatial: where the alert went | At most one per 150 ms, at most 6 in the air, Live page only | `transform` of one small dot (WAAPI) | ease-out | 600 ms | Yes, rate limited |
| Viewport buttons and chips (v2) | Feedback | Tens a day | `transform: scale(0.97)` | ease-out | 120 ms | Yes, removed under reduced motion |
| About pipeline step light (v2) | Explanation: the order of the pipeline | Loops on the About page only | `opacity` of an outline | ease-in-out | 7.2 s cycle | Yes: explanatory page, opacity only, none under reduced motion and in print |
| Speed, pause, rewind, table (v2) | | On demand | none: instant | | | No animation: these are controls, not content |
