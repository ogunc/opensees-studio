"""Live load reduction: tributary areas against hand values, factors against the codes."""

from __future__ import annotations

import itertools
import math

import numpy as np
import pytest

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    FloorLoad,
    LinearTimeSeries,
    Node,
    PlainLoadPattern,
    Project,
    ShellMITC4Element,
    StaticCase,
    SurfaceLoad,
)
from opensees_studio.core.design.live_load_model import (
    LiveLoadReduction,
    LiveReductionOverride,
    ReducibleLiveCase,
)
from opensees_studio.core.design.live_load_reduction import KGF_M2, element_factor, reduction
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.tributary_areas import tributary_areas
from opensees_studio.services.live_load_reduction import (
    guessed_live_cases,
    live_load_reductions,
    reduced_fields,
)

FIXED = (True,) * 6


class Model:
    """A frame typed by coordinates: joints are found or made where members end."""

    def __init__(self) -> None:
        self.nodes: dict[tuple[float, float, float], int] = {}
        self.fixed: set[int] = set()
        self.elements: list = []
        self.floors: list[FloorLoad] = []
        self.surfaces: list[SurfaceLoad] = []

    def node(self, x: float, y: float, z: float) -> int:
        return self.nodes.setdefault((x, y, z), len(self.nodes) + 1)

    def line(self, *points: tuple[float, float, float]) -> list[int]:
        ids = []
        for a, b in itertools.pairwise(points):
            ids.append(len(self.elements) + 1)
            self.elements.append(
                ElasticBeamColumn(id=ids[-1], nodes=(self.node(*a), self.node(*b)), section_id=1)
            )
        return ids

    def shell(self, *points: tuple[float, float, float]) -> int:
        eid = len(self.elements) + 1
        self.elements.append(
            ShellMITC4Element(id=eid, nodes=tuple(self.node(*p) for p in points), section_id=2)
        )
        return eid

    def project(self) -> Project:
        return Project(
            nodes=[
                Node(id=i, coords=c, restraint=FIXED if c[2] == 0.0 else (False,) * 6)
                for c, i in self.nodes.items()
            ],
            sections=[
                ElasticSection(id=1, E=2e11, A=0.01, Iz=1e-4, Iy=1e-4, G=8e10, J=1e-5),
            ],
            elements=self.elements,
            time_series=[LinearTimeSeries(id=1)],
            load_patterns=[
                PlainLoadPattern(
                    id=1,
                    name="LIVE",
                    time_series_id=1,
                    floor_loads=self.floors,
                    surface_loads=self.surfaces,
                )
            ],
            analyses=[StaticCase(id=1, name="LIVE", pattern_ids=[1])],
        )


def building(storeys: int = 3, q: float = 2400.0) -> tuple[Project, dict[str, list[int]]]:
    """Two bays of 8 m by two of 6 m, 3 m storeys, a two-way panel per bay."""
    m = Model()
    xs, ys = (0.0, 8.0, 16.0), (0.0, 6.0, 12.0)
    names: dict[str, list[int]] = {}
    for k in range(1, storeys + 1):
        z = 3.0 * k
        for i, x in enumerate(xs):
            for j, y in enumerate(ys):
                names[f"C{i}{j}{k}"] = m.line((x, y, z - 3.0), (x, y, z))
        for j, y in enumerate(ys):
            names[f"X{j}{k}"] = m.line(*((x, y, z) for x in (0.0, 4.0, 8.0, 12.0, 16.0)))
        for i, x in enumerate(xs):
            names[f"Y{i}{k}"] = m.line(*((x, y, z) for y in ys))
        for x in xs[:2]:
            for y in ys[:2]:
                corners = ((x, y), (x + 8.0, y), (x + 8.0, y + 6.0), (x, y + 6.0))
                m.floors.append(FloorLoad(nodes=tuple(m.node(*c, z) for c in corners), value=q))
    return m.project(), names


def areas(project: Project) -> dict[int, object]:
    return tributary_areas(project, [(project.load_patterns[0], 1.0)]).by_element


# ─────────────────────────── areas ───────────────────────────
def test_two_way_panels_give_each_member_its_yield_line_area() -> None:
    project, names = building()
    found = areas(project)
    # Long edge of an 8 x 6 panel: 3 m deep trapezoid, (8 + 2) / 2 * 3 = 15 m²; short: 9 m².
    assert found[names["X11"][0]].area == pytest.approx(30.0)
    assert found[names["X01"][0]].area == pytest.approx(15.0)
    assert found[names["Y11"][0]].area == pytest.approx(18.0)
    # The two elements of a span share it; the next span is another one.
    assert found[names["X11"][0]] is found[names["X11"][1]]
    assert found[names["X11"][0]] is not found[names["X11"][2]]
    assert found[names["X11"][0]].pressure == pytest.approx(2400.0)


def test_columns_add_the_floors_above() -> None:
    project, names = building()
    found = areas(project)
    for storey, floors in ((3, 1), (2, 2), (1, 3)):
        interior = found[names[f"C11{storey}"][0]]
        assert interior.area == pytest.approx(48.0 * floors)
        assert len(interior.floors) == floors
    assert found[names["C001"][0]].area == pytest.approx(12.0 * 3)
    assert found[names["C101"][0]].area == pytest.approx(24.0 * 3)
    total = sum(found[names[f"C{i}{j}1"][0]].area for i in range(3) for j in range(3))
    assert total == pytest.approx(16.0 * 12.0 * 3)


def test_secondary_beams_rest_on_the_girders() -> None:
    """One 9 x 6 m bay, one-way strips onto beams at third points, girders along X."""
    m = Model()
    xs = (0.0, 3.0, 6.0, 9.0)
    girders = [m.line(*((x, y, 3.0) for x in xs)) for y in (0.0, 6.0)]
    beams = [m.line((x, 0.0, 3.0), (x, 6.0, 3.0)) for x in xs]
    columns = [m.line((x, y, 0.0), (x, y, 3.0)) for x in (0.0, 9.0) for y in (0.0, 6.0)]
    for x in xs[:3]:
        corners = ((x, 0.0), (x + 3.0, 0.0), (x + 3.0, 6.0), (x, 6.0))
        m.floors.append(
            FloorLoad(
                nodes=tuple(m.node(*c, 3.0) for c in corners),
                value=2400.0,
                distribution="one_way_12",
            )
        )
    found = areas(m.project())
    assert found[beams[1][0]].area == pytest.approx(18.0)
    assert found[beams[0][0]].area == pytest.approx(9.0)
    # Two half reactions of 9 m² each.
    assert found[girders[0][0]].area == pytest.approx(18.0)
    assert found[girders[0][0]].element_ids == tuple(girders[0])
    for column in columns:
        assert found[column[0]].area == pytest.approx(54.0 / 4.0)


def test_a_cantilever_goes_to_its_support_and_marks_the_column() -> None:
    m = Model()
    beams = [m.line(*((x, y, 3.0) for x in (0.0, 6.0, 8.0))) for y in (0.0, 6.0)]
    cross = {x: m.line((x, 0.0, 3.0), (x, 6.0, 3.0)) for x in (0.0, 6.0, 8.0)}
    column = {(x, y): m.line((x, y, 0.0), (x, y, 3.0)) for x in (0.0, 6.0) for y in (0.0, 6.0)}
    corners = ((6.0, 0.0), (8.0, 0.0), (8.0, 6.0), (6.0, 6.0))
    m.floors.append(
        FloorLoad(
            nodes=tuple(m.node(*c, 3.0) for c in corners), value=1.0, distribution="one_way_12"
        )
    )
    found = areas(m.project())
    assert found[cross[6.0][0]].area == pytest.approx(6.0)
    assert found[cross[6.0][0]].edge_slab
    # The beam at the tips has no column: the two cantilevers carry it.
    assert found[cross[8.0][0]].area == pytest.approx(6.0)
    assert found[beams[0][1]].kind == "cantilever"
    assert found[beams[0][1]].area == pytest.approx(3.0)
    assert found[column[6.0, 0.0][0]].area == pytest.approx(6.0)
    assert found[column[6.0, 0.0][0]].overhangs == 1
    assert column[0.0, 0.0][0] not in found


def test_a_shell_floor_gives_the_same_areas_as_its_panels() -> None:
    panels, names = building(storeys=1)
    m = Model()
    for x in (0.0, 8.0, 16.0):
        for y in (0.0, 6.0, 12.0):
            m.line((x, y, 0.0), (x, y, 3.0))
    lines = {
        "X11": m.line(*((float(x), 6.0, 3.0) for x in range(17))),
        "X01": m.line(*((float(x), 0.0, 3.0) for x in range(17))),
        "Y11": m.line(*((8.0, float(y), 3.0) for y in range(13))),
    }
    m.line(*((float(x), 12.0, 3.0) for x in range(17)))
    for x in (0.0, 16.0):
        m.line(*((x, float(y), 3.0) for y in range(13)))
    for i in range(16):
        for j in range(12):
            square = ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))
            eid = m.shell(*((float(a), float(b), 3.0) for a, b in square))
            m.surfaces.append(SurfaceLoad(element_id=eid, value=-2400.0))
    found, expected = areas(m.project()), areas(panels)
    for name, ids in lines.items():
        assert found[ids[0]].area == pytest.approx(expected[names[name][0]].area, rel=0.03)
        assert found[ids[0]].pressure == pytest.approx(2400.0)
    assert found[5].area == pytest.approx(48.0, rel=0.01)  # the interior column


def test_a_flat_plate_goes_to_the_nearest_column() -> None:
    m = Model()
    columns = {
        (x, y): m.line((x, y, 0.0), (x, y, 3.0))[0]
        for x in (0.0, 6.0, 12.0)
        for y in (0.0, 6.0, 12.0)
    }
    for i in range(12):
        for j in range(12):
            square = ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))
            eid = m.shell(*((float(a), float(b), 3.0) for a, b in square))
            m.surfaces.append(SurfaceLoad(element_id=eid, value=-2400.0))
    found = areas(m.project())
    assert found[columns[6.0, 6.0]].area == pytest.approx(36.0)
    assert found[columns[0.0, 0.0]].area == pytest.approx(9.0)


# ─────────────────────────── codes ───────────────────────────
def test_asce7_22() -> None:
    def factor(**kw) -> float:  # type: ignore[no-untyped-def]
        return reduction(
            "ASCE 7-22", kw.pop("use", "general"), kw.pop("kind", "column"), **kw
        ).factor

    assert factor(area=48.0, k=4, pressure=2.4) == pytest.approx(0.25 + 4.57 / math.sqrt(192.0))
    assert factor(area=9.0, k=4, pressure=2.4) == 1.0  # 36 m² < 37.16 m²
    assert factor(area=100.0, k=4, pressure=2.4) == 0.5
    assert factor(area=480.0, k=4, floors=10, pressure=2.4) == 0.4
    assert factor(area=100.0, k=4, pressure=6.0) == 1.0
    assert factor(area=100.0, k=4, floors=2, pressure=6.0) == 0.8
    assert factor(area=100.0, k=4, floors=1, pressure=4.79) == 0.5
    assert factor(use="garage", area=100.0, k=4, floors=2, pressure=1.92) == 0.8
    assert factor(use="assembly", area=100.0, k=4, floors=2, pressure=4.79) == 1.0
    assert factor(use="roof", area=40.0, k=4, pressure=0.96) == pytest.approx(0.76)
    assert factor(use="roof", area=90.0, k=4, pressure=0.96) == pytest.approx(0.58 / 0.96)


def test_nscm() -> None:
    assert reduction("NSCM", "general", "beam", area=36.0, k=2, pressure=2.0).factor == 1.0
    value = reduction("NSCM", "general", "beam", area=50.0, k=2, pressure=2.0).factor
    assert value == pytest.approx(0.25 + 4.57 / 10.0)
    heavy = 600.0 * KGF_M2
    assert reduction("NSCM", "general", "beam", area=90.0, k=2, pressure=heavy).factor == 1.0
    assert reduction("NSCM", "general", "column", area=90.0, k=4, pressure=heavy).factor == 0.8


def test_rnc07() -> None:
    home = 200.0 * KGF_M2
    office = 250.0 * KGF_M2
    value = reduction("RNC-07", "residential", "column", area=100.0, k=4, pressure=home)
    assert value.factor == pytest.approx((100.0 + 42.0) / 200.0)
    value = reduction("RNC-07", "office", "beam", area=49.0, k=2, pressure=office)
    assert value.factor == pytest.approx((180.0 + 60.0) / 250.0)
    # Art. 12: 0.86 % per m², at most 23.1 (1 + CM/CV).
    general = reduction("RNC-07", "general", "beam", area=20.0, k=2, pressure=home)
    assert general.factor == pytest.approx(1.0 - 0.0086 * 20.0)
    capped = reduction("RNC-07", "general", "beam", area=60.0, k=2, pressure=home, dead=home)
    assert capped.factor == pytest.approx(1.0 - 0.462)
    assert reduction("RNC-07", "general", "beam", area=14.0, k=2, pressure=home).factor == 1.0


def test_en1991() -> None:
    value = reduction("EN 1991-1-1", "office", "beam", area=40.0, k=2, pressure=3.0).factor
    assert value == pytest.approx(0.75)
    shop = reduction("EN 1991-1-1", "shop", "beam", area=400.0, k=2, pressure=4.0).factor
    assert shop == 0.6
    assert reduction("EN 1991-1-1", "office", "column", area=400.0, k=4).factor == 1.0


def test_element_factor() -> None:
    assert [element_factor("ASCE 7-22", "column", n) for n in (0, 1, 2)] == [4, 3, 2]
    assert element_factor("NSCM", "column", 2) == 3
    assert element_factor("NSCM", "beam") == 2
    assert element_factor("ASCE 7-22", "beam", edge_slab=True) == 1


# ─────────────────────────── the design ───────────────────────────
def test_the_diagrams_of_the_live_case_are_reduced_member_by_member() -> None:
    project, names = building()
    chosen = LiveLoadReduction(
        cases=guessed_live_cases(project),
        overrides=[LiveReductionOverride(element_id=names["C001"][0], factor=0.6)],
    )
    assert chosen.cases == [ReducibleLiveCase(case_id=1)]
    interior, corner = names["C111"][0], names["C001"][0]
    ones = {e.id: np.ones(3) for e in project.elements}
    fields = {1: {"N": ones}, 2: {"N": ones}}
    out = reduced_fields(project, DesignSettings(live_load_reduction=chosen), fields)
    assert out[1]["N"][interior] == pytest.approx(max(0.4, 0.25 + 4.57 / math.sqrt(4 * 144.0)))
    assert out[1]["N"][corner] == pytest.approx(0.6)
    assert out[2]["N"][interior] == pytest.approx(1.0)
    assert fields[1]["N"][interior] == pytest.approx(1.0)
    assert reduced_fields(project, DesignSettings(), fields) == fields


def test_a_typed_area_gives_the_element_a_row_of_its_own() -> None:
    project, names = building()
    first, second = names["X11"][:2]
    chosen = LiveLoadReduction(
        code="NSCM",
        cases=[ReducibleLiveCase(case_id=1)],
        overrides=[LiveReductionOverride(element_id=first, area=50.0)],
    )
    rows = {r.element_ids: r for r in live_load_reductions(project, chosen).members}
    assert rows[(first,)].factor == pytest.approx(0.25 + 0.457)
    assert rows[(first,)].typed
    assert rows[(second,)].factor == 1.0  # 30 m² < 36 m²


def test_a_case_that_mixes_the_live_load_is_named() -> None:
    project, _names = building(storeys=1)
    project.analyses.append(StaticCase(id=2, name="1.2D+1.6L", pattern_ids=[1]))
    report = live_load_reductions(project, LiveLoadReduction(cases=[ReducibleLiveCase(case_id=1)]))
    assert any("1.2D+1.6L" in note for note in report.notes)


def test_a_project_without_it_saves_as_before() -> None:
    assert "live_load_reduction" not in DesignSettings().model_dump()


def test_the_memory_prints_the_table_only_when_the_load_is_reduced() -> None:
    from opensees_studio.services.calc_memory import build_member_memory
    from opensees_studio.services.steel_design import DesignReport

    project, _names = building(1)
    assert "KLL" not in build_member_memory(project, DesignReport(), language="es")
    project.design = DesignSettings(
        live_load_reduction=LiveLoadReduction(cases=[ReducibleLiveCase(case_id=1)])
    )
    page = build_member_memory(project, DesignReport(), language="es")
    assert "Reducción de carga viva" in page
    assert "4.7.2" in page
