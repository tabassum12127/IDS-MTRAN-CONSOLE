import numpy as np

from idsc.core.schema import Prediction
from idsc.service.baseline import BaselineRecorder
from idsc.service.pipeline import DriftWatch, Pipeline, drift_rows
from idsc.store.sqlite import Store
from tests.conftest import make_event


def test_baseline_sets_the_999th_percentile_and_counts_old_alerts():
    rec = BaselineRecorder(minutes=0.0, min_records=10, old_threshold=0.5)
    scores = np.linspace(0, 0.6, 1000)
    events = [make_event(i) for i in range(1000)]
    rec.add(
        events,
        [
            Prediction(e.event_id, "m", {}, "normal", float(s), 0, [], 1)
            for e, s in zip(events, scores, strict=True)
        ],
    )
    assert rec.progress() == 1.0
    result = rec.finish()
    assert abs(result.threshold - np.percentile(scores, 99.9)) < 1e-9
    assert result.alerts_at_old_threshold == int(np.sum(scores >= 0.5))
    assert "serror_rate" in result.reference


def test_pipeline_adopts_baseline_threshold(lite_bundle):
    p = Pipeline(lite_bundle, Store())
    p.recorder = BaselineRecorder(0.0, 5, p.threshold)
    p.process([make_event(i) for i in range(20)])
    p.finish_baseline()
    assert p.recorder is None and p.threshold == p.baseline.threshold


def test_drift_rows_rank_by_psi(lite_bundle):
    recent = [make_event(i, serror_rate=1.0).features for i in range(300)]
    rows = drift_rows(lite_bundle, recent, None)
    assert len(rows) == 10 and rows[0]["psi_training"] >= rows[-1]["psi_training"]


def test_drift_warning_needs_a_sustained_major_change():
    w = DriftWatch(sustain_s=60)
    assert not w.update(0.5, now=0)
    assert not w.update(0.5, now=30)
    assert not w.update(0.1, now=40)  # dipped below, so the clock restarts
    assert not w.update(0.4, now=50)
    assert w.update(0.4, now=111)
