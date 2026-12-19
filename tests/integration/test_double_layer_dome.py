"""The double-layer shallow dome example against the original script it was solved from.

Example by Amir Hossein Namadchi (AmirHosseinNamadchi/OpenSeesPy-Examples, MIT
License). Both cases run through the analysis CLI and are compared with what the
notebook's own calls give in OpenSeesPy
(``tests/data/namadchi/double_layer_dome.reference.json``):

- modal: the six eigenvalues (ARPACK in both, 1080 free DOF);
- transient: the apex history at all 800 steps and the vertical displacement of
  every free joint every 20th step.

- the vertical reactions of the thirty supports every 20th step: the application
  stores a time history's reaction as OpenSees' ``reactionIncInertia`` (the
  members' consistent mass moves the supports' reactions by up to 4 %), and the
  reference records the same next to the notebook's static ``reaction``.

On macOS the transient is 1.4e-7 away from the Linux reference: the modified Newton
steps stop at an unbalance of 1e-7, so a last-digit difference of that build moves
the history by about the tolerance. ``test_the_transient_is_the_original_calls``
shows it is the build and not the application: on every platform the CLI gives what
the notebook's own OpenSees calls give in the same process, exactly.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy")

from examples import double_layer_dome as example

from tests.integration._namadchi import reference, relative_difference, run_cli

EXACT = 1e-12
"""0.0 on Linux, where the reference was written: the same OpenSees calls."""
HISTORY = 1e-6 if sys.platform == "darwin" else EXACT
"""The transient against the Linux reference: 0.0 on Linux, below 1e-12 on Windows,
1.4e-7 on macOS (CI run 47086929811), the build's round-off at the 1e-7 unbalance."""


@pytest.fixture(scope="module")
def ref() -> dict[str, object]:
    return reference("double_layer_dome")


@pytest.fixture(scope="module")
def solved(tmp_path_factory: pytest.TempPathFactory) -> dict[int, object]:
    out: Path = tmp_path_factory.mktemp("double_layer_dome")
    return run_cli("double_layer_dome", [example.MODAL, example.HISTORY], out)


def test_modal(solved: dict[int, object], ref: dict) -> None:  # type: ignore[type-arg]
    modal = solved[example.MODAL]
    assert modal.solver == "genBandArpack"  # type: ignore[attr-defined]
    assert relative_difference(modal.eigenvalues, ref["eigenvalues"]) < EXACT  # type: ignore[attr-defined]
    assert relative_difference(modal.periods, ref["periods"]) < EXACT  # type: ignore[attr-defined]
    assert modal.periods[0] == pytest.approx(0.07189215, rel=1e-6)  # type: ignore[attr-defined]


def test_transient(solved: dict[int, object], ref: dict) -> None:  # type: ignore[type-arg]
    history = solved[example.HISTORY]
    assert history.n_steps == ref["steps"] == example.STEPS  # type: ignore[attr-defined]
    assert relative_difference(history.time(), ref["time"]) < 1e-15  # type: ignore[attr-defined]
    apex = history.node_disp_history(example.APEX)[:, 2]  # type: ignore[attr-defined]
    assert relative_difference(apex, ref["apex_uz"]) < HISTORY
    every = ref["every"]
    uz = np.column_stack(
        [history.node_disp_history(n)[:, 2] for n in ref["free_nodes"]]  # type: ignore[attr-defined]
    )
    assert relative_difference(uz[every - 1 :: every], np.array(ref["uz"])[:, 1:]) < HISTORY
    assert apex.min() == pytest.approx(-0.2942176, rel=1e-6)


def test_reactions(solved: dict[int, object], ref: dict) -> None:  # type: ignore[type-arg]
    history = solved[example.HISTORY]
    every = ref["every"]
    supports = range(1, 31)
    rz = np.column_stack(
        [history.node_reaction_history(n)[:, 2] for n in supports]  # type: ignore[attr-defined]
    )
    expected = np.array(ref["reactions_inc_inertia_z"])
    assert relative_difference(rz[every - 1 :: every], expected[:, 1:]) < HISTORY
    # The static reaction leaves the inertia out: it is not what is stored.
    static = np.array(ref["reactions_z"])[:, 1:]
    assert relative_difference(rz[every - 1 :: every], static) > 1e-3


def _notebook_apex() -> np.ndarray:
    """The notebook's transient, its own OpenSees calls, on this machine's build."""
    import openseespy.opensees as ops

    def rows(name: str) -> list[list[str]]:
        text = (example.DATA / f"dlsdome_{name}.txt").read_text(encoding="utf-8")
        return [line.split() for line in text.splitlines() if line and line[0] != "#"]

    ops.wipe()
    ops.model("basic", "-ndm", 3, "-ndf", 3)
    for n, xyz in enumerate(rows("nodes"), start=1):
        ops.node(n, *map(float, xyz))
    for n in range(1, 31):
        ops.fix(n, 1, 1, 1)
    ops.uniaxialMaterial("Elastic", 1, 2.0e8)
    for e, (i, j) in enumerate(rows("connectivity"), start=1):
        ops.element("corotTruss", e, int(i), int(j), 0.001, 1, "-rho", 7.85 * 0.001, "-cMass", 1)
    values = [float(v) for _, v in rows("load")]
    ops.timeSeries("Path", 1, "-dt", example.DT, "-values", *values)
    ops.pattern("Plain", 1, 1)
    for (n,) in rows("loaded_nodes"):
        ops.load(int(n), 0, 0, -1)
    ops.constraints("Plain")
    ops.numberer("Plain")
    ops.system("ProfileSPD")
    ops.test("NormUnbalance", 0.0000001, 100)
    ops.algorithm("ModifiedNewton")
    ops.integrator("Newmark", 0.5, 0.25)
    ops.analysis("Transient")
    apex = []
    for _ in range(example.STEPS):
        assert ops.analyze(1, example.DT) == 0
        apex.append(ops.nodeDisp(example.APEX, 3))
    ops.wipe()
    return np.array(apex)


def test_the_transient_is_the_original_calls(solved: dict[int, object]) -> None:
    history = solved[example.HISTORY]
    apex = history.node_disp_history(example.APEX)[:, 2]  # type: ignore[attr-defined]
    assert relative_difference(apex, _notebook_apex()) < EXACT
