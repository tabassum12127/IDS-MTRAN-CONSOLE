import json

from idsc.streams.live import TailSource, load_recorded
from idsc.streams.privacy import hash_address, load_key
from idsc.streams.replay import MAX_GAP_S, load_replay, pace
from tests.conftest import ROOT, make_event


def test_tail_reads_only_complete_new_lines(tmp_path):
    path = tmp_path / "events.jsonl"
    src = TailSource(path)
    assert src.poll(0) == []
    lines = [json.dumps(make_event(i).to_json()) for i in range(3)]
    path.write_text(lines[0] + "\n" + lines[1] + "\n" + lines[2][:20])
    assert len(src.poll(0)) == 2
    with path.open("a") as f:
        f.write(lines[2][20:] + "\nnot json\n")
    assert len(src.poll(0)) == 1 and src.bad_lines == 1
    assert not src.done


def test_recorded_session_is_paced(tmp_path):
    path = tmp_path / "rec.jsonl"
    path.write_text("\n".join(json.dumps(make_event(i).to_json()) for i in (0, 1, 30)))
    src = load_recorded(path)
    assert [round(o, 1) for o, _ in src.items] == [0.0, 1.0, 1.0 + MAX_GAP_S]


def test_replay_sample_loads_with_labels_and_capped_gaps():
    src = load_replay(ROOT / "sample_data/replay_sample.csv", "live28", b"k" * 32)
    offsets = [o for o, _ in src.items]
    assert len(src.items) <= 8000
    assert all(0 <= b - a <= MAX_GAP_S + 1e-9 for a, b in zip(offsets, offsets[1:], strict=False))
    assert all(e.label is not None and e.src.startswith("h:") for _, e in src.items[:50])
    assert src.poll(0.0) and not src.done


def test_pace_and_poll():
    src = pace([make_event(2), make_event(0)])
    assert len(src.poll(0.0)) == 1 and len(src.poll(5.0)) == 1 and src.done


def test_keyed_hash(tmp_path):
    key = load_key(tmp_path / "key")
    assert load_key(tmp_path / "key") == key
    h = hash_address("10.0.0.1", key)
    assert h.startswith("h:") and len(h) == 14 and h != hash_address("10.0.0.1", b"other")
