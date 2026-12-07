"""The share-pack builder: what goes in, what stays out, and when it refuses to build."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import zipfile
from pathlib import Path

import pytest

from tools import make_zip

TOP = "IDS-MTran-Console-9.9.9"
# Planted secrets are assembled at run time, so this file itself never looks like one.
HASH = "scr" + "ypt$16384$8$1$c2FsdHNhbHRzYWx0c2FsdA==$ZGlnZXN0ZGlnZXN0ZGlnZXN0ZGlnZXN0"
KEY_HEADER = "-----BEGIN OPENSSH PRIVATE " + "KEY-----"


def tree(root: Path) -> Path:
    files = {
        "app.py": "print('app')\n",
        "README.md": "# readme\n",
        "START_HERE.md": "# start\n",
        "idsc/__init__.py": "",
        "idsc/__pycache__/x.cpython-312.pyc": "junk",
        "tools/start.sh": "#!/bin/bash\r\necho hi\r\n",
        "tools/start.bat": "@echo off\r\necho hi\r\n",
        "models/lite28-1.0.0/model_card.json": json.dumps(
            {"version": "9.9.9", "demo": False, "exported_at": "2026"}
        ),
        "models/lite28-demo/model_card.json": json.dumps({"version": "0.0.1", "demo": True}),
        "sample_data/recorded_session.jsonl": "{}\n",
        "sample_data/other.jsonl": "{}\n",
        "docs/.DS_Store": "x",
        "live/events.jsonl": "{}\n",
        "live/.key": "ab" * 32,
        ".idsc_key": "ab" * 32,
        ".streamlit/config.toml": "[server]\n",
        ".streamlit/secrets.toml": f'[admins]\nadmin = "{HASH}"\n',
        ".streamlit/secrets.example.toml": '# admin = "scrypt$16384$8$1$...$..."\n',
        "dist/old.zip": "x",
        "training/runs/r1/log.txt": "x",
    }
    for rel, text in files.items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
    (root / "tools/start.sh").chmod(0o755)
    return root


def build(root: Path, *extra: str) -> tuple[int, Path]:
    out = root.parent / "out"
    return make_zip.main(["--root", str(root), "--out", str(out), *extra]), out / f"{TOP}.zip"


def test_clean_tree_ships_the_right_files_with_their_modes(tmp_path, capsys):
    code, dest = build(tree(tmp_path / "p"))
    assert code == 0, capsys.readouterr().out
    z = zipfile.ZipFile(dest)
    names = z.namelist()
    assert names == sorted(names) and all(n.startswith(f"{TOP}/") for n in names)
    rel = {n.removeprefix(f"{TOP}/") for n in names}
    assert {"app.py", "README.md", "START_HERE.md", "idsc/__init__.py", "tools/start.sh",
            "tools/start.bat", "sample_data/recorded_session.jsonl", ".streamlit/config.toml",
            ".streamlit/secrets.example.toml", "models/lite28-1.0.0/model_card.json"} <= rel  # fmt: skip
    for never in ("live/", ".idsc_key", "secrets.toml", "dist/", "training/runs", "__pycache__",
                  ".DS_Store", "other.jsonl"):  # fmt: skip
        assert not [r for r in rel if never in r and r != ".streamlit/secrets.example.toml"], never
    mode = lambda n: (z.getinfo(f"{TOP}/{n}").external_attr >> 16) & 0o777  # noqa: E731
    assert mode("tools/start.sh") == 0o755 and mode("tools/start.bat") == 0o644
    assert z.read(f"{TOP}/tools/start.sh") == b"#!/bin/bash\necho hi\n"
    assert z.read(f"{TOP}/tools/start.bat") == b"@echo off\r\necho hi\r\n"
    out = capsys.readouterr().out
    assert "SHA-256: " + hashlib.sha256(dest.read_bytes()).hexdigest() in out
    assert "Files per top-level folder" in out and "Left out" in out


def test_same_tree_gives_the_same_zip(tmp_path):
    root = tree(tmp_path / "p")
    _, dest = build(root)
    first = dest.read_bytes()
    os.utime(root / "app.py", (1, 1))
    _, dest = build(root)
    assert dest.read_bytes() == first


@pytest.mark.parametrize(
    ("rel", "text", "says"),
    [
        ("deploy/settings.toml", 'password = "hunter22"\n', "contains a password"),
        (
            "docs/notes.md",
            f"admin = {HASH}\n",
            "admin password hash",
        ),
        ("tools/id_rsa.txt", KEY_HEADER + "\n", "private key"),
        ("tests/data/home.pcap", "not really a capture", "packet capture"),
        ("docs/backup.key", "ab" * 32, "key file"),
        ("deploy/secrets.toml", "[admins]\n", "secrets file"),
        ("idsc/.env", "X=1\n", "secrets file"),
    ],
)
def test_planted_secrets_captures_and_keys_stop_the_build(tmp_path, capsys, rel, text, says):
    root = tree(tmp_path / "p")
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text)
    code, dest = build(root)
    out = capsys.readouterr().out
    assert code == 1 and "Refusing to build" in out and says in out and not dest.exists()


def test_extras_are_checked_too(tmp_path, capsys):
    root = tree(tmp_path / "p")
    extra = tmp_path / "Report"
    extra.mkdir()
    (extra / "report.docx").write_bytes(b"PK\x03\x04 not text")
    code, dest = build(root, "--add", str(extra))
    assert code == 0 and f"{TOP}/extras/Report/report.docx" in zipfile.ZipFile(dest).namelist()
    (extra / "capture.pcapng").write_bytes(b"\x0a\x0d\x0d\x0a")
    code, _ = build(root, "--add", str(extra))
    assert (
        code == 1 and "extras/Report/capture.pcapng is a packet capture" in capsys.readouterr().out
    )


def test_large_files_need_a_flag(tmp_path, capsys):
    root = tree(tmp_path / "p")
    with open(root / "models/lite28-1.0.0/model.onnx", "wb") as f:
        f.truncate(51 * 2**20)
    assert build(root)[0] == 1 and "over 50 MB" in capsys.readouterr().out
    assert build(root, "--allow-large")[0] == 0


def test_a_secret_tracked_by_git_fails_even_though_it_is_left_out(tmp_path, capsys):
    root = tree(tmp_path / "p")
    git = ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid"]
    subprocess.run([*git, "init", "-q"], cwd=root, check=True)
    subprocess.run([*git, "add", "-f", "app.py", ".streamlit/secrets.toml"], cwd=root, check=True)
    subprocess.run([*git, "commit", "-q", "-m", "x"], cwd=root, check=True)
    code, _ = build(root)
    out = capsys.readouterr().out
    assert code == 1 and "git tracks .streamlit/secrets.toml" in out
    assert "Not tracked by git but included" in out


def test_version_falls_back_to_the_date(tmp_path):
    (tmp_path / "models").mkdir()
    assert len(make_zip.version(tmp_path)) == 10
