"""TMS 402-16 strength design of reinforced masonry shear walls (#448).

The worked examples are of the 2008 MSJC Code, whose equations TMS 402-16
keeps: Taly, *Design of Reinforced Masonry Structures* (2nd ed., 2011),
Examples 7.16 to 7.18, and Klingner, *Masonry Structural Design* (2010),
section 6.4.3. Units kip and inch (Taly) or lb and inch (Klingner).
"""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.masonry import MasonryWall
from opensees_studio.core.masonry.simplified import SimplifiedCheckSettings
from opensees_studio.core.masonry.tms402 import (
    PHI_SHEAR,
    Bar,
    Section,
    axial_strength,
    bar_layout,
    critical_axial_capacity,
    nominal_moment,
    required_shear_ratio,
    section_forces,
    shear_strength,
    spacing_limit,
    special_ratios_ok,
    strain_multiple,
)
from opensees_studio.core.masonry.tms402_check import Tms402Error, tms402_check
from opensees_studio.core.masonry.tms402_model import Tms402Settings, WallReinforcement


def _taly_wall() -> Section:
    """Example 7.17: 224 in. long, 7.625 in. thick, ten No. 6 at 24 in., 4 in. from the ends."""
    bars = tuple(Bar(4.0 + 24.0 * i, 0.44) for i in range(10))
    return Section(224.0, 7.625, bars, 2.0, 60.0, 29_000.0, 0.0025)


def test_taly_7_17_flexural_capacity_without_axial_load() -> None:
    # The book stops its trials at c = 20 in. with 2.54 kips out of balance
    # and gets Mn = 27 569 k-in. = 2297 k-ft; the exact neutral axis is 20.26 in.
    found = nominal_moment(_taly_wall(), 0.0)
    assert found is not None
    assert found.c == pytest.approx(20.0, rel=0.02)
    assert found.mn / 12.0 == pytest.approx(2297.0, rel=0.01)
    # Extreme bar strain 0.025 in the book (c = 20); > 4 εy.
    assert found.steel_strain > 4 * 60.0 / 29_000.0


def test_taly_7_18_flexural_capacity_with_465_kips() -> None:
    # c = 60 in. (1.23 kips out of balance), φMn = 56 547 k-in. = 4712 k-ft.
    found = nominal_moment(_taly_wall(), 465.0)
    assert found is not None
    assert found.c == pytest.approx(60.0, rel=0.01)
    assert 0.9 * found.mn / 12.0 == pytest.approx(4712.0, rel=0.005)


def test_klingner_6_4_3_shear_strength() -> None:
    # Vnm = [4 - 1.75 (1.0)] 7.5 (285) sqrt(2500) + 0.25 (0.9 x 360 000) = 321.4 kips.
    shear = shear_strength(
        an=7.5 * 285.0,
        fm=2500.0,
        mu=36.0e6,
        vu=120_000.0,
        dv=285.0,
        pu=0.9 * 360_000.0,
        av=0.31,
        s=24.0,
        fy=60_000.0,
        psi=1.0,
    )
    assert shear.ratio_m_vd == 1.0  # 1.05 taken as 1.0
    assert shear.vnm == pytest.approx(321_400.0, rel=1e-3)
    # #5 at 24 in.: Vns = 0.5 (0.31 / 24) 60 000 (285) = 110.4 kips; Vn = 431.8 kips.
    assert shear.vns == pytest.approx(110_400.0, rel=1e-3)
    assert shear.vnm + shear.vns == pytest.approx(431_800.0, rel=1e-3)
    # The book stops there; 9.3.4.1.2.1 caps Vn at 4 An sqrt(f'm) = 427.5 kips
    # once Mu / Vu dv reaches 1.
    assert shear.vn == pytest.approx(4 * 7.5 * 285.0 * 50.0)


def test_taly_7_16_shear_above_the_hinge() -> None:
    # Vn = (4 - 1.75) (7.63 x 96) sqrt(2000) + 0.25 (18 600) = 78 354 lb.
    shear = shear_strength(
        an=7.63 * 96.0,
        fm=2000.0,
        mu=234.0,
        vu=16.69,
        dv=8.0,
        pu=18_600.0,
        av=0.0,
        s=0.0,
        fy=60_000.0,
        psi=1.0,
    )
    assert shear.vnm == pytest.approx(78_354.0, rel=1e-4)


def test_shear_limit_between_six_and_four_root_fm() -> None:
    common = dict(an=100.0, fm=2500.0, vu=1.0, dv=10.0, pu=1e9, av=0.0, s=0.0, fy=1.0, psi=1.0)
    assert shear_strength(mu=2.0, **common).vn == pytest.approx(6 * 100 * 50)
    assert shear_strength(mu=10.0, **common).vn == pytest.approx(4 * 100 * 50)
    assert shear_strength(mu=6.25, **common).vn == pytest.approx(5 * 100 * 50)
    assert shear_strength(mu=10.0, gamma_g=0.75, **common).vn == pytest.approx(3 * 100 * 50)


def _rho_max_closed_form(fm: float, fy: float, eps_y: float, eps_mu: float, alpha: float) -> float:
    # Klingner Fig. 6.29 with uniformly distributed bars, no axial load.
    k = eps_mu / (alpha * eps_y + eps_mu)
    return 0.64 * fm * k / (fy * (alpha * eps_y - eps_mu) / (alpha * eps_y + eps_mu))


def test_klingner_rho_max_closed_form_and_the_discrete_check() -> None:
    eps_y = 0.00207
    # The book's value, with its Nu / (b d φ) term: ρmax = 0.01064.
    k = 0.0035 / (4 * eps_y + 0.0035)
    num = 0.64 * 2500.0 * k - 416_250.0 / (7.5 * 285.0 * 0.9)
    rho = num / (60_000.0 * (4 * eps_y - 0.0035) / (4 * eps_y + 0.0035))
    assert rho == pytest.approx(0.01064, rel=2e-3)
    # The discrete check holds no axial load exactly at the closed-form ratio
    # when the bars are many and evenly spread over the depth.
    fm, fy, es = 2500.0, 60_000.0, 60_000.0 / eps_y
    rho0 = _rho_max_closed_form(fm, fy, eps_y, 0.0035, 4.0)
    depth, n = 285.0, 2001
    area = rho0 * 7.5 * depth / n
    bars = tuple(Bar(depth * i / (n - 1), area) for i in range(n))
    section = Section(depth, 7.5, bars, fm, fy, es, 0.0035)
    assert abs(critical_axial_capacity(section, 4.0)) < 2e-3 * fm * 7.5 * depth


def test_axial_strength_and_slenderness() -> None:
    section = _taly_wall()
    r = 7.625 / math.sqrt(12.0)
    pn, slender = axial_strength(section, 99.0 * r)
    assert slender == pytest.approx(99.0)
    an = 224.0 * 7.625
    base = 0.8 * (0.8 * 2.0 * (an - 4.4) + 60.0 * 4.4)
    assert pn == pytest.approx(base * (1 - (99.0 / 140.0) ** 2))
    pn2, _ = axial_strength(section, 120.0 * r)
    assert pn2 == pytest.approx(base * (70.0 / 120.0) ** 2)


def test_strain_multiples_and_spacing_and_ratios() -> None:
    # TMS 402-16 9.3.3.2.1 to 9.3.3.2.4.
    assert strain_multiple("special", 1.2) == 4.0
    assert strain_multiple("intermediate", 1.0) == 3.0
    assert strain_multiple("ordinary", 1.0) == 1.5
    for wall_class in ("ordinary", "intermediate", "special"):
        assert strain_multiple(wall_class, 0.5) == 1.5
    # Taly 7.16: 8 ft x 18 ft special wall: min(32, 72, 48) = 32 in. both ways.
    assert spacing_limit("special", 96.0, 216.0, 1.0) == pytest.approx((32.0, 32.0))
    # 7.3.2.5: 48 in. vertical only; bond beams keep the 120 in. of 7.3.2.3.1.
    assert spacing_limit("intermediate", 96.0, 216.0, 1.0) == (48.0, 120.0)
    assert spacing_limit("ordinary", 96.0, 216.0, 1.0) == (120.0, 120.0)
    assert special_ratios_ok(0.0013, 0.0007)
    assert not special_ratios_ok(0.0010, 0.0007)
    assert not special_ratios_ok(0.0020, 0.0006)
    # 7.3.2.6 (c): vertical at least a third of the shear reinforcement required.
    assert special_ratios_ok(0.0013, 0.0030, 0.0039)
    assert not special_ratios_ok(0.0012, 0.0030, 0.0039)


def test_required_shear_ratio_meets_phi_vn() -> None:
    an, fm, fy, dv, t = 96.0 * 7.625, 2000.0, 60_000.0, 96.0, 7.625
    shear = shear_strength(
        an=an, fm=fm, mu=1.0e6, vu=1.0e4, dv=dv, pu=0.0, av=0.0, s=1.0, fy=fy, psi=1.0
    )
    vu = 1.5 * PHI_SHEAR * shear.vnm
    rho = required_shear_ratio(
        vu=vu, phi=PHI_SHEAR, vnm=shear.vnm, gamma_g=1.0, fy=fy, dv=dv, thickness=t
    )
    vns = 0.5 * rho * t * fy * dv
    assert PHI_SHEAR * (shear.vnm + vns) == pytest.approx(vu)
    assert (
        required_shear_ratio(
            vu=0.5 * shear.vnm, phi=PHI_SHEAR, vnm=shear.vnm, gamma_g=1.0, fy=fy, dv=dv, thickness=t
        )
        == 0.0
    )


def test_bar_layout_spreads_bars_between_the_covers() -> None:
    bars = bar_layout(224.0, 4.0, 24.0, 0.44, end_area=0.88)
    assert len(bars) == 10
    assert bars[0].x == 4.0 and bars[-1].x == pytest.approx(220.0)
    assert bars[0].area == 0.88 and bars[1].area == 0.44
    assert len(bar_layout(224.0, 4.0, 25.0, 0.44)) == 10


def test_section_forces_balance_at_pure_tension_and_compression() -> None:
    section = _taly_wall()
    p, _ = section_forces(section, 1e-9)
    assert p == pytest.approx(-4.4 * 60.0, rel=1e-6)
    p, m = section_forces(section, 1e6)
    assert p == pytest.approx(0.8 * 2.0 * 224 * 7.625 + 4.4 * 60.0, rel=1e-6)
    assert abs(m) < 1e-6 * p * 224


def _walls(kind: str = "reinforced") -> list[MasonryWall]:
    walls = []
    i = 1
    for base in (0.0, 3.0):
        for (x0, y0), (x1, y1) in (
            ((0.0, 0.0), (6.0, 0.0)),
            ((0.0, 5.0), (6.0, 5.0)),
            ((0.0, 0.0), (0.0, 5.0)),
            ((6.0, 0.0), (6.0, 5.0)),
        ):
            walls.append(
                MasonryWall(
                    id=i,
                    start=(x0, y0),
                    end=(x1, y1),
                    base=base,
                    height=3.0,
                    thickness=0.19,
                    kind=kind,  # type: ignore[arg-type]
                )
            )
            i += 1
    return walls


def test_project_check_of_a_two_storey_building() -> None:
    settings = SimplifiedCheckSettings(
        coefficient=0.3,
        tms402=Tms402Settings(walls=[WallReinforcement(wall_id=1, vertical_spacing_mm=400.0)]),
    )
    result = tms402_check(_walls(), settings)
    assert len(result.walls) == 8  # 4 walls a storey, each in its own direction
    first = [w for w in result.walls if w.storey == 1]
    upper = [w for w in result.walls if w.storey == 2]
    # The first storey carries the overturning of both floors, the second only its own.
    shear = result.simplified.storeys[0].shear
    assert sum(w.vu for w in first if w.direction == 0) == pytest.approx(shear)
    assert max(w.mu for w in first) > max(w.mu for w in upper)
    s1 = result.simplified.storeys
    total = sum(s.force * (s.floor - s1[0].base) for s in s1)
    x_walls = [w for w in first if w.direction == 0]
    assert sum(w.mu for w in x_walls) == pytest.approx(total)
    # Dead and live: 1.2 D + 0.5 L exceeds 0.9 D.
    assert all(w.pu_max > w.pu_min > 0 for w in result.walls)
    # The wall with its own bars has more of them.
    w1 = next(w for w in first if w.wall_id == 1)
    w2 = next(w for w in first if w.wall_id == 2)
    assert w1.bars > w2.bars
    assert w1.phi_mn > w2.phi_mn
    # Special walls: the design shear is at least Vu.
    assert all(w.vu_design >= w.vu for w in result.walls)
    for w in result.walls:
        assert w.ratio_flexure == pytest.approx(w.mu / w.phi_mn)


def test_units_do_not_change_the_ratios() -> None:
    from opensees_studio.core.units import UnitSystem

    settings = SimplifiedCheckSettings(coefficient=0.3, tms402=Tms402Settings())
    si = tms402_check(_walls(), settings, UnitSystem.SI_M_N)
    walls_mm = [
        w.model_copy(
            update={
                "start": (w.start[0] * 1000, w.start[1] * 1000),
                "end": (w.end[0] * 1000, w.end[1] * 1000),
                "base": w.base * 1000,
                "height": w.height * 1000,
                "thickness": w.thickness * 1000,
            }
        )
        for w in _walls()
    ]
    mm = tms402_check(walls_mm, settings, UnitSystem.SI_MM_N)
    for a, b in zip(si.walls, mm.walls, strict=True):
        assert a.ratio == pytest.approx(b.ratio, rel=1e-9)
        assert a.mu * 1000 == pytest.approx(b.mu, rel=1e-9)


def test_no_reinforced_wall_is_an_error() -> None:
    with pytest.raises(Tms402Error):
        tms402_check(_walls("confined"), SimplifiedCheckSettings(coefficient=0.3))


def test_settings_keep_old_files_identical() -> None:
    assert (
        SimplifiedCheckSettings().model_dump() == SimplifiedCheckSettings(tms402=None).model_dump()
    )
    assert "tms402" not in SimplifiedCheckSettings().model_dump()
    dumped = SimplifiedCheckSettings(tms402=Tms402Settings()).model_dump()
    assert dumped["tms402"] == {}
    spec = Tms402Settings(walls=[WallReinforcement(wall_id=3, vertical_spacing_mm=600.0)])
    assert spec.reinforcement(3).vertical_spacing_mm == 600.0
    assert spec.reinforcement(4) == spec.default


def test_report_in_english_and_spanish() -> None:
    from opensees_studio.core.masonry.tms402_report import build_tms402_report

    settings = SimplifiedCheckSettings(coefficient=0.3, tms402=Tms402Settings())
    result = tms402_check(_walls(), settings)
    en = build_tms402_report(result, language="en", project_name="Box").markdown()
    es = build_tms402_report(result, language="es").markdown()
    assert en.startswith("# Reinforced masonry shear walls")
    assert "| Wall 1 | 1 | X |" in en
    assert es.startswith("# Muros de cortante de mampostería reforzada")
    assert "Revisiones" in es and "Barras verticales" in es
    assert "<table>" in build_tms402_report(result, language="es").html()
