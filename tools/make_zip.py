"""Build a zip of the project that another person can unzip and run.

python tools/make_zip.py [--verify] [--add "Project Documentation"] [--out dist]

One top folder, IDS-MTran-Console-<version>, so unzipping never spills files. Explicit rules
decide what goes in (docs/adr/0017): source, tests, docs, final model bundles, reports, sample
data and the launchers. Secrets, live capture data, keys, captures, caches and git are left
out. The build stops if anything that looks like a secret, a capture or a key would be
included. --verify unzips the result into a fresh folder, installs it and runs it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRS = ["idsc", "training", "evaluation", "tests", "docs", "models", "reports", "sample_data",
        "deploy", "tools", ".github"]  # fmt: skip
FILES = ["app.py", "pyproject.toml", "requirements.txt", "requirements-dev.txt",
         "requirements-train.txt", "render.yaml", ".gitignore", ".gitattributes", ".dockerignore",
         "README.md", "HOW_TO_SETUP.md", "ROLES.md", "START_HERE.md", "LICENCE.md",
         ".streamlit/config.toml", ".streamlit/secrets.example.toml"]  # fmt: skip
SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache",
             "__MACOSX", "node_modules", ".claude", "live", "dist"}  # fmt: skip
SKIP_PATHS = {"training/runs"}
LOCAL_SECRETS = {".idsc_key", ".streamlit/secrets.toml"}  # this computer's own, at the top level
SKIP_SUFFIXES = {".pyc", ".pyo", ".db", ".sqlite", ".sqlite3", ".log"}
KEEP_JSONL = {"sample_data/recorded_session.jsonl"}
CAPTURE_SUFFIXES = {".pcap", ".pcapng", ".cap"}
SECRET_FILES = {"secrets.toml", ".env"}
SECRET_PATTERNS = {
    "an admin password hash": re.compile(
        r"scrypt\$\d+\$\d+\$\d+\$[A-Za-z0-9+/]{16,}={0,2}\$[A-Za-z0-9+/]{20,}={0,2}"
    ),
    # a whole hard-coded value on its own line; placeholders and built strings do not match
    "a password": re.compile(
        r"\bpassword\s*=\s*[\"'][^\"'.<>{}\s]{4,}[\"']\s*(#.*)?$", re.IGNORECASE | re.MULTILINE
    ),
    "a private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}
SCRIPTS = {".sh", ".command"}  # LF endings and the executable bit
MAX_FILE = 50 * 2**20
EMAIL_LIMIT = 25 * 2**20
DATE = (2026, 1, 1, 0, 0, 0)  # every entry gets the same time, so the same tree gives the same zip


class Refused(Exception):
    """The build would ship something it must not."""


@dataclass
class Plan:
    files: dict[str, Path] = field(default_factory=dict)  # name inside the top folder to source
    excluded: Counter = field(default_factory=Counter)
    problems: list[str] = field(default_factory=list)


def _skip_reason(rel: str, path: Path) -> str | None:
    parts = rel.split("/")
    if any(p in SKIP_DIRS for p in parts[:-1]) or any(rel.startswith(s + "/") for s in SKIP_PATHS):
        return "folder never shipped (git, environments, caches, live/, dist/, training runs)"
    if parts[-1] == ".DS_Store":
        return "system files"
    if rel in LOCAL_SECRETS or (len(parts) == 1 and rel.startswith(".env")):
        return "this computer's secrets and keys"
    if path.suffix in SKIP_SUFFIXES:
        return "caches, databases and logs"
    if path.suffix == ".jsonl" and rel not in KEEP_JSONL:
        return "event files other than the recorded session"
    if rel.startswith("models/") and rel.count("/") == 1:
        return "loose files in models/ (only bundle folders ship)"
    return None


def _check(rel: str, path: Path, allow_large: bool) -> list[str]:
    name = path.name
    out = []
    if path.suffix.lower() in CAPTURE_SUFFIXES:
        out.append(f"{rel} is a packet capture")
    if name in (".key", ".idsc_key") or path.suffix == ".key":
        out.append(f"{rel} is a key file")
    if name in SECRET_FILES or name.startswith(".env"):
        out.append(f"{rel} is a secrets file")
    size = path.stat().st_size
    if size > MAX_FILE and not allow_large:
        out.append(f"{rel} is {size / 2**20:.0f} MB (over 50 MB; add --allow-large to ship it)")
    if size <= MAX_FILE:
        try:
            text = path.read_text(errors="strict")
        except (UnicodeDecodeError, OSError):
            text = ""
        for what, pattern in SECRET_PATTERNS.items():
            if pattern.search(text):
                out.append(f"{rel} contains {what}")
    return out


def plan(root: Path, extras: list[Path], with_reference: bool, with_checkpoints: bool,
         allow_large: bool) -> Plan:  # fmt: skip
    """Decide every file that goes in, and every reason something stays out."""
    p = Plan()
    dirs = DIRS + ["reference"] * with_reference + ["checkpoints"] * with_checkpoints
    sources = [(root / d, d) for d in dirs if (root / d).is_dir()]
    sources += [(root / f, f) for f in FILES if (root / f).is_file()]
    sources += [(e, f"extras/{e.name}") for e in extras]
    for src, base in sources:
        walk = [src] if src.is_file() else sorted(x for x in src.rglob("*") if x.is_file())
        for f in walk:
            if f.is_symlink():
                p.excluded["symbolic links"] += 1
                continue
            rel = base if src.is_file() else f"{base}/{f.relative_to(src).as_posix()}"
            reason = _skip_reason(rel, f)
            if reason:
                p.excluded[reason] += 1
                continue
            p.problems += _check(rel, f, allow_large)
            p.files[rel] = f
    for name in ("reference", "checkpoints"):
        if (root / name).is_dir() and name not in dirs:
            p.excluded[f"{name}/ (add --with-{name})"] += sum(
                1 for x in (root / name).rglob("*") if x.is_file()
            )
    if (root / "models").is_dir():
        p.problems += [f"models/{b.name} has no model_card.json" for b in (root / "models").iterdir()
                       if b.is_dir() and not (b / "model_card.json").exists()]  # fmt: skip
    return p


def git_check(root: Path, p: Plan) -> list[str]:
    """Compare with git: report surprises, and return problems for tracked secrets."""
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        print("Not a git checkout: the git cross-check was skipped.")
        return []
    tracked = {t for t in out.stdout.decode().split("\0") if t}
    included = {k for k in p.files if not k.startswith("extras/")}
    left_out = sorted(tracked - included)
    untracked_in = sorted(included - tracked)
    if left_out:
        print(f"Tracked by git but left out ({len(left_out)}): {', '.join(left_out[:12])}"
              f"{' ...' if len(left_out) > 12 else ''}")  # fmt: skip
    if untracked_in:
        print(f"Not tracked by git but included ({len(untracked_in)}): {', '.join(untracked_in[:12])}"
              f"{' ...' if len(untracked_in) > 12 else ''}")  # fmt: skip
    problems = []
    for t in sorted(tracked):
        f = root / t
        if f.is_file() and (f.name in SECRET_FILES or t == ".streamlit/secrets.toml"):
            problems.append(f"git tracks {t}, a secrets file: remove it from git first")
        elif f.is_file() and f.stat().st_size <= MAX_FILE:
            try:
                text = f.read_text()
            except (UnicodeDecodeError, OSError):
                continue
            problems += [f"git tracks {t}, which contains {w}"
                         for w, pat in SECRET_PATTERNS.items() if pat.search(text)]  # fmt: skip
    return problems


def version(root: Path) -> str:
    """Return the newest trained bundle's version, else today's date."""
    cards = [json.loads(c.read_text()) for c in (root / "models").glob("*/model_card.json")]
    real = [c for c in cards if not c.get("demo")]
    if real:
        return max(real, key=lambda c: c.get("exported_at", ""))["version"]
    return time.strftime("%Y-%m-%d")


def write_zip(p: Plan, top: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for rel in sorted(p.files):
            src = p.files[rel]
            data = src.read_bytes()
            script = src.suffix in SCRIPTS
            if script:
                data = data.replace(b"\r\n", b"\n")
            info = zipfile.ZipInfo(f"{top}/{rel}", DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            executable = script or (os.access(src, os.X_OK) and src.suffix != ".bat")
            mode = 0o755 if executable else 0o644
            info.external_attr = (0o100000 | mode) << 16  # regular file plus its permission bits
            info.create_system = 3  # Unix, so unzip tools honour the bits
            z.writestr(info, data)


def summary(dest: Path, p: Plan) -> None:
    digest = hashlib.sha256(dest.read_bytes()).hexdigest()
    size = dest.stat().st_size
    print(f"\nZip: {dest.resolve()}")
    print(f"Size: {size / 2**20:.1f} MB ({size:,} bytes)")
    print(f"SHA-256: {digest}")
    tops = Counter(r.split("/")[0] if "/" in r else "(top level)" for r in p.files)
    print("Files per top-level folder: " + ", ".join(f"{k} {v}" for k, v in sorted(tops.items())))
    print(
        "Left out: " + ("; ".join(f"{v} {k}" for k, v in sorted(p.excluded.items())) or "nothing")
    )
    if size > EMAIL_LIMIT:
        print("Over 25 MB, near email limits. The 10 largest files:")
        for rel in sorted(p.files, key=lambda r: -p.files[r].stat().st_size)[:10]:
            print(f"  {p.files[rel].stat().st_size / 2**20:6.1f} MB  {rel}")


def verify(dest: Path, top: str) -> bool:
    """Unzip into a fresh folder, install, run the doctor, the smoke test and a health check."""
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(dest) as z:
            z.extractall(tmp)
        for info in zipfile.ZipFile(dest).infolist():  # extractall drops permission bits
            os.chmod(Path(tmp) / info.filename, (info.external_attr >> 16) & 0o777)
        app = Path(tmp) / top
        venv_py = app / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        steps = [
            ("create .venv", [sys.executable, "-m", "venv", str(app / ".venv")]),
            ("install requirements.txt", [str(venv_py), "-m", "pip", "install", "--quiet",
                                          "--disable-pip-version-check", "-r", "requirements.txt"]),
            ("python -m idsc.doctor", [str(venv_py), "-m", "idsc.doctor"]),
            ("AppTest smoke over every page", [str(venv_py), "-m", "tools.smoke"]),
        ]  # fmt: skip
        for name, cmd in steps:
            print(f"verify: {name} ...", flush=True)
            r = subprocess.run(
                cmd, cwd=app, capture_output=True, text=True, timeout=1800, check=False
            )
            if r.returncode != 0:
                print(f"verify FAILED at {name}:\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
                return False
        print("verify: start the app headless and check /_stcore/health ...", flush=True)
        port = 8765
        env = {**os.environ, "IDSC_LOCAL_CAPTURE": "1"}
        proc = subprocess.Popen([str(venv_py), "-m", "streamlit", "run", "app.py", "--server.headless",
                                 "true", "--server.address", "127.0.0.1", "--server.port", str(port)],
                                cwd=app, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        ok = False
        try:
            for _ in range(60):
                time.sleep(1)
                try:
                    with direct.open(f"http://127.0.0.1:{port}/_stcore/health", timeout=2) as r:
                        ok = r.read().strip() == b"ok"
                except OSError:
                    continue
                if ok:
                    break
        finally:
            proc.terminate()
            proc.wait(timeout=20)
        print(f"verify: health check {'ok' if ok else 'FAILED'}")
        return ok


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--root", type=Path, default=ROOT, help="project folder (holds app.py)")
    ap.add_argument("--out", type=Path, default=None, help="output folder (default: dist/)")
    ap.add_argument("--with-reference", action="store_true", help="include reference/ (dataset)")
    ap.add_argument("--with-checkpoints", action="store_true", help="include checkpoints/")
    ap.add_argument("--add", type=Path, action="append", default=[],
                    help="extra file or folder, placed under extras/ (repeatable)")  # fmt: skip
    ap.add_argument("--allow-large", action="store_true", help="allow files over 50 MB")
    ap.add_argument("--verify", action="store_true", help="unzip, install and run the result")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    if not (root / "app.py").is_file():
        print(f"{root} has no app.py; pass the project folder with --root.")
        return 2
    missing = [a for a in args.add if not a.exists()]
    if missing:
        print(f"--add path not found: {', '.join(map(str, missing))}")
        return 2
    p = plan(root, [a.resolve() for a in args.add], args.with_reference, args.with_checkpoints,
             args.allow_large)  # fmt: skip
    problems = p.problems + git_check(root, p)
    if problems:
        print("Refusing to build the zip:")
        for x in problems:
            print(f"  - {x}")
        return 1
    top = f"IDS-MTran-Console-{version(root)}"
    dest = (args.out or root / "dist") / f"{top}.zip"
    write_zip(p, top, dest)
    summary(dest, p)
    if args.verify:
        ok = verify(dest, top)
        print(f"\nVerify: {'PASS' if ok else 'FAIL'}")
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
