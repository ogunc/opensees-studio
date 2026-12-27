"""A ribbed slab bends as its T section says, on the mesh of Define → Slab with Openings."""

from __future__ import annotations

import pytest

pytest.importorskip("openseespy")

from opensees_studio.core import LinearTimeSeries, PlainLoadPattern, Project, StaticCase
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.core.design.slab_model import RibbedSlab
from opensees_studio.core.loads import SurfaceLoad
from opensees_studio.core.ribbed_slab import RibbedMaterial, build_ribbed_model, concrete_volume
from opensees_studio.core.self_weight import total_self_weight
from opensees_studio.core.slab_outline import SlabOutline, plan_slab, rectangle
from opensees_studio.core.units import UnitSystem
from opensees_studio.services.material_quantities import material_quantities
from opensees_studio.services.opensees_runner import OpenSeesRunner

Q, LENGTH, WIDTH = 5e3, 6.0, 3.0
CONCRETE = RibbedMaterial(Ec=25e9, nu=0.2, rho=2400.0, rho_filler=800.0)


def _cantilever(kind: str, along: str, angle: float) -> tuple[Project, object, RibbedSlab]:
    """Clamped at x = 0, spanning along X; the ribs along ``along`` of the shells."""
    slab = RibbedSlab(
        section_id=1,
        name="R",
        kind=kind,  # type: ignore[arg-type]
        topping=0.05,
        rib_depth=0.25,
        rib_width=0.12,
        rib_width_top=0.12,
        spacing=0.6,
        ribs_along=along,  # type: ignore[arg-type]
    )
    project = Project(ndm=3, ndf=6)
    project.meta.units = UnitSystem.SI_M_N
    model = build_ribbed_model(slab, CONCRETE, first_material_id=1, units=UnitSystem.SI_M_N)
    project.materials += model.materials
    project.sections.append(model.section)
    project.design = DesignSettings(ribbed_slabs=[slab])
    outline = tuple(rectangle((LENGTH / 2, WIDTH / 2), LENGTH, WIDTH))
    plan = plan_slab(project, SlabOutline(0.0, outline, 1, 0.25, axis_angle=angle))
    project.nodes += [
        n.model_copy(update={"restraint": (True,) * 6}) if n.coords[0] < 1e-9 else n
        for n in plan.mesh.new_nodes
    ]
    project.elements += plan.mesh.new_elements
    project.time_series.append(LinearTimeSeries(id=1))
    project.load_patterns.append(
        PlainLoadPattern(
            id=1,
            time_series_id=1,
            surface_loads=[SurfaceLoad(element_id=i, value=-Q) for i in plan.element_ids],
        )
    )
    project.analyses.append(StaticCase(id=1, name="q", pattern_ids=[1]))
    return project, model.properties, slab


@pytest.mark.parametrize(
    ("kind", "along", "angle", "stiffness"),
    [
        ("joist_block", "x", 0.0, "EI_strong"),
        ("joist_block", "x", 90.0, "EI_weak"),  # the ribs along Y: only the topping spans
        ("joist_block", "y", 90.0, "EI_strong"),
        ("waffle", "x", 0.0, "EI_strong"),
    ],
)
def test_a_cantilever_deflects_as_its_t_section(
    kind: str, along: str, angle: float, stiffness: str, tmp_path
) -> None:  # type: ignore[no-untyped-def]
    project, props, _slab = _cantilever(kind, along, angle)
    results = OpenSeesRunner(project).run(project.analyses[0], results_dir=tmp_path)
    tip = [n.id for n in project.nodes if n.coords[0] > LENGTH - 1e-9]
    mean = sum(float(results.node_disp[n][-1][2]) for n in tip) / len(tip)
    ei, ga = getattr(props, stiffness), props.GA_shear_strong * 5.0 / 6.0  # type: ignore[attr-defined]
    expected = Q * LENGTH**4 / (8.0 * ei)
    if stiffness == "EI_strong":
        expected += Q * LENGTH**2 / (2.0 * ga)
    assert -mean == pytest.approx(expected, rel=0.03)


def test_the_weight_and_the_concrete() -> None:
    project, props, slab = _cantilever("joist_block", "x", 0.0)
    area = LENGTH * WIDTH
    weight = props.mass_per_area * 9.80665 * area  # type: ignore[attr-defined]
    assert total_self_weight(project) == pytest.approx(weight)
    (row,) = material_quantities(project).rows
    assert row.kind == "Concrete"
    assert row.volume == pytest.approx(concrete_volume(slab) * area)
