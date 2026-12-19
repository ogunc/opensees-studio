"""Nothing that prints stops on the console's encoding.

A Turkish Windows console in a pipe or a log file is cp1254, a western one
cp1252, and some CI shells are ASCII. Two example scripts stopped there with
``UnicodeEncodeError`` while printing the Greek beta of a seismic summary, and
the analysis child wrote its stderr in that code page while every parent
decodes it as UTF-8. ``opensees_studio.console.use_utf8_streams`` is the fix;
these tests run the real processes with ``PYTHONIOENCODING`` set to each of
those encodings.

* Every example script, on a copy of ``examples/``: exit code 0, and the
  ``.osmodel`` it writes is the committed one byte for byte.
* The analysis CLI with a custom block that prints non-ASCII text: exit code
  0, the protocol parses, the text reaches stderr as UTF-8 and the results
  are the same as under the default encoding.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.child_cli import ALLOW_CUSTOM_COMMANDS_FLAG, analysis_cli_command
from opensees_studio.core.custom_commands import CustomCommandBlock
from opensees_studio.services import load_project, save_project
from opensees_studio.services.result_store import load_manifest, load_results

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
ENCODINGS = ("cp1254", "cp1252", "ascii")
SCRIPTS = sorted(p.name for p in EXAMPLES.glob("*.py") if not p.name.startswith("_"))
#: What the custom block prints: a Greek beta, a sign and Turkish letters.
TEXT = "beta = β ≥ 0.2, Öğünç"

pytestmark = pytest.mark.slow


def _env(encoding: str | None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    if encoding is not None:
        env["PYTHONIOENCODING"] = encoding
    # UTF-8 mode would hide the defect: it is off on a Windows console by default.
    env["PYTHONUTF8"] = "0"
    return env


@pytest.fixture(scope="module")
def example_copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """``examples/`` without the generated files, so a script writes into the copy."""
    root = tmp_path_factory.mktemp("examples_copy") / "examples"
    shutil.copytree(EXAMPLES, root, ignore=shutil.ignore_patterns("*.osmodel", "__pycache__"))
    return root


def _run_script(root: Path, script: str, encoding: str) -> tuple[str, int, str]:
    proc = subprocess.run(
        [sys.executable, str(root / script)],
        cwd=root.parent,
        capture_output=True,
        env=_env(encoding),
        timeout=600,
    )
    return script, proc.returncode, proc.stderr.decode("utf-8", errors="replace")[-1500:]


@pytest.mark.parametrize("encoding", ENCODINGS)
def test_every_example_script_runs_and_writes_the_same_model(
    example_copy: Path, encoding: str
) -> None:
    for written in example_copy.glob("*.osmodel"):
        written.unlink()
    with ThreadPoolExecutor(max_workers=max(1, min(8, os.cpu_count() or 1))) as pool:
        runs = list(pool.map(lambda s: _run_script(example_copy, s, encoding), SCRIPTS))

    failed = {script: err for script, code, err in runs if code != 0}
    assert not failed, f"{len(failed)} script(s) failed under {encoding}: {failed}"
    for committed in sorted(EXAMPLES.glob("*.osmodel")):
        written = example_copy / committed.name
        assert written.is_file(), f"{committed.name} was not written"
        assert written.read_bytes() == committed.read_bytes(), committed.name


def _project_with_a_printing_block(tmp_path: Path) -> Path:
    project = load_project(EXAMPLES / "portal_frame.osmodel")
    project.custom_commands = [
        CustomCommandBlock(id=1, name="Print", code=f"print({TEXT!r}, flush=True)")
    ]
    return save_project(project, tmp_path / "printing.osmodel")


def _run_cli(project: Path, out: Path, encoding: str | None) -> subprocess.CompletedProcess[bytes]:
    cmd = [
        *analysis_cli_command(),
        "--project",
        str(project),
        "--cases",
        "1",
        "--out",
        str(out),
        ALLOW_CUSTOM_COMMANDS_FLAG,
    ]
    return subprocess.run(cmd, capture_output=True, env=_env(encoding), timeout=300)


def _displacements(out: Path) -> np.ndarray:
    (entry,) = load_manifest(out)["cases"]
    disp = load_results(entry, out).node_disp
    return np.array([disp[node] for node in sorted(disp)], dtype=float)


@pytest.fixture(scope="module")
def reference(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, np.ndarray]:
    root = tmp_path_factory.mktemp("cli_reference")
    project = _project_with_a_printing_block(root)
    proc = _run_cli(project, root / "out", None)
    assert proc.returncode == 0, proc.stderr[-2000:]
    return project, _displacements(root / "out")


@pytest.mark.parametrize("encoding", ENCODINGS)
def test_the_analysis_cli_writes_utf8_and_the_same_results(
    reference: tuple[Path, np.ndarray], tmp_path: Path, encoding: str
) -> None:
    project, expected = reference
    proc = _run_cli(project, tmp_path / "out", encoding)

    assert proc.returncode == 0, proc.stderr[-2000:]
    lines = [json.loads(line) for line in proc.stdout.decode("utf-8").splitlines() if line]
    assert lines and lines[-1]["type"] == "case_finished"
    # As the GUI reads it: UTF-8, nothing escaped or replaced.
    assert TEXT in proc.stderr.decode("utf-8")
    np.testing.assert_array_equal(_displacements(tmp_path / "out"), expected)
