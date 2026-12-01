"""Learn cards: defensive explanations only. What the attack is, its footprint in the data,
why detection works or fails, and how to defend. No operational detail for real systems.
"""

from __future__ import annotations

from dataclasses import dataclass

from idsc.range.catalogue import CATALOGUE


@dataclass(frozen=True)
class Card:
    what: str
    footprint: str
    detection: str
    defend: str


_CARDS = {
    "syn_flood": (
        "A denial of service that fills a server's table of half-open connections.",
        "The window features carry it: count and serror_rate jump within two seconds.",
        "Both models catch fast floods easily. At intensity 1 or with high stealth the window looks far less unusual.",
        "SYN cookies, rate limits per source at the edge and upstream filtering of spoofed sources.",
    ),
    "icmp_reflection": (
        "Third-party machines are tricked into sending replies to the victim.",
        "Echo replies (ecr_i) from hundreds of sources with nobody having asked.",
        "Easy for both models: the service and the volume are distinctive.",
        "Drop unsolicited echo replies at the border and ask providers to filter spoofed traffic.",
    ),
    "ping_flood": (
        "One machine overwhelms a host with echo requests.",
        "One source, one destination, very high count, sometimes oversized or fragmented packets.",
        "Easy at any intensity above the lowest.",
        "Rate-limit ICMP per source and block oversized or fragmented echo requests.",
    ),
    "udp_flood": (
        "A flood of small datagrams that the server must inspect and reject.",
        "High count of tiny udp records, often to many different services.",
        "Easy when fast. Spread over random ports, srv_count stays low but count still climbs.",
        "Close unused UDP services, rate-limit and filter at the network edge.",
    ),
    "http_flood": (
        "Bots make real web requests to exhaust the application.",
        "Completed connections at a high rate with uniform request sizes and few sources.",
        "Harder: it resembles a flash crowd. The uniform sizes and repeated sources give it away.",
        "Application rate limits, challenge pages for suspicious clients and caching.",
    ),
    "slow_dos": (
        "Holds connections open for minutes so legitimate users cannot get one.",
        "Few long connections in state S1 or RSTO; the window counts stay low.",
        "Often missed: there is no burst, only unusually long, unfinished sessions.",
        "Minimum transfer rates and header timeouts on the web server, and connection caps per source.",
    ),
    "fragment_attack": (
        "Malformed fragments that some systems handle badly.",
        "wrong_fragment above zero, which normal traffic almost never shows.",
        "Easy: one header field is almost a signature on its own.",
        "Patch the network stack and drop malformed fragments at the border.",
    ),
    "ntp_amplification": (
        "Small forged queries make time servers send large replies to the victim.",
        "Large ntp_u replies from many sources; the training data never contained it.",
        "Unseen by the model. Watch whether it is called dos, missed as normal or flagged unfamiliar.",
        "Disable monitoring queries on time servers and filter spoofed traffic upstream.",
    ),
    "port_scan": (
        "Reconnaissance: finding which services a host offers.",
        "Many different services on one host: diff_srv_rate high, many REJ or S0 flags.",
        "Fast scans are easy. High stealth means one probe every few seconds and window features stay calm.",
        "Close unused ports, alert on many refused connections from one source and use a firewall default deny.",
    ),
    "host_sweep": (
        "Reconnaissance: finding which machines exist.",
        "One source touching many destinations with the same service.",
        "Fair: a monitoring box does something similar, which is why the data has normal sweeps too.",
        "Keep an inventory of expected scanners and alert on unexpected sources that touch many hosts.",
    ),
    "service_enum": (
        "Reconnaissance: reading service banners and versions.",
        "Short completed connections to every service of a host, mixed with refused ones.",
        "Moderate: completed handshakes look ordinary one by one.",
        "Hide version banners, keep services patched and watch for one source touching every service.",
    ),
    "slow_scan": (
        "Reconnaissance stretched out to stay under rate thresholds.",
        "Isolated refused or silent connections; almost nothing in the windows.",
        "Often missed, by design. Each record alone looks like a stray connection.",
        "Long-horizon correlation per source, honeypot ports and logging that keeps days, not seconds.",
    ),
    "fin_xmas_scan": (
        "A scan using flag combinations normal clients never send.",
        "Flags SH and OTH across many ports of one host.",
        "Unseen by the model. The rare flags often make it unfamiliar even when the class is wrong.",
        "Stateful firewalls drop packets that do not belong to a valid connection.",
    ),
    "credential_bruteforce": (
        "Guessing passwords against a login service.",
        "num_failed_logins above zero on many sessions; sizes grow with each try.",
        "The content features carry it. The header-only lite28 model misses many runs; full41 catches most.",
        "Multi-factor sign-in, lockouts with back-off, keys instead of passwords and alerts on failed logins.",
    ),
    "ftp_abuse": (
        "Misusing a guest account to store or take files.",
        "is_guest_login with hot and file creations, then very large transfers.",
        "Header-only sensors see big transfers, which also happen normally. Content features make it clear.",
        "Disable anonymous upload, set quotas and monitor guest activity.",
    ),
    "web_exploit": (
        "Crafted requests that make a web application misbehave.",
        "Ordinary sizes and flags; hot and num_compromised above zero inside the session.",
        "Hard for lite28: the headers look normal. full41 does better but overlaps with normal web.",
        "Patch applications, validate input, use a web application firewall and least privilege.",
    ),
    "http_form_bruteforce": (
        "Password guessing through a web login form.",
        "Failed logins on http, which the training data never had.",
        "Unseen by the model. A useful test of whether a new service for an old trick is noticed.",
        "Rate-limit login forms, add multi-factor sign-in and lock out after repeated failures.",
    ),
    "privilege_escalation": (
        "A normal user session gains administrator rights it should not have.",
        "root_shell, num_root and su_attempted inside one session.",
        "Invisible to lite28, which cannot see content. full41 catches most runs, though admins look similar.",
        "Patch local flaws, limit sudo, log privileged commands and review them.",
    ),
    "rootkit_install": (
        "An intruder hides tools on a host after gaining administrator rights.",
        "Many file creations and root commands in one session.",
        "lite28 misses it; full41 catches it easily because the counters are extreme.",
        "File integrity monitoring, secure boot and rebuilding compromised hosts from known images.",
    ),
    "http_tunnel": (
        "A remote shell hidden inside a long web session.",
        "Long, balanced web sessions; otherwise close to normal.",
        "Unseen and hard. Expect misses; duration and balance are the only hints.",
        "Egress proxies with inspection, limits on session length and alerts on long-lived web sessions.",
    ),
}
assert set(_CARDS) == set(CATALOGUE)
CARDS = {k: Card(*v) for k, v in _CARDS.items()}
RULES = (
    "Simulation only. Nothing is sent to any network.",
    "You pick from a closed list. You cannot type a target, an address or any text except your codename.",
    "Your codename, scenarios, settings and times are kept in an audit log while the server runs. No addresses are stored.",
    "Range events are labelled SIMULATED and never count towards the model's reported accuracy.",
    "Do not use what you learn here against systems you do not own or have permission to test.",
)

CONTENT_FAMILIES = ("r2l", "u2r")


def reason(family: str, detected_share: float | None, header_only: bool) -> str:
    """Return a plain sentence on why a run was caught or missed."""
    if detected_share is None:
        return "No events were scored, so there is nothing to explain yet."
    if detected_share >= 0.8:
        text = "Caught: most events crossed the alert threshold."
    elif detected_share >= 0.2:
        text = "Partly caught: some events looked like attacks, others passed as normal."
    else:
        text = "Missed: most events looked like normal traffic to the model."
    if header_only and family in CONTENT_FAMILIES:
        text += (
            " The header-only sensor cannot see content counters such as failed logins or root"
            " shells, which is where this kind of attack shows."
        )
    return text


def try_next(scenario: str, stealth: str, intensity: int, detected_share: float | None) -> str:
    """Suggest one change for the next run, as a defender would test a sensor."""
    from idsc.range.catalogue import CATALOGUE

    s = CATALOGUE[scenario]
    if detected_share is None:
        return "Launch it again and watch your lane in the viewport."
    if detected_share >= 0.8 and s.stealth and stealth != "high":
        return "Try the same attack at a higher stealth level and see where detection breaks down."
    if detected_share >= 0.8 and intensity > 1:
        return (
            "Try intensity 1: a quieter run tests whether the window features still give it away."
        )
    if detected_share < 0.2 and s.family in CONTENT_FAMILIES:
        return "Ask the organisers to switch the sensor to network and host, then run it again."
    if detected_share < 0.2 and intensity < 5:
        return "Raise the intensity and compare how the window features change."
    if s.unseen:
        return "Compare it with a known attack of the same family and check the unfamiliar count."
    return "Try an attack from another family and compare the reports."
