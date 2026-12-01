"""Behaviour engine: pure functions that create connection summaries for the Sandbox Office.

Every behaviour is ported from reference/ids_synth/generate_realistic_ids_dataset.py
(functions s_* for normal traffic and a_* for attacks, same distributions and parameter
ranges), so Range rows follow the training distribution. Differences from the generator:
- one connection at a time, so the hub can pace them, instead of whole campaigns at once;
- named virtual hosts instead of integer ids;
- a stealth level that scales the scenario's natural rate and, for r2l and u2r, how loud
  its content counters are.

A summary holds the 9 basic fields, the 13 content counters, host names, ports and a
relative time. It never holds a packet, a payload or an address.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from idsc.range import sandbox as sb

CONTENT = (
    "hot", "num_failed_logins", "logged_in", "num_compromised", "root_shell", "su_attempted",
    "num_root", "num_file_creations", "num_shells", "num_access_files", "num_outbound_cmds",
    "is_host_login", "is_guest_login",
)  # fmt: skip
SILENT = {"S0", "REJ", "RSTOS0", "SH", "OTH"}
STEALTH_RATE = {"low": 1.0, "medium": 0.3, "high": 0.08}
STEALTH_LOUDNESS = {"low": 1.0, "medium": 0.7, "high": 0.4}
TCP_BENIGN_FLAGS = {
    "SF": 0.958, "RSTO": 0.012, "RSTR": 0.010, "S1": 0.006, "S0": 0.004, "REJ": 0.004,
    "S2": 0.003, "S3": 0.002, "OTH": 0.001,
}  # fmt: skip


@dataclass
class Summary:
    """One connection summary: numbers and names only."""

    src: str
    dst: str
    service: str
    proto: str = "tcp"
    flag: str = "SF"
    sport: int = 0
    dport: int = 0
    duration: float = 0.0
    src_bytes: float = 0.0
    dst_bytes: float = 0.0
    wrong_fragment: int = 0
    urgent: int = 0
    content: dict[str, int] = field(default_factory=dict)
    rel_t: float = 0.0

    def features(self) -> dict[str, Any]:
        """Apply the generator's physical rules and return the 22 non-window features."""
        flag, service, sbytes, dbytes = self.flag, self.service, self.src_bytes, self.dst_bytes
        duration = self.duration
        if self.proto == "tcp" and flag in SILENT:
            sbytes = dbytes = duration = 0
        if self.proto != "tcp" and flag not in ("SF", "REJ"):
            flag = "SF"
        if self.proto == "icmp":
            service = service if service in ("ecr_i", "eco_i") else "eco_i"
            self.sport = 0
            sbytes = max(sbytes, 8)
        if self.proto == "udp":
            sbytes = max(sbytes, 1)
        self.flag, self.service = flag, service
        out: dict[str, Any] = {
            "duration": int(max(duration, 0)),
            "protocol_type": self.proto,
            "service": service,
            "flag": flag,
            "src_bytes": int(round(sbytes)),
            "dst_bytes": int(round(dbytes)),
            "land": int(self.src == self.dst),
            "wrong_fragment": int(self.wrong_fragment),
            "urgent": int(self.urgent),
        }
        for k in CONTENT:
            out[k] = int(self.content.get(k, 0))
        return out


# ---------------------------------------------------------------- sampling helpers
def lognorm(rng: np.random.Generator, median: float, sigma: float, lo=0.0, hi=None) -> float:
    x = rng.lognormal(np.log(max(median, 1e-9)), sigma)
    return float(np.clip(x, lo, hi if hi is not None else np.inf))


def eph(rng: np.random.Generator) -> int:
    return int(rng.integers(32768, 61000))


def pick(rng: np.random.Generator, items, p=None):
    items = list(items)
    return items[int(rng.choice(len(items), p=p))]


def flag_of(rng: np.random.Generator, probs: dict[str, float]) -> str:
    names = list(probs)
    p = np.array([probs[k] for k in names], float)
    return names[int(rng.choice(len(names), p=p / p.sum()))]


def benign_content(rng: np.random.Generator, svc: str) -> dict[str, int]:
    """Content counters of one normal session (generator: benign_content)."""
    c = dict.fromkeys(CONTENT, 0)
    r = rng.random()
    if svc in ("http", "http_443"):
        c["logged_in"] = int(r < 0.80)
        c["hot"] = int(rng.integers(1, 3)) if rng.random() < 0.03 else 0
    elif svc in ("ssh", "telnet"):
        c["logged_in"] = int(r < 0.96)
        c["num_failed_logins"] = int(rng.integers(1, 3)) if rng.random() < 0.03 else 0
        admin = rng.random() < 0.05 and c["logged_in"]
        if admin:
            c["su_attempted"] = int(rng.random() < 0.15)
            c["root_shell"] = int(rng.random() < 0.35)
            c["num_root"] = int(rng.geometric(0.45)) if rng.random() < 0.6 else 0
            c["num_file_creations"] = int(rng.geometric(0.5)) if rng.random() < 0.5 else 0
            c["num_shells"] = int(rng.random() < 0.15)
            c["num_access_files"] = int(rng.integers(1, 3)) if rng.random() < 0.3 else 0
            c["hot"] = int(rng.integers(1, 4)) if rng.random() < 0.35 else 0
    elif svc in ("ftp", "ftp_data"):
        c["logged_in"] = int(r < 0.95)
        c["is_guest_login"] = int(rng.random() < 0.05 and c["logged_in"])
        c["hot"] = int(rng.integers(1, 4)) if rng.random() < 0.06 else 0
        c["num_file_creations"] = int(rng.integers(1, 3)) if rng.random() < 0.05 else 0
        c["num_access_files"] = int(rng.random() < 0.03)
    elif svc in ("pop_3", "imap4"):
        c["logged_in"] = int(r < 0.95)
        c["num_failed_logins"] = int(rng.random() < 0.015)
    elif svc == "smtp":
        c["logged_in"] = int(r < 0.45)
    elif svc in ("sql_net", "ldap"):
        c["logged_in"] = int(r < 0.90)
        c["num_failed_logins"] = int(rng.random() < 0.005)
    elif svc == "netbios_ssn":
        c["logged_in"] = int(r < 0.85)
        c["num_access_files"] = int(rng.random() < 0.03)
        c["hot"] = int(rng.random() < 0.01)
    return c


def short_duration(rng, median=0.12, sigma=1.2, p_long=0.04, lo=5, hi=120) -> float:
    if rng.random() < p_long:
        return float(rng.uniform(lo, hi))
    return lognorm(rng, median, sigma, 0, 3000)


def scan_ports(rng: np.random.Generator) -> deque[int]:
    """Return a port order like the generator's scan_ports (sequential, top first or random)."""
    base = np.array(sorted(set(sb.TOP_PORTS) | set(range(1, 1025))))
    if rng.random() < 0.4:
        order = base
    elif rng.random() < 0.5:
        top = np.array(sb.TOP_PORTS)
        order = np.concatenate([top, rng.permutation(np.setdiff1d(base, top))])
    else:
        order = rng.permutation(base)
    return deque(int(p) for p in order)


def attacker(rng: np.random.Generator, internal_p: float = 0.0) -> str:
    if rng.random() < internal_p:
        return pick(rng, sb.WORKSTATIONS)
    return pick(rng, sb.BOTS)


# ---------------------------------------------------------------- attack behaviours
class Behaviour:
    """One campaign's tool settings, drawn once; next() returns its next connection."""

    natural_rate: float  # connections per simulated second, as the generator would play it

    def __init__(self, rng: np.random.Generator, target: str, stealth: str) -> None:
        self.rng, self.target, self.stealth = rng, target, stealth
        self.k_rate = STEALTH_RATE[stealth]
        self.loud = STEALTH_LOUDNESS[stealth]

    def next(self) -> Summary:  # pragma: no cover - every scenario overrides it
        raise NotImplementedError


class SynFlood(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = lognorm(rng, 400, 0.8, 30, 3000) * self.k_rate
        self.svc = pick(rng, sb.SERVERS[target])
        self.land = rng.random() < 0.06
        self.spoof = rng.random() < 0.55
        self.bots = list(rng.choice(sb.BOTS, int(rng.integers(1, 7)), replace=False))
        p = rng.uniform(0.82, 0.98)
        self.flags = {"S0": p, "REJ": (1 - p) * 0.6, "RSTOS0": (1 - p) * 0.2,
                      "SF": (1 - p) * 0.15, "S1": (1 - p) * 0.05}  # fmt: skip
        self.multi = rng.random() < 0.2
        self.svcs = list(sb.SERVERS[target]) + ["private", "other"]

    def next(self):
        r = self.rng
        svc = pick(r, self.svcs) if self.multi else self.svc
        src = (
            self.target
            if self.land
            else (pick(r, sb.SPOOFED) if self.spoof else pick(r, self.bots))
        )
        sport = sb.SERVICE_PORT.get(self.svc, 80) if self.land else eph(r)
        return Summary(src, self.target, svc, "tcp", flag_of(r, self.flags), sport,
                       sb.SERVICE_PORT.get(svc, 0))  # fmt: skip


class IcmpReflection(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = lognorm(rng, 350, 0.8, 80, 3000) * self.k_rate
        self.pool = list(rng.choice(sb.REFLECTORS, int(rng.integers(20, 300)), replace=False))
        self.size = pick(
            rng, [1032, 520, 1480, int(rng.integers(100, 1480))], [0.45, 0.25, 0.2, 0.1]
        )

    def next(self):
        return Summary(pick(self.rng, self.pool), self.target, "ecr_i", "icmp", "SF",
                       src_bytes=self.size)  # fmt: skip


class PingFlood(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = lognorm(rng, 150, 0.7, 20, 1500) * self.k_rate
        self.pod = rng.random() < 0.3
        self.size = 1480 if self.pod else int(pick(rng, [56, 64, 1472, 8192]))
        self.reply = rng.uniform(0.3, 0.9)
        self.src = attacker(rng)

    def next(self):
        reply = self.rng.random() < self.reply
        return Summary(self.src, self.target, "eco_i", "icmp", "SF", src_bytes=self.size,
                       dst_bytes=self.size if reply else 0, wrong_fragment=int(self.pod))  # fmt: skip


class UdpFlood(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = lognorm(rng, 300, 0.8, 40, 2500) * self.k_rate
        self.random_ports = rng.random() < 0.6
        self.svc = pick(rng, ["domain_u", "ntp_u"])
        self.size = int(pick(rng, [18, 64, 512, 1024, 1400]))
        self.spoof = rng.random() < 0.4
        self.src = attacker(rng)
        rej = 0.1
        self.flags = {"SF": 1 - rng.uniform(0, 0.15), "REJ": rej}

    def next(self):
        r = self.rng
        port = int(r.integers(1024, 65535)) if self.random_ports else sb.SERVICE_PORT[self.svc]
        svc = sb.service_of_port(port) if self.random_ports else self.svc
        src = pick(r, sb.SPOOFED) if self.spoof else self.src
        return Summary(src, self.target, svc, "udp", flag_of(r, self.flags), eph(r), port,
                       src_bytes=self.size + int(r.integers(-3, 4)))  # fmt: skip


class HttpFlood(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = lognorm(rng, 40, 0.6, 10, 250) * self.k_rate
        self.svc = pick(rng, ["http", "http_443"])
        self.bots = list(rng.choice(sb.BOTS, int(rng.integers(3, 40)), replace=False))
        self.heavy = rng.random() < 0.25
        self.mean, self.sd = rng.uniform(250, 900), rng.uniform(5, 40)

    def next(self):
        r = self.rng
        sbytes = (
            lognorm(r, 20000, 0.5, 3000, 90000)
            if self.heavy
            else max(r.normal(self.mean, self.sd), 60)
        )
        dbytes = lognorm(r, 3000, 0.3, 200) if r.random() < 0.85 else 0
        c = benign_content(r, "http")
        c["logged_in"] = int(r.random() < 0.7)
        if self.heavy:
            c["hot"] = 2 if r.random() < 0.5 else 0
        flag = flag_of(r, {"SF": 0.86, "RSTO": 0.06, "S1": 0.04, "RSTR": 0.03, "S0": 0.01})
        return Summary(pick(r, self.bots), self.target, self.svc, "tcp", flag, eph(r),
                       sb.SERVICE_PORT[self.svc], np.floor(lognorm(r, 0.3, 0.8, 0, 30)),
                       sbytes, dbytes, content=c)  # fmt: skip


class SlowDos(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = rng.uniform(0.5, 4.0) * max(self.k_rate, 0.3)
        self.bots = list(rng.choice(sb.BOTS, int(rng.integers(1, 4)), replace=False))

    def next(self):
        r = self.rng
        flag = flag_of(r, {"S1": 0.5, "RSTO": 0.25, "SF": 0.25})
        return Summary(pick(r, self.bots), self.target, "http", "tcp", flag, eph(r), 80,
                       lognorm(r, 120, 0.6, 20, 900), lognorm(r, 60, 0.8, 5, 400),
                       lognorm(r, 30, 1.0, 0, 300))  # fmt: skip


class FragmentAttack(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = lognorm(rng, 60, 0.6, 10, 400) * self.k_rate
        self.bots = list(rng.choice(sb.BOTS, 2))
        self.wf = int(pick(rng, [1, 3]))
        self.size = int(pick(rng, [28, 56]))

    def next(self):
        r = self.rng
        return Summary(pick(r, self.bots), self.target, "private", "udp", "SF", eph(r),
                       int(r.integers(1024, 65535)), src_bytes=self.size, wrong_fragment=self.wf)  # fmt: skip


class NtpAmplification(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = lognorm(rng, 250, 0.6, 40, 2000) * self.k_rate
        self.pool = list(rng.choice(sb.REFLECTORS, int(rng.integers(30, 300)), replace=False))
        self.size = int(pick(rng, [468, 440], [0.6, 0.4]))

    def next(self):
        r = self.rng
        return Summary(pick(r, self.pool), self.target, "ntp_u", "udp", "SF", 123, eph(r),
                       src_bytes=self.size)  # fmt: skip


def scan_flag(
    rng, host: str, port: int, mode: str, p_rst: float, stealthy: bool
) -> tuple[str, bool]:
    """Connection state of one probed port (generator: _scan_flags)."""
    is_open = port in sb.open_ports(host)
    closed = "REJ" if rng.random() < p_rst else "S0"
    if stealthy and rng.random() < 0.35:
        closed = "RSTOS0"
    if is_open:
        return ("SF" if mode == "connect" else "RSTO"), True
    return closed, False


class PortScan(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        speed = {"low": "fast", "medium": "normal", "high": "slow"}[stealth]
        self.natural_rate = {
            "fast": lognorm(rng, 700, 0.5, 250, 2500),
            "normal": lognorm(rng, 60, 0.6, 15, 220),
            "slow": rng.uniform(1, 6),
        }[speed]
        self.ports = scan_ports(rng)
        self.mode = pick(rng, ["connect", "syn"], [0.45, 0.55])
        self.p_rst = rng.uniform(0.1, 1.0)
        self.stealthy = rng.random() < 0.3
        self.evasive = rng.random() < 0.15
        self.fixed_sport = eph(rng) if rng.random() < 0.6 else None
        self.src = attacker(rng, 0.15)

    def next(self):
        r = self.rng
        if not self.ports:
            self.ports = scan_ports(r)
        port = self.ports.popleft()
        flag, is_open = scan_flag(r, self.target, port, self.mode, self.p_rst, self.stealthy)
        if self.evasive and not is_open and r.random() < 0.5:
            flag = "SH"
        return Summary(self.src, self.target, sb.service_of_port(port), "tcp", flag,
                       self.fixed_sport or eph(r), port)  # fmt: skip


class HostSweep(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = lognorm(rng, 40, 1.0, 2, 800) * self.k_rate
        space = list(sb.SERVER_NAMES) + list(sb.WORKSTATIONS) + list(sb.DARK)
        self.order = deque(rng.permutation(space) if rng.random() < 0.5 else space)
        self.src = attacker(rng, 0.2)
        self.icmp = rng.random() < 0.6
        self.size = int(pick(rng, [8, 18, 28, 56], [0.3, 0.25, 0.2, 0.25]))
        self.port = int(pick(rng, [22, 23, 80, 443, 139, 21, 25, 3389, 1521]))
        self.mode = pick(rng, ["connect", "syn"])
        self.p_rst = rng.uniform(0.2, 1.0)
        self.fixed_sport = eph(rng) if rng.random() < 0.5 else None

    def next(self):
        r = self.rng
        host = str(self.order[0])
        self.order.rotate(-1)
        if self.icmp:
            reply = sb.alive(host) and r.random() < 0.9
            return Summary(self.src, host, "eco_i", "icmp", "SF", src_bytes=self.size,
                           dst_bytes=self.size if reply else 0)  # fmt: skip
        if self.port in sb.open_ports(host):
            flag = "SF" if self.mode == "connect" else "RSTO"
        else:
            flag = "REJ" if sb.alive(host) and r.random() < self.p_rst else "S0"
        return Summary(self.src, host, sb.PORT_SERVICE.get(self.port, "other"), "tcp", flag,
                       self.fixed_sport or eph(r), self.port)  # fmt: skip


class ServiceEnum(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = lognorm(rng, 15, 0.8, 2, 120) * max(self.k_rate, 0.2)
        others = [s for s in sb.SERVER_NAMES if s != target]
        extra = list(rng.choice(others, int(rng.integers(0, 3)), replace=False))
        self.victims = [target, *extra]
        self.plan: deque[tuple[str, str, int, bool]] = deque()
        self.src = attacker(rng, 0.1)

    def _refill(self):
        r = self.rng
        for v in self.victims:
            for s in sb.SERVERS[v]:
                for _ in range(int(r.integers(2, 6))):  # several probes per open port
                    self.plan.append((v, s, sb.SERVICE_PORT.get(s, 0), True))
            for p in r.choice(sb.TOP_PORTS, int(r.integers(3, 12))):
                p = int(p)
                self.plan.append((v, sb.PORT_SERVICE.get(p, "other"), p, p in sb.open_ports(v)))

    def next(self):
        r = self.rng
        if not self.plan:
            self._refill()
        host, svc, port, is_open = self.plan.popleft()
        udp = svc in ("domain_u", "ntp_u")
        if udp:
            flag = "SF"
        elif is_open:
            flag = flag_of(r, {"SF": 0.85, "RSTO": 0.10, "S1": 0.05})
        else:
            flag = "REJ"
        return Summary(
            self.src, host, svc, "udp" if udp else "tcp", flag, eph(r), port,
            np.floor(lognorm(r, 0.4, 1.0, 0, 20)) if is_open else 0,
            int(r.integers(0, 200)) if is_open else 0,
            int(r.integers(0, 400)) if is_open and r.random() < 0.7 else 0,
        )  # fmt: skip


class SlowScan(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = 1.0 / rng.uniform(6, 30)
        pool = (
            list(sb.SERVER_NAMES) + list(sb.WORKSTATIONS) if rng.random() < 0.85 else list(sb.DARK)
        )
        self.victims = list(rng.choice(pool, int(rng.integers(1, 4)), replace=False))
        if target != "office":
            self.victims[0] = target
        self.src = attacker(rng, 0.1)
        self.ports = list(sb.TOP_PORTS) + list(range(1, 1024))

    def next(self):
        r = self.rng
        port = int(pick(r, self.ports))
        flag = flag_of(r, {"S0": 0.5, "REJ": 0.33, "RSTOS0": 0.12, "SF": 0.05})
        return Summary(self.src, str(pick(r, self.victims)), sb.service_of_port(port), "tcp",
                       flag, eph(r), port)  # fmt: skip


class FinXmasScan(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = lognorm(rng, 80, 0.6, 20, 400) * max(self.k_rate, 0.1)
        self.ports = scan_ports(rng)
        self.sport = eph(rng)
        self.src = attacker(rng)

    def next(self):
        r = self.rng
        if not self.ports:
            self.ports = scan_ports(r)
        port = self.ports.popleft()
        flag = flag_of(r, {"SH": 0.45, "OTH": 0.35, "RSTOS0": 0.1, "REJ": 0.07, "S0": 0.03})
        return Summary(
            self.src, self.target, sb.service_of_port(port), "tcp", flag, self.sport, port
        )


# service: (max tries per connection, base src, per-try src, base dst, per-try dst, duration)
BRUTE = {
    "ssh": (6, 1700, 280, 2000, 150, 1.8), "ftp": (3, 50, 20, 120, 60, 0.6),
    "telnet": (3, 40, 30, 150, 60, 3.0), "pop_3": (3, 30, 20, 80, 50, 0.4),
    "imap4": (3, 40, 25, 90, 55, 0.5),
}  # fmt: skip


class CredentialBruteforce(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        options = [s for s in sb.SERVERS[target] if s in BRUTE] or ["ssh"]
        self.svc = pick(rng, options)
        self.natural_rate = lognorm(rng, 2.0, 0.9, 0.2, 12) * max(self.k_rate, 0.15)
        many = rng.random() < (0.2 if stealth == "low" else 0.6)
        self.bots = list(
            rng.choice(
                sb.BOTS, int(rng.integers(8, 40) if many else rng.integers(1, 4)), replace=False
            )
        )
        mx = BRUTE[self.svc][0]
        self.max_tries = max(1, round(mx * self.loud))

    def next(self):
        r = self.rng
        _, bs, ps, bd, pd_, dm = BRUTE[self.svc]
        k = min(int(r.geometric(0.5)), self.max_tries)
        won = r.random() < 0.004
        c = dict.fromkeys(CONTENT, 0)
        c.update(num_failed_logins=k, logged_in=int(won), hot=int(r.integers(1, 4)) if won else 0)
        flag = flag_of(r, {"SF": 0.90, "RSTO": 0.06, "RSTR": 0.04})
        return Summary(
            pick(r, self.bots), self.target, self.svc, "tcp", flag, eph(r),
            sb.SERVICE_PORT[self.svc], np.floor(lognorm(r, dm, 0.4, 0, 60)),
            max(bs + ps * k + r.normal(0, 0.06 * bs + 10), 0),
            max(bd + pd_ * k + r.normal(0, 0.06 * bd + 10), 0), content=c,
        )  # fmt: skip


class FtpAbuse(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = 3.0 / rng.uniform(5, 120)  # a control and about two data sessions
        self.src = attacker(rng)
        self.queue: deque[Summary] = deque()

    def _session(self):
        r = self.rng
        guest = int(r.random() < 0.75)
        c = dict.fromkeys(CONTENT, 0)
        c.update(logged_in=1, is_guest_login=guest, hot=int(r.integers(2, 13) * self.loud) or 1,
                 num_file_creations=int(r.integers(1, 6)), num_access_files=int(r.integers(0, 3)))  # fmt: skip
        self.queue.append(Summary(self.src, self.target, "ftp", "tcp", "SF", eph(r), 21,
                                  lognorm(r, 60, 1.0, 5, 3000), lognorm(r, 250, 0.6, 40),
                                  lognorm(r, 500, 0.6, 60), content=c))  # fmt: skip
        for _ in range(int(r.integers(1, 4))):
            up = r.random() < 0.4
            big = lognorm(r, 2e6, 1.4, 5e3, 8e8)
            d = dict.fromkeys(CONTENT, 0)
            d.update(logged_in=1, is_guest_login=guest, hot=int(r.integers(1, 7)))
            self.queue.append(Summary(self.src, self.target, "ftp_data", "tcp", "SF", eph(r), 20,
                                      lognorm(r, 20, 1.2, 0, 3000), big if up else 0,
                                      0 if up else big, content=d))  # fmt: skip

    def next(self):
        if not self.queue:
            self._session()
        return self.queue.popleft()


class WebExploit(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = lognorm(rng, 1.5, 0.8, 0.1, 8) * max(self.k_rate, 0.2)
        self.svc = pick(rng, ["http", "http_443"], [0.8, 0.2])
        self.src = attacker(rng)

    def next(self):
        r = self.rng
        c = dict.fromkeys(CONTENT, 0)
        c["logged_in"] = int(r.random() < 0.4)
        c["hot"] = int(r.integers(1, 4)) if r.random() < 0.35 * self.loud else 0
        c["num_compromised"] = int(r.random() < 0.1 * self.loud)
        flag = flag_of(r, {"SF": 0.85, "RSTO": 0.08, "RSTR": 0.07})
        db = lognorm(r, 400, 0.3, 100) if r.random() < 0.6 else lognorm(r, 6000, 1.2, 100, 5e6)
        return Summary(self.src, self.target, self.svc, "tcp", flag, eph(r),
                       sb.SERVICE_PORT[self.svc], np.floor(lognorm(r, 0.3, 0.9, 0, 30)),
                       lognorm(r, 900, 0.7, 300, 8000), db, content=c)  # fmt: skip


class HttpFormBruteforce(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = lognorm(rng, 6, 0.7, 1, 25) * max(self.k_rate, 0.2)
        self.bots = list(rng.choice(sb.BOTS, 3))
        self.svc = pick(rng, ["http", "http_443"])

    def next(self):
        r = self.rng
        c = dict.fromkeys(CONTENT, 0)
        c["num_failed_logins"] = int(r.random() < 0.8 * self.loud)
        flag = flag_of(r, {"SF": 0.95, "RSTO": 0.03, "RSTR": 0.02})
        return Summary(pick(r, self.bots), self.target, self.svc, "tcp", flag, eph(r),
                       sb.SERVICE_PORT[self.svc], np.floor(lognorm(r, 0.2, 0.6, 0, 10)),
                       lognorm(r, 430, 0.1, 200), lognorm(r, 1800, 0.15, 400), content=c)  # fmt: skip


class PrivilegeEscalation(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = 1.0 / 102.5  # one session every 5 to 200 s
        self.svc = "telnet" if target == "legacy" and rng.random() < 0.6 else "ssh"
        self.src = attacker(rng, 0.5)

    def next(self):
        r, q = self.rng, self.loud
        root = r.random() < 0.75 * q
        c = dict.fromkeys(CONTENT, 0)
        c.update(
            logged_in=1, root_shell=int(root),
            hot=int(r.integers(1, 6)) if r.random() < 0.65 * q else 0,
            num_compromised=int(r.integers(1, 7)) if r.random() < 0.6 * q else 0,
            su_attempted=int(r.random() < 0.2 * q),
            num_root=int(r.geometric(0.3)) if root else 0,
            num_file_creations=int(r.integers(1, 6)) if r.random() < 0.6 * q else 0,
            num_shells=int(r.integers(1, 3)) if r.random() < 0.4 * q else 0,
            num_access_files=int(r.integers(1, 4)) if r.random() < 0.4 * q else 0,
        )  # fmt: skip
        big = 5 if r.random() < 0.3 else 1
        flag = flag_of(r, {"SF": 0.85, "RSTO": 0.10, "S1": 0.05})
        return Summary(self.src, self.target, self.svc, "tcp", flag, eph(r),
                       sb.SERVICE_PORT[self.svc], lognorm(r, 60, 1.0, 5, 3000),
                       lognorm(r, 1500, 1.0, 400, 80000) * big, lognorm(r, 5000, 1.0, 600, 5e5),
                       content=c)  # fmt: skip


class RootkitInstall(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = 1.0 / 62.5  # one session every 5 to 120 s
        self.svc = {"files-ftp": "ftp_data", "legacy": "telnet"}.get(target, "ssh")
        self.src = attacker(rng, 0.5)

    def next(self):
        r, q = self.rng, self.loud
        c = dict.fromkeys(CONTENT, 0)
        c.update(
            logged_in=1, root_shell=1, hot=max(1, int(r.integers(2, 9) * q)),
            num_compromised=int(r.integers(0, 11) * q), num_root=max(1, int(r.integers(2, 31) * q)),
            num_file_creations=max(1, int(r.integers(3, 26) * q)),
            su_attempted=int(r.random() < 0.3 * q), num_access_files=int(r.integers(1, 5)),
        )  # fmt: skip
        big = self.svc == "ftp_data"
        sbytes = lognorm(r, 400000, 1.2, 20000, 5e7) if big else lognorm(r, 3000, 0.9, 500, 2e5)
        return Summary(self.src, self.target, self.svc, "tcp", "SF", eph(r),
                       sb.SERVICE_PORT[self.svc], lognorm(r, 90, 0.9, 5, 3000), sbytes,
                       lognorm(r, 4000, 1.0, 300, 1e6), content=c)  # fmt: skip


class HttpTunnel(Behaviour):
    def __init__(self, rng, target, stealth):
        super().__init__(rng, target, stealth)
        self.natural_rate = 1.0 / 215.0  # one long session every 30 to 400 s
        self.svc = pick(rng, ["http", "http_443"])
        self.src = attacker(rng, 0.5)

    def next(self):
        r = self.rng
        c = dict.fromkeys(CONTENT, 0)
        c.update(logged_in=1, hot=int(r.integers(1, 4)) if r.random() < 0.5 * self.loud else 0,
                 num_compromised=int(r.integers(0, 3)), num_shells=int(r.random() < 0.3 * self.loud))  # fmt: skip
        flag = flag_of(r, {"SF": 0.6, "S1": 0.4})
        return Summary(self.src, self.target, self.svc, "tcp", flag, eph(r),
                       sb.SERVICE_PORT[self.svc], lognorm(r, 900, 0.5, 120, 7000),
                       lognorm(r, 60000, 0.8, 5000), lognorm(r, 80000, 0.8, 5000), content=c)  # fmt: skip


BEHAVIOURS: dict[str, type[Behaviour]] = {
    "syn_flood": SynFlood, "icmp_reflection": IcmpReflection, "ping_flood": PingFlood,
    "udp_flood": UdpFlood, "http_flood": HttpFlood, "slow_dos": SlowDos,
    "fragment_attack": FragmentAttack, "ntp_amplification": NtpAmplification,
    "port_scan": PortScan, "host_sweep": HostSweep, "service_enum": ServiceEnum,
    "slow_scan": SlowScan, "fin_xmas_scan": FinXmasScan,
    "credential_bruteforce": CredentialBruteforce, "ftp_abuse": FtpAbuse,
    "web_exploit": WebExploit, "http_form_bruteforce": HttpFormBruteforce,
    "privilege_escalation": PrivilegeEscalation, "rootkit_install": RootkitInstall,
    "http_tunnel": HttpTunnel,
}  # fmt: skip


def behaviour(scenario: str, rng: np.random.Generator, target: str, stealth: str) -> Behaviour:
    """Return the behaviour for a validated scenario, target host and stealth level."""
    return BEHAVIOURS[scenario](rng, target, stealth)


# ---------------------------------------------------------------- normal office traffic
def _web(r):
    inbound = r.random() < 0.5
    if inbound:
        client, server = pick(r, sb.EXT_CLIENTS), pick(r, ["web-01", "web-02"], [0.6, 0.4])
    else:
        client, server = pick(r, sb.WORKSTATIONS), None
    svc = "http_443" if r.random() < 0.80 else "http"
    hosts = list(r.choice(sb.EXT_WEB, int(r.integers(1, 6)), replace=False))
    out, t = [], 0.0
    for _ in range(int(r.geometric(0.35))):
        m = min(1 + int(r.poisson(4.0)), 30)
        for dt in np.sort(r.uniform(0, 1.5, m)):
            empty = r.random() < 0.04
            out.append(Summary(
                client, server or str(pick(r, hosts)), svc, "tcp", flag_of(r, TCP_BENIGN_FLAGS),
                eph(r), sb.SERVICE_PORT[svc], 0 if empty else short_duration(r),
                0 if empty else lognorm(r, 700 if svc == "http_443" else 380, 0.55, 60),
                0 if empty else lognorm(r, 2800, 1.7, 0, 8e6), content=benign_content(r, svc),
                rel_t=t + float(dt),
            ))  # fmt: skip
        t += lognorm(r, 10, 1.0)
    return out


def _dns(r):
    x = r.random()
    if x < 0.60:
        src, dst = pick(r, sb.WORKSTATIONS), pick(r, ["dns-ntp", "dns-02"])
    elif x < 0.85:
        src, dst = "dns-ntp", pick(r, sb.EXT_DNS)
    else:
        src, dst = pick(r, sb.EXT_DNS), "dns-ntp"
    n = int(r.integers(10, 31)) if r.random() < 0.10 else 1 + min(int(r.poisson(3.0)), 12)
    return [
        Summary(src, dst, "domain_u", "udp", "SF", eph(r), 53, 0, lognorm(r, 42, 0.25, 28, 120),
                0 if r.random() < 0.015 else lognorm(r, 110, 0.5, 30, 512), rel_t=float(dt))
        for dt in np.sort(r.uniform(0, 1.8, n))
    ]  # fmt: skip


def _smtp(r):
    src, dst = (
        (pick(r, sb.EXT_MAIL), "mail") if r.random() < 0.6 else ("mail", pick(r, sb.EXT_MAIL))
    )
    n = int(r.integers(5, 41)) if r.random() < 0.15 else int(r.integers(1, 4))
    return [
        Summary(src, dst, "smtp", "tcp", flag_of(r, TCP_BENIGN_FLAGS), eph(r), 25,
                lognorm(r, 1.5, 1.0, 0, 300), lognorm(r, 4000, 1.6, 120, 5e7),
                lognorm(r, 250, 0.4, 40, 3000), content=benign_content(r, "smtp"), rel_t=float(dt))
        for dt in np.sort(r.uniform(0, 6, n))
    ]  # fmt: skip


def _mailclient(r):
    svc = pick(r, ["pop_3", "imap4"], [0.4, 0.6])
    client = pick(r, sb.WORKSTATIONS)
    return [
        Summary(client, "mail", svc, "tcp", flag_of(r, TCP_BENIGN_FLAGS), eph(r),
                sb.SERVICE_PORT[svc], lognorm(r, 1.0, 1.2, 0, 600), lognorm(r, 110, 0.5, 20),
                lognorm(r, 900, 1.5, 0, 5e7), content=benign_content(r, svc), rel_t=float(dt))
        for dt in np.sort(r.uniform(0, 4, int(r.integers(1, 4))))
    ]  # fmt: skip


def _ssh(r):
    svc = "telnet" if r.random() < 0.07 else "ssh"
    dst = "legacy" if svc == "telnet" else pick(r, sb.SSH_SERVERS, [0.4, 0.4, 0.2])
    client = pick(r, sb.WORKSTATIONS[:25])
    return [
        Summary(client, dst, svc, "tcp", flag_of(r, {"SF": 0.90, "S1": 0.06, "RSTO": 0.02, "RSTR": 0.02}),
                eph(r), sb.SERVICE_PORT[svc], lognorm(r, 120, 1.5, 1, 20000),
                lognorm(r, 2500, 1.4, 300), lognorm(r, 9000, 1.8, 300, 2e8),
                content=benign_content(r, svc), rel_t=float(dt))
        for dt in np.sort(r.uniform(0, 30, int(r.integers(1, 3))))
    ]  # fmt: skip


def _automation(r):
    n = int(r.integers(6, 30))
    dst = pick(r, sb.SSH_SERVERS)
    src = "ssh-02" if dst == "ssh-01" else "ssh-01"
    out = []
    for dt in np.sort(r.uniform(0, r.uniform(3, 25), n)):
        c = benign_content(r, "ssh")
        c.update(logged_in=1, num_failed_logins=0)
        out.append(Summary(src, dst, "ssh", "tcp", flag_of(r, {"SF": 0.97, "RSTO": 0.02, "RSTR": 0.01}),
                           eph(r), 22, lognorm(r, 2.5, 0.5, 0, 60), lognorm(r, 2100, 0.2, 800),
                           lognorm(r, 2600, 0.3, 800), content=c, rel_t=float(dt)))  # fmt: skip
    return out


def _ftp(r):
    client = pick(r, sb.WORKSTATIONS) if r.random() < 0.6 else pick(r, sb.EXT_CLIENTS)
    ctrl = benign_content(r, "ftp")
    dur = lognorm(r, 25, 1.2, 1, 3000)
    out = [Summary(client, "files-ftp", "ftp", "tcp", flag_of(r, TCP_BENIGN_FLAGS), eph(r), 21,
                   dur, lognorm(r, 180, 0.8, 20), lognorm(r, 300, 0.8, 20), content=ctrl)]  # fmt: skip
    nd = int(r.integers(8, 51)) if r.random() < 0.10 else int(r.integers(1, 5))
    active = r.random() < 0.5
    for dt in np.sort(r.uniform(1, max(dur, 2), nd)):
        up = r.random() < 0.30
        big = lognorm(r, 50000, 2.2, 200, 5e8)
        c = benign_content(r, "ftp_data")
        c.update(logged_in=1, is_guest_login=ctrl["is_guest_login"])
        src, dst = ("files-ftp", client) if active else (client, "files-ftp")
        sbytes = (0 if up else big) if active else (big if up else 0)
        dbytes = (big if up else 0) if active else (0 if up else big)
        out.append(Summary(src, dst, "ftp_data", "tcp", flag_of(r, TCP_BENIGN_FLAGS),
                           20 if active else eph(r), 20, lognorm(r, 3, 1.3, 0, 800), sbytes,
                           dbytes, content=c, rel_t=float(dt)))  # fmt: skip
    return out


def _ntp(r):
    sport = 123 if r.random() < 0.6 else eph(r)
    return [Summary(pick(r, sb.WORKSTATIONS), "dns-ntp", "ntp_u", "udp", "SF", sport, 123,
                    0, 48, 48)]  # fmt: skip


def _simple(svc, dst, sbm, sbs, dbm, dbs, dm, ds, span, nmax, src=None):
    def make(r):
        client = src(r) if src else pick(r, sb.WORKSTATIONS)
        n = int(r.integers(1, nmax))
        return [
            Summary(client, dst(r) if callable(dst) else dst, svc, "tcp",
                    flag_of(r, TCP_BENIGN_FLAGS), eph(r), sb.SERVICE_PORT.get(svc, 0),
                    lognorm(r, dm, ds, 0, 20000), lognorm(r, sbm, sbs, 40),
                    lognorm(r, dbm, dbs, 0, 2e9), content=benign_content(r, svc), rel_t=float(dt))
            for dt in np.sort(r.uniform(0, span, n))
        ]  # fmt: skip

    return make


def _db(r):
    n = int(r.integers(8, 41)) if r.random() < 0.15 else int(r.integers(1, 5))
    src = "app" if r.random() < 0.7 else pick(r, sb.WORKSTATIONS[:30])
    return [
        Summary(src, "database", "sql_net", "tcp", flag_of(r, TCP_BENIGN_FLAGS), eph(r), 1521,
                lognorm(r, 3, 1.5, 0, 7200), lognorm(r, 1200, 1.2, 100),
                lognorm(r, 8000, 1.6, 100, 1e9), content=benign_content(r, "sql_net"), rel_t=float(dt))
        for dt in np.sort(r.uniform(0, 4, n))
    ]  # fmt: skip


def _udp_app(r):
    client, dst = pick(r, sb.WORKSTATIONS), pick(r, sb.EXT_APP)
    return [
        Summary(client, dst, "private", "udp", "SF", eph(r), int(r.integers(1024, 65535)),
                lognorm(r, 3, 1.5, 0, 7200), lognorm(r, 8000, 1.5, 40, 5e8),
                0 if r.random() < 0.3 else lognorm(r, 12000, 1.6, 0, 5e8), rel_t=float(dt))
        for dt in np.sort(r.uniform(0, 3, int(r.integers(1, 4))))
    ]  # fmt: skip


def _tcp_app(r):
    client = pick(r, sb.WORKSTATIONS)
    dst = "app" if r.random() < 0.5 else pick(r, sb.EXT_APP)
    return [
        Summary(client, dst, "other", "tcp", flag_of(r, TCP_BENIGN_FLAGS), eph(r),
                int(r.integers(1024, 65535)), short_duration(r, 0.5, 1.3, 0.08, 5, 300),
                lognorm(r, 900, 1.3, 40), lognorm(r, 4000, 1.6, 0, 5e8),
                content=benign_content(r, "other"), rel_t=float(dt))
        for dt in np.sort(r.uniform(0, 3, int(r.integers(1, 4))))
    ]  # fmt: skip


def _ping(r):
    n = int(r.integers(1, 6))
    size = int(pick(r, [32, 56, 64, 84, 1000], [0.2, 0.4, 0.2, 0.1, 0.1]))
    pool = list(sb.SERVER_NAMES) + list(sb.WORKSTATIONS)
    dst = pick(r, pool) if r.random() < 0.6 else pick(r, sb.EXT_WEB)
    src = pick(r, sb.WORKSTATIONS)
    return [
        Summary(src, dst, "eco_i", "icmp", "SF", src_bytes=size,
                dst_bytes=size if r.random() < 0.92 else 0, rel_t=i + float(r.normal(0, 0.01)))
        for i in range(n)
    ]  # fmt: skip


def _monitor(r):
    out, t = [], 0.0
    for host, services in sb.SERVERS.items():
        t += r.uniform(0.2, 0.6)
        out.append(
            Summary(sb.MONITOR, host, "eco_i", "icmp", "SF", src_bytes=56, dst_bytes=56, rel_t=t)
        )
        for svc in services:
            if svc in ("domain_u", "ntp_u", "finger", "auth"):
                continue
            t += r.uniform(0.2, 0.6)
            out.append(Summary(sb.MONITOR, host, svc, "tcp", "SF", eph(r), sb.SERVICE_PORT.get(svc, 0),
                               0, int(r.integers(0, 110)), int(r.integers(0, 350)),
                               content=benign_content(r, svc), rel_t=t))  # fmt: skip
    return out


def _retry(r):
    n = int(r.integers(5, 60))
    server = pick(r, sb.SERVER_NAMES)
    svc = pick(r, sb.SERVERS[server])
    if r.random() < 0.3:  # stale configuration pointing at a wrong port
        svc = sb.service_of_port(int(pick(r, list(sb.TOP_PORTS) + [8081, 9000, 5000, 6379])))
    proto = "udp" if svc in ("domain_u", "ntp_u") else "tcp"
    client = pick(r, sb.WORKSTATIONS)
    times = np.cumsum(r.uniform(0.3, 5.0, n))
    return [
        Summary(client, server, svc, proto,
                flag_of(r, {"REJ": 0.70, "S0": 0.30}) if proto == "tcp" else "REJ", eph(r),
                sb.SERVICE_PORT.get(svc, 0), rel_t=float(dt))
        for dt in times
    ]  # fmt: skip


def _stray(r):
    n = int(r.integers(1, 4))
    udp = r.random() < 0.3
    src = pick(r, sb.EXT_CLIENTS) if r.random() < 0.7 else pick(r, sb.WORKSTATIONS)
    dst = pick(r, list(sb.SERVER_NAMES) + list(sb.WORKSTATIONS))
    out = []
    for dt in np.sort(r.uniform(0, 8, n)):
        port = int(r.integers(1024, 65535))
        svc = "other" if r.random() < 0.25 else sb.service_of_port(port)
        flag = "REJ" if udp else flag_of(r, {"S0": 0.5, "REJ": 0.4, "RSTO": 0.06, "RSTR": 0.04})
        out.append(Summary(src, dst, svc, "udp" if udp else "tcp", flag, eph(r), port,
                           src_bytes=int(r.integers(20, 200)) if udp else 0, rel_t=float(dt)))  # fmt: skip
    return out


def _ident(r):
    dst = pick(r, sb.EXT_MAIL)
    return [
        Summary("mail", dst, "auth", "tcp", flag_of(r, {"SF": 0.5, "REJ": 0.5}), eph(r), 113,
                0, int(r.integers(7, 16)), int(r.integers(0, 40)), rel_t=float(dt))
        for dt in np.sort(r.uniform(0, 2, int(r.integers(1, 3))))
    ]  # fmt: skip


# Share of normal connections each behaviour produces (generator: BENIGN_MIX, without the
# flash crowd, which is a rare burst of hundreds of visitors).
BACKGROUND_MIX = [
    (_web, 0.40), (_dns, 0.15), (_smtp, 0.06), (_mailclient, 0.05), (_ssh, 0.04),
    (_automation, 0.012), (_ftp, 0.04), (_ntp, 0.03),
    (_simple("ldap", "directory", 400, 0.5, 2500, 0.9, 0.5, 1.2, 3, 4), 0.03),
    (_db, 0.03),
    (_simple("netbios_ssn", "fileshare", 5000, 1.8, 30000, 2.2, 6, 1.5, 5, 4), 0.03),
    (_udp_app, 0.04), (_tcp_app, 0.02), (_ping, 0.012), (_monitor, 0.03), (_retry, 0.01),
    (_stray, 0.015), (_ident, 0.004),
]  # fmt: skip
# Natural rate of normal connections in the office during working hours, per simulated
# second (IDS-Synth: 1.0 to 1.7 normal rows a second between 10:00 and 17:00).
BACKGROUND_NATURAL_RATE = 1.4


class Background:
    """Draws whole normal sessions in the generator's mix of behaviours."""

    def __init__(self, rng: np.random.Generator) -> None:
        self.rng = rng
        sizes = []
        probe = np.random.default_rng(7)
        for fn, _ in BACKGROUND_MIX:
            sizes.append(np.mean([len(fn(probe)) for _ in range(60)]))
        w = np.array([share / size for (_, share), size in zip(BACKGROUND_MIX, sizes, strict=True)])
        self.p = w / w.sum()
        self.mean_size = float(np.dot(self.p, sizes))

    def session(self) -> list[Summary]:
        """Return one normal session's connections with times relative to its start."""
        fn = BACKGROUND_MIX[int(self.rng.choice(len(BACKGROUND_MIX), p=self.p))][0]
        return fn(self.rng)
