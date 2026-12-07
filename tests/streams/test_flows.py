import pytest

from idsc.streams.flows import FlowTable, Packet, service_for


def run(packets):
    table = FlowTable()
    done = []
    for p in packets:
        done += table.add(p)
    return done + table.flush()


def pkt(t, outbound, **flags):
    a, b = ("10.0.0.1", 40000), ("10.0.0.2", 80)
    (src, sp), (dst, dp) = (a, b) if outbound else (b, a)
    return Packet(t, src, dst, sp, dp, "tcp", flags.pop("size", 0), **flags)


@pytest.mark.parametrize(
    ("packets", "flag"),
    [
        ([pkt(0, True, syn=True)], "S0"),
        ([pkt(0, True, syn=True), pkt(0.1, False, rst=True, ack=True)], "REJ"),
        (
            [
                pkt(0, True, syn=True),
                pkt(0.1, False, syn=True, ack=True),
                pkt(0.2, True, fin=True),
                pkt(0.3, False, fin=True),
            ],
            "SF",
        ),
        ([pkt(0, True, syn=True), pkt(0.1, False, syn=True, ack=True)], "S1"),
        (
            [pkt(0, True, syn=True), pkt(0.1, False, syn=True, ack=True), pkt(0.2, True, fin=True)],
            "S2",
        ),
        (
            [
                pkt(0, True, syn=True),
                pkt(0.1, False, syn=True, ack=True),
                pkt(0.2, False, fin=True),
            ],
            "S3",
        ),
        (
            [pkt(0, True, syn=True), pkt(0.1, False, syn=True, ack=True), pkt(0.2, True, rst=True)],
            "RSTO",
        ),
        (
            [
                pkt(0, True, syn=True),
                pkt(0.1, False, syn=True, ack=True),
                pkt(0.2, False, rst=True),
            ],
            "RSTR",
        ),
        ([pkt(0, True, syn=True), pkt(0.1, True, rst=True)], "RSTOS0"),
        ([pkt(0, True, syn=True), pkt(0.1, True, fin=True)], "SH"),
        ([pkt(0, True, ack=True)], "OTH"),
    ],
)
def test_kdd_flags(packets, flag):
    (flow,) = run(packets)
    assert flow.flag() == flag


def test_bytes_each_way_and_duration():
    (flow,) = run(
        [
            pkt(0, True, syn=True),
            pkt(1, False, syn=True, ack=True),
            pkt(2, True, size=100),
            pkt(3.5, False, size=700),
            pkt(4, True, fin=True),
            pkt(4.2, False, fin=True),
        ]
    )
    assert (flow.src_bytes, flow.dst_bytes) == (100, 700)
    assert int(flow.last - flow.start) == 4


def test_idle_flows_expire():
    table = FlowTable()
    table.add(Packet(0, "a", "b", 1, 53, "udp", 10))
    done = table.add(Packet(100, "c", "d", 2, 53, "udp", 10))
    assert len(done) == 1 and done[0].src == "a"


def test_services_from_port_table():
    assert service_for("tcp", 80, -1) == "http"
    assert service_for("udp", 53, -1) == "domain_u"
    assert service_for("tcp", 50000, -1) == "private"  # the generator's rule for high ports
    assert service_for("tcp", 999, -1) == "other"
    assert service_for("udp", 443, -1) == "other"  # QUIC is not http_443
    assert service_for("tcp", 1521, -1) == "sql_net"
    assert service_for("icmp", 0, 8) == "eco_i"
    assert service_for("icmp", 0, 0) == "ecr_i"
    assert service_for("icmp", 0, 3) == "eco_i"  # the generator folds every other type here


def test_port_table_names_are_in_the_trained_vocabulary():
    import json
    from pathlib import Path

    from idsc.streams.flows import ALL_SERVICES

    root = Path(__file__).resolve().parents[2] / "models"
    for pre in root.glob("*/preprocess.json"):
        if json.loads((pre.parent / "model_card.json").read_text()).get("demo"):
            continue  # demo bundles use a random NSL-KDD style vocabulary
        vocab = json.loads(pre.read_text())["categorical"].get("service")
        if vocab:
            assert ALL_SERVICES <= set(vocab), pre


def test_long_flows_split_every_active_period_and_keep_the_handshake():
    table = FlowTable(30, 30, active_s=120)
    out = table.add(pkt(0, True, syn=True))
    out += table.add(pkt(0.1, False, syn=True, ack=True))
    for t in range(10, 250, 10):
        out += table.add(pkt(t, True, size=1))
    out += table.add(pkt(250, True, fin=True)) + table.add(pkt(250.1, False, fin=True))
    assert [f.flag() for f in out] == ["S1", "S1", "SF"]
    assert [f.start for f in out] == [0, 120, 240]
    assert sum(f.src_bytes for f in out) == 24
