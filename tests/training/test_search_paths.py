"""Checkpoints of the two feature sets must never share a file name."""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "training" / "search.py"


def test_checkpoint_path_names_the_feature_set():
    tree = ast.parse(SRC.read_text())
    names = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.JoinedStr)
        and any(isinstance(v, ast.Constant) and str(v.value).endswith(".pt") for v in n.values)
    ]
    assert names, "no checkpoint path found"
    for n in names:
        parts = [ast.unparse(v.value) for v in n.values if isinstance(v, ast.FormattedValue)]
        assert "self.fs" in parts, ast.unparse(n)
