"""IMKBilin through the Material Tester (its child CLI) against a direct OpenSeesPy script."""

from __future__ import annotations

from itertools import pairwise

import numpy as np
import pytest

from opensees_studio.core import IMKBilin
from opensees_studio.services.material_tester import (
    CyclicSegment,
    LoadProtocol,
    test_uniaxial_material_in_child,
)

ops = pytest.importorskip("openseespy.opensees")

HINGE = IMKBilin(
    id=7,
    Ke=1e5,
    theta_p_Plus=0.02,
    theta_pc_Plus=0.1,
    theta_u_Plus=0.3,
    My_Plus=1000.0,
    MmaxMy_Plus=1.1,
    ResM_Plus=0.4,
    theta_p_Neg=0.025,
    theta_pc_Neg=0.12,
    theta_u_Neg=0.3,
    My_Neg=900.0,
    MmaxMy_Neg=1.15,
    ResM_Neg=0.3,
    LamdaS=2.0,
    LamdaC=2.0,
    LamdaK=2.0,
    Cs=1.0,
    Cc=1.0,
    Ck=1.0,
    D_Plus=1.0,
    D_Neg=1.0,
)
PROTOCOL = LoadProtocol(
    kind="cyclic",
    max_compressive=-0.06,
    n_steps_per_branch=40,
    cycles=[
        CyclicSegment(compressive_peak=-0.005, tensile_peak=0.005, n_cycles=2),
        CyclicSegment(compressive_peak=-0.03, tensile_peak=0.03, n_cycles=2),
        CyclicSegment(compressive_peak=-0.06, tensile_peak=0.06, n_cycles=1),
    ],
)


def _direct() -> tuple[np.ndarray, np.ndarray]:
    """The tester's zero-length spring written out by hand, with the OpenSees command."""
    ops.wipe()
    ops.model("basic", "-ndm", 1, "-ndf", 1)
    ops.node(1, 0.0)
    ops.node(2, 0.0)
    ops.fix(1, 1)
    ops.uniaxialMaterial(
        "IMKBilin", 7, 1e5, 0.02, 0.1, 0.3, 1000.0, 1.1, 0.4,
        0.025, 0.12, 0.3, 900.0, 1.15, 0.3, 2.0, 2.0, 2.0, 1.0, 1.0, 1.0, 1.0, 1.0,
    )  # fmt: skip
    ops.element("zeroLength", 1, 1, 2, "-mat", 7, "-dir", 1)
    ops.timeSeries("Linear", 1)
    ops.pattern("Plain", 1, 1)
    ops.load(2, 1.0)
    ops.system("BandGeneral")
    ops.constraints("Plain")
    ops.numberer("RCM")
    ops.test("NormDispIncr", 1e-12, 200)
    ops.algorithm("Newton")
    ops.analysis("Static")
    targets = [0.0]
    for amplitude, n in ((0.005, 2), (0.03, 2), (0.06, 1)):
        targets += [-amplitude, amplitude, 0.0] * n
    strain, stress = [], []
    for start, end in pairwise(targets):
        ops.integrator("DisplacementControl", 2, 1, (end - start) / 40)
        for _ in range(40):
            assert ops.analyze(1) == 0
            strain.append(ops.nodeDisp(2, 1))
            ops.reactions()
            stress.append(-ops.nodeReaction(1, 1))
    ops.wipe()
    return np.array(strain), np.array(stress)


def test_a_cyclic_test_matches_a_direct_script() -> None:
    result = test_uniaxial_material_in_child(HINGE, PROTOCOL)
    strain, stress = _direct()
    assert len(result.stress) == len(stress) == 15 * 40
    scale = np.abs(stress).max()
    assert np.abs(np.array(result.strain) - strain).max() / 0.06 < 1e-12
    assert np.abs(np.array(result.stress) - stress).max() / scale < 1e-12  # 0.0 on Linux
    # It yields, caps and deteriorates: the last peak is below the first one at 0.06.
    assert scale > 1000.0
    assert np.abs(stress[-40:]).max() < scale
