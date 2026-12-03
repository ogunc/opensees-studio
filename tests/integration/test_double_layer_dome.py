"""The double-layer shallow dome example against the original script it was solved from.

Example by Amir Hossein Namadchi (AmirHosseinNamadchi/OpenSeesPy-Examples, MIT
License). Both cases run through the analysis CLI and are compared with what the
notebook's own calls give in OpenSeesPy
(``tests/data/namadchi/double_layer_dome.reference.json``):

- modal: the six eigenvalues (ARPACK in both, 1080 free DOF);
- transient: the apex history at all 800 steps and the vertical displacement of
  every free joint every 20th step.

The notebook's reactions are kept in the reference, but a time history records
no reactions in the application yet (a roadmap item).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy")

from examples import double_layer_dome as example

from tests.integration._namadchi import reference, relative_difference, run_cli

EXACT = 1e-12
"""0.0 on Linux, where the reference was written: the same OpenSees calls."""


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
    assert relative_difference(apex, ref["apex_uz"]) < EXACT
    every = ref["every"]
    uz = np.column_stack(
        [history.node_disp_history(n)[:, 2] for n in ref["free_nodes"]]  # type: ignore[attr-defined]
    )
    assert relative_difference(uz[every - 1 :: every], np.array(ref["uz"])[:, 1:]) < EXACT
    assert apex.min() == pytest.approx(-0.2942176, rel=1e-6)
