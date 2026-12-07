"""Flow table: group packet headers into connections and derive the basic KDD features."""

from __future__ import annotations

from dataclasses import dataclass, field

TCP_IDLE_S, OTHER_IDLE_S = 60.0, 10.0
LINGER_S = 5.0  # late ACKs after a close belong to the old connection, not a new one
EXPIRE_EVERY_S = 1.0  # idle checks walk every open flow, so run them at most once a second

# Fixed port table, the same as PORT2SVC in the IDS-Synth generator (docs/adr/0015), split by
# protocol so that UDP 443 (QUIC) is not mistaken for http_443. Unlisted ports follow the
# generator too: below 1024 "other", from 1024 up "private". Every name is in the bundles'
# service vocabulary; a name outside it would become "other" in the feature engine.
SERVICES_TCP = {
    20: "ftp_data", 21: "ftp", 22: "ssh", 23: "telnet", 25: "smtp", 53: "domain_u", 79: "finger",
    80: "http", 110: "pop_3", 113: "auth", 139: "netbios_ssn", 143: "imap4", 389: "ldap",
    443: "http_443", 1521: "sql_net",
}  # fmt: skip
SERVICES_UDP = {53: "domain_u", 123: "ntp_u"}
ALL_SERVICES = {
    *SERVICES_TCP.values(),
    *SERVICES_UDP.values(),
    "eco_i",
    "ecr_i",
    "other",
    "private",
}
_PRIVATE_FROM = 1024


@dataclass
class Packet:
    """The header fields the flow table needs from one packet."""

    ts: float
    src: str
    dst: str
    sport: int
    dport: int
    proto: str  # tcp, udp or icmp
    size: int  # IP payload bytes after the transport header
    syn: bool = False
    ack: bool = False
    fin: bool = False
    rst: bool = False
    urg: bool = False
    wrong_fragment: bool = False
    icmp_type: int = -1


@dataclass
class Flow:
    """One connection, seen from the side that sent the first packet."""

    key: tuple
    start: float
    last: float
    src: str
    dst: str
    sport: int
    dport: int
    proto: str
    service: str
    src_bytes: int = 0
    dst_bytes: int = 0
    wrong_fragment: int = 0
    urgent: int = 0
    state: set[str] = field(default_factory=set)

    def flag(self) -> str:
        """Return the KDD connection flag from the TCP handshake and teardown seen."""
        if self.proto != "tcp":
            return "SF"
        s = self.state
        if "orig_syn" not in s:
            return "OTH"
        if "resp_synack" not in s:
            if "resp_rst" in s:
                return "REJ"
            if "orig_rst" in s:
                return "RSTOS0"
            return "SH" if "orig_fin" in s else "S0"
        if "orig_rst" in s:
            return "RSTO"
        if "resp_rst" in s:
            return "RSTR"
        if "orig_fin" in s and "resp_fin" in s:
            return "SF"
        if "orig_fin" in s:
            return "S2"
        return "S3" if "resp_fin" in s else "S1"

    def closed(self) -> bool:
        """Return True once the TCP connection has ended by FIN on both sides or RST."""
        s = self.state
        return bool({"orig_rst", "resp_rst"} & s) or {"orig_fin", "resp_fin"} <= s


def service_for(proto: str, dport: int, icmp_type: int) -> str:
    """Return the KDD service name for a destination port or ICMP type, as the generator does."""
    if proto == "icmp":
        return "ecr_i" if icmp_type == 0 else "eco_i"  # the generator knows only these two
    table = SERVICES_TCP if proto == "tcp" else SERVICES_UDP
    if dport in table:
        return table[dport]
    return "private" if dport >= _PRIVATE_FROM else "other"


class FlowTable:
    """Track open flows and hand back finished ones.

    A flow ends on a clean close or reset, after idle_s seconds without a packet and, if
    active_s is set, every active_s seconds of a long connection, which then continues as a
    new record that keeps its handshake state (docs/adr/0015).
    """

    def __init__(
        self,
        idle_tcp_s: float = TCP_IDLE_S,
        idle_other_s: float = OTHER_IDLE_S,
        active_s: float | None = None,
    ) -> None:
        self.flows: dict[tuple, Flow] = {}
        self.closed: dict[tuple, float] = {}
        self.idle_tcp_s, self.idle_other_s, self.active_s = idle_tcp_s, idle_other_s, active_s
        self.expired_at = float("-inf")

    def add(self, p: Packet) -> list[Flow]:
        """Add one packet; return flows that finished or timed out because of it."""
        done = self.expire(p.ts) if p.ts - self.expired_at >= EXPIRE_EVERY_S else []
        fwd = (p.proto, p.src, p.sport, p.dst, p.dport)
        rev = (p.proto, p.dst, p.dport, p.src, p.sport)
        flow, outbound = self.flows.get(fwd), True
        if flow is None and rev in self.flows:
            flow, outbound = self.flows[rev], False
        if flow is None and not p.syn and (fwd in self.closed or rev in self.closed):
            return done
        if flow is None:
            flow = Flow(fwd, p.ts, p.ts, p.src, p.dst, p.sport, p.dport, p.proto,
                        service_for(p.proto, p.dport, p.icmp_type))  # fmt: skip
            self.flows[fwd] = flow
        if self.active_s is not None and p.ts - flow.start >= self.active_s:
            done.append(flow)
            flow = self.flows[flow.key] = Flow(
                flow.key, p.ts, p.ts, flow.src, flow.dst, flow.sport, flow.dport, flow.proto,
                flow.service, state=flow.state & {"orig_syn", "resp_synack"},
            )  # fmt: skip
        flow.last = p.ts
        side = "orig" if outbound else "resp"
        if outbound:
            flow.src_bytes += p.size
        else:
            flow.dst_bytes += p.size
        flow.wrong_fragment += int(p.wrong_fragment)
        flow.urgent += int(p.urg)
        if p.proto == "tcp":
            if p.syn and not p.ack and outbound:
                flow.state.add("orig_syn")
            if p.syn and p.ack and not outbound:
                flow.state.add("resp_synack")
            for name, on in (("fin", p.fin), ("rst", p.rst)):
                if on:
                    flow.state.add(f"{side}_{name}")
            if flow.closed():
                done.append(self.flows.pop(flow.key))
                self.closed[flow.key] = p.ts
        return done

    def expire(self, now: float) -> list[Flow]:
        """Remove and return flows idle for longer than their protocol's timeout."""
        self.expired_at = now
        self.closed = {k: t for k, t in self.closed.items() if now - t <= LINGER_S}
        out = []
        for key, f in list(self.flows.items()):
            if now - f.last > (self.idle_tcp_s if f.proto == "tcp" else self.idle_other_s):
                out.append(self.flows.pop(key))
        return out

    def flush(self) -> list[Flow]:
        """Remove and return every open flow, for the end of a capture."""
        out, self.flows = list(self.flows.values()), {}
        return out
