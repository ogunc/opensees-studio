"""A semirigid floor: the meshed slab carries the storey, the diaphragm ties nothing.

Four cantilever columns under one slab, pushed sideways at the two columns on
x = 0. Tied by a rigid diaphragm all four move together; with no floor at all
the loaded pair moves alone; under a semirigid diaphragm with the slab meshed
by Run the loaded pair moves less than alone and more than tied, the far pair
follows, and the floating retained node stays still.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    RigidDiaphragm,
    StaticCase,
)
from opensees_studio.core.geometry.elements import ShellMITC4Element
from opensees_studio.core.mesh import pre_run_auto_mesh
from opensees_studio.core.model_check import Severity, check_model
from opensees_studio.core.sections import ElasticMembranePlateSection
from opensees_studio.services.opensees_runner import OpenSeesRunner

FIXED = (True,) * 6
H = 3.0
CORNERS = [(0.0, 0.0), (8.0, 0.0), (8.0, 4.0), (0.0, 4.0)]
CENTRE = 100


def _storey(floor: str) -> Project:
    nodes = [
        Node(id=10 + c, coords=(x, y, 0.0), restraint=FIXED) for c, (x, y) in enumerate(CORNERS)
    ]
    nodes += [Node(id=20 + c, coords=(x, y, H)) for c, (x, y) in enumerate(CORNERS)]
    elements: list = [
        ElasticBeamColumn(id=1 + c, nodes=(10 + c, 20 + c), section_id=1) for c in range(4)
    ]
    diaphragms: list[RigidDiaphragm] = []
    if floor in ("rigid", "semirigid"):
        nodes.append(Node(id=CENTRE, coords=(4.5, 2.5, H)))
        diaphragms.append(
            RigidDiaphragm(
                id=1, retained_node=CENTRE, constrained_nodes=(20, 21, 22, 23), kind=floor
            )
        )
    if floor == "semirigid":
        elements.append(
            ShellMITC4Element(id=10, nodes=(20, 21, 22, 23), section_id=2, mesh_size=1.0)
        )
    project = Project(
        ndm=3,
        ndf=6,
        nodes=nodes,
        elements=elements,
        diaphragms=diaphragms,
        sections=[
            ElasticSection(id=1, E=30e9, A=0.09, Iz=6.75e-4, Iy=6.75e-4, G=12.5e9, J=1.1e-3),
            # A thin, soft slab, so that it flexes in its plane noticeably.
            ElasticMembranePlateSection(id=2, E=3e7, nu=0.2, h=0.02),
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[
                    NodalLoad(node_id=20, forces=(10e3, 0, 0, 0, 0, 0)),
                    NodalLoad(node_id=23, forces=(10e3, 0, 0, 0, 0, 0)),
                ],
            )
        ],
        analyses=[StaticCase(id=1, name="Push", pattern_ids=[1])],
    )
    plan = pre_run_auto_mesh(project)
    removed = set(plan.removed_element_ids)
    project.nodes.extend(plan.new_nodes)
    project.elements[:] = [e for e in project.elements if e.id not in removed]
    project.elements.extend(plan.new_elements)
    return project


def _ux(floor: str, tmp_path: Path) -> tuple[float, float, Project, object]:
    project = _storey(floor)
    results = OpenSeesRunner(project).run(project.analyses[0], results_dir=tmp_path / floor)
    return (
        float(results.node_disp[20][0][0]),
        float(results.node_disp[21][0][0]),
        project,
        results,
    )


def test_a_semirigid_floor_lies_between_tied_and_free(tmp_path: Path) -> None:
    near_rigid, far_rigid, _, _ = _ux("rigid", tmp_path)
    near_free, far_free, _, _ = _ux("none", tmp_path)
    near, far, project, results = _ux("semirigid", tmp_path)
    assert near_rigid == pytest.approx(far_rigid, rel=1e-9)
    assert far_free == pytest.approx(0.0, abs=1e-12)
    assert near_rigid < near < near_free
    assert 0.0 < far < far_rigid
    # The slab was meshed, and the retained node no element touches is held.
    assert sum(isinstance(e, ShellMITC4Element) for e in project.elements) == 32
    assert max(abs(float(v)) for v in results.node_disp[CENTRE][0]) == 0.0
    errors = [f for f in check_model(project).findings if f.severity is Severity.ERROR]
    assert not errors
