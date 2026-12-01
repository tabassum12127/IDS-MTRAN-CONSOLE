"""The Range's hard safety rules, enforced by reading code."""

import ast
from pathlib import Path

import numpy as np
import pytest

from idsc.range import catalogue, engine, learn, sandbox

ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN = {
    "socket", "scapy", "subprocess", "requests", "urllib", "urllib3", "http", "httpx",
    "asyncio", "ssl", "ftplib", "smtplib", "telnetlib", "paramiko", "os", "sys", "shutil",
    "multiprocessing", "ctypes", "selectors", "select", "dpkt", "pickle", "importlib",
}  # fmt: skip


def _imports(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
        elif isinstance(node, ast.Call) and getattr(node.func, "id", "") in (
            "__import__",
            "exec",
            "eval",
            "open",
        ):
            names.add(node.func.id)
    return names


def test_range_imports_no_networking_or_process_modules():
    files = sorted((ROOT / "idsc/range").glob("*.py"))
    assert files
    for f in files:
        bad = _imports(f) & (FORBIDDEN | {"__import__", "exec", "eval", "open"})
        assert not bad, f"{f.name} imports {bad}"


def test_range_imports_only_core_schema_from_the_project():
    for f in (ROOT / "idsc/range").glob("*.py"):
        for node in ast.walk(ast.parse(f.read_text())):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("idsc"):
                assert node.module.startswith(("idsc.range", "idsc.core.schema")), (f, node.module)


def test_catalogue_is_exactly_the_twenty_ids_synth_scenarios():
    expected = {
        "dos": ["syn_flood", "icmp_reflection", "ping_flood", "udp_flood", "http_flood",
                "slow_dos", "fragment_attack", "ntp_amplification"],
        "probe": ["port_scan", "host_sweep", "service_enum", "slow_scan", "fin_xmas_scan"],
        "r2l": ["credential_bruteforce", "ftp_abuse", "web_exploit", "http_form_bruteforce"],
        "u2r": ["privilege_escalation", "rootkit_install", "http_tunnel"],
    }  # fmt: skip
    assert {f: [s.id for s in ss] for f, ss in catalogue.by_family().items()} == expected
    assert set(catalogue.UNSEEN) == {
        "ntp_amplification", "fin_xmas_scan", "http_form_bruteforce", "http_tunnel"
    }  # fmt: skip
    assert set(learn.CARDS) == set(catalogue.CATALOGUE)


@pytest.mark.parametrize("scenario", list(catalogue.CATALOGUE))
def test_summaries_hold_only_numbers_and_catalogue_names(scenario):
    s = catalogue.CATALOGUE[scenario]
    role = s.targets[0]
    host = sandbox.TARGET_ROLES[role][0]
    b = engine.behaviour(scenario, np.random.default_rng(0), host, "low")
    names = set(sandbox.SERVER_NAMES) | set(sandbox.WORKSTATIONS) | set(sandbox.DARK) | set(
        sandbox.EXT_CLIENTS + sandbox.EXT_WEB + sandbox.EXT_DNS + sandbox.EXT_MAIL + sandbox.EXT_APP
        + sandbox.BOTS + sandbox.SPOOFED + sandbox.REFLECTORS
    ) | {sandbox.MONITOR}  # fmt: skip
    for _ in range(200):
        x = b.next()
        f = x.features()
        assert x.src in names and x.dst in names  # names from the Sandbox Office, never addresses
        assert "." not in x.src and ":" not in x.src
        assert isinstance(x.sport, int) and isinstance(x.dport, int)
        for k, v in f.items():
            if k in ("protocol_type", "service", "flag"):
                assert isinstance(v, str) and v.isascii() and len(v) < 16
            else:
                assert isinstance(v, int), (k, v)


def test_requests_are_validated_against_the_catalogue():
    ok = {
        "scenario": "port_scan",
        "target": "web server",
        "intensity": 3,
        "duration_s": 30,
        "stealth": "high",
    }
    assert catalogue.validate(ok).scenario == "port_scan"
    bad = [
        {**ok, "scenario": "nmap -sS 10.0.0.1"},
        {**ok, "target": "10.0.0.5"},
        {**ok, "target": "workstation; rm -rf /"},
        {**ok, "intensity": 6},
        {**ok, "intensity": 0},
        {**ok, "intensity": True},
        {**ok, "intensity": "3"},
        {**ok, "duration_s": 9},
        {**ok, "duration_s": 61},
        {**ok, "stealth": "max"},
        {**ok, "payload": "GET / HTTP/1.1"},
        {**ok, "scenario": "slow_scan", "target": "whole office", "stealth": "high"},
        "port_scan",
    ]  # fmt: skip
    for raw in bad:
        with pytest.raises(ValueError):
            catalogue.validate(raw)


def test_learn_cards_are_defensive():
    words = (
        "exploit code",
        "payload",
        "shellcode",
        "metasploit",
        "nmap",
        "hydra",
        "sqlmap",
        "run this",
    )
    for card in learn.CARDS.values():
        text = " ".join(vars(card).values()).lower()
        assert not any(w in text for w in words), text
        assert card.defend
    assert learn.RULES[0] == "Simulation only. Nothing is sent to any network."
