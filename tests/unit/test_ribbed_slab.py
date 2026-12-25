"""Ribbed, waffle and joist-and-block slabs: stiffness, concrete and the limits of 8.8 / 9.8."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design.slab_model import RibbedSlab
from opensees_studio.core.ribbed_slab import (
    RibbedMaterial,
    build_ribbed_model,
    concrete_volume,
    is_joist_construction,
    joist_limits,
    rib_section,
    ribbed_of,
    ribbed_properties,
    solid_section,
    with_ribbed,
)
from opensees_studio.core.steel_deck import deck_layers, layered_stiffness
from opensees_studio.core.units import UnitSystem

CONCRETE = RibbedMaterial(Ec=25e9, nu=0.2, rho=2400.0)


def _slab(**changes: object) -> RibbedSlab:
    values = {
        "section_id": 1,
        "name": "R",
        "topping": 0.05,
        "rib_depth": 0.25,
        "rib_width": 0.10,
        "rib_width_top": 0.10,
        "spacing": 0.60,
        **changes,
    }
    return RibbedSlab(**values)  # type: ignore[arg-type]


def test_the_t_section_by_hand() -> None:
    # Flange 600 x 50, web 100 x 250 (mm): A = 55 000, ȳ = (30 000·275 + 25 000·125)/55 000.
    rib = rib_section(_slab())
    assert rib.area == pytest.approx(0.055)
    y = (30_000 * 275 + 25_000 * 125) / 55_000
    assert rib.centroid * 1e3 == pytest.approx(y)
    inertia = (
        600 * 50**3 / 12 + 30_000 * (275 - y) ** 2 + 100 * 250**3 / 12 + 25_000 * (y - 125) ** 2
    )
    assert rib.inertia * 1e12 == pytest.approx(inertia)
    props = ribbed_properties(_slab(), CONCRETE)
    assert props.EI_strong == pytest.approx(25e9 * rib.inertia / 0.6)
    assert props.EI_weak == pytest.approx(25e9 * 0.05**3 / 12)


def test_a_rib_as_wide_as_its_spacing_is_a_solid_slab() -> None:
    props = ribbed_properties(_slab(rib_width=0.5999999, rib_width_top=0.5999999), CONCRETE)
    assert props.EI_strong == pytest.approx(25e9 * 0.3**3 / 12, rel=1e-5)
    assert props.concrete_area == pytest.approx(0.3, rel=1e-5)


def test_a_waffle_counts_the_crossings_once() -> None:
    waffle = _slab(kind="waffle")
    assert concrete_volume(waffle) == pytest.approx(0.05 + 0.25 * (1.0 - (0.5 / 0.6) ** 2))
    props = ribbed_properties(waffle, CONCRETE)
    assert props.EI_weak == pytest.approx(props.EI_strong)
    assert props.GI_twist < math.sqrt(props.EI_strong * props.EI_weak) / 2.4  # less than Huber's
    # Tapered ribs: the pyramid frustum of the void.
    tapered = _slab(kind="waffle", rib_width_top=0.14)
    a, b = 0.5**2, 0.46**2
    void = 0.25 / 3.0 * (a + b + math.sqrt(a * b))
    assert concrete_volume(tapered) == pytest.approx(0.30 - void / 0.36)


def test_the_blocks_weigh_and_do_not_stiffen() -> None:
    blocks = RibbedMaterial(Ec=25e9, nu=0.2, rho=2400.0, rho_filler=800.0)
    slab = _slab(kind="joist_block")
    with_blocks, bare = ribbed_properties(slab, blocks), ribbed_properties(slab, CONCRETE)
    assert with_blocks.EI_strong == bare.EI_strong
    void = 0.25 * 0.5 / 0.6
    assert with_blocks.mass_per_area - bare.mass_per_area == pytest.approx(800.0 * void)


@pytest.mark.parametrize("kind", ["one_way", "waffle"])
@pytest.mark.parametrize("along", ["x", "y"])
def test_the_layers_have_the_stiffness(kind: str, along: str) -> None:
    slab = _slab(kind=kind, spacing_2=0.8, rib_width_2=0.12, ribs_along=along)
    props = ribbed_properties(slab, CONCRETE)
    layers = deck_layers(props, slab.ribs_along)
    assert all(min(x.Ex, x.Ey, x.Gxy) > 0.0 for x in layers)
    out = layered_stiffness(layers)
    strong, weak = ("x", "y") if along == "x" else ("y", "x")
    assert out[f"EI{strong}"] == pytest.approx(props.EI_strong)
    assert out[f"EI{weak}"] == pytest.approx(props.EI_weak)
    assert out["GI"] == pytest.approx(props.GI_twist)
    assert out["mass"] == pytest.approx(props.mass_per_area)


def test_the_model_and_the_solid_head() -> None:
    model = build_ribbed_model(_slab(), CONCRETE, first_material_id=5, units=UnitSystem.SI_M_N)
    assert [m.id for m in model.materials] == [5, 6, 7, 8] and model.section.id == 1
    weight = model.section.unit_weight * model.section.h
    assert weight == pytest.approx(2400 * 9.80665 * (0.05 + 0.25 / 6))
    solid = solid_section(_slab(), CONCRETE, section_id=2, units=UnitSystem.SI_M_N)
    assert solid.h == pytest.approx(0.30) and solid.unit_weight == pytest.approx(2400 * 9.80665)


def test_the_limits_of_joist_construction() -> None:
    assert is_joist_construction(_slab(), UnitSystem.SI_M_N)
    # In millimetres the answer is the same.
    mm = _slab(topping=50, rib_depth=250, rib_width=100, rib_width_top=100, spacing=600)
    assert is_joist_construction(mm, UnitSystem.SI_MM_N)

    def fails(slab: RibbedSlab) -> set[str]:
        return {x.clause for x in joist_limits(slab, UnitSystem.SI_M_N) if not x.ok}

    assert fails(_slab(rib_width=0.09)) == {"9.8.1.2"}
    assert fails(_slab(rib_depth=0.36)) == {"9.8.1.3"}
    # 0.80 clear: too far apart, and the topping is under 800 / 12.
    assert fails(_slab(spacing=0.90)) == {"9.8.1.4", "9.8.3.1"}
    assert fails(_slab(kind="waffle", topping=0.045)) == {"8.8.3.1"}
    # Structural fillers lower the least topping from 50 to 40 mm.
    blocks = _slab(kind="joist_block", topping=0.045)
    assert fails(blocks) == {"9.8.3.1"}
    assert fails(blocks.model_copy(update={"structural_filler": True})) == set()


def test_bad_geometry_is_refused() -> None:
    for changes in (
        {"rib_width_top": 0.05},
        {"spacing": 0.1},
        {"kind": "waffle", "spacing_2": 0.1},
    ):
        with pytest.raises(ValueError, match=r"rib|Rib"):
            ribbed_properties(_slab(**changes), CONCRETE)


def test_the_project_remembers_the_ribs() -> None:
    from opensees_studio.core import Project
    from opensees_studio.core.design.settings import DesignSettings

    project = Project(ndm=3, ndf=6)
    assert "ribbed_slabs" not in DesignSettings().model_dump()
    assert ribbed_of(project, 1) is None
    slabs = with_ribbed(with_ribbed([], _slab()), _slab(topping=0.06))
    project.design = DesignSettings(ribbed_slabs=slabs)
    found = ribbed_of(Project.model_validate(project.model_dump()), 1)
    assert found is not None and found.topping == 0.06 and len(slabs) == 1
