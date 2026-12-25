"""ACI 350-20 reinforcement of walls and slabs: the clauses by hand, and the service."""

from __future__ import annotations

import math

import numpy as np
import pytest

from opensees_studio.core import (
    CombinationTerm,
    ElasticMembranePlateSection,
    LoadCombination,
    Node,
    Project,
    ProjectMeta,
    ShellMITC4Element,
    StaticCase,
    UnitSystem,
)
from opensees_studio.core.design.aci350 import (
    FOOT,
    INCH,
    KSI,
    Aci350Error,
    SectionData,
    durability_factor,
    durability_steel,
    face_steel,
    flexural_steel,
    fs_max_flexure,
    fs_max_tension,
    shrinkage_temperature_ratio,
    strength_steel,
)
from opensees_studio.services.concrete_tank_design import (
    TankDesignSettings,
    default_fc,
    tank_reinforcement,
)
from opensees_studio.services.results import StaticResults

FY = 60.0 * KSI


def _ksi(value: float) -> float:
    return value / KSI


def test_fs_max_follows_10_6_4_1_with_beta_by_thickness() -> None:
    # s = 6 in, db = 0.5 in: sqrt(36 + 4 (2.25)²) = 7.5 in.
    thin = fs_max_flexure(6 * INCH, 0.5 * INCH, 12 * INCH, fy=FY)
    assert _ksi(thin) == pytest.approx(320.0 / (1.35 * 7.5))
    thick = fs_max_flexure(6 * INCH, 0.5 * INCH, 16 * INCH, fy=FY)
    assert _ksi(thick) == pytest.approx(320.0 / (1.2 * 7.5))


def test_fs_max_floors_and_caps() -> None:
    wide = (12 * INCH, 0.625 * INCH, 12 * INCH)  # 320 / (1.35 x 12.86) = 18.4 ksi
    assert _ksi(fs_max_flexure(*wide, fy=FY, two_way=False)) == pytest.approx(20.0)
    assert _ksi(fs_max_flexure(*wide, fy=FY, two_way=True)) == pytest.approx(24.0)
    severe = fs_max_flexure(*wide, fy=FY, two_way=False, exposure="severe")
    assert _ksi(severe) == pytest.approx(17.0)
    severe_two = fs_max_flexure(*wide, fy=FY, two_way=True, exposure="severe")
    assert _ksi(severe_two) == pytest.approx(20.0)
    close = (4 * INCH, 0.5 * INCH, 16 * INCH)  # 44.3 ksi before the caps
    assert _ksi(fs_max_flexure(*close, fy=FY)) == pytest.approx(36.0)
    assert _ksi(fs_max_flexure(*close, fy=40.0 * KSI)) == pytest.approx(24.0)
    with pytest.raises(Aci350Error):
        fs_max_flexure(0.0, 0.5 * INCH, 0.3, fy=FY)


def test_direct_tension_and_durability_factor() -> None:
    assert _ksi(fs_max_tension()) == pytest.approx(20.0)
    assert _ksi(fs_max_tension("severe")) == pytest.approx(17.0)
    sd = durability_factor(FY, 20.0 * KSI, gamma=1.4)
    assert sd == pytest.approx(0.9 * 60.0 / (1.4 * 20.0))
    assert durability_factor(FY, 36.0 * KSI, gamma=2.0) == 1.0


@pytest.mark.parametrize(
    ("feet", "restraint", "ratio"),
    [
        (10.0, "reduced", 0.0025),
        (40.0, "reduced", 0.0025),
        (20.0, "normal", 0.0025),
        (25.0, "normal", 0.00375),
        (30.0, "normal", 0.0050),
        (20.0, "maximum", 0.0050),
        (25.0, "maximum", 0.0075),
        (45.0, "maximum", 0.0100),
    ],
)
def test_shrinkage_and_temperature_table_12_13_2_1(
    feet: float, restraint: str, ratio: float
) -> None:
    assert shrinkage_temperature_ratio(feet * FOOT, restraint) == pytest.approx(ratio)  # type: ignore[arg-type]


def test_flexural_steel_gives_back_its_moment() -> None:
    fc, fy, d = 28e6, 420e6, 0.25
    moment = 120e3
    area = flexural_steel(moment, d, fc, fy)
    a = area * fy / (0.85 * fc)
    assert area * fy * (d - a / 2.0) == pytest.approx(moment)
    assert flexural_steel(0.0, d, fc, fy) == 0.0
    with pytest.raises(Aci350Error):
        flexural_steel(5e6, d, fc, fy)


def test_strength_durability_and_minimum() -> None:
    section = SectionData(thickness=0.30, fc=28e6, fy=420e6, bar_diameter=0.016, spacing=0.20)
    d = 0.30 - 2 * INCH - 0.008
    assert section.depth == pytest.approx(d)
    assert section.provided == pytest.approx(math.pi * 0.016**2 / 4 / 0.2)
    m, n = 40e3, 100e3
    assert strength_steel(section, m, 0.0) == pytest.approx(flexural_steel(m / 0.9, d, 28e6, 420e6))
    assert strength_steel(section, 0.0, n) == pytest.approx(n / (0.9 * 420e6))
    fs = fs_max_flexure(0.2, 0.016, 0.3, fy=420e6, two_way=True)
    assert durability_steel(section, m, 0.0) == pytest.approx(
        flexural_steel(m * 420e6 / fs, d, 28e6, 420e6)
    )
    assert durability_steel(section, 0.0, n) == pytest.approx(n / fs_max_tension())
    big = face_steel(
        section,
        factored_moment=1.4 * m,
        factored_tension=0.0,
        service_moment=m,
        service_tension=0.0,
        minimum=1e-4,
    )
    # fy / fs,max (420 / 179) exceeds 1.4 / 0.9: durability governs.
    assert big.governs == "durability"
    small = face_steel(
        section,
        factored_moment=0.0,
        factored_tension=0.0,
        service_moment=0.0,
        service_tension=0.0,
        minimum=1e-4,
    )
    assert (small.governs, small.required) == ("minimum", 1e-4)


def _slab_project() -> Project:
    """One 1 m x 1 m slab shell (normal +Z, local 1 along X), one case, two combinations."""
    return Project(
        meta=ProjectMeta(name="slab", units=UnitSystem.SI_M_N),
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0)),
            Node(id=2, coords=(1.0, 0.0, 0.0)),
            Node(id=3, coords=(1.0, 1.0, 0.0)),
            Node(id=4, coords=(0.0, 1.0, 0.0)),
        ],
        sections=[
            ElasticMembranePlateSection(
                id=1, name="Slab 300 mm", E=4700.0 * math.sqrt(28.0) * 1e6, nu=0.2, h=0.3
            )
        ],
        elements=[ShellMITC4Element(id=10, nodes=(1, 2, 3, 4), section_id=1)],
        analyses=[StaticCase(id=1, name="DEAD", pattern_ids=[1])],
        combinations=[
            LoadCombination(id=1, name="D (service)", terms=[CombinationTerm(ref_id=1)]),
            LoadCombination(id=2, name="1.4D", terms=[CombinationTerm(ref_id=1, factor=1.4)]),
        ],
    )


def test_the_service_designs_each_face_from_the_combinations() -> None:
    project = _slab_project()
    m11 = 50e3  # tension on the +3 (top) face, along local 1 = X
    results = StaticResults(
        case_id=1,
        case_name="DEAD",
        n_steps=1,
        element_stresses={10: np.array([[0.0, 0.0, 0.0, m11, 0.0, 0.0, 0.0, 0.0]])},
    )
    settings = TankDesignSettings(joint_spacing=5.0, two_way=True)
    report = tank_reinforcement(project, {1: results}, settings)
    faces = {(f.face, f.direction): f for f in report.faces}
    assert set(faces) == {
        ("top", "along X"),
        ("top", "along Y"),
        ("bottom", "along X"),
        ("bottom", "along Y"),
    }
    section = SectionData(thickness=0.3, fc=28e6, fy=420e6, two_way=True)
    durability = durability_steel(section, m11, 0.0)
    strength = strength_steel(section, 1.4 * m11, 0.0)
    top = faces[("top", "along X")]
    assert top.required == pytest.approx(max(durability, strength))
    assert (top.governs, top.combination) == ("durability", "D (service)")
    bottom = faces[("bottom", "along X")]
    assert (bottom.governs, bottom.required) == ("minimum", pytest.approx(0.0025 * 0.3 / 2))
    first = report.rows[0]
    assert (first.section, first.face, first.direction) == (
        "Slab 300 mm",
        "bottom",
        "along X",
    )
    assert default_fc(project) == pytest.approx(28e6)


def test_the_service_says_what_is_missing() -> None:
    project = _slab_project()
    assert "run the analysis cases first" in " ".join(tank_reinforcement(project, {}).notes)
    project.sections = []
    project.elements = []
    assert "create the tank" in " ".join(tank_reinforcement(project, {}).notes)
