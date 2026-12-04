"""Each frame and bar class: its end forces balance its loads, and the diagrams agree with them.

A member in two pieces, fixed at its first joint and free at its last, carries a
uniform load in each of its local axes on both pieces, a point load on the first
and a load at the tip in every global direction. For every class the
application writes (elastic, force-based and displacement-based frames, frames
with hinges; trusses and corotational trusses under an axial load), in 2D and in
3D on a member that is not parallel to any axis and turned about its own axis:

- each piece's end forces (OpenSees' ``localForce``, as stored) balance its own
  loads in its local axes, forces and moments about end i;
- end i's force, turned to global axes, is the reaction the support reports;
- every diagram is continuous where the pieces meet (end j's sign convention
  agrees with end i's), and the station values of the loaded piece reach its end
  values (the span loads are read in the axes the end forces use);
- a bar pulled apart draws a negative axial force: the diagram's N is positive
  in compression, as ``DiagramData`` and the help page say.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import (
    BeamWithHingesElement,
    CorotTrussElement,
    DispBeamColumn,
    ElasticBeamColumn,
    ElasticSection,
    ElasticUniaxial,
    ForceBeamColumn,
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    PointElementLoad,
    Project,
    StaticCase,
    TrussElement,
    UniformElementLoad,
)
from opensees_studio.core.geometry.local_axes import frame_local_axes
from opensees_studio.services.element_forces import ForceComponent, extract_diagram_data
from opensees_studio.services.opensees_runner import OpenSeesRunner

FIXED = (True,) * 6
TIP = (5.0, 3.0, -2.0, 0.0, 0.0, 0.0)


def _frame(cls: type, ndm: int, eid: int, nodes: tuple[int, int]) -> Any:
    if cls is BeamWithHingesElement:
        return cls(
            id=eid, nodes=nodes, section_i_id=1, section_j_id=1, lp_i=0.2, lp_j=0.2,
            E=2e8, A=0.01, Iz=1e-4, Iy=1e-4, G=8e7, J=2e-4,
        )  # fmt: skip
    angle = 30.0 if ndm == 3 else 0.0
    return cls(id=eid, nodes=nodes, section_id=1, local_axis_angle=angle)


def _member(cls: type, ndm: int) -> Project:
    bar = cls in (TrussElement, CorotTrussElement)
    end = (3.0, 1.0, 2.0) if ndm == 3 else (3.0, 0.0, 2.0)
    if bar:  # a straight line of bars stands only along an axis it is held across
        end = (3.0, 0.0, 0.0)
    points = [tuple(k * c for c in end) for k in (0.0, 0.5, 1.0)]
    if bar:
        elements = [cls(id=k, nodes=(k, k + 1), area=0.01, material_id=1) for k in (1, 2)]
        axis = np.asarray(end) / np.linalg.norm(end)
        tip = (*(7.0 * axis), 0.0, 0.0, 0.0)  # along the bar, pulling
        element_loads: list[Any] = []
        point_loads: list[Any] = []
    else:
        elements = [_frame(cls, ndm, k, (k, k + 1)) for k in (1, 2)]
        tip = TIP if ndm == 3 else (5.0, 0.0, -2.0, 0.0, 0.0, 0.0)
        wz = -0.8 if ndm == 3 else 0.0
        element_loads = [UniformElementLoad(element_id=k, wx=0.3, wy=-1.2, wz=wz) for k in (1, 2)]
        point_loads = [PointElementLoad(element_id=1, px=0.5, py=2.0, pz=-wz, x=0.3)]
    free = (False, True, True, True, True, True) if bar else (False,) * 6
    return Project(
        ndm=ndm,
        ndf=(3 if bar else 6) if ndm == 3 else (2 if bar else 3),
        nodes=[
            Node(id=1, coords=points[0], restraint=FIXED),
            Node(id=2, coords=points[1], restraint=free),
            Node(id=3, coords=points[2], restraint=free),
        ],
        materials=[ElasticUniaxial(id=1, E=2e8)],
        sections=[ElasticSection(id=1, E=2e8, A=0.01, Iz=1e-4, Iy=1e-4, G=8e7, J=2e-4)],
        elements=elements,
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=3, forces=tip)],
                element_loads=element_loads,
                point_loads=point_loads,
            )
        ],
        analyses=[StaticCase(id=1, name="load", pattern_ids=[1])],
    )


def _axes(project: Project, element: Any) -> np.ndarray:
    coords = {n.id: n.coords for n in project.nodes}
    angle = float(getattr(element, "local_axis_angle", 0.0) or 0.0)
    axes = frame_local_axes(project.ndm, coords[element.nodes[0]], coords[element.nodes[1]], angle)
    assert axes is not None
    return np.array(axes)


def _split(project: Project, forces: np.ndarray) -> tuple[np.ndarray, ...]:
    """``(f_i, m_i, f_j, m_j)`` in local x, y, z from a stored local force vector."""
    v = np.asarray(forces, dtype=float)
    if project.ndf == 6:
        return v[0:3], v[3:6], v[6:9], v[9:12]
    if project.ndf == 3 and project.ndm == 2:  # N, Vy, Mz per end
        return (
            np.array([v[0], v[1], 0.0]), np.array([0.0, 0.0, v[2]]),
            np.array([v[3], v[4], 0.0]), np.array([0.0, 0.0, v[5]]),
        )  # fmt: skip
    half = v.size // 2  # a bar: its axial force and nothing across it
    return (
        np.array([v[0], 0.0, 0.0]), np.zeros(3), np.array([v[half], 0.0, 0.0]), np.zeros(3),
    )  # fmt: skip


CLASSES = [
    ElasticBeamColumn, ForceBeamColumn, DispBeamColumn, BeamWithHingesElement,
    TrussElement, CorotTrussElement,
]  # fmt: skip


@pytest.mark.parametrize("ndm", [2, 3])
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_end_forces_balance_the_loads_and_the_diagrams_follow_them(cls: type, ndm: int) -> None:
    project = _member(cls, ndm)
    results = OpenSeesRunner(project).run(project.analyses[0])
    pattern = project.load_patterns[0]
    scale = 10.0

    for element in project.elements:
        axes = _axes(project, element)
        length = float(
            np.linalg.norm(
                np.subtract(
                    project.node(element.nodes[1]).coords, project.node(element.nodes[0]).coords
                )
            )
        )
        f_i, m_i, f_j, m_j = _split(project, results.element_forces[element.id][-1])
        force = f_i + f_j
        moment = m_i + m_j + np.cross([length, 0.0, 0.0], f_j)
        for load in pattern.element_loads:
            if load.element_id == element.id:
                w = length * np.array([load.wx, load.wy, load.wz])
                force += w
                moment += np.cross([0.5 * length, 0.0, 0.0], w)
        for load in pattern.point_loads:
            if load.element_id == element.id:
                p = np.array([load.px, load.py, load.pz])
                force += p
                moment += np.cross([load.x * length, 0.0, 0.0], p)
        if project.ndm == 2:  # in-plane: local x, y and the moment about z
            force[2] = moment[0] = moment[1] = 0.0
        assert np.abs(force).max() <= 1e-9 * scale, (element.id, force)
        assert np.abs(moment).max() <= 1e-9 * scale * length, (element.id, moment)
        if element.id == 1:
            # The support's reaction is the member's resisting force at end i.
            reaction = np.zeros(3)
            reaction[: project.ndm] = results.node_reaction[1][-1][: project.ndm]
            if project.ndm == 2:
                reaction = np.array([reaction[0], 0.0, reaction[1]])
            assert np.allclose(axes.T @ f_i, reaction, rtol=0, atol=1e-9 * scale)

    components = (
        [ForceComponent.N]
        if cls in (TrussElement, CorotTrussElement)
        else [ForceComponent.N, ForceComponent.V2, ForceComponent.M3]
        + ([ForceComponent.V3, ForceComponent.T, ForceComponent.M2] if ndm == 3 else [])
    )
    for component in components:
        data = extract_diagram_data(project, results, component, stations=True)
        values = dict(
            zip(
                data.element_ids.tolist(),
                zip(data.values_i, data.values_j, strict=True),
                strict=True,
            )
        )
        assert values[1][1] == pytest.approx(values[2][0], abs=1e-9 * scale), component
        for eid, (s, v) in data.stations.items():
            assert v[0] == pytest.approx(values[eid][0], abs=1e-9 * scale), (component, eid)
            assert v[-1] == pytest.approx(values[eid][1], abs=1e-9 * scale), (component, eid)
            assert s[0] == 0.0 and s[-1] == 1.0
        if component is ForceComponent.N and cls in (TrussElement, CorotTrussElement):
            # The diagram draws compression positive (DiagramData; the steel check
            # reads it so): a bar pulled by 7 draws -7 along its whole length.
            assert values[1][0] == pytest.approx(-7.0) and values[2][1] == pytest.approx(-7.0)
