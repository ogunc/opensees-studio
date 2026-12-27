"""Design → Slabs on ribbed slabs, against statics.

* A one-way joist slab between two supported edges: ``q s L² / 8`` and ``q s L / 2``
  in each rib, and next to nothing for the topping across.
* A waffle slab with solid heads: ribs and heads designed apart, the notes on a
  column without one.
"""

from __future__ import annotations

import math

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    LinearTimeSeries,
    Node,
    PlainLoadPattern,
    Project,
    StaticCase,
)
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.settings_base import DesignLoadSet
from opensees_studio.core.design.slab_model import (
    RibbedSlab,
    SlabColumnSpec,
    SlabDesign,
    SlabStripSpec,
)
from opensees_studio.core.loads import SurfaceLoad
from opensees_studio.core.ribbed_slab import RibbedMaterial, build_ribbed_model, solid_section
from opensees_studio.core.slab_outline import SlabOutline, plan_slab, rectangle, with_solid_heads
from opensees_studio.core.units import UnitSystem
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.slab_design import check_slab

CONCRETE = RibbedMaterial(Ec=25e9, nu=0.2, rho=2400.0)
Q, SPACING = 8e3, 0.6
CASE = DesignLoadSet(source="case", ref_id=1)


def _project(kind: str) -> tuple[Project, RibbedSlab]:
    ribs = RibbedSlab(
        section_id=1,
        name="R",
        kind=kind,  # type: ignore[arg-type]
        topping=0.05,
        rib_depth=0.25,
        rib_width=0.12,
        rib_width_top=0.12,
        spacing=SPACING,
    )
    project = Project(ndm=3, ndf=6)
    project.meta.units = UnitSystem.SI_M_N
    model = build_ribbed_model(ribs, CONCRETE, first_material_id=1, units=UnitSystem.SI_M_N)
    project.materials += model.materials
    project.sections += [
        model.section,
        solid_section(ribs, CONCRETE, section_id=2, units=UnitSystem.SI_M_N),
        ElasticSection(id=3, E=25e9, A=0.25, Iz=5.2e-3, Iy=5.2e-3, G=10e9, J=8.8e-3),
    ]
    project.design = DesignSettings(ribbed_slabs=[ribs])
    project.time_series.append(LinearTimeSeries(id=1))
    return project, ribs


def _solve(project: Project, slab: SlabOutline, tmp_path, held=None):  # type: ignore[no-untyped-def]
    plan = plan_slab(project, slab)
    project.nodes += [
        n.model_copy(update={"restraint": held(*n.coords[:2])}) if held else n
        for n in plan.mesh.new_nodes
    ]
    project.elements += plan.mesh.new_elements
    project.load_patterns.append(
        PlainLoadPattern(
            id=1,
            time_series_id=1,
            surface_loads=[SurfaceLoad(element_id=i, value=-Q) for i in plan.element_ids],
        )
    )
    project.analyses.append(StaticCase(id=1, name="U", pattern_ids=[1]))
    return {1: OpenSeesRunner(project).run(project.analyses[0], results_dir=tmp_path)}


def _design(strips: list[SlabStripSpec], elevation: float = 0.0, **more: object) -> SlabDesign:
    return SlabDesign(
        elevation=elevation,
        thickness=0.30,
        cover=0.03,
        bar_diameter=0.012,
        fc=28e6,
        fy=420e6,
        strips=strips,
        strength_sets=[CASE],
        service_set=CASE,
        **more,  # type: ignore[arg-type]
    )


def test_a_one_way_joist_slab(tmp_path) -> None:  # type: ignore[no-untyped-def]
    span, width = 5.0, 4.8
    project, _ribs = _project("joist_block")

    def held(x: float, y: float) -> tuple[bool, ...]:
        edge = x < 1e-9 or x > span - 1e-9
        corner = edge and y < 1e-9
        return (corner and x < 1e-9, corner, edge, False, False, corner and x < 1e-9)

    outline = tuple(rectangle((span / 2, width / 2), span, width))
    results = _solve(project, SlabOutline(0.0, outline, 1, 0.25), tmp_path, held)
    along = SlabStripSpec(
        name="L", start=(0.0, 2.4), end=(span, 2.4), width_left=1.2, width_right=1.2
    )
    across = SlabStripSpec(
        name="T", start=(2.5, 0.0), end=(2.5, width), width_left=1.0, width_right=1.0
    )
    report = check_slab(project, results, _design([along, across]))
    rows = {(r.strip, r.face): r for r in report.strips}
    ribs = 2.4 / SPACING

    bottom = rows["L · ribs", "Bottom"]
    assert bottom.mu / 1e3 / ribs == pytest.approx(Q * SPACING * span**2 / 8.0, rel=0.02)
    bar = math.pi * 144 / 4
    needed = math.ceil(max(bottom.steel.required, bottom.steel.minimum) / ribs / bar)
    assert bottom.steel.per_rib == needed and bottom.steel.bars == 4 * needed
    assert 0.5 < bottom.ratio <= 1.0
    # Nothing pulls on the top: no bars asked for and no ratio.
    assert rows["L · ribs", "Top"].steel.per_rib == 0 and rows["L · ribs", "Top"].ratio < 0.1

    (shear,) = report.rib_shear
    assert shear.vu == pytest.approx(Q * SPACING * span / 2.0, rel=0.06)
    assert shear.station < 0.3 or shear.station > span - 0.3

    topping = rows["T · topping", "Bottom"]
    assert topping.steel.minimum == pytest.approx(0.0018 * 50 * 2000)
    assert abs(topping.mu) < 0.05 * bottom.mu
    first = next(r for r in report.deflections if r.strip == "L")
    assert first.deflection.ie < first.deflection.ig
    assert report.notes == []


def test_a_waffle_slab_with_solid_heads(tmp_path) -> None:  # type: ignore[no-untyped-def]
    project, _ribs = _project("waffle")
    for k in range(9):
        x, y = 7.2 * (k % 3), 7.2 * (k // 3)
        project.nodes += [
            Node(id=k + 1, coords=(x, y, 0.0), restraint=(True,) * 6),
            Node(id=k + 101, coords=(x, y, 3.0)),
        ]
        project.elements.append(ElasticBeamColumn(id=k + 1, nodes=(k + 1, k + 101), section_id=3))
    plain = SlabOutline(3.0, tuple(rectangle((7.2, 7.2), 14.4, 14.4)), 1, 0.6)
    results = _solve(project, with_solid_heads(project, plain, 2.4, 2), tmp_path)
    strip = SlabStripSpec(
        name="CS", start=(0.0, 7.2), end=(7.2, 7.2), width_left=1.8, width_right=1.8
    )
    column = SlabColumnSpec(node_id=105, c_x=0.5, c_y=0.5)
    report = check_slab(project, results, _design([strip], 3.0, columns=[column]))
    names = {r.strip for r in report.strips}
    assert names == {"CS · ribs", "CS · R solid"}
    rows = {(r.strip, r.face): r for r in report.strips}
    head = rows["CS · R solid", "Top"]
    assert head.steel.per_rib is None and head.steel.width == pytest.approx(2400.0)
    assert abs(head.mu) > abs(rows["CS · ribs", "Top"].mu)
    assert (rows["CS · ribs", "Bottom"].steel.per_rib or 0) >= 1
    assert len(report.rib_shear) == 1 and report.notes == []

    # The tables of the report, in Spanish too.
    from opensees_studio.services.report_i18n import _phrase
    from opensees_studio.services.report_slabs import slabs_section

    assert project.design is not None
    project.design = project.design.model_copy(
        update={"slabs": [_design([strip], 3.0, columns=[column])]}
    )
    html = slabs_section(project, results, lambda h, r: f"{h}{r}")
    title = "Shear of the ribs (ACI 318-19 22.5, 8.8, 9.8)"
    assert title in html and _phrase(title) != title and _phrase("Per rib") == "Por nervio"


def test_ribs_that_reach_the_column_are_said(tmp_path) -> None:  # type: ignore[no-untyped-def]
    project, _ribs = _project("waffle")
    project.nodes += [
        Node(id=1, coords=(3.0, 3.0, 0.0), restraint=(True,) * 6),
        Node(id=2, coords=(3.0, 3.0, 3.0)),
    ]
    project.elements.append(ElasticBeamColumn(id=1, nodes=(1, 2), section_id=3))
    slab = SlabOutline(3.0, tuple(rectangle((3.0, 3.0), 6.0, 6.0)), 1, 0.6)
    results = _solve(project, slab, tmp_path)
    strips = [
        SlabStripSpec(name="S", start=(0.0, 3.0), end=(6.0, 3.0), width_left=1.5, width_right=1.5),
        SlabStripSpec(name="S", start=(3.0, 0.0), end=(3.0, 6.0), width_left=1.5, width_right=1.5),
    ]
    columns = [SlabColumnSpec(node_id=2, c_x=0.5, c_y=0.5)]
    report = check_slab(project, results, _design(strips, 3.0, columns=columns))
    from opensees_studio.services.report_i18n import _phrase

    (note,) = [n for n in report.notes if "the ribs reach the column" in n]
    assert "los nervios llegan a la columna" in _phrase(note)
    assert {r.strip for r in report.strips} == {"S · ribs", "S (2) · ribs"}
