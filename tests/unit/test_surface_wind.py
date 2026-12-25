"""Define → Wind on Roof and Cladding: the loads against the warehouse wizard's and by hand."""

from __future__ import annotations

import math

import numpy as np
import pytest

from opensees_studio.core import Node, Project
from opensees_studio.core.code_combinations import generate_for_code
from opensees_studio.core.combinations import guess_load_role, is_one_signed_wind
from opensees_studio.core.default_materials import default_materials
from opensees_studio.core.geometry.elements import ElasticBeamColumn, ShellMITC4Element
from opensees_studio.core.i18n import catalog
from opensees_studio.core.storey_wind import WindLoadParameters, storey_wind_forces
from opensees_studio.core.surface_wind import (
    CLADDING,
    GABLE_NOTE,
    LEFT_NOTE,
    MONO_NOTE,
    NOTES,
    WALLS_AS_STOREYS,
    WALLS_NONE,
    SurfaceWindParameters,
    surface_wind,
)
from opensees_studio.core.units import UnitSystem
from opensees_studio.core.warehouse import (
    Warehouse,
    WarehouseSpec,
    build_warehouse,
    building_shape,
    wind_loads,
)
from opensees_studio.core.wind import KGF, WindError, asce7_wind_cases, rnc07_wind_cases

SI = UnitSystem.SI_M_N
SECTIONS = {"column": 1, "rafter": 2, "purlin": 3, "girt": 4, "brace": 5, "end_column": 6}
#: RNC-07, zone 2, group B, R2, flat terrain, under 10 m: the pressure of Cp = 1.
Q = 0.0479 * 45.0**2 * KGF
RNC = WindLoadParameters(code="rnc07", zone=2)
ASCE = WindLoadParameters(code="asce7_16", speed=50.0)


def _warehouse(**fields) -> tuple[Project, Warehouse]:  # type: ignore[no-untyped-def]
    values = {"span": 20.0, "eave_height": 6.0, "frame_spacing": 6.0, "n_frames": 6, **fields}
    w = build_warehouse(WarehouseSpec(**values), SECTIONS, first_node_id=1, first_element_id=1)
    return _project(w.nodes, w.elements), w


def _project(nodes: list, elements: list, units: UnitSystem = SI) -> Project:  # type: ignore[type-arg]
    project = Project(ndm=3, ndf=6)
    project.meta.units = units
    project.materials.extend(default_materials(project.next_material_id(), units))
    project.nodes, project.elements = nodes, elements
    return project


def _shed(
    height,  # type: ignore[no-untyped-def]
    *,
    lines_along: int = 1,
    lx: float = 12.0,
    ly: float = 24.0,
    lines: int = 5,
    scale: float = 1.0,
    units: UnitSystem = SI,
) -> tuple[Project, list[int]]:
    """Purlins only, over four corner columns, on the roof ``height(x, y)``; and the purlins' ids."""
    nodes: list[Node] = []
    elements: list[ElasticBeamColumn] = []

    def node(x: float, y: float, z: float) -> int:
        nodes.append(Node(id=len(nodes) + 1, coords=(x * scale, y * scale, z * scale)))
        return len(nodes)

    def bar(a: int, b: int) -> int:
        elements.append(ElasticBeamColumn(id=len(elements) + 1, nodes=(a, b), section_id=1))
        return len(elements)

    for x in (0.0, lx):
        for y in (0.0, ly):
            bar(node(x, y, 0.0), node(x, y, height(x, y)))
    purlins = []
    for k in range(lines):
        r = k / (lines - 1)
        ends = ((r * lx, 0.0), (r * lx, ly)) if lines_along == 1 else ((0.0, r * ly), (lx, r * ly))
        purlins.append(bar(*(node(x, y, height(x, y)) for x, y in ends)))
    return _project(nodes, elements, units), purlins


def _case(result, name: str):  # type: ignore[no-untyped-def]
    return next(c for c in result.cases if c.name == name)


# ── parity with the wizard ──
@pytest.mark.parametrize("slope", [0.0, 0.1, 0.3])
@pytest.mark.parametrize("wind", [RNC, ASCE], ids=["rnc07", "asce7"])
def test_purlins_get_the_loads_of_the_warehouse_wizard(
    slope: float, wind: WindLoadParameters
) -> None:
    project, w = _warehouse(slope=slope)
    shape = building_shape(w.spec, SI)
    result = surface_wind(
        project, list(w.purlin_station), SurfaceWindParameters(wind=wind, walls=WALLS_NONE)
    )
    reference = (
        rnc07_wind_cases(shape, regional_speed=45.0)
        if wind is RNC
        else asce7_wind_cases(shape, speed=50.0)
    )
    assert [c.name for c in result.cases] == [c.name for c in reference]
    inner = {e for e, k in w.purlin_station.items() if 0 < k < len(w.stations) - 1}
    for case, ref in zip(result.cases, reference, strict=True):
        mine = {ld.element_id: (ld.wx, ld.wy, ld.wz) for ld in case.element_loads}
        theirs = {
            ld.element_id: (ld.wx, ld.wy, ld.wz)
            for ld in wind_loads(w, ref, SI)
            if ld.element_id in inner and ld.element_id in mine
        }
        assert theirs
        for element_id, load in theirs.items():
            assert mine[element_id] == pytest.approx(load, rel=1e-6, abs=1e-6)


def test_the_closest_family_carries_the_cladding() -> None:
    project, w = _warehouse(slope=0.1)
    ids = [e.id for e in project.elements]
    result = surface_wind(
        project, ids, SurfaceWindParameters(wind=RNC, walls=WALLS_NONE, directions=("+X",))
    )
    loaded = {ld.element_id for ld in result.cases[0].element_loads}
    loaded |= {ld.element_id for ld in result.cases[0].distributed_loads}
    assert loaded and loaded <= set(w.purlin_station)
    assert any(text == LEFT_NOTE for text, _values in result.notes)


# ── the envelope ──
def test_a_gable_with_the_ridge_along_x_is_found_and_lifted() -> None:
    """RNC-07, wind along the ridge: -0.8 q on both slopes, net of nothing."""
    project, purlins = _shed(lambda _x, y: 5.0 + 0.2 * min(y, 24.0 - y), lines_along=0)
    result = surface_wind(
        project, purlins, SurfaceWindParameters(wind=RNC, walls=WALLS_NONE, directions=("+X",))
    )
    text, values = result.notes[0]
    assert text == GABLE_NOTE and values["axis"] == "X" and values["top"] == "7.4"
    low, high = result.cases[0].pressures["roof"]
    assert low == pytest.approx(high)
    # The uplift is the pressure over the plan, whatever the slope.
    assert result.cases[0].resultant[2] == pytest.approx(-low * 12.0 * 24.0)
    assert low < -0.7 * Q


def test_a_single_slope_falling_with_x_mirrors_the_one_that_climbs() -> None:
    up, purlins = _shed(lambda x, _y: 5.0 + 0.1 * x)
    down, _ = _shed(lambda x, _y: 6.2 - 0.1 * x)
    p = SurfaceWindParameters(wind=RNC, walls=WALLS_NONE, openings="x0")
    q = SurfaceWindParameters(wind=RNC, walls=WALLS_NONE, openings="x1")
    climbs, falls = surface_wind(up, purlins, p), surface_wind(down, purlins, q)
    assert climbs.notes[0][0] == falls.notes[0][0] == MONO_NOTE
    for name, other in (("WIND +X", "WIND -X"), ("WIND -X", "WIND +X"), ("WIND +Y", "WIND +Y")):
        fx, fy, fz = _case(climbs, name).resultant
        assert _case(falls, other).resultant == pytest.approx((-fx, fy, fz))


def test_a_roof_that_is_none_of_the_three_is_refused() -> None:
    project, purlins = _shed(lambda x, _y: 5.0 + 0.05 * (x - 6.0) ** 2)
    with pytest.raises(WindError, match="flat, single-pitched or"):
        surface_wind(project, purlins, SurfaceWindParameters(wind=RNC))


def test_2d_and_empty_choices_are_refused() -> None:
    project, purlins = _shed(lambda _x, _y: 5.0)
    with pytest.raises(WindError, match="Choose the members"):
        surface_wind(project, [], SurfaceWindParameters())
    with pytest.raises(WindError, match="direction"):
        surface_wind(project, purlins, SurfaceWindParameters(directions=()))
    with pytest.raises(WindError, match="3D"):
        surface_wind(Project(ndm=2, ndf=3), [1], SurfaceWindParameters())


# ── components and cladding ──
def test_cladding_suction_of_a_flat_roof_by_hand() -> None:
    """RNC-07 Tabla 16 on five purlins at 3 m, 24 m long; b/10 = 1.2 m.

    The middle one collects 72 m²: -1.2 inside and -2 in the end strips (the
    table's limits), each less the 0.025 from inside, over its 3 m.
    """
    project, purlins = _shed(lambda _x, _y: 5.0)
    p = SurfaceWindParameters(wind=RNC, action=CLADDING, walls=WALLS_NONE)
    result = surface_wind(project, purlins, p)
    assert [c.name for c in result.cases] == ["WIND CC SUCTION", "WIND CC PUSH"]
    pieces = [ld for ld in result.cases[0].distributed_loads if ld.element_id == purlins[2]]
    assert [(ld.x_start, ld.x_end) for ld in pieces] == [
        (0.0, pytest.approx(0.05)),
        (pytest.approx(0.05), pytest.approx(0.95)),
        (pytest.approx(0.95), 1.0),
    ]
    size = [math.hypot(ld.wy_start, ld.wz_start) for ld in pieces]
    assert size == pytest.approx([2.025 * Q * 3.0, 1.225 * Q * 3.0, 2.025 * Q * 3.0])
    whole = 2.025 * (12 * 24) - 0.8 * (9.6 * 21.6)
    # The edge purlins collect 36 m², whose Cp are at the limits as well.
    assert result.cases[0].resultant[2] == pytest.approx(whole * Q)


def test_a_typed_area_replaces_the_member_s_own() -> None:
    project, purlins = _shed(lambda _x, _y: 5.0)
    p = SurfaceWindParameters(wind=RNC, action=CLADDING, walls=WALLS_NONE, area=5.0)
    low, high = surface_wind(project, purlins, p).cases[0].pressures["roof"]
    # Edge purlins mix both zones: the worst is the all-corner piece, Cp = -3 + 5/10.
    assert low == pytest.approx(-2.525 * Q)
    assert high < -1.3 * Q


# ── shells, storeys, units ──
def test_shells_take_the_pressure_along_their_normal_either_way_round() -> None:
    z = 5.0
    corners = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0), (20.0, 0.0), (20.0, 10.0)]
    nodes = [Node(id=k + 1, coords=(x, y, z)) for k, (x, y) in enumerate(corners)]
    nodes += [Node(id=k + 7, coords=(x, y, 0.0)) for k, (x, y) in enumerate(corners)]
    shells = [
        ShellMITC4Element(id=1, nodes=(1, 2, 3, 4), section_id=1),
        ShellMITC4Element(id=2, nodes=(2, 3, 6, 5), section_id=1),  # normal down
    ]
    project = _project(nodes, shells)
    p = SurfaceWindParameters(wind=RNC, walls=WALLS_NONE, directions=("+X",))
    case = surface_wind(project, [1, 2], p).cases[0]
    first, second = case.surface_loads
    assert first.value > 0.0 and second.value == pytest.approx(-first.value)
    assert case.resultant == pytest.approx((0.0, 0.0, 200.0 * first.value))


def test_walls_as_storey_forces_go_in_the_same_case() -> None:
    project, purlins = _shed(lambda _x, _y: 5.0)
    p = SurfaceWindParameters(wind=RNC, walls=WALLS_AS_STOREYS)
    result = surface_wind(project, purlins, p)
    shear = storey_wind_forces(project, 0, RNC).base_shear
    assert _case(result, "WIND +X").resultant[0] == pytest.approx(shear)
    against = _case(result, "WIND -X")
    assert sum(ld.forces[0] for ld in against.nodal_loads) == pytest.approx(-shear)
    assert against.resultant[2] > 0.0


def test_the_units_of_the_project_do_not_change_the_force() -> None:
    p = SurfaceWindParameters(wind=RNC, action=CLADDING, walls=WALLS_NONE)
    metres, ids = _shed(lambda x, _y: 5.0 + 0.1 * min(x, 12.0 - x))
    millimetres, _ = _shed(
        lambda x, _y: 5.0 + 0.1 * min(x, 12.0 - x), scale=1000.0, units=UnitSystem.SI_MM_N
    )
    a, b = surface_wind(metres, ids, p).cases[0], surface_wind(millimetres, ids, p).cases[0]
    assert np.allclose(a.resultant, b.resultant, atol=1e-3)
    assert a.pressures["roof"][0] == pytest.approx(b.pressures["roof"][0] * 1e6)


# ── the interface and the combinations ──
def test_every_note_has_its_spanish() -> None:
    assert [text for text in NOTES if text not in catalog("es")] == []


def test_a_wind_of_one_direction_is_never_reversed() -> None:
    for name in ("WIND +X", "WIND -Y B", "wind cc suction", "WIND CC PUSH"):
        assert is_one_signed_wind(name) and guess_load_role(name) == "W"
    for name in ("WIND X", "WIND X +e", "WIND", "EQ +X"):
        assert not is_one_signed_wind(name)
    combos = generate_for_code("asce7_lrfd", {"D": [1], "W": [2, 3]}, peak_cases={2})
    factors = {t.factor for c in combos for t in c.terms if t.ref_id == 2}
    assert factors and min(factors) > 0.0
    assert min(t.factor for c in combos for t in c.terms if t.ref_id == 3) < 0.0
