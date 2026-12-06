"""The reinforced concrete 3D frame example against the original script it was solved from.

Example by Amir Hossein Namadchi (AmirHosseinNamadchi/OpenSeesPy-Examples, MIT
License), after Fernando Gutierrez Urzua's model. Every case runs through the
analysis CLI and is compared with what the notebook's own calls give in
OpenSeesPy (``tests/data/namadchi/rc_frame_3d.reference.json``):

- gravity: base reactions, top joint displacements and member end forces at the
  ten load steps;
- modal: the three eigenvalues (the application solves them with the dense
  fullGenLapack, the notebook with ARPACK);
- pushovers in X and Y: the top joints' displacements and the base shear at all
  10 000 steps, every member's end forces every 50th step;
- time histories in X and Y: the top joints' displacement and acceleration every
  10th step, the member end forces every 100th, and their peaks over all
  17 537 steps, and the base reactions every 10th step. The application stores
  a time history's reaction as OpenSees' ``reactionIncInertia`` (with the members'
  Rayleigh damping), and the reference records the same next to the notebook's
  static ``reaction``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy")

from examples import rc_frame_3d as example

from tests.integration._namadchi import reference, relative_difference, run_cli

EXACT = 1e-12
"""Gravity, modal and the time histories: 5e-14 or less on Linux, where the reference was written."""
PUSHOVER = 1e-10
"""The pushovers with line search: 9.7e-12 on Linux (X), 4.7e-13 (Y)."""
TOP = (5, 6, 7, 8)
BASE = (1, 2, 3, 4)
MEMBERS = range(1, 9)


@pytest.fixture(scope="module")
def ref() -> dict[str, object]:
    return reference("rc_frame_3d")


@pytest.fixture(scope="module")
def solved(tmp_path_factory: pytest.TempPathFactory) -> dict[int, object]:
    out: Path = tmp_path_factory.mktemp("rc_frame_3d")
    cases = [
        example.GRAVITY,
        example.MODAL,
        example.PUSH_X,
        example.PUSH_Y,
        example.HISTORY_X,
        example.HISTORY_Y,
    ]
    return run_cli("rc_frame_3d", cases, out)


def test_gravity(solved: dict[int, object], ref: dict) -> None:  # type: ignore[type-arg]
    gravity = solved[example.GRAVITY]
    expected = ref["gravity"]
    reactions = np.array(expected["reactions"])[1:, 1:]  # row 0 is the unloaded state
    ours = np.hstack([gravity.node_reaction[n] for n in BASE])  # type: ignore[attr-defined]
    assert relative_difference(ours, reactions) < EXACT
    disp = np.hstack([gravity.node_disp[n] for n in TOP])  # type: ignore[attr-defined]
    assert relative_difference(disp, np.array(expected["disp"])[1:, 1:]) < EXACT
    forces = np.hstack([gravity.element_forces[e] for e in MEMBERS])  # type: ignore[attr-defined]
    assert relative_difference(forces, np.array(expected["forces"])[1:, 1:]) < EXACT
    # 80 kN under each column, to the gravity's convergence tolerance.
    assert reactions[-1, 2] == pytest.approx(80.0, rel=1e-10)


def test_modal(solved: dict[int, object], ref: dict) -> None:  # type: ignore[type-arg]
    modal = solved[example.MODAL]
    assert modal.solver == "fullGenLapack"  # type: ignore[attr-defined]
    assert relative_difference(modal.eigenvalues, ref["eigenvalues"]) < EXACT  # type: ignore[attr-defined]
    omega = np.sqrt(modal.eigenvalues)  # type: ignore[attr-defined]
    # The damping of the histories is 2 * 5 % over the omega the notebook writes with 7 digits.
    assert 0.1 / float(f"{omega[0]:2.6e}") == example.BETA_K["X"] == ref["rayleigh_X"][1]
    assert 0.1 / float(f"{omega[2]:2.6e}") == example.BETA_K["Y"] == ref["rayleigh_Y"][1]


@pytest.mark.parametrize(("direction", "dof"), [("X", 0), ("Y", 1)])
def test_pushover(solved: dict[int, object], ref: dict, direction: str, dof: int) -> None:  # type: ignore[type-arg]
    push = solved[example.PUSH_X if direction == "X" else example.PUSH_Y]
    expected = ref["pushover"][direction]
    assert push.n_steps == example.PUSH_STEPS  # type: ignore[attr-defined]
    disp = np.array(expected["disp"])
    assert relative_difference(push.control_disp, disp[:, 1]) < PUSHOVER  # type: ignore[attr-defined]
    ours = np.column_stack([push.node_disp[n][:, dof] for n in TOP])  # type: ignore[attr-defined]
    assert relative_difference(ours, disp[:, 1:]) < PUSHOVER
    reactions = np.array(expected["reactions"])
    base_shear = -reactions[:, 1 + dof :: 6].sum(axis=1)
    assert relative_difference(push.base_shear, base_shear) < PUSHOVER  # type: ignore[attr-defined]
    every = ref["pushover_every"]
    forces = np.hstack([np.asarray(push.element_forces[e])[::every] for e in MEMBERS])  # type: ignore[attr-defined]
    assert relative_difference(forces, np.array(expected["forces"])[:, 1:]) < PUSHOVER
    assert push.control_disp[-1] == pytest.approx(0.1, rel=1e-9)  # type: ignore[attr-defined]


@pytest.mark.parametrize(("direction", "dof"), [("X", 0), ("Y", 1)])
def test_time_history(solved: dict[int, object], ref: dict, direction: str, dof: int) -> None:  # type: ignore[type-arg]
    history = solved[example.HISTORY_X if direction == "X" else example.HISTORY_Y]
    expected = ref["history"][direction]
    assert history.n_steps == expected["steps"] == example.HISTORY_STEPS[direction]  # type: ignore[attr-defined]
    every = ref["history_every"]
    rows = slice(every - 1, None, every)
    disp_ref = np.array(expected["disp"])
    assert relative_difference(history.time()[rows], disp_ref[:, 0]) < 1e-15  # type: ignore[attr-defined]
    disp = np.column_stack([history.node_disp_history(n)[:, dof] for n in TOP])  # type: ignore[attr-defined]
    assert relative_difference(disp[rows], disp_ref[:, 1:]) < EXACT
    accel = np.column_stack([history.node_accel_history(n)[:, dof] for n in TOP])  # type: ignore[attr-defined]
    assert relative_difference(accel[rows], np.array(expected["accel"])[:, 1:]) < EXACT
    forces = np.hstack([history.element_force_history(e) for e in MEMBERS])  # type: ignore[attr-defined]
    force_rows = slice(10 * every - 1, None, 10 * every)
    assert relative_difference(forces[force_rows], np.array(expected["forces"])[:, 1:]) < EXACT
    reactions = np.hstack([history.node_reaction_history(n) for n in BASE])  # type: ignore[attr-defined]
    with_inertia = np.array(expected["reactions_inertia"])
    assert relative_difference(history.time()[rows], with_inertia[:, 0]) < 1e-15  # type: ignore[attr-defined]
    assert relative_difference(reactions[rows], with_inertia[:, 1:]) < EXACT
    # The static reaction leaves the damping out: it is not what is stored.
    static = np.array(expected["reactions"])[:, 1:]
    assert relative_difference(reactions[rows], static) > 1e-6
    peaks = expected["peaks"]
    assert relative_difference(np.abs(disp).max(axis=0), peaks["disp"]) < EXACT
    assert relative_difference(np.abs(accel).max(axis=0), peaks["accel"]) < EXACT
    assert relative_difference(np.abs(forces).max(axis=0), peaks["forces"]) < EXACT
