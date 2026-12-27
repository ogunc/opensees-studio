"""The girder bridge example solved by OpenSees against SBDH Design Example 2B, Table 2."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core.bridges import aashto_lrfd as lrfd
from opensees_studio.services import load_project
from opensees_studio.services.opensees_runner import OpenSeesRunner

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "girder_bridge_2span.osmodel"
KIP_FT = lrfd.KIP * lrfd.FOOT


def test_pier_moments_of_table_2() -> None:
    project = load_project(EXAMPLE)
    assert project.design is not None and project.design.girder_bridge is not None
    deck = project.design.girder_bridge
    # The last member of span 1 of an exterior girder ends at the pier.
    at_pier = deck.lines[0].elements[5]
    moments = {}
    for case in project.analyses:
        if case.type != "Static":
            continue
        forces = np.asarray(OpenSeesRunner(project).run(case).element_forces[at_pier])[-1]
        moments[case.name] = abs(forces[10]) / KIP_FT
    # Table 2 at the pier: DC1 -1,387 (1.376 klf · 90²/8 = 1,393), DC2 -263, DW -216.
    assert moments["DEAD"] == pytest.approx(1387.0, rel=5e-3)
    assert moments["DC2"] == pytest.approx(263.0, abs=0.5)
    assert moments["DW"] == pytest.approx(216.0, abs=1.0)
