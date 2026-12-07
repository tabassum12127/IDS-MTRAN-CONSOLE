"""Tiny hand-written benign captures for the sensor tests, written to a temporary folder.

Every packet is built in memory with dpkt and saved to a file. Nothing is ever sent.
The expected values beside each connection are worked out by hand from the packets below.
"""

from __future__ import annotations

import socket
import struct
from pathlib import Path

import dpkt

T0 = 1_764_410_400.0
CLIENT, SERVER, RESOLVER = "10.1.0.10", "10.1.0.20", "10.1.0.1"
CLIENT6, SERVER6 = "fd00::10", "fd00::20"
LOOPBACK = "127.0.0.1"
ADDRESSES = [CLIENT, SERVER, RESOLVER, CLIENT6, SERVER6, LOOPBACK]
S, A, F, R = dpkt.tcp.TH_SYN, dpkt.tcp.TH_ACK, dpkt.tcp.TH_FIN, dpkt.tcp.TH_RST


def write_pcap(path: Path, frames: list[tuple[float, bytes]], linktype: int = 1,
               snaplen: int = 128) -> Path:  # fmt: skip
    """Write classic pcap records, cutting each frame at snaplen like tcpdump -s does."""
    out = [struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, snaplen, linktype)]
    for ts, frame in frames:
        cut = frame[:snaplen]
        sec, usec = int(ts), round((ts - int(ts)) * 1e6)
        out.append(struct.pack("<IIII", sec, usec, len(cut), len(frame)) + cut)
    path.write_bytes(b"".join(out))
    return path


def _ip(src: str, dst: str, l4, proto: int) -> bytes:
    if ":" in src:
        ip6 = dpkt.ip6.IP6(src=socket.inet_pton(socket.AF_INET6, src),
                           dst=socket.inet_pton(socket.AF_INET6, dst), nxt=proto, hlim=64,
                           data=l4)  # fmt: skip
        ip6.plen = len(bytes(l4))
        return bytes(ip6)
    ip = dpkt.ip.IP(src=socket.inet_aton(src), dst=socket.inet_aton(dst), p=proto, data=l4)
    ip.len = len(ip)
    return bytes(ip)


def eth(src: str, dst: str, l4, proto: int) -> bytes:
    ethertype = 0x86DD if ":" in src else 0x0800
    return b"\x04" * 6 + b"\x02" * 6 + struct.pack("!H", ethertype) + _ip(src, dst, l4, proto)


def tcp(src, dst, sport, dport, flags, payload=b"", link=eth) -> bytes:
    l4 = dpkt.tcp.TCP(sport=sport, dport=dport, flags=flags, data=payload)
    return link(src, dst, l4, dpkt.ip.IP_PROTO_TCP)


def udp(src, dst, sport, dport, payload) -> bytes:
    return eth(src, dst, dpkt.udp.UDP(sport=sport, dport=dport, data=payload), dpkt.ip.IP_PROTO_UDP)


def icmp(src, dst, kind, data) -> bytes:
    l4 = dpkt.icmp.ICMP(type=kind, data=dpkt.icmp.ICMP.Echo(id=1, seq=1, data=data))
    return eth(src, dst, l4, dpkt.ip.IP_PROTO_ICMP)


def loop(src, dst, l4, proto) -> bytes:
    return struct.pack("<I", 2) + _ip(src, dst, l4, proto)  # DLT_NULL: address family, host order


# Connection key (client port) to the hand-computed result.
EXPECTED = {
    50000: dict(service="http", flag="SF", duration=1, src_bytes=40, dst_bytes=300),
    50010: dict(service="http", flag="SF", duration=0, src_bytes=0, dst_bytes=0),
    50001: dict(service="private", flag="REJ", duration=0, src_bytes=0, dst_bytes=0),
    50002: dict(service="ssh", flag="S0", duration=1, src_bytes=0, dst_bytes=0),
    53000: dict(service="domain_u", flag="SF", duration=0, src_bytes=30, dst_bytes=46),
    0: dict(service="eco_i", flag="SF", duration=0, src_bytes=56, dst_bytes=56),
    50003: dict(service="http_443", flag="SF", duration=1, src_bytes=100, dst_bytes=500),
    50004: dict(service="http", flag="RSTO", duration=0, src_bytes=0, dst_bytes=1400),
}
EXPECTED_SKIPPED = {"not IP": 1, "other protocol": 1}


def office(path: Path) -> Path:
    """Ethernet capture: every connection kind in EXPECTED plus two frames the sensor skips."""
    t = T0
    arp = b"\xff" * 6 + b"\x02" * 6 + b"\x08\x06" + b"\x00" * 28
    hop_by_hop = eth(CLIENT6, SERVER6, b"\x3a\x00" + b"\x00" * 6, 0)  # IPv6 option header
    frames = [
        # 50000: a web fetch with a clean close; the request is 40 bytes, the answer 300.
        (t + 0.00, tcp(CLIENT, SERVER, 50000, 80, S)),
        (t + 0.01, tcp(SERVER, CLIENT, 80, 50000, S | A)),
        (t + 0.02, tcp(CLIENT, SERVER, 50000, 80, A)),
        (t + 0.03, tcp(CLIENT, SERVER, 50000, 80, A, b"G" * 40)),
        # 50010 starts after 50000 but finishes first: the reorder buffer puts it second.
        (t + 0.20, tcp(CLIENT, SERVER, 50010, 80, S)),
        (t + 0.21, tcp(SERVER, CLIENT, 80, 50010, S | A)),
        (t + 0.30, tcp(CLIENT, SERVER, 50010, 80, F | A)),
        (t + 0.40, tcp(SERVER, CLIENT, 80, 50010, F | A)),
        (t + 0.50, tcp(SERVER, CLIENT, 80, 50000, A, b"H" * 300)),
        (t + 1.20, tcp(CLIENT, SERVER, 50000, 80, F | A)),
        (t + 1.30, tcp(SERVER, CLIENT, 80, 50000, F | A)),
        (t + 1.31, tcp(CLIENT, SERVER, 50000, 80, A)),  # late ACK after the close: ignored
        # 50001: refused.
        (t + 2.000, tcp(CLIENT, SERVER, 50001, 8081, S)),
        (t + 2.001, tcp(SERVER, CLIENT, 8081, 50001, R | A)),
        # 50002: never answered, one retransmission a second later.
        (t + 3.0, tcp(CLIENT, SERVER, 50002, 22, S)),
        (t + 4.0, tcp(CLIENT, SERVER, 50002, 22, S)),
        # 53000: a name lookup.
        (t + 5.00, udp(CLIENT, RESOLVER, 53000, 53, b"\x00" * 30)),
        (t + 5.02, udp(RESOLVER, CLIENT, 53, 53000, b"\x00" * 46)),
        # ICMP echo request and reply with 56 data bytes.
        (t + 6.00, icmp(CLIENT, RESOLVER, 8, b"p" * 56)),
        (t + 6.01, icmp(RESOLVER, CLIENT, 0, b"p" * 56)),
        # 50003: IPv6 web fetch over 443.
        (t + 7.00, tcp(CLIENT6, SERVER6, 50003, 443, S)),
        (t + 7.01, tcp(SERVER6, CLIENT6, 443, 50003, S | A)),
        (t + 7.02, tcp(CLIENT6, SERVER6, 50003, 443, A, b"q" * 100)),
        (t + 7.50, tcp(SERVER6, CLIENT6, 443, 50003, A, b"r" * 500)),
        (t + 8.00, tcp(CLIENT6, SERVER6, 50003, 443, F | A)),
        (t + 8.01, tcp(SERVER6, CLIENT6, 443, 50003, F | A)),
        # 50004: the server's 1400-byte answer is cut at 128 bytes; its length still counts.
        (t + 9.00, tcp(CLIENT, SERVER, 50004, 80, S)),
        (t + 9.01, tcp(SERVER, CLIENT, 80, 50004, S | A)),
        (t + 9.02, tcp(SERVER, CLIENT, 80, 50004, A, b"x" * 1400)),
        (t + 9.50, tcp(CLIENT, SERVER, 50004, 80, R)),
        (t + 9.60, arp),
        (t + 9.70, hop_by_hop),
    ]
    return write_pcap(path, frames)


def loopback(path: Path) -> Path:
    """Loopback (DLT_NULL) capture of one local web request to port 8501."""

    def lo(src, dst, sport, dport, flags, payload=b""):
        return tcp(src, dst, sport, dport, flags, payload, link=loop)

    t = T0
    frames = [
        (t + 0.00, lo(LOOPBACK, LOOPBACK, 51000, 8501, S)),
        (t + 0.01, lo(LOOPBACK, LOOPBACK, 8501, 51000, S | A)),
        (t + 0.02, lo(LOOPBACK, LOOPBACK, 51000, 8501, A, b"g" * 20)),
        (t + 0.03, lo(LOOPBACK, LOOPBACK, 8501, 51000, A, b"h" * 60)),
        (t + 0.04, lo(LOOPBACK, LOOPBACK, 51000, 8501, F | A)),
        (t + 0.05, lo(LOOPBACK, LOOPBACK, 8501, 51000, F | A)),
    ]
    return write_pcap(path, frames, linktype=0)


def wifi_radio(path: Path) -> Path:
    """Three frames with link type 105 (802.11 radio frames), which the sensor does not read."""
    return write_pcap(path, [(T0 + i, b"\x08\x00" + b"\x00" * 40) for i in range(3)], linktype=105)
