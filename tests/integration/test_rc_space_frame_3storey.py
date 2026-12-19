"""The RC space frame example gives the numbers printed in the tutorial it is taken from.

Reference: "Three-Dimensional Structural Analysis with OpenSeesPy" (Dr. Wahab,
revision 1.0), Appendix B and the verification checks of its section 20. The
references are the printed, rounded values; the tolerances are half a unit of
their last digit or a little more.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy")

from examples import rc_space_frame_3storey as example

from opensees_studio.core import Project
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.spectrum import mass_participation

BASE = (1, 2, 3, 4)
LEVELS = (1, 2, 3)


@pytest.fixture(scope="module")
def project() -> Project:
    return example.build_rc_space_frame()


def _run(project: Project, case_id: int, results_dir: Path | None = None):  # type: ignore[no-untyped-def]
    case = next(c for c in project.analyses if c.id == case_id)
    if results_dir is None:
        return OpenSeesRunner(project).run(case)
    return OpenSeesRunner(project).run(case, results_dir=results_dir)


def test_weights_and_lateral_forces() -> None:
    assert sum(example.storey_weights().values()) == pytest.approx(993.52, abs=0.01)
    assert list(example.lateral_forces().values()) == pytest.approx([18.25, 36.49, 44.62], abs=0.01)


def test_gravity(project: Project) -> None:
    result = _run(project, example.GRAVITY)
    reactions = [result.node_reaction[n][-1][2] for n in BASE]
    assert reactions == pytest.approx([356.6280] * 4, abs=5e-4)
    assert 1000.0 * result.disp(301, 3) == pytest.approx(-0.413, abs=5e-4)
    beam = result.element_forces[20101][-1]
    assert beam[2] == pytest.approx(63.510, abs=5e-4)
    assert (beam[4], beam[10]) == pytest.approx((-60.256, 60.256), abs=5e-4)


def test_modal(project: Project) -> None:
    result = _run(project, example.MODAL)
    # Unloaded frame: the tutorial's "Linear" row. Under 1.2D + 1.6L it prints 0.3162 s,
    # 0.3 % longer, because the P-Delta columns soften.
    assert result.periods[0] == pytest.approx(0.3153, abs=5e-5)
    tutorial = [0.3162, 0.2939, 0.1633, 0.0962, 0.0917, 0.0539, 0.0532, 0.0516, 0.0316]
    assert list(result.periods) == pytest.approx(tutorial, rel=4e-3)
    for direction, mode, percent in ((1, 1, 84.57), (2, 2, 85.36), (6, 3, 85.89)):
        modes = mass_participation(project, result, direction)
        assert 100.0 * modes[mode - 1].mass_ratio == pytest.approx(percent, abs=0.02)


def test_equivalent_lateral_force(project: Project) -> None:
    result = _run(project, example.ELF)
    displacements = [1000.0 * result.disp(example.centre(k), 1) for k in LEVELS]
    assert displacements == pytest.approx([1.159, 2.727, 3.754], abs=6e-4)
    assert -sum(result.node_reaction[n][-1][0] for n in BASE) == pytest.approx(99.352, abs=6e-4)
    column = result.element_forces[10101][-1]
    assert [column[i] for i in (0, 6, 1, 2, 4, 10, 5, 11)] == pytest.approx(
        [323.75, -308.00, -7.51, -10.52, 32.88, -4.48, -6.76, -13.52], abs=6e-3
    )
    beam = result.element_forces[20101][-1]
    assert [beam[i] for i in (2, 8, 4, 10)] == pytest.approx(
        [48.97, 78.05, -13.01, 107.51], abs=6e-3
    )


def test_response_spectrum_brackets_the_time_history(project: Project) -> None:
    # Not in the tutorial. Its record is matched to this spectrum within about 3 %, so the
    # CQC peaks stand next to the time history's 30.71 mm and 833.24 kN.
    result = _run(project, example.SPECTRUM)
    roof = 1000.0 * float(result.combined_disp[example.centre(3)][0])
    assert roof == pytest.approx(30.710, rel=0.05)
    shear = sum(float(np.ravel(result.node_reaction[n])[0]) for n in BASE)
    assert shear == pytest.approx(833.24, rel=0.05)


def test_time_history(project: Project, tmp_path: Path) -> None:
    result = _run(project, example.HISTORY, tmp_path)
    assert result.n_steps == example.MOTION_STEPS
    floors = np.array([result.node_disp_history(example.centre(k))[:, 0] for k in LEVELS])
    assert list(1000.0 * np.abs(floors).max(axis=1)) == pytest.approx(
        [9.644, 22.471, 30.710], abs=6e-4
    )
    drifts = np.diff(np.vstack([np.zeros(floors.shape[1]), floors]), axis=0) / example.HS
    assert list(np.abs(drifts).max(axis=1)) == pytest.approx([0.00357, 0.00477, 0.00305], abs=6e-6)
    # The reaction is the column shear plus the P-Delta share of its axial force.
    shear = np.zeros(result.n_steps)
    for line in BASE:
        forces = result.element_force_history(example.column(line, 1))
        top = result.node_disp_history(example.joint(line, 1))[:, 0]
        shear += forces[:, 2] - forces[:, 6] * top / example.HS
    assert np.abs(shear).max() == pytest.approx(833.24, abs=0.01)
