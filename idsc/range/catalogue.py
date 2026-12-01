"""The closed catalogue: exactly the 20 IDS-Synth scenarios, their bounds and validation.

A player never sends events or free text. They send a request (scenario, target role,
intensity, duration, stealth) and validate() accepts it only if every field is one of the
values listed here. Anything else raises ValueError with a plain message.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from idsc.core.schema import CLASSES

FAMILIES = ("dos", "probe", "r2l", "u2r")
FAMILY_TITLES = {
    "dos": "Denial of service",
    "probe": "Probing",
    "r2l": "Remote to local",
    "u2r": "User to root",
}
INTENSITY = range(1, 6)
INTENSITY_EPS = {1: 2, 2: 5, 3: 10, 4: 20, 5: 40}  # events per wall second
DURATION_S = range(10, 61)
STEALTH = ("low", "medium", "high")

SERVER_ROLES = (
    "web server", "app server", "mail server", "name and time server", "file transfer server",
    "remote login server", "legacy server", "database", "directory", "file share",
)  # fmt: skip
WEB_ROLES = ("web server", "app server")


@dataclass(frozen=True)
class Scenario:
    """One catalogue entry."""

    id: str
    family: str
    title: str
    summary: str
    footprint: str
    targets: tuple[str, ...]
    stealth: bool = True
    unseen: bool = False


CATALOGUE: dict[str, Scenario] = {
    s.id: s
    for s in [
        Scenario("syn_flood", "dos", "SYN flood",
                 "Opens connections to one server and never finishes them.",
                 "Hundreds of half-open (S0) connections to one host in two seconds: count and serror_rate near the top.",
                 SERVER_ROLES),
        Scenario("icmp_reflection", "dos", "ICMP reflection",
                 "Many reflectors send echo replies the victim never asked for.",
                 "A storm of ecr_i records from hundreds of different sources to one host.",
                 (*SERVER_ROLES, "workstation")),
        Scenario("ping_flood", "dos", "Ping flood",
                 "One machine sends echo requests as fast as it can.",
                 "One source, one destination, eco_i, very high count; some runs set wrong_fragment.",
                 SERVER_ROLES),
        Scenario("udp_flood", "dos", "UDP flood",
                 "Floods a server with small datagrams to random or fixed ports.",
                 "Very high count of udp records with tiny src_bytes, often to many different services.",
                 SERVER_ROLES),
        Scenario("http_flood", "dos", "HTTP flood",
                 "A few dozen bots fetch the same pages with real handshakes.",
                 "Completed web connections (SF) at a high rate with unusually uniform request sizes.",
                 WEB_ROLES),
        Scenario("slow_dos", "dos", "Slow denial of service",
                 "Holds a few connections open for minutes to tie up the server.",
                 "Few long web connections in state S1 or RSTO; counts stay low, durations are long.",
                 WEB_ROLES, stealth=False),
        Scenario("fragment_attack", "dos", "Fragment attack",
                 "Sends malformed fragments that some systems fail to reassemble.",
                 "wrong_fragment above zero on small udp records to one host.",
                 SERVER_ROLES),
        Scenario("ntp_amplification", "dos", "NTP amplification",
                 "Reflectors answer forged time queries with large replies to the victim.",
                 "Large ntp_u replies from many sources to one host; looks like busy time traffic.",
                 SERVER_ROLES, unseen=True),
        Scenario("port_scan", "probe", "Port scan",
                 "Tries many ports on one host to see which answer.",
                 "Many services on one host in a short time: high diff_srv_rate, refused (REJ) or silent (S0) connections.",
                 (*SERVER_ROLES, "workstation")),
        Scenario("host_sweep", "probe", "Host sweep",
                 "Asks every address in the office whether a machine is there.",
                 "One source touching many destinations with the same service; srv_diff_host_rate high.",
                 ("whole office",)),
        Scenario("service_enum", "probe", "Service enumeration",
                 "Connects to open services and reads their banners.",
                 "Short completed connections to every service a host offers, plus refused ones nearby.",
                 SERVER_ROLES),
        Scenario("slow_scan", "probe", "Slow scan",
                 "One probe every few seconds against a handful of hosts.",
                 "Isolated refused or silent connections to odd ports; window counts barely move.",
                 ("whole office", *SERVER_ROLES), stealth=False),
        Scenario("fin_xmas_scan", "probe", "FIN and Xmas scan",
                 "Probes ports with flag patterns ordinary clients never send.",
                 "Flags SH and OTH, which are rare in training data, across many ports of one host.",
                 SERVER_ROLES, unseen=True),
        Scenario("credential_bruteforce", "r2l", "Credential guessing",
                 "Guesses passwords on a remote login, file transfer or mail service.",
                 "num_failed_logins above zero on many sessions to one service; sizes grow with the number of tries.",
                 ("remote login server", "file transfer server", "legacy server", "mail server")),
        Scenario("ftp_abuse", "r2l", "Guest FTP abuse",
                 "Uses a guest account to move large files on and off the file server.",
                 "is_guest_login with hot and num_file_creations raised, followed by very large ftp_data transfers.",
                 ("file transfer server",)),
        Scenario("web_exploit", "r2l", "Web exploit",
                 "Sends crafted requests to a web application.",
                 "Ordinary looking web sessions with hot and sometimes num_compromised above zero.",
                 WEB_ROLES),
        Scenario("http_form_bruteforce", "r2l", "Web form guessing",
                 "Guesses passwords through a web login form.",
                 "Failed logins on http, a service where the training data never saw them.",
                 WEB_ROLES, unseen=True),
        Scenario("privilege_escalation", "u2r", "Privilege escalation",
                 "A user session turns into an administrator session it should not have.",
                 "root_shell, num_root and su_attempted inside an ssh or telnet session.",
                 ("remote login server", "legacy server")),
        Scenario("rootkit_install", "u2r", "Rootkit install",
                 "An intruder with administrator rights hides tools on the host.",
                 "Many file creations and root commands in one session; content counters are extreme.",
                 ("remote login server", "legacy server", "file transfer server")),
        Scenario("http_tunnel", "u2r", "HTTP tunnel",
                 "Hides a remote shell inside a long web session.",
                 "A long, symmetrical web session; almost normal except for its length and balance.",
                 WEB_ROLES, unseen=True),
    ]
}  # fmt: skip
assert len(CATALOGUE) == 20 and all(s.family in CLASSES for s in CATALOGUE.values())
UNSEEN = tuple(k for k, s in CATALOGUE.items() if s.unseen)


@dataclass(frozen=True)
class Request:
    """A validated launch request."""

    scenario: str
    target: str
    intensity: int
    duration_s: int
    stealth: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "scenario": self.scenario,
            "target": self.target,
            "intensity": self.intensity,
            "duration_s": self.duration_s,
            "stealth": self.stealth,
        }


def _int(value: Any, name: str, allowed: range) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value not in allowed:
        raise ValueError(
            f"{name} must be a whole number from {allowed.start} to {allowed.stop - 1}."
        )
    return value


def validate(raw: dict[str, Any]) -> Request:
    """Return a Request if every field is a catalogue value, else raise ValueError."""
    if not isinstance(raw, dict) or set(raw) - {
        "scenario",
        "target",
        "intensity",
        "duration_s",
        "stealth",
    }:
        raise ValueError("A request has only scenario, target, intensity, duration_s and stealth.")
    scenario = CATALOGUE.get(raw.get("scenario")) if isinstance(raw.get("scenario"), str) else None
    if scenario is None:
        raise ValueError("Unknown scenario. Pick one from the catalogue.")
    target = raw.get("target")
    if not isinstance(target, str) or target not in scenario.targets:
        raise ValueError(f"{scenario.title} can target: {', '.join(scenario.targets)}.")
    stealth = raw.get("stealth", "low")
    if stealth not in STEALTH or (not scenario.stealth and stealth != "low"):
        raise ValueError("Stealth must be low, medium or high where the scenario offers it.")
    return Request(
        scenario.id,
        target,
        _int(raw.get("intensity"), "Intensity", INTENSITY),
        _int(raw.get("duration_s"), "Duration", DURATION_S),
        stealth,
    )


def by_family() -> dict[str, list[Scenario]]:
    """Return scenarios grouped by family, in catalogue order."""
    return {f: [s for s in CATALOGUE.values() if s.family == f] for f in FAMILIES}
