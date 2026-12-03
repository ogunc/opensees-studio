"""A corotational truss reports its axial force, in static and time-history results.

``corotTruss`` answers no ``localForce``. The static results took its global
``eleForce`` instead, so the axial-force diagram of an inclined bar showed the
global X component (3 kN where the bar carries 4.65 kN), and a time history
recorded no forces for it at all (the dome example drew nothing). Both now hold
``[-N, 0, 0, N, 0, 0]``, the layout a ``truss`` gives with ``localForce``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from opensees_studio.core import (
    CorotTrussElement,
    ElasticUniaxial,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    StaticCase,
    TransientCase,
    TrussElement,
)
from opensees_studio.services.opensees_runner import OpenSeesRunner

ops = pytest.importorskip("openseespy.opensees")

E, AREA = 100.0, 1.0
L0 = 5.0
ROLLER = {2: (False, False, True, False, False, False), 3: (False, True, True, False, False, False)}
"""Free along X only (a 2D model lives in the X-Z plane)."""


def _project(ndm: int) -> Project:
    """Two 3-4-5 bars, a truss and a corotational truss, pulled along X at the free end."""
    nodes = []
    elements = []
    for k, cls in ((1, TrussElement), (2, CorotTrussElement)):
        a, b = 2 * k - 1, 2 * k
        nodes += [
            Node(id=a, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
            Node(
                id=b,
                coords=(3.0, 0.0, 4.0) if ndm == 2 else (3.0, 4.0, 0.0),
                restraint=ROLLER[ndm],
            ),
        ]
        elements.append(cls(id=k, nodes=(a, b), area=AREA, material_id=1))
    pull = (3.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    return Project(
        ndm=ndm,
        ndf=ndm,
        nodes=nodes,
        materials=[ElasticUniaxial(id=1, E=E)],
        elements=elements,
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=n, forces=pull) for n in (2, 4)],
            )
        ],
        analyses=[
            StaticCase(id=1, name="Pull", pattern_ids=[1], algorithm="Newton", tolerance=1e-12),
            TransientCase(id=2, name="Pull in time", pattern_ids=[1], dt=0.1, n_steps=10),
        ],
    )


def _axial(project: Project, element_id: int, disp: np.ndarray) -> float:
    """The corotational truss's force from its current length (engineering strain)."""
    a, b = project.elements[element_id - 1].nodes
    xa = np.array(project.nodes[a - 1].coords)
    d = np.asarray(disp, dtype=float)
    move = (d[0], 0.0, d[1]) if d.size == 2 else d[:3]  # 2D: (Ux, Uz) in OpenSees' order
    xb = np.array(project.nodes[b - 1].coords) + move
    return E * AREA * (np.linalg.norm(xb - xa) - L0) / L0


@pytest.mark.parametrize("ndm", [2, 3])
def test_static_results_hold_the_axial_force(ndm: int) -> None:
    project = _project(ndm)
    result = OpenSeesRunner(project).run(project.analyses[0])
    ops.wipe()
    width = 2 * ndm
    truss = np.asarray(result.element_forces[1])[-1]
    corot = np.asarray(result.element_forces[2])[-1]
    assert truss.size == corot.size == width
    assert truss[0] == pytest.approx(-5.0, rel=1e-12)  # 3 kN along X on a bar at 3-4-5
    n = _axial(project, 2, np.asarray(result.node_disp[4])[-1])
    assert -corot[0] == corot[width // 2] == pytest.approx(n, rel=1e-9)
    assert n > 4.0  # not the global X component, 3 kN


@pytest.mark.parametrize("ndm", [2, 3])
def test_a_time_history_records_the_axial_force(ndm: int, tmp_path: Path) -> None:
    project = _project(ndm)
    result = OpenSeesRunner(project).run(project.analyses[1], results_dir=tmp_path)
    ops.wipe()
    width = 2 * ndm
    forces = result.element_force_history(2)
    assert forces.shape == (10, width)
    assert np.array_equal(-forces[:, 0], forces[:, width // 2])
    assert not forces[:, 1 : width // 2].any()
    last = _axial(project, 2, result.node_disp_history(4)[-1])
    assert forces[-1, width // 2] == pytest.approx(last, rel=1e-9)
