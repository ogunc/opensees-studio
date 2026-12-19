"""The steel moment frame with a leaning column against the original script it was solved from.

Example by Amir Hossein Namadchi (``NLSMRF.ipynb`` of
AmirHosseinNamadchi/OpenSeesPy-Examples, MIT License), after Kolay and Ricles
(2016). The modal, gravity and time-history cases run through the analysis CLI
and are compared with the notebook's own calls in OpenSeesPy: both eigenvalues,
the gravity reactions and displacements, and the sway of the roof, the first
floor and the leaning column and the base shear at all 2000 steps of the
Northridge record.

The few parts in 10^13 left come from the fibres: the notebook uses
``section WFSection2d``, the example the same fibres as rectangular patches
(``core.sections.w_shape_patches``), which OpenSees places within 3e-15.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy")

from examples import steel_mrf_leaning_column as example

from tests.integration._namadchi import reference, relative_difference, run_cli

TOLERANCE = 1e-11
SIGN = np.array([1.0, 1.0, -1.0])
"""A 2D rotation of the results is -1 times OpenSees' (core.plane)."""


@pytest.fixture(scope="module")
def ref() -> dict:  # type: ignore[type-arg]
    return reference("steel_mrf_leaning_column")


@pytest.fixture(scope="module")
def solved(tmp_path_factory: pytest.TempPathFactory) -> dict[int, object]:
    out: Path = tmp_path_factory.mktemp("steel_mrf_leaning_column")
    return run_cli(
        "steel_mrf_leaning_column", [example.MODAL, example.GRAVITY, example.HISTORY], out
    )


def test_the_record_is_the_one_the_notebook_builds(ref: dict) -> None:  # type: ignore[type-arg]
    values = example.record_values()
    assert len(values) == ref["record_points"] == example.HISTORY_STEPS


def test_modal(solved: dict[int, object], ref: dict) -> None:  # type: ignore[type-arg]
    modal = solved[example.MODAL]
    assert relative_difference(modal.eigenvalues, ref["eigenvalues"]) < TOLERANCE  # type: ignore[attr-defined]
    # The periods the notebook prints.
    assert modal.periods == pytest.approx([0.61688251, 0.11741945], rel=1e-7)  # type: ignore[attr-defined]


def test_gravity(solved: dict[int, object], ref: dict) -> None:  # type: ignore[type-arg]
    gravity = solved[example.GRAVITY]
    assert ref["gravity_ok"] == 0
    reactions = np.hstack([gravity.node_reaction[n][-1] * SIGN for n in (1, 2, 100)])  # type: ignore[attr-defined]
    assert relative_difference(reactions, np.hstack(ref["gravity"]["reactions"])) < TOLERANCE
    disp = np.hstack(
        [gravity.node_disp[n][-1] * SIGN for n in (12, 27, 101, 102)]  # type: ignore[attr-defined]
    )
    assert relative_difference(disp, np.hstack(ref["gravity"]["disp"])) < TOLERANCE


def test_time_history(solved: dict[int, object], ref: dict) -> None:  # type: ignore[type-arg]
    history = solved[example.HISTORY]
    assert ref["history_ok"] == 0
    assert history.n_steps == example.HISTORY_STEPS  # type: ignore[attr-defined]
    assert relative_difference(history.time(), ref["time"]) < 1e-15  # type: ignore[attr-defined]
    roof = history.node_disp_history(example.ROOF)[:, 0]  # type: ignore[attr-defined]
    assert relative_difference(roof, ref["roof_ux"]) < TOLERANCE
    expected = np.array(ref["floor_ux_lean_ux_base_shear"])
    floor = history.node_disp_history(example.FLOOR)[:, 0]  # type: ignore[attr-defined]
    lean = history.node_disp_history(example.LEAN_FLOOR)[:, 0]  # type: ignore[attr-defined]
    assert relative_difference(floor, expected[:, 0]) < TOLERANCE
    assert relative_difference(lean, expected[:, 1]) < TOLERANCE
    # The frame yields: the roof drifts about 0.32 m under three times the record.
    assert np.abs(roof).max() == pytest.approx(0.3215625, rel=1e-6)
