"""Material quantities: steel kg, concrete m³, bars of RC fibre sections, floor areas."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    FiberSection,
    Node,
    Project,
)
from opensees_studio.core.geometry.elements import ShellMITC4Element
from opensees_studio.core.loads import FloorLoad, PlainLoadPattern
from opensees_studio.core.materials import Concrete01, ElasticIsotropic, Steel01
from opensees_studio.core.project import ProjectMeta
from opensees_studio.core.sections import (
    ElasticMembranePlateSection,
    RectangularPatch,
    StraightLayer,
)
from opensees_studio.core.units import UnitSystem
from opensees_studio.services.material_quantities import (
    CONCRETE,
    REINFORCEMENT,
    STEEL,
    QuantityRow,
    material_quantities,
    register_reinforcement_source,
    unregister_reinforcement_source,
)
from opensees_studio.services.summary_tables import quantity_tables

G = 9.80665


def _frame(project: Project, section_id: int, length: float = 5.0, first: int = 1) -> None:
    project.nodes += [
        Node(id=first, coords=(0.0, 0.0, 0.0)),
        Node(id=first + 1, coords=(0.0, 0.0, length)),
    ]
    project.elements.append(
        ElasticBeamColumn(id=first, nodes=(first, first + 1), section_id=section_id)
    )


def test_a_steel_member_weighs_its_unit_weight_times_its_volume() -> None:
    project = Project(ndm=3, ndf=6)
    project.materials.append(
        ElasticIsotropic(id=1, name="A36", E=200e9, nu=0.3, rho=7850.0, Fy=250e6)
    )
    project.sections.append(
        ElasticSection(
            id=1,
            name="W8",
            E=200e9,
            A=0.01,
            Iz=1e-5,
            Iy=1e-5,
            G=80e9,
            J=1e-6,
            material_id=1,
            unit_weight=77000.0,
        )
    )
    _frame(project, 1)
    (row,) = material_quantities(project).rows
    assert (row.kind, row.material, row.section, row.element) == (STEEL, "A36", "W8", "Frame")
    assert row.count == 1
    assert row.length == pytest.approx(5.0)
    assert row.volume == pytest.approx(0.05)
    assert row.mass == pytest.approx(77000.0 * 0.05 / G)
    assert row.density_source == "section"


def test_quantities_are_in_si_whatever_the_units_of_the_model() -> None:
    project = Project(ndm=3, ndf=6, meta=ProjectMeta(units=UnitSystem.US_IN_KIP))
    project.materials.append(ElasticIsotropic(id=1, name="A992", E=29000.0, nu=0.3, Fy=50.0))
    project.sections.append(
        ElasticSection(
            id=1,
            name="W",
            E=29000.0,
            A=10.0,
            Iz=100.0,
            Iy=10.0,
            G=11200.0,
            J=1.0,
            material_id=1,
        )
    )
    _frame(project, 1, length=120.0)
    (row,) = material_quantities(project).rows
    assert row.length == pytest.approx(120 * 0.0254)
    assert row.volume == pytest.approx(10 * 0.0254**2 * 120 * 0.0254)
    assert row.mass == pytest.approx(7850.0 * row.volume)
    assert row.density_source == "nominal"


def test_an_rc_fibre_section_gives_its_concrete_and_its_bars() -> None:
    project = Project(ndm=3, ndf=6)
    project.materials += [
        Concrete01(id=1, name="f'c 28", fpc=-28e6, epsc0=-0.002, fpcu=-20e6, epsU=-0.004),
        Steel01(id=2, name="Grade 60", Fy=420e6, E0=200e9, b=0.01),
    ]
    project.sections.append(
        FiberSection(
            id=1,
            name="C-1",
            GJ=1e6,
            patches=[
                RectangularPatch(
                    material_id=1, n_fib_y=4, n_fib_z=4, y_i=-0.25, z_i=-0.15, y_j=0.25, z_j=0.15
                )
            ],
            layers=[
                StraightLayer(
                    material_id=2,
                    n_bars=4,
                    bar_area=5e-4,
                    y_start=-0.2,
                    z_start=0.0,
                    y_end=0.2,
                    z_end=0.0,
                )
            ],
        )
    )
    _frame(project, 1, length=3.0)
    rows = {r.kind: r for r in material_quantities(project).rows}
    assert rows[CONCRETE].volume == pytest.approx(0.5 * 0.3 * 3.0)
    assert rows[CONCRETE].mass == pytest.approx(2400.0 * 0.45)
    assert rows[REINFORCEMENT].element == "Bars"
    assert rows[REINFORCEMENT].volume == pytest.approx(4 * 5e-4 * 3.0)
    assert rows[REINFORCEMENT].mass == pytest.approx(7850.0 * 6e-3)


def test_a_shell_counts_its_area_and_its_volume() -> None:
    project = Project(ndm=3, ndf=6)
    project.nodes += [
        Node(id=1, coords=(0.0, 0.0, 0.0)),
        Node(id=2, coords=(4.0, 0.0, 0.0)),
        Node(id=3, coords=(4.0, 3.0, 0.0)),
        Node(id=4, coords=(0.0, 3.0, 0.0)),
    ]
    project.sections.append(
        ElasticMembranePlateSection(id=1, name="Slab 200", E=25e9, nu=0.2, h=0.2, unit_weight=24e3)
    )
    project.elements.append(ShellMITC4Element(id=1, nodes=(1, 2, 3, 4), section_id=1))
    (row,) = material_quantities(project).rows
    assert (row.kind, row.element) == (CONCRETE, "Shell")
    assert row.area == pytest.approx(12.0)
    assert row.volume == pytest.approx(2.4)
    assert row.mass == pytest.approx(24e3 * 2.4 / G)


def test_a_rigid_member_is_not_a_quantity_and_the_note_says_so() -> None:
    project = Project(ndm=3, ndf=6)
    project.sections.append(
        ElasticSection(id=1, name="Rigid", E=200e9, A=1.0, Iz=1.0, Iy=1.0, G=80e9, J=1.0)
    )
    _frame(project, 1)
    result = material_quantities(project)
    assert result.rows == []
    assert any("rigid frame (1)" in note for note in result.notes)


def test_a_section_without_a_material_is_known_by_its_modulus() -> None:
    project = Project(ndm=3, ndf=6)
    project.sections += [
        ElasticSection(id=1, name="T-1", E=21.5e9, A=0.18, Iz=1e-3, Iy=1e-3, G=9e9, J=1e-3),
        ElasticSection(id=2, name="HSS", E=200e9, A=0.002, Iz=1e-5, Iy=1e-5, G=80e9, J=1e-6),
    ]
    _frame(project, 1)
    _frame(project, 2, first=3)
    kinds = {r.section: r.kind for r in material_quantities(project).rows}
    assert kinds == {"T-1": CONCRETE, "HSS": STEEL}


def test_by_material_adds_up_the_sections_of_a_material() -> None:
    project = Project(ndm=3, ndf=6)
    project.materials.append(ElasticIsotropic(id=1, name="A36", E=200e9, nu=0.3, Fy=250e6))
    for sid, area in ((1, 0.01), (2, 0.02)):
        project.sections.append(
            ElasticSection(
                id=sid,
                name=f"S{sid}",
                E=200e9,
                A=area,
                Iz=1e-5,
                Iy=1e-5,
                G=80e9,
                J=1e-6,
                material_id=1,
            )
        )
    _frame(project, 1, length=2.0)
    _frame(project, 2, length=2.0, first=3)
    (total,) = material_quantities(project).by_material()
    assert total.count == 2
    assert total.length == pytest.approx(4.0)
    assert total.volume == pytest.approx(0.06)


def test_a_floor_panel_loaded_by_several_patterns_counts_once() -> None:
    project = Project(ndm=3, ndf=6)
    project.nodes += [
        Node(id=1, coords=(0.0, 0.0, 3.0)),
        Node(id=2, coords=(5.0, 0.0, 3.0)),
        Node(id=3, coords=(5.0, 4.0, 3.0)),
        Node(id=4, coords=(0.0, 4.0, 3.0)),
    ]
    panel = FloorLoad(nodes=(1, 2, 3, 4), value=2.0)
    project.load_patterns += [
        PlainLoadPattern(id=1, name="DEAD", time_series_id=1, floor_loads=[panel]),
        PlainLoadPattern(
            id=2,
            name="LIVE",
            time_series_id=1,
            floor_loads=[FloorLoad(nodes=(2, 3, 4, 1), value=3.0)],
        ),
    ]
    (floor,) = material_quantities(project).floors
    assert (floor.elevation, floor.panels) == (3.0, 1)
    assert floor.area == pytest.approx(20.0)
    tabs = dict(quantity_tables(project))
    assert tabs["Floor areas"].rows[-1][0] == "Total"


def test_a_reinforcement_design_adds_its_rows_through_the_hook() -> None:
    def stirrups(project: Project) -> list[QuantityRow]:
        return [
            QuantityRow(REINFORCEMENT, "Grade 60", "C-1", "Stirrups", 10, 25.0, 0.0, 1e-3, 7.85)
        ]

    register_reinforcement_source(stirrups)
    try:
        rows = material_quantities(Project(ndm=3, ndf=6)).rows
    finally:
        unregister_reinforcement_source(stirrups)
    assert [r.element for r in rows] == ["Stirrups"]
    assert math.isclose(rows[0].mass or 0.0, 7.85)
