"""Hand-written benign capture for tests: an HTTP fetch, a DNS lookup and a refused connection.

Built in memory with dpkt. Nothing here is ever sent on a network.
"""

from __future__ import annotations

import io
import socket

import dpkt

CLIENT, SERVER, RESOLVER = "192.168.1.10", "192.168.1.20", "192.168.1.1"


def _frame(src: str, dst: str, l4, proto: int) -> bytes:
    ip = dpkt.ip.IP(src=socket.inet_aton(src), dst=socket.inet_aton(dst), p=proto, data=l4)
    ip.len = len(ip)
    return bytes(dpkt.ethernet.Ethernet(src=b"\x02" * 6, dst=b"\x04" * 6, data=ip))


def _tcp(src, dst, sport, dport, flags, payload=b""):
    return _frame(
        src,
        dst,
        dpkt.tcp.TCP(sport=sport, dport=dport, flags=flags, data=payload),
        dpkt.ip.IP_PROTO_TCP,
    )


def benign_pcap() -> bytes:
    """Return pcap bytes for three ordinary connections."""
    S, A, F, R = dpkt.tcp.TH_SYN, dpkt.tcp.TH_ACK, dpkt.tcp.TH_FIN, dpkt.tcp.TH_RST
    request = b"GET / HTTP/1.1\r\nHost: example.test\r\n\r\n"
    response = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"
    t = 1_764_410_400.0
    frames = [
        (t + 0.00, _tcp(CLIENT, SERVER, 51000, 80, S)),
        (t + 0.01, _tcp(SERVER, CLIENT, 80, 51000, S | A)),
        (t + 0.02, _tcp(CLIENT, SERVER, 51000, 80, A)),
        (t + 0.03, _tcp(CLIENT, SERVER, 51000, 80, A, request)),
        (t + 0.05, _tcp(SERVER, CLIENT, 80, 51000, A, response)),
        (t + 0.06, _tcp(CLIENT, SERVER, 51000, 80, F | A)),
        (t + 0.07, _tcp(SERVER, CLIENT, 80, 51000, F | A)),
        (t + 0.08, _tcp(CLIENT, SERVER, 51000, 80, A)),
        (
            t + 0.50,
            _frame(
                CLIENT,
                RESOLVER,
                dpkt.udp.UDP(sport=53000, dport=53, data=b"\x00" * 30),
                dpkt.ip.IP_PROTO_UDP,
            ),
        ),
        (
            t + 0.52,
            _frame(
                RESOLVER,
                CLIENT,
                dpkt.udp.UDP(sport=53, dport=53000, data=b"\x00" * 46),
                dpkt.ip.IP_PROTO_UDP,
            ),
        ),
        (t + 1.00, _tcp(CLIENT, SERVER, 51001, 8081, S)),
        (t + 1.01, _tcp(SERVER, CLIENT, 8081, 51001, R | A)),
    ]
    buf = io.BytesIO()
    w = dpkt.pcap.Writer(buf)
    for ts, frame in frames:
        w.writepkt(frame, ts=ts)
    return buf.getvalue()
