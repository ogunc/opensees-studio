"""Periods of a small space truss with consistent mass, against a direct OpenSeesPy script."""

from __future__ import annotations

import numpy as np
import openseespy.opensees as ops

from opensees_studio.core import (
    CorotTrussElement,
    ElasticUniaxial,
    ModalCase,
    Node,
    Project,
    TrussElement,
)
from opensees_studio.services.opensees_runner import OpenSeesRunner

# A three-legged space truss: three supports on a triangle, two free joints above.
COORDS = {
    1: (0.0, 0.0, 0.0),
    2: (4.0, 0.0, 0.0),
    3: (2.0, 3.5, 0.0),
    4: (2.0, 1.2, 3.0),
    5: (2.5, 1.0, 5.0),
}
BARS = [(1, 4), (2, 4), (3, 4), (1, 5), (2, 5), (3, 5), (4, 5)]
E, AREA, RHO = 2.0e8, 1.0e-3, 7.85e-3
N_MODES = 4


def _project(consistent: bool) -> Project:
    return Project(
        ndm=3,
        ndf=3,
        nodes=[Node(id=n, coords=xyz, restraint=(n <= 3,) * 6) for n, xyz in COORDS.items()],
        materials=[ElasticUniaxial(id=1, E=E)],
        elements=[
            (CorotTrussElement if k % 2 else TrussElement)(
                id=k, nodes=bar, area=AREA, material_id=1, rho=RHO, consistent_mass=consistent
            )
            for k, bar in enumerate(BARS, start=1)
        ],
        analyses=[ModalCase(id=1, name="Modal", n_modes=N_MODES)],
    )


def _direct_periods(solver: str) -> np.ndarray:
    ops.wipe()
    ops.model("basic", "-ndm", 3, "-ndf", 3)
    for n, xyz in COORDS.items():
        ops.node(n, *xyz)
        if n <= 3:
            ops.fix(n, 1, 1, 1)
    ops.uniaxialMaterial("Elastic", 1, E)
    for k, bar in enumerate(BARS, start=1):
        kind = "corotTruss" if k % 2 else "truss"
        ops.element(kind, k, *bar, AREA, 1, "-rho", RHO, "-cMass", 1)
    eigenvalues = np.asarray(ops.eigen(f"-{solver}", N_MODES), dtype=float)
    ops.wipe()
    return 2.0 * np.pi / np.sqrt(eigenvalues)


def _app_periods(consistent: bool) -> tuple[np.ndarray, str]:
    project = _project(consistent)
    result = OpenSeesRunner(project).run(project.analyses[0])
    ops.wipe()
    return np.asarray(result.periods, dtype=float), result.solver


def test_consistent_mass_periods_match_a_direct_script_and_differ_from_lumped() -> None:
    ours, solver = _app_periods(True)
    theirs = _direct_periods(solver)
    assert np.max(np.abs(ours - theirs) / theirs) <= 1e-12
    lumped, _ = _app_periods(False)
    assert np.min(np.abs(lumped - ours) / ours) > 1e-3
