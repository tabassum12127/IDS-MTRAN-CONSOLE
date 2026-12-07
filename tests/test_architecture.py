"""Enforce the package dependency rule (docs/adr/0006) by reading every import with ast."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Package -> project packages it may import. A package may always import itself.
ALLOWED = {
    "idsc.core": set(),
    "idsc.auth": set(),
    "idsc.range": {"idsc.core.schema"},
    "idsc.data": {"idsc.core.schema"},
    "idsc.streams": {"idsc.core.schema"},
    "idsc.capture": {"idsc.core.schema", "idsc.streams"},
    "idsc.store": {"idsc.core", "idsc.data", "idsc.streams"},
    "idsc.service": {
        "idsc.core",
        "idsc.data",
        "idsc.streams",
        "idsc.store",
        "idsc.range",
        "idsc.auth",
    },
    "idsc.doctor": {"idsc.core"},  # runs the sensor as a program, never imports it
    "idsc.ui": {"idsc.core", "idsc.service", "idsc.store", "idsc.auth"},
    "training": {"idsc.core", "idsc.data", "evaluation.metrics"},
    "evaluation": {
        "idsc.core",
        "idsc.data",
        "idsc.service",
        "idsc.auth",
    },  # range_report drives the hub
    "app": {"idsc.core", "idsc.service", "idsc.store", "idsc.ui", "idsc.auth"},
}
PROJECT = ("idsc", "training", "evaluation", "tools", "app")


def package_of(path: Path) -> str:
    parts = path.relative_to(ROOT).with_suffix("").parts
    if parts[0] == "idsc":
        return ".".join(parts[:2])
    return parts[0]


def imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text())
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.append(node.module)
    return [n for n in names if n.split(".")[0] in PROJECT]


def allowed(source: str, target: str) -> bool:
    if target == source or target.startswith(source + "."):
        return True
    return any(target == a or target.startswith(a + ".") for a in ALLOWED[source])


def test_dependency_rule():
    files = [
        ROOT / "app.py",
        *ROOT.glob("idsc/**/*.py"),
        *ROOT.glob("training/*.py"),
        *ROOT.glob("evaluation/*.py"),
    ]
    violations = []
    for f in files:
        source = package_of(f)
        if source == "idsc.__init__":
            continue
        for target in imports(f):
            if not allowed(source, target):
                violations.append(f"{f.relative_to(ROOT)} imports {target}")
    assert not violations, "\n".join(violations)


def test_app_never_imports_training():
    for f in [ROOT / "app.py", *ROOT.glob("idsc/**/*.py")]:
        assert not any(t.startswith("training") for t in imports(f)), f


def test_rule_rejects_upward_imports():
    assert not allowed("idsc.core", "idsc.service.runner")
    assert not allowed("idsc.streams", "idsc.core.bundle")
    assert not allowed("idsc.ui", "idsc.streams.pcap")
    assert not allowed("idsc.range", "idsc.streams.windows")
    assert not allowed("idsc.auth", "idsc.core.schema")
    assert not allowed("idsc.ui", "idsc.range.engine")
    assert not allowed("idsc.capture", "idsc.core.bundle")
    assert not allowed("idsc.core", "idsc.capture.sensor")
    assert not allowed("idsc.range", "idsc.capture.cmd")
