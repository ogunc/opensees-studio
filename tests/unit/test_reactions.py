"""Support reactions: the rows the table shows and the vectors the viewport draws."""

from __future__ import annotations

import numpy as np

from opensees_studio.core import (
    EqualDOFConstraint,
    ImposedDisplacement,
    LinearTimeSeries,
    Node,
    PlainLoadPattern,
    Project,
    RigidDiaphragm,
    RigidLink,
)
from opensees_studio.core.reactions import (
    largest_force,
    largest_moment,
    reaction_rows,
    support_node_ids,
    supports_only,
)


def _project(ndm: int = 3, ndf: int = 6) -> Project:
    return Project(
        ndm=ndm,
        ndf=ndf,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
            Node(id=2, coords=(3.0, 0.0, 0.0), restraint=(True,) * 6),
            Node(id=3, coords=(6.0, 0.0, 0.0)),
        ],
    )


def test_a_six_wide_reaction_splits_into_forces_and_moments() -> None:
    rows = reaction_rows(_project(), {1: np.array([1.0, -2.0, 3.0, 4.0, -5.0, 6.0])})

    assert len(rows) == 1
    assert rows[0].node_id == 1
    assert rows[0].forces == (1.0, -2.0, 3.0)
    assert rows[0].moments == (4.0, -5.0, 6.0)
    assert rows[0].magnitude == np.linalg.norm([1.0, -2.0, 3.0])


def test_a_2d_reaction_maps_to_the_xz_plane() -> None:
    """2D storage is (Ux, Uz, Ry): Fx, Fz and My (the moment about the global Y the
    plane's normal is), the others zero."""
    rows = reaction_rows(_project(2, 3), {1: np.array([7.0, -8.0, 9.0])})

    assert rows[0].forces == (7.0, 0.0, -8.0)
    assert rows[0].moments == (0.0, 9.0, 0.0)


def test_a_truss_reaction_is_read_by_its_own_layout() -> None:
    """A 2D truss stores (Fx, Fz) and a 3D truss (Fx, Fy, Fz): both have rows, and a 3D
    truss's three values are not read as a 2D frame's."""
    rows = reaction_rows(_project(2, 2), {1: np.array([7.0, -8.0])})
    assert rows[0].forces == (7.0, 0.0, -8.0) and rows[0].moments == (0.0, 0.0, 0.0)
    rows = reaction_rows(_project(3, 3), {1: np.array([7.0, -8.0, 9.0])})
    assert rows[0].forces == (7.0, -8.0, 9.0) and rows[0].moments == (0.0, 0.0, 0.0)


def test_a_per_step_reaction_reads_the_last_step() -> None:
    steps = np.array([[1.0, 0.0, 0.0, 0.0, 0.0, 0.0], [5.0, 0.0, 0.0, 0.0, 0.0, 0.0]])

    rows = reaction_rows(_project(), {1: steps})

    assert rows[0].forces == (5.0, 0.0, 0.0)


def test_free_nodes_and_missing_entries_are_skipped() -> None:
    """Support 2 has no entry and joint 3 is free: neither has a row."""
    rows = reaction_rows(_project(), {1: np.zeros(6), 3: np.ones(6)})

    assert [row.node_id for row in rows] == [1], "project order, no phantom rows"


def test_a_constrained_joint_is_not_a_support() -> None:
    """A diaphragm, an equalDOF or a rigid link ties joints; it holds none of them."""
    project = _project()
    project.nodes.append(Node(id=4, coords=(9.0, 0.0, 0.0)))
    project.diaphragms.append(RigidDiaphragm(id=1, retained_node=4, constrained_nodes=(3,)))
    project.mp_constraints.append(
        EqualDOFConstraint(retained_node=3, constrained_node=4, dofs=(1,))
    )
    project.rigid_links.append(RigidLink(retained_node=4, constrained_node=3))
    forces = {nid: np.full(6, 5.0) for nid in (1, 2, 3, 4)}

    assert support_node_ids(project) == {1, 2}
    assert [row.node_id for row in reaction_rows(project, forces)] == [1, 2]
    assert sorted(supports_only(project, forces)) == [1, 2]
    assert sorted(supports_only(None, forces)) == [1, 2, 3, 4]


def test_springs_and_imposed_motions_are_supports() -> None:
    project = _project()
    project.nodes.append(Node(id=4, coords=(9.0, 0.0, 0.0), spring=(0.0, 0.0, 1e6, 0, 0, 0)))
    project.nodes.append(Node(id=5, coords=(12.0, 0.0, 0.0)))
    project.time_series.append(LinearTimeSeries(id=1))
    project.load_patterns.append(
        PlainLoadPattern(
            id=1,
            time_series_id=1,
            imposed_displacements=[ImposedDisplacement(node_id=5, dof=3, value=0.01)],
        )
    )

    assert support_node_ids(project) == {1, 2, 4, 5}


def test_a_reaction_of_the_wrong_width_is_ignored() -> None:
    assert reaction_rows(_project(), {1: np.zeros(2)}) == []


def test_the_largest_values_are_what_the_scale_is_built_from() -> None:
    rows = reaction_rows(
        _project(),
        {
            1: np.array([3.0, 4.0, 0.0, 0.0, 0.0, 1.0]),
            2: np.array([1.0, 0.0, 0.0, 0.0, 0.0, 6.0]),
        },
    )

    assert largest_force(rows) == 5.0
    assert largest_moment(rows) == 6.0


def test_no_rows_report_zero_scale() -> None:
    assert largest_force([]) == 0.0
    assert largest_moment([]) == 0.0
