import json

import pytest

from idsc.core.schema import FEATURE_SETS, IdscError
from idsc.streams.pcap import pcap_to_events
from tests.streams.benign_pcap import CLIENT, SERVER, benign_pcap

KEY = b"k" * 32
VOCAB = ["http", "domain_u", "private", "other"]


def test_benign_capture_becomes_three_connections():
    events, summary = pcap_to_events(benign_pcap(), KEY, VOCAB, "fixture.pcap")
    assert summary.packets == 12 and not summary.truncated
    by_service = {e.features["service"]: e for e in events}
    assert set(by_service) == {"http", "domain_u", "private"}
    http = by_service["http"].features
    assert (http["flag"], http["protocol_type"]) == ("SF", "tcp")
    assert http["src_bytes"] == 38 and http["dst_bytes"] == 40
    assert by_service["domain_u"].features["flag"] == "SF"
    assert by_service["private"].features["flag"] == "REJ"
    for e in events:
        assert set(e.features) == set(FEATURE_SETS["live28"])


def test_addresses_never_leave_unhashed():
    events, _ = pcap_to_events(benign_pcap(), KEY, VOCAB, "fixture.pcap")
    text = json.dumps([e.to_json() for e in events])
    assert CLIENT not in text and SERVER not in text
    assert all(e.src.startswith("h:") and len(e.src) == 14 for e in events)


def test_limits_and_bad_files():
    with pytest.raises(IdscError, match="limit"):
        pcap_to_events(benign_pcap(), KEY, VOCAB, "x", max_bytes=10)
    _, summary = pcap_to_events(benign_pcap(), KEY, VOCAB, "x", max_packets=5)
    assert summary.truncated and summary.packets == 5
    with pytest.raises(IdscError, match="not a pcap"):
        pcap_to_events(b"hello, not a capture" * 10, KEY, VOCAB, "x")
