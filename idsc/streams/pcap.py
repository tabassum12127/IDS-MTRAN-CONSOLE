"""Read packet headers from a capture file (pcap or pcapng) into connection events.

Only header fields are decoded; payload bytes are never parsed, kept or stored.
"""

from __future__ import annotations

import io
import socket
import struct
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import BinaryIO

import dpkt

from idsc.core.schema import Event, IdscError
from idsc.streams.features import flows_to_events
from idsc.streams.flows import FlowTable, Packet
from idsc.streams.windows import WindowEngine

# Link-layer header types (from the pcap format) and how many bytes to skip before IP.
DLT_NULL, DLT_EN10MB, DLT_RAW, DLT_LOOP, DLT_LINUX_SLL = 0, 1, 101, 108, 113
_PROTO = {6: "tcp", 17: "udp", 1: "icmp", 58: "icmp"}
_ICMP6_TYPES = {128: 8, 129: 0}  # echo request and reply in ICMPv6 numbering; others map to -1


@dataclass
class PcapSummary:
    """What happened while reading a capture."""

    packets: int = 0
    used: int = 0
    truncated: bool = False


def _ip_offset(linktype: int, buf: bytes) -> int | None:
    if linktype == DLT_EN10MB:
        off, ethertype = 14, struct.unpack("!H", buf[12:14])[0] if len(buf) >= 14 else 0
        while ethertype in (0x8100, 0x88A8) and len(buf) >= off + 4:  # VLAN tags
            ethertype = struct.unpack("!H", buf[off + 2 : off + 4])[0]
            off += 4
        return off if ethertype in (0x0800, 0x86DD) else None
    if linktype == DLT_LINUX_SLL:
        return 16
    if linktype in (DLT_NULL, DLT_LOOP):
        return 4
    if linktype in (DLT_RAW, 12, 14):
        return 0
    return None


def parse_packet(ts: float, buf: bytes, linktype: int) -> Packet | None:
    """Decode the IP and transport headers of one frame; return None for anything else."""
    off = _ip_offset(linktype, buf)
    if off is None or len(buf) < off + 20:
        return None
    ip = buf[off:]
    version = ip[0] >> 4
    if version == 4:
        ihl = (ip[0] & 0x0F) * 4
        total = struct.unpack("!H", ip[2:4])[0]
        frag = struct.unpack("!H", ip[6:8])[0]
        proto_num = ip[9]
        src, dst = (
            socket.inet_ntop(socket.AF_INET, ip[12:16]),
            socket.inet_ntop(socket.AF_INET, ip[16:20]),
        )
        more, offset = bool(frag & 0x2000), (frag & 0x1FFF) * 8
        payload_len = total - ihl
        # shortcut: "wrong" means a fragment that runs past the IP size limit or a non-final
        # fragment not a multiple of 8 bytes; upgrade if the dataset defines it differently.
        wrong = offset + payload_len > 65535 or (more and payload_len % 8 != 0)
        if offset > 0:
            return None  # later fragments carry no transport header
        t = ip[ihl:]
    elif version == 6 and len(ip) >= 40:
        payload_len = struct.unpack("!H", ip[4:6])[0]
        proto_num = ip[6]  # shortcut: extension headers are not followed
        src, dst = (
            socket.inet_ntop(socket.AF_INET6, ip[8:24]),
            socket.inet_ntop(socket.AF_INET6, ip[24:40]),
        )
        wrong, t = False, ip[40:]
    else:
        return None
    proto = _PROTO.get(proto_num)
    if proto is None:
        return None
    if proto == "icmp":
        if len(t) < 1:
            return None
        icmp_type = _ICMP6_TYPES.get(t[0], -1) if proto_num == 58 else t[0]
        return Packet(
            ts, src, dst, 0, 0, "icmp", max(payload_len - 8, 0),
            wrong_fragment=wrong, icmp_type=icmp_type,
        )  # fmt: skip
    if len(t) < 8:
        return None
    sport, dport = struct.unpack("!HH", t[:4])
    if proto == "udp":
        return Packet(
            ts, src, dst, sport, dport, "udp", max(payload_len - 8, 0), wrong_fragment=wrong
        )
    if len(t) < 14:
        return None
    header = (t[12] >> 4) * 4
    flags = t[13]
    return Packet(
        ts, src, dst, sport, dport, "tcp", max(payload_len - header, 0),
        syn=bool(flags & 0x02), ack=bool(flags & 0x10), fin=bool(flags & 0x01),
        rst=bool(flags & 0x04), urg=bool(flags & 0x20), wrong_fragment=wrong,
    )  # fmt: skip


def read_packets(f: BinaryIO) -> tuple[Iterator[tuple[float, bytes]], int]:
    """Open a pcap or pcapng stream and return its frames and link type."""
    start = f.tell() if f.seekable() else None  # a capture pipe cannot rewind
    try:
        reader = dpkt.pcap.Reader(f)
    except ValueError:
        if start is None:
            raise IdscError("The capture stream is not in pcap format") from None
        f.seek(start)
        try:
            reader = dpkt.pcapng.Reader(f)
        except ValueError:
            raise IdscError("This is not a pcap or pcapng capture file") from None
    return iter(reader), reader.datalink()


def pcap_to_events(
    data: bytes,
    key: bytes,
    service_vocab: list[str],
    source_id: str,
    max_bytes: int = 50 * 2**20,
    max_packets: int = 500_000,
    progress: Callable[[float], None] | None = None,
) -> tuple[list[Event], PcapSummary]:
    """Parse a whole capture into live28 events, within the size and packet limits."""
    if len(data) > max_bytes:
        raise IdscError(
            f"Capture is {len(data) / 2**20:.0f} MB; the limit is {max_bytes // 2**20} MB"
        )
    f = io.BytesIO(data)
    frames, linktype = read_packets(f)
    table, summary, flows = FlowTable(), PcapSummary(), []
    try:
        for ts, buf in frames:
            summary.packets += 1
            if summary.packets > max_packets:
                summary.truncated = True
                summary.packets -= 1
                break
            p = parse_packet(float(ts), buf, linktype)
            if p is not None:
                summary.used += 1
                flows += table.add(p)
            if progress and summary.packets % 5000 == 0:
                progress(min(f.tell() / max(len(data), 1), 1.0))
    except (dpkt.NeedData, dpkt.UnpackError):
        summary.truncated = True  # a cut-off final record; keep what was read
    flows += table.flush()
    if progress:
        progress(1.0)
    return flows_to_events(flows, WindowEngine(), key, service_vocab, "pcap", source_id), summary
