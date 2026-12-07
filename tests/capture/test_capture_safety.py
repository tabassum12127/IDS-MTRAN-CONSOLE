"""Passive only, own traffic only, headers only: checked on the code itself."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from idsc.capture import cmd
from idsc.core.schema import IdscError

ROOT = Path(__file__).resolve().parents[2]
CAPTURE = sorted((ROOT / "idsc/capture").glob("*.py"))
MONITOR_FLAGS = {"-I", "--monitor-mode"}


def _names(tree: ast.AST) -> set[str]:
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module.split(".")[0])
        elif isinstance(node, ast.Name):
            out.add(node.id)
        elif isinstance(node, ast.Attribute):
            out.add(node.attr)
    return out


@pytest.mark.parametrize("path", CAPTURE, ids=lambda p: p.name)
def test_capture_code_cannot_send(path):
    names = _names(ast.parse(path.read_text()))
    assert not names & {"scapy", "sendp", "sendto", "sendall"}, path.name
    if path.name != "selftest.py":  # the loopback self-test is the one place a socket may open
        assert "socket" not in names, path.name


def _python_files():
    yield from CAPTURE
    yield from (ROOT / "tools").glob("*.py")
    doctor = ROOT / "idsc/doctor.py"
    if doctor.exists():
        yield doctor


@pytest.mark.parametrize("path", list(_python_files()), ids=lambda p: p.name)
def test_no_shell_true(path):
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.keyword) and node.arg == "shell":
            assert isinstance(node.value, ast.Constant) and node.value.value is False, path.name


@pytest.mark.parametrize("build", [cmd.tcpdump_args, cmd.dumpcap_args])
def test_capture_arguments_are_own_traffic_and_headers_only(build):
    args = build("en0")
    assert isinstance(args, list) and "-p" in args
    assert args[args.index("-s") + 1] == "128"
    assert not MONITOR_FLAGS & set(args)
    assert "ip or ip6" in args and args[args.index("-i") + 1] == "en0"


@pytest.mark.parametrize("name", ["", "en0; rm -rf /", "$(id)", "a" * 17, "en 0", "-I", "en0\n"])
def test_interface_pattern_is_enforced(name):
    with pytest.raises(IdscError):
        cmd.tcpdump_args(name)


def test_interface_must_be_one_the_machine_lists():
    assert cmd.choose_interface(None, ["lo0", "en0"], "en0") == "en0"
    assert cmd.choose_interface("lo0", ["lo0", "en0"], "en0") == "lo0"
    with pytest.raises(IdscError, match="no interface called"):
        cmd.choose_interface("en9", ["lo0", "en0"], "en0")
    with pytest.raises(IdscError, match="No active"):
        cmd.choose_interface(None, ["lo0"], None)


def test_printed_pipeline_puts_sudo_on_the_capture_tool_only():
    text = cmd.pipeline_text("en0")
    left, right = text.split(" | ")
    assert left.startswith("sudo tcpdump -i en0 -p -n -U -s 128 -w - 'ip or ip6'")
    assert "sudo" not in right and right.endswith(
        "-m idsc.capture --stdin --iface en0 --out live/events.jsonl"
    )


def test_route_and_interface_parsers():
    mac = "   route to: default\ndestination: default\n  gateway: 192.0.2.1\n  interface: en0\n"
    assert cmd.parse_route_get(mac) == "en0"
    assert cmd.parse_route_get("route: writing to routing socket: not in table") is None
    assert (
        cmd.parse_ip_route("default via 192.0.2.1 dev wlp2s0 proto dhcp metric 600\n") == "wlp2s0"
    )
    assert cmd.parse_ip_route("") is None
    assert cmd.parse_ifconfig_list("lo0 gif0 en0 utun3\n") == ["lo0", "gif0", "en0", "utun3"]
    win = "1. \\Device\\NPF_{ABC} (Wi-Fi)\n2. \\Device\\NPF_Loopback (Adapter for loopback)\n"
    assert cmd.parse_dumpcap_list(win) == ["1", "2"]


def test_only_tools_and_tests_import_capture():
    for path in ROOT.glob("**/*.py"):
        rel = path.relative_to(ROOT).parts
        if rel[0] in {"tests", "tools", ".venv", "reference", "dist"} or rel[:2] == (
            "idsc",
            "capture",
        ):
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("idsc.capture"), path
            elif isinstance(node, ast.Import):
                assert not any(a.name.startswith("idsc.capture") for a in node.names), path


def test_selftest_stays_on_loopback():
    import re

    from idsc.capture import selftest

    text = (ROOT / "idsc/capture/selftest.py").read_text()
    assert set(re.findall(r"\d+\.\d+\.\d+\.\d+", text)) == {"127.0.0.1"}
    assert "localhost" not in text and "0.0.0.0" not in text
    assert selftest.run(2) == 0
