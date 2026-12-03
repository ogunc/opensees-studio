"""Each convergence norm reaches OpenSees and changes how far it iterates.

The pushover of ``steel_mrf_2storey`` (Bilin hinges, fibre columns, NormDispIncr
1e-6, NewtonLineSearch, 5000 steps to 0.5 m) is run with each norm. The exported
script shows the ``test`` command each one sends, and the runs agree within the
test's tolerance (3.2e-6 of the largest base shear here) but not to the last
digit: the max-norm moves the last base shear by 3.6e-7 kN, so the norm is used.
The time history with the max-norm is the original script's
(``test_steel_mrf_2storey.py``).
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy")

from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.opensees_script import export_script

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "steel_mrf_2storey.osmodel"


def _case(norm: int):  # type: ignore[no-untyped-def]
    project = load_project(EXAMPLE)
    push = next(c for c in project.analyses if c.type == "Pushover")
    case = push.model_copy(update={"test_norm": norm})
    return project, case


@pytest.mark.parametrize(
    ("norm", "call"),
    [
        (2, "ops.test('NormDispIncr', 1e-06, 100)"),
        (0, "ops.test('NormDispIncr', 1e-06, 100, 0, 0)"),
        (1, "ops.test('NormDispIncr', 1e-06, 100, 0, 1)"),
    ],
)
def test_each_norm_is_sent_and_the_push_converges(norm: int, call: str) -> None:
    project, case = _case(norm)
    assert call in export_script(project, case)
    results = OpenSeesRunner(project).run(case)
    assert results.n_steps == 5000
    assert results.control_disp[-1] == pytest.approx(0.5 + results.control_disp[0], rel=1e-9)


def test_the_norms_give_results_that_differ_within_the_tolerance() -> None:
    shears = {}
    for norm in (2, 0, 1):
        project, case = _case(norm)
        shears[norm] = OpenSeesRunner(project).run(case).base_shear
    assert float(shears[0][-1]) != float(shears[2][-1]), "the max-norm takes effect"
    for norm in (0, 1):
        assert abs(shears[norm] - shears[2]).max() < 1e-5 * abs(shears[2]).max()
