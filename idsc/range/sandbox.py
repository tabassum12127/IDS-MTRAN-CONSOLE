"""The Sandbox Office: a fictional network of named virtual hosts. There are no addresses.

The inventory mirrors the IDS-Synth data card and the SERVERS table in
reference/ids_synth/generate_realistic_ids_dataset.py: 60 workstations, 13 servers, outside
clients and servers, attacker machines, spoofed sources and reflectors. Hosts are names only.
"""

from __future__ import annotations

# Server name -> services it offers (generator ids 1 to 13, in order).
SERVERS: dict[str, tuple[str, ...]] = {
    "web-01": ("http", "http_443"),
    "web-02": ("http", "http_443"),
    "mail": ("smtp", "pop_3", "imap4"),
    "dns-ntp": ("domain_u", "ntp_u"),
    "files-ftp": ("ftp", "ftp_data"),
    "ssh-01": ("ssh",),
    "ssh-02": ("ssh",),
    "legacy": ("telnet", "ssh", "finger", "auth"),
    "database": ("sql_net",),
    "directory": ("ldap",),
    "fileshare": ("netbios_ssn",),
    "app": ("other", "http"),
    "dns-02": ("domain_u",),
}
SERVER_NAMES = tuple(SERVERS)
WEB_SERVERS = ("web-01", "web-02", "app")
SSH_SERVERS = ("ssh-01", "ssh-02", "legacy")
MONITOR = "monitor"

WORKSTATIONS = tuple(f"ws-{i:02d}" for i in range(1, 61))
DARK = tuple(f"unused-{i:03d}" for i in range(1, 131))  # internal names with no machine
EXT_CLIENTS = tuple(f"visitor-{i:03d}" for i in range(1, 601))
EXT_WEB = tuple(f"site-{i:03d}" for i in range(1, 151))
EXT_DNS = tuple(f"resolver-{i}" for i in range(1, 6))
EXT_MAIL = tuple(f"mailhub-{i:02d}" for i in range(1, 16))
EXT_APP = tuple(f"cloudapp-{i:03d}" for i in range(1, 101))
BOTS = tuple(f"bot-{i:02d}" for i in range(1, 81))
SPOOFED = tuple(f"spoofed-{i:04d}" for i in range(1, 1001))
REFLECTORS = tuple(f"reflector-{i:04d}" for i in range(1, 1001))

PORT_SERVICE = {
    80: "http", 443: "http_443", 25: "smtp", 21: "ftp", 20: "ftp_data", 22: "ssh",
    23: "telnet", 110: "pop_3", 143: "imap4", 389: "ldap", 1521: "sql_net",
    139: "netbios_ssn", 113: "auth", 79: "finger", 53: "domain_u", 123: "ntp_u",
}  # fmt: skip
SERVICE_PORT = {v: k for k, v in PORT_SERVICE.items()}
TOP_PORTS = (
    21, 22, 23, 25, 53, 79, 80, 110, 111, 113, 135, 139, 143, 389, 443, 445, 587, 993, 995,
    1433, 1521, 1723, 3306, 3389, 5432, 5900, 8000, 8080, 8443, 9100,
)  # fmt: skip

# Target roles a player can pick from. Each maps to the hosts that fill that role.
TARGET_ROLES: dict[str, tuple[str, ...]] = {
    "web server": ("web-01", "web-02"),
    "app server": ("app",),
    "mail server": ("mail",),
    "name and time server": ("dns-ntp", "dns-02"),
    "file transfer server": ("files-ftp",),
    "remote login server": ("ssh-01", "ssh-02"),
    "legacy server": ("legacy",),
    "database": ("database",),
    "directory": ("directory",),
    "file share": ("fileshare",),
    "workstation": WORKSTATIONS[:8],
    "whole office": ("office",),  # sweeps and slow scans range over many hosts
}


def service_of_port(port: int) -> str:
    """Return the service name the dataset uses for a port."""
    return PORT_SERVICE.get(int(port), "other" if port < 1024 else "private")


def open_ports(host: str) -> set[int]:
    """Return the ports a host answers on (servers by role, half the workstations on 139)."""
    if host in SERVERS:
        return {SERVICE_PORT[s] for s in SERVERS[host] if s in SERVICE_PORT}
    if host in WORKSTATIONS and int(host[3:]) % 2 == 0:
        return {139}
    return set()


def alive(host: str) -> bool:
    """Return True if a machine answers at this name."""
    return host in SERVERS or host in WORKSTATIONS or host == MONITOR
