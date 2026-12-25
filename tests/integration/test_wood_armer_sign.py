"""The sign Wood-Armer takes from OpenSees: a positive M11 puts the +3 face in tension."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project
from opensees_studio.core.defaults import make_load_cases
from opensees_studio.core.design.wood_armer import wood_armer
from opensees_studio.core.geometry.elements import ShellMITC4Element
from opensees_studio.core.geometry.node import Node
from opensees_studio.core.loads import SurfaceLoad
from opensees_studio.core.sections import ElasticMembranePlateSection
from opensees_studio.services.opensees_runner import OpenSeesRunner


def test_a_plate_pushed_down_has_its_bottom_face_in_tension() -> None:
    """A simply supported square plate (normal +Z) under a load towards -Z sags."""
    project = Project(ndm=3, ndf=6)
    project.sections.append(ElasticMembranePlateSection(id=1, E=3e10, nu=0.2, h=0.2))
    n, length = 8, 4.0
    ids: dict[tuple[int, int], int] = {}
    for j in range(n + 1):
        for i in range(n + 1):
            edge = i in (0, n) or j in (0, n)
            corner = i == 0 and j == 0
            restraint = (corner, corner or (i == n and j == 0), edge, False, False, False)
            ids[i, j] = len(project.nodes) + 1
            project.nodes.append(
                Node(
                    id=ids[i, j], coords=(i * length / n, j * length / n, 0.0), restraint=restraint
                )
            )
    for j in range(n):
        for i in range(n):
            project.elements.append(
                ShellMITC4Element(
                    id=len(project.elements) + 1,
                    nodes=(ids[i, j], ids[i + 1, j], ids[i + 1, j + 1], ids[i, j + 1]),
                    section_id=1,
                )
            )
    series, patterns, cases = make_load_cases(project, ["Q"])
    project.time_series += series
    project.load_patterns += patterns
    project.analyses += cases
    patterns[0].surface_loads.extend(
        SurfaceLoad(element_id=e.id, value=-1000.0, direction="Z") for e in project.elements
    )
    results = OpenSeesRunner(project).run(cases[0])
    centre = next(e for e in project.elements if e.nodes[0] == ids[n // 2 - 1, n // 2 - 1])
    row = np.asarray(results.element_stresses[centre.id])[-1]
    assert row[3] < 0.0 and row[4] < 0.0
    demand = wood_armer(row)
    assert demand.minus.along_1 > 0.0 and demand.minus.along_2 > 0.0
    assert demand.plus.along_1 == 0.0 and demand.plus.along_2 == 0.0
    # Near the middle the moment is close to the plate's 0.0479 q a² (Timoshenko).
    assert demand.minus.along_1 == pytest.approx(0.0479 * 1000.0 * length**2, rel=0.15)
