"""Define → Wind Loads: storey forces of RNC-07 and ASCE 7-16 on any model, checked by hand."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from opensees_studio.core import Node, PlainLoadPattern, Project, RigidDiaphragm, Storey
from opensees_studio.core.combinations import guess_load_role
from opensees_studio.core.storey_wind import (
    WindError,
    WindLoadParameters,
    storey_wind_forces,
    wind_nodal_forces,
    wind_pattern_names,
)
from opensees_studio.core.units import UnitSystem
from opensees_studio.core.warehouse import WarehouseSpec, WarehouseWind, warehouse_wind_cases
from opensees_studio.core.wind import KGF, asce7_velocity_pressure
from opensees_studio.services.persistence import load_project

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def _building(
    ndm: int = 3, storeys: bool = True, plan: tuple[float, float] = (12.0, 10.0)
) -> Project:
    """Three floors at 3, 6 and 9 m, the corners of a ``plan`` box, no mass."""
    lx, ly = plan
    corners = ((0.0, 0.0), (lx, 0.0), (0.0, ly), (lx, ly)) if ndm == 3 else ((0.0, 0.0), (lx, 0.0))
    nodes = []
    for z in (0.0, 3.0, 6.0, 9.0):
        for x, y in corners:
            nodes.append(Node(id=len(nodes) + 1, coords=(x, y, z)))
    project = Project(ndm=ndm, ndf=6 if ndm == 3 else 3, nodes=nodes)
    if storeys:
        project.storeys = [Storey(id=k, name=f"S{k}", elevation=3.0 * k) for k in (1, 2, 3)]
    return project


RNC = WindLoadParameters(code="rnc07", zone=2, group="B", roughness="R2", topography="T3")


def test_rnc07_storey_forces_by_hand() -> None:
    """Below 10 m Fα = 1 and on R2/T3 FTR = 1: VD = VR = 45 m/s everywhere.

    Net pressure = (0.8 + 0.4) 0.0479 VD² kg/m², times the width across the
    wind and the band of each floor: 1.5-4.5, 4.5-7.5 and 7.5-9 m.
    """
    project = _building()
    net = 1.2 * 0.0479 * 45.0**2 * KGF
    x = storey_wind_forces(project, 0, RNC)
    assert [lv.pressure for lv in x.levels] == pytest.approx([net] * 3)
    assert [lv.force for lv in x.levels] == pytest.approx(
        [net * 10 * 3, net * 10 * 3, net * 10 * 1.5]
    )
    assert x.base_shear == pytest.approx(net * 10 * 7.5)
    y = storey_wind_forces(project, 1, RNC)
    assert [lv.force for lv in y.levels] == pytest.approx(
        [net * 12 * 3, net * 12 * 3, net * 12 * 1.5]
    )


def test_asce7_storey_forces_by_hand() -> None:
    """Windward 0.8 qz G, leeward -0.5 qh G (L/B = 1.2): exposure C, V = 50 m/s."""
    project = _building(plan=(12.0, 12.0))
    p = WindLoadParameters(code="asce7_16", speed=50.0, exposure="C")
    result = storey_wind_forces(project, 0, p)
    q = [asce7_velocity_pressure(z, 50.0, "C") for z in (0.0, 9.0)]  # qz below 4.572 m, qh
    qh = q[1]
    # First band 1.5-4.5 m lies below 15 ft: qz is constant there.
    first = (0.85 * 0.8 * q[0] + 0.85 * 0.5 * qh) * 12 * 3
    assert result.levels[0].force == pytest.approx(first)
    # The others integrate qz: compare with a fine midpoint sum.
    lo, hi, n = 4.5, 7.5, 3000
    dz = (hi - lo) / n
    windward = (
        sum(0.85 * 0.8 * asce7_velocity_pressure(lo + (k + 0.5) * dz, 50.0, "C") for k in range(n))
        * dz
    )
    second = (windward + 0.85 * 0.5 * qh * (hi - lo)) * 12
    assert result.levels[1].force == pytest.approx(second, rel=1e-6)


def test_the_pressures_are_the_warehouse_wizards_for_the_same_input() -> None:
    project = _building(plan=(20.0, 30.0))
    spec = WarehouseSpec(span=20.0, eave_height=9.0, frame_spacing=6.0, n_frames=6, slope=0.0)
    pairs = (
        (RNC, WarehouseWind(method="rnc07", speed=45.0, exposure="R2", topography="T3")),
        (
            WindLoadParameters(code="asce7_16", speed=50.0, exposure="B", kzt=1.1),
            WarehouseWind(method="asce7", speed=50.0, exposure="B", topographic_factor=1.1),
        ),
    )
    for params, wind in pairs:
        wizard = {c.name: c for c in warehouse_wind_cases(spec, wind, UnitSystem.SI_M_N)}
        ours = storey_wind_forces(project, 0, params).case
        theirs = wizard[ours.name]
        for z in (0.5, 3.0, 6.0, 8.9):
            assert ours.walls["x0"].at(z) == pytest.approx(theirs.walls["x0"].at(z))


def test_without_storeys_every_level_with_joints_takes_wind() -> None:
    with_storeys = storey_wind_forces(_building(), 0, RNC)
    without = storey_wind_forces(_building(storeys=False), 0, RNC)
    assert [lv.force for lv in without.levels] == pytest.approx(
        [lv.force for lv in with_storeys.levels]
    )


def test_a_2d_frame_takes_its_tributary_width_along_x_only() -> None:
    project = _building(ndm=2)
    with pytest.raises(WindError, match="tributary"):
        storey_wind_forces(project, 0, RNC)
    p = WindLoadParameters(code="rnc07", zone=2, tributary_width=5.0)
    result = storey_wind_forces(project, 0, p)
    net = 1.2 * 0.0479 * 45.0**2 * KGF
    assert result.levels[0].force == pytest.approx(net * 5 * 3)
    with pytest.raises(WindError, match="X only"):
        storey_wind_forces(project, 1, p)


def test_forces_spread_evenly_over_a_floor_without_mass() -> None:
    project = _building()
    result = storey_wind_forces(project, 0, RNC)
    loads = wind_nodal_forces(project, result, 0, RNC)
    floor = [n.id for n in project.nodes if n.coords[2] == 3.0]
    assert [loads[n][0] for n in floor] == pytest.approx([result.levels[0].force / 4] * 4)
    assert sum(v[0] for v in loads.values()) == pytest.approx(result.base_shear)


def test_torsion_case_is_three_quarters_at_fifteen_percent_of_b_at_a_diaphragm() -> None:
    project = _building()
    top = [n.id for n in project.nodes if n.coords[2] == 9.0]
    project.nodes.append(Node(id=99, coords=(6.0, 5.0, 9.0), mass=(1.0, 1.0, 0, 0, 0, 1.0)))
    project.diaphragms = [
        RigidDiaphragm(id=1, perp_dirn=3, retained_node=99, constrained_nodes=tuple(top))
    ]
    p = WindLoadParameters(code="asce7_16", speed=50.0)
    result = storey_wind_forces(project, 0, p)
    force = result.levels[-1].force
    loads = wind_nodal_forces(project, result, 1, p)
    assert loads[99][0] == pytest.approx(0.75 * force)
    # Load along X, e = +0.15 x 10 m along Y: Mz = -F e.
    assert loads[99][5] == pytest.approx(-0.75 * force * 1.5)
    assert all(n not in loads for n in top)


def test_pattern_names_are_read_as_wind_by_the_combination_generators() -> None:
    names = [n for n, _ in wind_pattern_names("X", True)]
    assert names == ["WIND X", "WIND X +e", "WIND X -e"]
    assert {guess_load_role(n) for n in names} == {"W"}


def test_project_units_are_converted() -> None:
    """The same building in mm and N gives the same newtons and N/mm² pressures."""
    metres = _building()
    mm = metres.model_copy(deep=True)
    mm.meta.units = UnitSystem.SI_MM_N
    mm.nodes = [n.model_copy(update={"coords": tuple(c * 1e3 for c in n.coords)}) for n in mm.nodes]
    mm.storeys = [s.model_copy(update={"elevation": s.elevation * 1e3}) for s in mm.storeys]
    a = storey_wind_forces(metres, 0, RNC)
    b = storey_wind_forces(mm, 0, RNC)
    assert [lv.force for lv in b.levels] == pytest.approx([lv.force for lv in a.levels])
    assert b.levels[0].pressure == pytest.approx(a.levels[0].pressure * 1e-6)
    assert b.levels[0].height == pytest.approx(3000.0)


def test_the_managua_wind_of_rnc07_example_iii_is_what_the_example_applies() -> None:
    """PR 434 wrote ``WIND +X`` / ``+Y`` by hand at the diaphragms: the same forces."""
    project = load_project(EXAMPLES / "rnc07_ejemplo_iii.osmodel")
    p = WindLoadParameters(code="rnc07", zone=1, group="B", roughness="R3", topography="T3")
    for d, name in ((0, "WIND +X"), (1, "WIND +Y")):
        result = storey_wind_forces(project, d, p)
        loads = wind_nodal_forces(project, result, 0, p)
        pattern = next(x for x in project.load_patterns if x.name == name)
        assert isinstance(pattern, PlainLoadPattern)
        for load in pattern.nodal_loads:
            assert loads[load.node_id][d] == pytest.approx(load.forces[d], rel=1e-9)
        assert math.isclose(
            result.base_shear, sum(nl.forces[d] for nl in pattern.nodal_loads), rel_tol=1e-9
        )
