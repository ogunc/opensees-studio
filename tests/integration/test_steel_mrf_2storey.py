"""The two-storey steel moment frame example against the original script it was solved from.

Example by Amir Hossein Namadchi (AmirHosseinNamadchi/OpenSeesPy-Examples, MIT
License), after Fernando Gutierrez Urzua's model. Each case runs through the
analysis CLI and is compared with what the notebook's own calls give in
OpenSeesPy (``tests/data/namadchi/steel_mrf_2storey.reference.json``):

- gravity: reactions, joint displacements and member end forces at the ten load steps;
- modal: both eigenvalues (the application solves them with the dense
  fullGenLapack, the notebook with ARPACK);
- pushover: the roof and first-floor displacement and the base shear at all 5000
  steps, every member's end forces every 50th step;
- time history: the floor displacements, base reactions and hinge moments at
  every 0.02 s of the record, and their peaks over all 60 471 steps.

The time history uses the max-norm in its convergence test, as the notebook asks
(``test NormDispIncr 1e-6 5000 0 0``). Until the norm could be chosen it ran with
the 2-norm and differed by 2.6e-7; the notebook run with the 2-norm
(``history_disp_norm2``) shows that difference is the norm alone.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy")

from examples import steel_mrf_2storey as example

from tests.integration._namadchi import reference, relative_difference, run_cli

EXACT = 1e-12
"""Linear and nonlinear static, modal: the same OpenSees calls, round-off apart."""
HISTORY = 1e-12
"""The time history with the notebook's max-norm: 1.4e-14 on Linux, where the reference was written."""
SIGN = np.array([1.0, 1.0, -1.0])
"""A 2D rotation or moment of the results is -1 times OpenSees' (core.plane)."""


@pytest.fixture(scope="module")
def ref() -> dict[str, object]:
    return reference("steel_mrf_2storey")


@pytest.fixture(scope="module")
def solved(tmp_path_factory: pytest.TempPathFactory) -> dict[int, object]:
    out: Path = tmp_path_factory.mktemp("steel_mrf_2storey")
    cases = [example.GRAVITY, example.MODAL, example.PUSHOVER, example.HISTORY]
    return run_cli("steel_mrf_2storey", cases, out)


def _forces(results: object, rows: slice | int = slice(None)) -> np.ndarray:
    """End forces of the ten members side by side, as the notebook's recorder writes them."""
    forces = results.element_forces  # type: ignore[attr-defined]
    return np.hstack([np.atleast_2d(np.asarray(forces[e])[rows]) for e in range(1, 11)])


def test_gravity(solved: dict[int, object], ref: dict) -> None:  # type: ignore[type-arg]
    gravity = solved[example.GRAVITY]
    expected = ref["gravity"]
    reactions = np.array(expected["reactions"])[1:, 1:]  # row 0 is the unloaded state
    ours = np.hstack([gravity.node_reaction[n] * SIGN for n in (1, 2)])  # type: ignore[attr-defined]
    assert relative_difference(ours, reactions) < EXACT
    disp = np.array(expected["disp"])[1:, 1:]
    ours = np.hstack([np.asarray(gravity.node_disp[n]) * SIGN for n in (3, 4, 5, 6)])  # type: ignore[attr-defined]
    assert relative_difference(ours, disp) < EXACT
    assert relative_difference(_forces(gravity), np.array(expected["forces"])[1:, 1:]) < EXACT
    # 220 kN under each column: two joint loads and half of each beam.
    assert reactions[-1, 1] == pytest.approx(220.0, rel=1e-12)


def test_modal(solved: dict[int, object], ref: dict) -> None:  # type: ignore[type-arg]
    modal = solved[example.MODAL]
    assert relative_difference(modal.eigenvalues, ref["eigenvalues"]) < EXACT  # type: ignore[attr-defined]
    assert modal.periods == pytest.approx([2.317208, 0.6210913], rel=1e-6)  # type: ignore[attr-defined]
    shape = modal.mode_shapes[1]  # type: ignore[attr-defined]
    ratio = abs(shape[5][0] / shape[3][0])
    assert ratio == pytest.approx(ref["phi"][2] / ref["phi"][1], rel=2e-5)


def test_pushover(solved: dict[int, object], ref: dict) -> None:  # type: ignore[type-arg]
    push = solved[example.PUSHOVER]
    expected = ref["pushover"]
    assert ref["pushover_ok"] == 0 and push.n_steps == 5000  # type: ignore[attr-defined]
    disp = np.array(expected["disp"])
    reactions = np.array(expected["reactions"])
    assert relative_difference(push.control_disp, disp[:, 2]) < EXACT  # type: ignore[attr-defined]
    assert relative_difference(push.node_disp[3][:, 0], disp[:, 1]) < EXACT  # type: ignore[attr-defined]
    base_shear = -(reactions[:, 1] + reactions[:, 4])
    assert relative_difference(push.base_shear, base_shear) < EXACT  # type: ignore[attr-defined]
    every = ref["pushover_every"]
    forces = _forces(push, slice(None, None, every))
    assert relative_difference(forces, np.array(expected["forces"])[:, 1:]) < EXACT
    assert push.base_shear.max() == pytest.approx(base_shear.max(), rel=EXACT)  # type: ignore[attr-defined]


def test_time_history(solved: dict[int, object], ref: dict) -> None:  # type: ignore[type-arg]
    history = solved[example.HISTORY]
    expected = ref["history"]
    assert ref["time_history_ok"] == 0
    assert history.n_steps == ref["time_history_steps"] == example.HISTORY_STEPS  # type: ignore[attr-defined]
    every = ref["history_every"]
    rows = slice(every - 1, None, every)
    disp = np.array(expected["disp"])
    assert relative_difference(history.time()[rows], disp[:, 0]) < 1e-15  # type: ignore[attr-defined]
    floors = np.column_stack([history.node_disp_history(n)[:, 0] for n in (3, 5)])  # type: ignore[attr-defined]
    assert relative_difference(floors[rows], disp[:, 1:]) < HISTORY
    forces = {e: history.element_force_history(e) for e in example.HINGES}  # type: ignore[attr-defined]
    hinges = np.column_stack([forces[e][:, 0] for e in example.HINGES])
    assert relative_difference(hinges[rows], np.array(expected["hinges"])[:, 1:]) < HISTORY
    peaks = np.abs(floors).max(axis=0)
    assert relative_difference(peaks, expected["peaks"]["disp"]) < HISTORY
    assert relative_difference(np.abs(hinges).max(axis=0), expected["peaks"]["hinges"]) < HISTORY


def test_the_time_history_difference_is_the_convergence_norm(
    solved: dict[int, object],
    ref: dict,  # type: ignore[type-arg]
) -> None:
    """The norm matters: the notebook with the 2-norm is 2.6e-7 away from itself."""
    history = solved[example.HISTORY]
    every = ref["history_every"]
    rows = slice(every - 1, None, every)
    floors = np.column_stack([history.node_disp_history(n)[:, 0] for n in (3, 5)])  # type: ignore[attr-defined]
    norm2 = np.array(ref["history_disp_norm2"])[:, 1:]
    assert relative_difference(floors[rows], norm2) > 1e-8
