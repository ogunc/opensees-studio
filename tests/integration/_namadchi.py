"""Shared steps of the tests that compare an example with the original script it was solved from.

Each example of ``tests/data/namadchi`` has a reference file written by running
the original OpenSeesPy script (``<name>_reference.py`` beside it, 17 significant
digits). A test runs the committed ``examples/<name>.osmodel`` through the
analysis CLI, exactly as the application does, reads the results back with
``load_results`` and compares them with the reference.

The difference reported is relative to the size of the quantity: the largest
``|ours - reference|`` over a history (or a set of values) divided by the
largest ``|reference|`` of it, so a value that crosses zero is not divided by
nothing.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

from opensees_studio.child_cli import analysis_cli_command
from opensees_studio.services.result_store import load_manifest, load_results

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples"
REFERENCES = ROOT / "tests" / "data" / "namadchi"


def reference(name: str) -> dict[str, Any]:
    """The reference results of example ``name``, as the original script wrote them."""
    data: dict[str, Any] = json.loads(
        (REFERENCES / f"{name}.reference.json").read_text(encoding="utf-8")
    )
    return data


def run_cli(name: str, cases: list[int], out: Path, timeout: float = 1800.0) -> dict[int, Any]:
    """Run ``cases`` of ``examples/<name>.osmodel`` through the analysis CLI; results by case."""
    cmd = [
        *analysis_cli_command(),
        "--project",
        str(EXAMPLES / f"{name}.osmodel"),
        "--cases",
        *(str(c) for c in cases),
        "--out",
        str(out),
    ]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout)
    assert proc.returncode == 0, proc.stdout[-4000:] + proc.stderr[-4000:]
    entries = load_manifest(out)["cases"]
    return {int(e["case_id"]): load_results(e, out) for e in entries}


def relative_difference(ours: Any, theirs: Any) -> float:
    """``max |ours - theirs| / max |theirs|`` (0 when both are zero)."""
    a = np.asarray(ours, dtype=float)
    b = np.asarray(theirs, dtype=float)
    assert a.shape == b.shape, f"{a.shape} against {b.shape}"
    scale = float(np.max(np.abs(b))) if b.size else 0.0
    diff = float(np.max(np.abs(a - b))) if a.size else 0.0
    if scale == 0.0:
        return diff
    return diff / scale
