import dataclasses

from idsc.service.pipeline import Pipeline, replay_source
from idsc.service.runner import Runner
from idsc.store.sqlite import Store
from idsc.streams.replay import pace
from tests.conftest import make_event


def make_runner(bundle, settings, **kw):
    settings = dataclasses.replace(settings, **kw)
    store = Store(store_max=settings.store_max)
    return Runner(Pipeline(bundle, store), settings), store


def test_run_once_scores_batches_of_at_most_64(lite_bundle, settings):
    runner, store = make_runner(lite_bundle, settings)
    runner.source = pace([make_event(0) for _ in range(150)])
    sizes = []
    while not (runner.source.done and not runner.queue):
        sizes.append(runner.run_once(flush=True))
    assert max(sizes) == 64 and sum(sizes) == 150
    assert store.count() == 150 and runner.scored == 150 and runner.labelled == 150


def test_full_queue_drops_oldest_and_counts_them(lite_bundle, settings):
    runner, store = make_runner(lite_bundle, settings, queue_max=100)
    events = [make_event(i) for i in range(130)]
    runner.submit(events)
    assert runner.skipped == 30 and len(runner.queue) == 100
    assert runner.queue[0].event_id == events[30].event_id
    while runner.queue:
        runner.run_once(flush=True)
    assert runner.scored == 100


def test_replay_source_runs_end_to_end(lite_bundle, settings):
    runner, store = make_runner(lite_bundle, settings)
    runner.source, runner.speed = replay_source(settings, "live28"), 1e6
    for _ in range(5):
        runner.run_once(flush=True)
    assert runner.scored > 0 and 0 <= runner.correct <= runner.labelled
    assert runner.state == "stopped"


def test_thread_start_and_stop(lite_bundle, settings):
    runner, _ = make_runner(lite_bundle, settings)
    runner.start(pace([make_event(0)]), "test")
    runner.thread.join(timeout=5)
    assert runner.scored == 1 and runner.state == "finished"
