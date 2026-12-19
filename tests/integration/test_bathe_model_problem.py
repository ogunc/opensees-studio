"""The Bathe model problem example against the original script it was solved from.

Example by Amir Hossein Namadchi (AmirHosseinNamadchi/OpenSeesPy-Examples, MIT
License), after Bathe and Noh (2012). The reference is the displacement,
velocity and acceleration of joints 2 and 3 at every step of both integrators,
from the original one-dimensional model; the example is a 2D model with only Ux
free, solved by the analysis CLI.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy")

from examples import bathe_model_problem as example

from tests.integration._namadchi import reference, relative_difference, run_cli

TOLERANCE = 1e-12
CASES = {example.NEWMARK: "newmark", example.TRBDF2: "trbdf2"}


@pytest.fixture(scope="module")
def solved(tmp_path_factory: pytest.TempPathFactory) -> dict[int, object]:
    out: Path = tmp_path_factory.mktemp("bathe_model_problem")
    return run_cli("bathe_model_problem", list(CASES), out)


def test_the_imposed_motion_is_the_original_series() -> None:
    ref = reference("bathe_model_problem")
    assert ref["series_times"] == example.SERIES_TIMES
    assert ref["series_values"] == example.SERIES_VALUES


@pytest.mark.parametrize("case", list(CASES))
@pytest.mark.parametrize("node", [2, 3])
@pytest.mark.parametrize("quantity", ["disp", "vel", "accel"])
def test_every_step_matches_the_original_script(
    solved: dict[int, object], case: int, node: int, quantity: str
) -> None:
    ref = reference("bathe_model_problem")[CASES[case]]
    results = solved[case]
    assert not results.early_stop  # type: ignore[attr-defined]
    history = getattr(results, f"node_{quantity}_history")(node)[:, 0]
    # The script records the start (all zero at t = 0) before its first step.
    assert relative_difference(np.concatenate([[0.0], results.time()]), ref["time"]) < 1e-15  # type: ignore[attr-defined]
    ours = np.concatenate([[0.0], history])
    assert relative_difference(ours, ref[f"node{node}_{quantity}"]) < TOLERANCE


def test_trbdf2_damps_the_spurious_oscillation(solved: dict[int, object]) -> None:
    """The point of the example: Newmark keeps the stiff mode in joint 2's acceleration.

    The exact acceleration of joint 2 is about -1.44 sin(1.2 t). Newmark is
    hundreds off it to the end; the Bathe scheme starts at 18 and settles.
    """
    newmark = solved[example.NEWMARK].node_accel_history(2)[:, 0]  # type: ignore[attr-defined]
    bathe = solved[example.TRBDF2].node_accel_history(2)[:, 0]  # type: ignore[attr-defined]
    time = solved[example.TRBDF2].time()  # type: ignore[attr-defined]
    exact = -2.7273e-7 * np.sin(time) - 1.44 * np.sin(1.2 * time)
    # The last step runs past the end of the imposed series, which drops to 0 there.
    late = slice(10, -1)
    assert np.abs(newmark - exact)[late].max() > 500.0
    assert np.abs(bathe - exact)[late].max() < 1.0
