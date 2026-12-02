"""The elastoplastic SDOF example against the original script it was solved from.

Example by Amir Hossein Namadchi (AmirHosseinNamadchi/OpenSeesPy-Examples, MIT
License), the system of Clough and Penzien. The reference is the displacement of
the mass at every step of 0.01 s, from the original one-dimensional model; the
example is a 2D model with only Ux free, solved by the analysis CLI.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy")

from examples import elastoplastic_sdof as example

from tests.integration._namadchi import reference, relative_difference, run_cli

TOLERANCE = 1e-10
"""Linux gives the reference exactly (it was written there); the macOS build of
OpenSeesPy rounds the yielding steps differently, 2.2e-12 on the CI runner."""


@pytest.fixture(scope="module")
def solved(tmp_path_factory: pytest.TempPathFactory) -> dict[int, object]:
    out: Path = tmp_path_factory.mktemp("elastoplastic_sdof")
    return run_cli("elastoplastic_sdof", [example.EPP, example.ELASTIC], out)


@pytest.mark.parametrize(
    ("case", "key"), [(example.EPP, "epp_disp"), (example.ELASTIC, "elastic_disp")]
)
def test_every_step_matches_the_original_script(
    solved: dict[int, object], case: int, key: str
) -> None:
    ref = reference("elastoplastic_sdof")
    results = solved[case]
    assert not results.early_stop  # type: ignore[attr-defined]
    ours = results.node_disp_history(example.MASS_NODE[case])[:, 0]  # type: ignore[attr-defined]
    time = results.time()  # type: ignore[attr-defined]
    # The script records the start (0 at t = 0) before its first step.
    assert relative_difference(time, ref["time"][1:]) < 1e-15
    assert relative_difference(np.concatenate([[0.0], ours]), ref[key]) < TOLERANCE


def test_the_elastoplastic_mass_yields_and_drifts(solved: dict[int, object]) -> None:
    """What the book shows: the yielding system goes further than the elastic one."""
    ref = reference("elastoplastic_sdof")
    assert max(ref["epp_disp"]) == pytest.approx(2.72138, abs=1e-5)
    assert max(ref["elastic_disp"]) == pytest.approx(2.11330, abs=1e-5)
    epp = solved[example.EPP].node_disp_history(2)[:, 0]  # type: ignore[attr-defined]
    elastic = solved[example.ELASTIC].node_disp_history(4)[:, 0]  # type: ignore[attr-defined]
    assert epp.max() > elastic.max() > example.YIELD_DISP
