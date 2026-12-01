"""Flow table: group packet headers into connections and derive the basic KDD features."""

from __future__ import annotations

from dataclasses import dataclass, field

TCP_IDLE_S, OTHER_IDLE_S = 60.0, 10.0
LINGER_S = 5.0  # late ACKs after a close belong to the old connection, not a new one

# Fixed port table. Ports outside it map to "other"; names outside the bundle's vocabulary
# are mapped to "other" later by the feature engine.
SERVICES_TCP = {
    20: "ftp_data", 21: "ftp", 22: "ssh", 23: "telnet", 25: "smtp", 53: "domain", 79: "finger",
    80: "http", 110: "pop_3", 111: "sunrpc", 113: "auth", 119: "nntp", 139: "netbios_ssn",
    143: "imap4", 179: "bgp", 194: "IRC", 389: "ldap", 443: "http_443", 513: "login",
    514: "shell", 6000: "X11", 6667: "IRC", 8001: "http_8001",
}  # fmt: skip
SERVICES_UDP = {53: "domain_u", 69: "tftp_u", 123: "ntp_u", 137: "netbios_ns", 138: "netbios_dgm"}
ICMP_SERVICES = {8: "eco_i", 0: "ecr_i", 13: "tim_i", 3: "urp_i"}
_PRIVATE_LIMIT = 1024  # KDD calls unlisted well-known ports "private"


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
    """Return the KDD service name for a destination port or ICMP type."""
    if proto == "icmp":
        return ICMP_SERVICES.get(icmp_type, "oth_i")
    table = SERVICES_TCP if proto == "tcp" else SERVICES_UDP
    if dport in table:
        return table[dport]
    return "private" if dport < _PRIVATE_LIMIT else "other"


class FlowTable:
    """Track open flows and hand back finished ones in start-time order."""

    def __init__(self) -> None:
        self.flows: dict[tuple, Flow] = {}
        self.closed: dict[tuple, float] = {}

    def add(self, p: Packet) -> list[Flow]:
        """Add one packet; return flows that finished or timed out because of it."""
        done = self.expire(p.ts)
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
        self.closed = {k: t for k, t in self.closed.items() if now - t <= LINGER_S}
        out = []
        for key, f in list(self.flows.items()):
            if now - f.last > (TCP_IDLE_S if f.proto == "tcp" else OTHER_IDLE_S):
                out.append(self.flows.pop(key))
        return out

    def flush(self) -> list[Flow]:
        """Remove and return every open flow, for the end of a capture."""
        out, self.flows = list(self.flows.values()), {}
        return out
