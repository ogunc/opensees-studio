"""The design of a slab with openings, against statics.

A cantilever slab with a round opening is statically determinate as a whole: the
moment across any full-width cut follows from the load beyond it,
whatever the mesh (quadrilaterals, and triangles around the opening).
"""

from __future__ import annotations

import math

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticMembranePlateSection,
    ElasticSection,
    LinearTimeSeries,
    Node,
    PlainLoadPattern,
    Project,
    StaticCase,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.settings_base import DesignLoadSet
from opensees_studio.core.design.slab_model import SlabColumnSpec, SlabDesign, SlabStripSpec
from opensees_studio.core.loads import SurfaceLoad
from opensees_studio.core.plan_mesh import polygon_area
from opensees_studio.core.slab_outline import SlabOutline, SlabZone, circle, plan_slab, rectangle
from opensees_studio.core.units import UnitSystem
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.slab_design import check_slab
from opensees_studio.services.slab_opening_checks import slab_region
from opensees_studio.services.slab_strips import Strip, axis_deflection, strip_cuts

Q = 10e3
LENGTH, WIDTH = 6.0, 4.0
FIXED = (True,) * 6


def _loaded(project: Project, slab: SlabOutline) -> Project:
    plan = plan_slab(project, slab)
    project.nodes += plan.mesh.new_nodes
    project.elements += plan.mesh.new_elements
    project.time_series.append(LinearTimeSeries(id=1))
    project.load_patterns.append(
        PlainLoadPattern(
            id=1,
            time_series_id=1,
            surface_loads=[SurfaceLoad(element_id=i, value=-Q) for i in plan.element_ids],
        )
    )
    project.analyses.append(StaticCase(id=1, name="U", pattern_ids=[1]))
    return project


@pytest.mark.parametrize("formulation", ["ShellMITC4", "ShellDKGQ"])
def test_the_cuts_of_a_cantilever_slab_meet_statics(formulation: str, tmp_path) -> None:  # type: ignore[no-untyped-def]
    project = Project(ndm=3, ndf=6)
    project.sections += [
        ElasticMembranePlateSection(id=1, E=25e9, nu=0.2, h=0.2),
        ElasticMembranePlateSection(id=2, E=25e9, nu=0.2, h=0.3),
    ]
    hole = circle((3.0, 2.0), 1.6, 0.25)
    slab = SlabOutline(
        0.0,
        tuple(rectangle((LENGTH / 2, WIDTH / 2), LENGTH, WIDTH)),
        1,
        0.25,
        openings=(tuple(hole),),
        zones=(SlabZone(tuple(rectangle((0.5, WIDTH / 2), 1.0, 2.0)), 2),),
        formulation=formulation,
    )
    _loaded(project, slab)
    project.nodes = [
        n.model_copy(update={"restraint": FIXED}) if n.coords[0] < 1e-9 else n
        for n in project.nodes
    ]
    assert any(len(e.nodes) == 3 for e in project.elements)
    results = OpenSeesRunner(project).run(project.analyses[0], results_dir=tmp_path)
    strip = Strip("All", (0.0, WIDTH / 2), (LENGTH, WIDTH / 2), WIDTH / 2, WIDTH / 2, 0.0)
    cuts = strip_cuts(project, results, strip, stations=49)

    # First moment of the slab beyond each cut, the opening taken out.
    def beyond(s: float) -> float:
        moment = 0.0
        steps = 2000
        dx = (LENGTH - s) / steps
        for k in range(steps):
            x = s + (k + 0.5) * dx
            chord = 2.0 * math.sqrt(max(radius**2 - (x - 3.0) ** 2, 0.0))
            moment += (WIDTH - chord) * dx * (x - s)
        return moment

    radius = math.sqrt(abs(polygon_area(hole)) / math.pi)
    top = Q * WIDTH * LENGTH**2 / 2.0
    for s, parts in cuts:
        if not 0.3 < s < 5.0:
            continue
        # Between two lines of joints: an element's mean resultant is that of its middle.
        if abs((s / 0.25) % 1.0 - 0.5) > 1e-6:
            continue
        carried = sum(c.moment for c in parts.values())
        assert carried == pytest.approx(-Q * beyond(s), abs=0.02 * top)
        assert set(parts) == ({1, 2} if s < 1.0 else {1})
    by_station = {round(s, 3): parts for s, parts in cuts}
    assert by_station[3.0][1].width == pytest.approx(WIDTH - 1.6, abs=0.03)
    assert by_station[0.5][2].width == pytest.approx(2.0)
    # The axis crosses the opening: the deflection is read on either side of it.
    assert axis_deflection(project, results, strip) > 0.0


@pytest.fixture(scope="module")
def plates(tmp_path_factory):  # type: ignore[no-untyped-def]
    """A 2 × 2 bay flat plate on nine columns: whole, and with an opening by the inner column."""
    out = {}
    for name, openings in (("whole", ()), ("cut", (tuple(rectangle((6.8, 6.0), 0.8, 0.8)),))):
        project = Project(ndm=3, ndf=6)
        project.meta.units = UnitSystem.SI_M_N
        project.sections += [
            ElasticMembranePlateSection(id=1, E=25e9, nu=0.2, h=0.2),
            ElasticSection(id=2, E=25e9, A=0.16, Iz=2.13e-3, Iy=2.13e-3, G=10e9, J=3.6e-3),
        ]
        for k in range(9):
            x, y = 6.0 * (k % 3), 6.0 * (k // 3)
            project.nodes += [
                Node(id=k + 1, coords=(x, y, 0.0), restraint=FIXED),
                Node(id=k + 101, coords=(x, y, 3.0)),
            ]
            project.elements.append(
                ElasticBeamColumn(id=k + 1, nodes=(k + 1, k + 101), section_id=2)
            )
        _loaded(
            project,
            SlabOutline(3.0, tuple(rectangle((6.0, 6.0), 12.0, 12.0)), 1, 0.4, openings=openings),
        )
        results = OpenSeesRunner(project).run(
            project.analyses[0], results_dir=tmp_path_factory.mktemp(name)
        )
        out[name] = (project, {1: results})
    return out


def _design() -> SlabDesign:
    def strip(name: str, start, end, kind: str) -> SlabStripSpec:  # type: ignore[no-untyped-def]
        return SlabStripSpec(
            name=name, start=start, end=end, width_left=1.5, width_right=1.5, kind=kind
        )

    return SlabDesign(
        elevation=3.0,
        thickness=0.2,
        cover=0.03,
        bar_diameter=0.012,
        fc=28e6,
        fy=420e6,
        strips=[
            strip("CS X", (6.0, 6.0), (12.0, 6.0), "column"),
            strip("MS X", (6.0, 9.0), (12.0, 9.0), "middle"),
            strip("CS Y", (6.0, 6.0), (6.0, 12.0), "column"),
        ],
        columns=[
            SlabColumnSpec(node_id=105, c_x=0.4, c_y=0.4),
            SlabColumnSpec(node_id=106, c_x=0.4, c_y=0.4, position="edge_x"),
        ],
        strength_sets=[DesignLoadSet(source="case", ref_id=1)],
        service_set=DesignLoadSet(source="case", ref_id=1),
    )


def test_an_opening_beside_a_column(plates) -> None:  # type: ignore[no-untyped-def]
    whole = check_slab(*plates["whole"], _design())
    cut = check_slab(*plates["cut"], _design())
    assert whole.openings == [] and all(p.lost == 0.0 for p in whole.punching)
    assert all(r.steel.width == pytest.approx(3000.0) for r in whole.strips)

    # The opening's near side is 0.4 m from the column's centre and 0.8 m long: the
    # lines at 45 degrees leave three sides of the critical section.
    inner, edge = cut.punching
    side = 400.0 + inner.d
    assert inner.lost == pytest.approx(side) and inner.b0 == pytest.approx(3.0 * side)
    assert edge.lost == 0.0
    assert inner.ratio > 1.2 * whole.punching[0].ratio

    # Two column strips cross there: one eighth of the strip is the limit of 8.5.4.2.
    rows = {r.strip: r for r in cut.openings}
    assert set(rows) == {"CS X", "CS Y"}
    assert rows["CS X"].width == pytest.approx(0.8)
    assert rows["CS X"].limit == pytest.approx(1.0 / 8.0)
    assert not rows["CS X"].prescriptive
    assert rows["CS X"].top >= 1 and rows["CS X"].each_side(3) == 2
    # The hogging moment at the column goes through what the opening leaves.
    top = next(r for r in cut.strips if (r.strip, r.face) == ("CS X", "Top"))
    assert top.steel.width == pytest.approx(2200.0, rel=1e-6) or top.station < 0.4


def test_the_report_lists_the_opening_in_spanish(plates) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.services.report_i18n import _phrase
    from opensees_studio.services.report_slabs import OPENING_NOTE, slabs_section
    from opensees_studio.services.slab_opening_checks import OPENING_HEADERS

    project, results = plates["cut"]
    project.design = DesignSettings(slabs=[_design()])
    html = slabs_section(project, results, lambda h, rows: f"{h}{rows}")
    assert "Openings (ACI 318-19 8.5.4)" in html
    for text in ("Openings (ACI 318-19 8.5.4)", "Net width", "b0 lost", OPENING_NOTE):
        assert _phrase(text) != text, text
    assert all(_phrase(h) != h for h in OPENING_HEADERS)


def test_the_region_of_a_level(plates) -> None:  # type: ignore[no-untyped-def]
    region = slab_region(plates["cut"][0], 3.0)
    assert len(region.outlines) == len(region.openings) == 1
    assert region.section_id == 1
    assert slab_region(plates["cut"][0], 9.0).openings == ()
