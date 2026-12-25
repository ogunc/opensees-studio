"""A joint tied by a constraint is not a support: no reaction row, and the rows still balance.

A 3D frame of four fixed columns and four beams carries nodal loads at its top
joints. Three variants tie top joints together: a rigid diaphragm on a retained
node at the centre of the floor, an ``equalDOF`` between two column tops, and a
rigid link from a column top to a joint beside it. OpenSees reports the force
that crosses each tie at the tied joints as if it were a reaction; the Reactions
panel, the viewport arrows and the Results table used to list those joints as
supports ("19 restrained node(s)" on a frame with four).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    EqualDOFConstraint,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    RigidLink,
    StaticCase,
)
from opensees_studio.core.constraints import RigidDiaphragm
from opensees_studio.core.reactions import reaction_rows, support_node_ids
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.result_tables import static_tables

SUPPORTS = (1, 2, 3, 4)
H, L = 3.0, 5.0
LOADS = {
    5: (2.0e4, 1.0e4, -5.0e4, 0.0, 0.0, 0.0),
    6: (0.0, -3.0e4, -4.0e4, 0.0, 0.0, 0.0),
    7: (1.0e4, 0.0, -6.0e4, 0.0, 0.0, 0.0),
    8: (0.0, 0.0, -3.0e4, 0.0, 0.0, 0.0),
}


def _project(tie: str) -> Project:
    corners = [(0.0, 0.0), (L, 0.0), (L, L), (0.0, L)]
    nodes = [
        Node(id=k + 1, coords=(x, y, 0.0), restraint=(True,) * 6)
        for k, (x, y) in enumerate(corners)
    ]
    nodes += [Node(id=k + 5, coords=(x, y, H)) for k, (x, y) in enumerate(corners)]
    elements = [ElasticBeamColumn(id=k + 1, nodes=(k + 1, k + 5), section_id=1) for k in range(4)]
    elements += [
        ElasticBeamColumn(id=k + 5, nodes=(k + 5, (k + 1) % 4 + 5), section_id=1) for k in range(4)
    ]
    loads = dict(LOADS)
    diaphragms: list[RigidDiaphragm] = []
    mp_constraints: list[EqualDOFConstraint] = []
    rigid_links: list[RigidLink] = []
    if tie == "diaphragm":
        nodes.append(Node(id=9, coords=(L / 2, L / 2, H)))
        diaphragms.append(RigidDiaphragm(id=1, retained_node=9, constrained_nodes=(5, 6, 7, 8)))
        loads[9] = (3.0e4, -2.0e4, 0.0, 0.0, 0.0, 1.0e4)
    elif tie == "equalDOF":
        # Along the line 5 -> 6 (X): an equalDOF across it (Y) would add a couple that
        # no rigid body takes, so the supports alone could not balance the moments.
        mp_constraints.append(EqualDOFConstraint(retained_node=5, constrained_node=6, dofs=(1,)))
    else:
        nodes.append(Node(id=9, coords=(-0.5, 0.0, H)))
        rigid_links.append(RigidLink(kind="beam", retained_node=5, constrained_node=9))
        loads[9] = (1.0e4, 2.0e4, -2.0e4, 0.0, 0.0, 0.0)
    return Project(
        ndm=3,
        ndf=6,
        nodes=nodes,
        sections=[ElasticSection(id=1, E=30e9, G=12e9, A=0.16, Iz=2.1e-3, Iy=2.1e-3, J=3.6e-3)],
        elements=elements,
        diaphragms=diaphragms,
        mp_constraints=mp_constraints,
        rigid_links=rigid_links,
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=n, forces=f) for n, f in loads.items()],
            )
        ],
        analyses=[StaticCase(id=1, name="static", pattern_ids=[1], constraints="Transformation")],
    )


@pytest.mark.parametrize("tie", ["diaphragm", "equalDOF", "rigidLink"])
def test_constrained_joints_are_not_listed_as_supports(tie: str, tmp_path: Path) -> None:
    project = _project(tie)
    results = OpenSeesRunner(project).run(project.analyses[0], results_dir=tmp_path)

    # The run does report a force at a tied joint: the listing is what must leave it out.
    tied = [nid for nid in results.node_reaction if nid not in SUPPORTS]
    assert any(np.abs(np.atleast_2d(results.node_reaction[n])[-1]).max() > 1.0 for n in tied)

    assert support_node_ids(project) == set(SUPPORTS)
    rows = reaction_rows(project, results.node_reaction)
    assert [row.node_id for row in rows] == list(SUPPORTS)
    _disp, reactions, _forces = static_tables(results, project)
    assert [row[0] for row in reactions.rows] == list(SUPPORTS)

    # The supports alone balance the loads: forces, and moments about the origin.
    applied = np.zeros(6)
    coords = {node.id: np.asarray(node.coords, dtype=float) for node in project.nodes}
    for load in project.load_patterns[0].nodal_loads:
        f = np.asarray(load.forces, dtype=float)
        applied[:3] += f[:3]
        applied[3:] += f[3:] + np.cross(coords[load.node_id], f[:3])
    held = np.zeros(6)
    for row in rows:
        f = np.asarray(row.forces)
        held[:3] += f
        held[3:] += np.asarray(row.moments) + np.cross(coords[row.node_id], f)
    np.testing.assert_allclose(held, -applied, rtol=0.0, atol=1e-6 * np.abs(applied).max())
