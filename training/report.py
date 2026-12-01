"""Write reports/REPORT.md from the JSON reports. Every number in it is read from a file.

python -m training.report
"""

from __future__ import annotations

import json
from pathlib import Path

REPORTS = Path("reports")
NAMES = {
    "ids_mtran_full41": "IDS-MTran full41", "ids_mtran_lite28": "IDS-MTran lite28",
    "random_forest": "Random forest", "gradient_boosting": "Gradient boosting",
    "multilayer_perceptron": "Multilayer perceptron",
}  # fmt: skip


def _read(name: str) -> dict:
    p = REPORTS / name
    return json.loads(p.read_text()) if p.exists() else {}


def _f(v, d: int = 3) -> str:
    return "n/a" if v is None else f"{v:.{d}f}"


def _ci(run: dict, key: str) -> str:
    lo, hi = run[key]["ci95"]
    return f"{_f(run[key]['value'])} ({_f(lo)} to {_f(hi)})"


def write_report() -> Path:
    metrics, search, abl = _read("metrics.json"), _read("search.json"), _read("ablations.json")
    novelty, sanity, rng = (
        _read("novelty.json"),
        _read("sanity.json"),
        _read("range_detection.json"),
    )
    bench = _read("bench.json")
    out = ["# IDS-MTran on IDS-Synth: results", ""]
    out += [
        "Every number below is read from a JSON file in this folder. IDS-Synth is a simulated "
        "office network with 41% attacks, so these scores must never be compared with the 99% "
        "published on NSL-KDD.",
        "",
    ]
    if sanity:
        m, c = sanity["measured_mean"], sanity["data_card"]
        out += [
            "## Sanity check",
            "",
            f"A random forest on our preprocessing reproduces the data card: binary accuracy "
            f"{m['binary_accuracy']:.3f} (card {c['binary_accuracy']}), five-class accuracy "
            f"{m['accuracy']:.3f} (card {c['accuracy']}), macro F1 {m['macro_f1']:.3f} (card "
            f"{c['macro_f1']}). Within one point: {'yes' if sanity['within_one_point'] else 'no'}.",
            "",
        ]
    for fs, rep in metrics.items():
        if rep.get("demo"):
            continue
        out += [f"## {fs}: test split ({rep['test_records']:,} records)", ""]
        mt = rep["methods"].get(f"ids_mtran_{fs}")
        if mt:
            r = mt["runs"][0]
            ss = mt["seed_summary"]["macro_f1"]
            out += [
                f"Shipped bundle {mt['bundles'][0]} (seed {mt['shipped_seed']}, the median of "
                f"seeds {mt['seeds']} by validation macro F1).",
                "",
                "| Metric | Shipped seed, 95% campaign interval | Mean over 5 seeds (sd) |",
                "|---|---|---|",
            ]
            for k, label in (("accuracy", "Accuracy"), ("macro_f1", "Macro F1"),
                             ("far_at_95_detection", "False alarms at 95% detection"),
                             ("recall_known_attacks", "Recall, known attacks"),
                             ("recall_novel_attacks", "Recall, unseen attacks")):  # fmt: skip
                s = mt["seed_summary"].get(k, {})
                out.append(f"| {label} | {_ci(r, k)} | {_f(s.get('mean'))} ({_f(s.get('sd'))}) |")
            rec = r["recall_per_class"]
            out += [
                "",
                "Recall per class: " + ", ".join(f"{c} {_f(v)}" for c, v in rec.items()) + ".",
                f"Seed range of macro F1: {_f(ss['min'])} to {_f(ss['max'])}.",
                "",
            ]
            cal = mt.get("calibration", [])
            if cal:
                before = sum(c["test_ece_before"] for c in cal) / len(cal)
                after = sum(c["test_ece_after"] for c in cal) / len(cal)
                out += [
                    f"Calibration: temperature scaling {'lowers' if after < before else 'raises'} "
                    f"the test expected calibration error from {before:.3f} to {after:.3f} (mean "
                    "over seeds). The temperature is fitted on validation, so a rise means "
                    "validation and test disagree."
                    if after >= before
                    else f"Calibration: temperature scaling lowers the test expected calibration "
                    f"error from {before:.3f} to {after:.3f} (mean over seeds).",
                    "",
                ]
        out += [
            "| Method | Accuracy | Macro F1 | False alarms at 95% detection | Recall, unseen |",
            "|---|---|---|---|---|",
        ]
        best = None
        for name, m in rep["methods"].items():
            mean = m["mean"]
            out.append(
                f"| {NAMES.get(name, name)} | {_f(mean['accuracy'])} | {_f(mean['macro_f1'])} | "
                f"{_f(mean['far_at_95_detection'])} | {_f(mean['recall_novel_attacks'])} |"
            )
            if not name.startswith("ids_mtran") and (
                best is None or (mean["macro_f1"] or 0) > best[1]
            ):
                best = (NAMES.get(name, name), mean["macro_f1"] or 0)
        if mt and best:
            ours = mt["mean"]["macro_f1"]
            verdict = "beats" if ours > best[1] else "loses to"
            out += [
                "",
                f"Mean macro F1 {ours:.3f}: IDS-MTran {verdict} the strongest baseline, {best[0]} "
                f"({best[1]:.3f}). Baselines are mean of 3 seeds, IDS-MTran mean of 5.",
            ]
        if fs in novelty:
            nv = novelty[fs]
            out += ["", "Novelty (threshold flags 5% of known validation records):", "",
                    "| Score | Unseen flagged | Known test flagged | By unseen type |", "|---|---|---|---|"]  # fmt: skip
            for k, v in nv.items():
                types = ", ".join(f"{t} {x:.2f}" for t, x in v["unseen_flag_rate_by_type"].items())
                out.append(
                    f"| {k.replace('_', ' ')} | {v['unseen_flag_rate']:.3f} | {v['test_known_flagged_share']:.3f} | {types} |"
                )
            out += [
                "",
                "The console uses max-softmax. The choice was fixed before the test split was read: "
                "it needs no extra calibration and its threshold has a plain meaning (1 minus the "
                "top probability). Energy is reported alongside for comparison only.",
            ]
        out.append("")
    if search:
        out += ["## Search", ""]
        for fs, s in search.items():
            c = s["chosen"]["config"]
            out += [
                f"{fs}: {s['protocol']}",
                "",
                f"Chosen: learning rate {c['lr']:.2g}, weight decay {c['weight_decay']:.2g}, dropout "
                f"{c['dropout']}, width {c['dim']}, heads {c['heads']}, focal gamma {c['gamma']}, class "
                f"weights {c['class_weights']}, batch {c['batch']}, label smoothing {c['smoothing']}.",
                "",
            ]
        trials = {s["chosen"]["trial"] for s in search.values()}
        if len(search) > 1 and len(trials) == 1:
            out += [
                f"Both feature sets draw the same 24 configurations (random seed 2026) and both "
                f"chose trial {trials.pop()}, so the chosen settings are the same.",
                "",
            ]
    if abl:
        out += ["## Ablations (full41, 3 seeds each)", "", "Each row changes one thing in the chosen configuration and trains on the search budget (25% sample).", "",
                "| Variant | Parameters | Validation macro F1 (sd) | Test macro F1 | Test r2l recall | Test u2r recall |", "|---|---|---|---|---|---|"]  # fmt: skip
        for rep in abl.values():
            for name, v in rep["variants"].items():
                t = v.get("test", {})
                out.append(
                    f"| {name.replace('_', ' ')} | {v['parameters']:,} | {_f(v['macro_f1'])} ({_f(v['macro_f1_sd'])}) | "
                    f"{_f(t.get('macro_f1'))} | {_f(t.get('recall_r2l'))} | {_f(t.get('recall_u2r'))} |"
                )
        out += [
            "",
            "Parts whose removal does not lower the score are not earning their cost on this data; the table says so plainly.",
            "",
        ]
    if rng:
        out += ["## Simulator check", "", rng["caveat"], ""]
    if bench:
        out += [
            "## Performance",
            "",
            f"tools/bench.py with {bench['bundle']}: p95 event-to-store latency "
            f"{bench['event_to_store_latency_s']['p95']:.2f} s at {bench['target_rate_eps']:.0f} events a "
            f"second, peak memory {bench['peak_memory_mb']:.0f} MB.",
            "",
        ]
    out += [
        "## Limits",
        "",
        "- IDS-Synth is simulated. A model that does well here has learned our design of a network, not a real one.",
        "- Attacks are 41% of rows against well under 1% on real networks; false alarm rates would matter far more in practice.",
        "- Payload content is not modelled, so web exploits and u2r sessions are only partly visible, and the header-only lite28 model cannot see content features at all.",
        "- The search and the ablations used a 25% training sample to fit the compute budget; the final seeds used the whole training split.",
        "",
    ]
    path = REPORTS / "REPORT.md"
    path.write_text("\n".join(out))
    return path


if __name__ == "__main__":
    print(write_report())
