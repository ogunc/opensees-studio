"""ACI 318-19 torsion and the outlines of T, L and circular sections.

The numbers are those of StructurePoint, *Design of Reinforced Concrete Beam with
Equilibrium Torsion (ACI 318-14)*: a 14 x 24 in. beam with 1.5 in. of clear cover,
f'c = 4 ksi, fy = 60 ksi, Vu = 57.14 kip and Tu = 28 kip·ft.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from opensees_studio.core import Project
from opensees_studio.core.design import aci318_torsion as torsion
from opensees_studio.core.design.aci318 import (
    RcSection,
    ShearReinforcement,
    check_station,
    interaction_curve,
)
from opensees_studio.core.design.rc_design import Bar, BeamDemand, beam_bars, design_beam, with_bars
from opensees_studio.core.design.rc_round import (
    design_round_column,
    round_bars,
    spiral_pitch_limit,
)
from opensees_studio.core.design.rc_shapes import CircGeometry, RectGeometry
from opensees_studio.core.design.settings import ConcreteDesign
from opensees_studio.core.sections.concrete import ConcreteSectionSpec, build_concrete_section
from opensees_studio.services.concrete_design import rc_section
from opensees_studio.services.rc_detail_sections import section_geometry

INCH, KIP = 25.4, 4448.2216  # mm, N
FTKIP, KSI = KIP * 12 * INCH, KIP / INCH**2
#: 14 x 24 in.; the cover of the geometry goes to the bars, inside the #4 stirrup.
BEAM = RectGeometry(h=24 * INCH, b=14 * INCH, yc=0.0, zc=0.0, cover=2.0 * INCH)
FC, FY = 4.0 * KSI, 60.0 * KSI


def _steel(tu: float) -> torsion.TorsionSteel:
    return torsion.torsion_steel(tu, BEAM, tie=0.5 * INCH, fc=FC, fy=FY, fyt=FY, mpa=1.0, mm=1.0)


def test_threshold_and_cracking_torsion_of_the_example() -> None:
    assert BEAM.torsion_outline() == pytest.approx((336 * INCH**2, 76 * INCH))
    phi_tcr = torsion.PHI * torsion.cracking_torsion(BEAM, FC, 1.0) / FTKIP
    assert phi_tcr == pytest.approx(23.49, rel=0.01)  # 0.33 √MPa is 3.97 √psi
    assert torsion.design_torsion(5.7 * FTKIP, BEAM, FC, 1.0) == 0.0
    assert torsion.design_torsion(28 * FTKIP, BEAM, FC, 1.0) == 28 * FTKIP
    reduced = torsion.design_torsion(28 * FTKIP, BEAM, FC, 1.0, compatibility=True)
    assert reduced / FTKIP == pytest.approx(phi_tcr)


def test_stirrups_bars_and_section_of_the_example() -> None:
    steel = _steel(28 * FTKIP)
    assert steel.aoh / INCH**2 == pytest.approx(215.25)
    assert steel.ph / INCH == pytest.approx(62.0)
    assert steel.at_s / INCH == pytest.approx(0.0204, rel=5e-3)
    assert steel.al / INCH**2 == pytest.approx(1.265, rel=5e-3)
    assert steel.al_min / INCH**2 == pytest.approx(0.506, rel=0.045)  # 5.06 √psi, not 5
    assert steel.spacing_limit / INCH == pytest.approx(7.75)
    vc, d, vu = 38.07 * KIP, 21.5 * INCH, 57.14 * KIP
    size = torsion.section_ratio(vu, vc, BEAM.b, d, steel, FC, 1.0)
    assert size == pytest.approx(325.6 / 474.3, rel=0.01)
    # (Av + 2 At) / s = 0.0704 in²/in needed: a #4 closed stirrup at 0.40 / 0.0704 = 5.68 in.
    leg = 0.2 * INCH**2 / (5.68 * INCH)
    assert torsion.stirrup_ratio(vu, vc, d, FY, 2, steel, leg) == pytest.approx(1.0, rel=5e-3)


def _rc(spec: ConcreteSectionSpec, transverse: str = "tied") -> tuple[RcSection, object]:
    """The section as the frame check reads it from what the wizard builds."""
    built = build_concrete_section(spec, material_id=1, section_id=1)
    assert built.fiber is not None
    project = Project(ndm=3, ndf=6, materials=built.materials, sections=[built.fiber])
    settings = ConcreteDesign.model_validate({"transverse": transverse})
    section = rc_section(project, built.fiber, settings)
    assert section is not None
    return section, section_geometry(built.fiber)


def test_the_outline_is_read_from_the_fibres() -> None:
    common = {"h": 0.6, "b": 0.3, "bf": 1.0, "hf": 0.12, "clear_cover": 0.04}
    _, rect = _rc(ConcreteSectionSpec(shape="rect", **common))
    _, tee = _rc(ConcreteSectionSpec(shape="tee", **common))
    _, ell = _rc(ConcreteSectionSpec(shape="ell", **common))
    _, circle = _rc(ConcreteSectionSpec(shape="circ", h=0.6, clear_cover=0.04))
    assert isinstance(rect, RectGeometry) and not rect.flanged
    assert (rect.h, rect.b, rect.cover) == pytest.approx((0.6, 0.3, 0.05))
    assert isinstance(tee, RectGeometry) and tee.flange_side == 1.0
    assert (tee.h, tee.b, tee.hf, tee.bf) == pytest.approx((0.6, 0.3, 0.12, 1.0))
    assert tee.gross_area == pytest.approx(0.3 * 0.6 + 0.7 * 0.12)
    assert isinstance(ell, RectGeometry)
    assert ell.overhangs == pytest.approx((0.0, 0.7))
    assert isinstance(circle, CircGeometry)
    assert (circle.diameter, circle.cover) == pytest.approx((0.6, 0.05))
    # 9.2.4.4: each overhang counts up to 4 hf = 0.48 or the 0.48 below the flange.
    acp, pcp = tee.torsion_outline()
    assert acp == pytest.approx(0.18 + 0.7 * 0.12)
    assert pcp == pytest.approx(1.8 + 2 * 0.7)


def test_the_shear_of_a_t_is_the_one_of_its_web() -> None:
    spec = ConcreteSectionSpec(shape="tee", h=0.6, b=0.3, bf=1.2, hf=0.12, n_side=0)
    section, tee = _rc(spec)
    curves = {"y": interaction_curve(section, "y"), "z": interaction_curve(section, "z")}
    stirrups = ShearReinforcement(av=2 * 78.54e-6, spacing=0.2, fyt=420e6)
    found = check_station(
        section, curves, pu=0.0, m3=100e3, m2=0.0, v2=150e3, v3=0.0, t=0.0,
        shear=stirrups, geometry=tee, mm=1e-3,
    )  # fmt: skip
    d = 0.6 - spec.cover_to_bars
    vc = 0.17 * math.sqrt(30.0) * 1e6 * 0.3 * d
    vs = 2 * 78.54e-6 * 420e6 * d / 0.2
    ratio = next(c.ratio for c in found.checks if c.name.startswith("Shear V2"))
    assert ratio == pytest.approx(150e3 / (0.75 * (vc + vs)), rel=0.01)


def test_a_circle_takes_the_resultant_of_moment_and_shear() -> None:
    section, circle = _rc(ConcreteSectionSpec(shape="circ", h=0.5, n_bars=12))
    curves = {"y": interaction_curve(section, "y"), "z": interaction_curve(section, "z")}
    stirrups = ShearReinforcement(av=2 * 78.54e-6, spacing=0.15, fyt=420e6)

    def ratios(m3: float, m2: float, v2: float, v3: float) -> dict[str, float]:
        out = check_station(
            section, curves, pu=600e3, m3=m3, m2=m2, v2=v2, v3=v3, t=0.0,
            shear=stirrups, geometry=circle, mm=1e-3,
        )  # fmt: skip
        return {c.name: c.ratio for c in out.checks}

    one, both = ratios(150e3, 0.0, 100e3, 0.0), ratios(120e3, 90e3, 80e3, 60e3)
    assert one == pytest.approx(both)
    assert "Flexure (resultant) with axial force" in one
    # 22.5.2.2: bw = D and d = 0.8 D. 22.5.5.1(a) with Nu / 6 Ag.
    vc = (0.17 * math.sqrt(30.0) + 600e3 / 1e6 / (6 * math.pi * 0.25**2)) * 1e6 * 0.5 * 0.4
    vs = 2 * 78.54e-6 * 420e6 * 0.4 / 0.15
    assert one["Shear (resultant)"] == pytest.approx(100e3 / (0.75 * (vc + vs)), rel=0.02)


def _bar(name: str, mm: float) -> Bar:
    return Bar(name, mm / 1000, math.pi * (mm / 1000) ** 2 / 4)


BARS = [_bar(f"φ{d}", d) for d in (16, 20, 25)]
TIES = [_bar("φ10", 10), _bar("φ12", 12)]


def test_a_beam_in_torsion_gets_side_bars_and_closed_stirrups_that_pass() -> None:
    section, rect = _rc(ConcreteSectionSpec(h=0.6, b=0.4))
    assert isinstance(rect, RectGeometry)
    plain = BeamDemand((150e3, 200e3, 150e3), (250e3, 50e3, 250e3), (180e3, 90e3, 180e3))
    twisted = BeamDemand(plain.m_pos, plain.m_neg, plain.v, (50e3, 20e3, 50e3))
    keys = {"fyt": 420e6, "mm": 1e-3, "bars": BARS, "stirrups": TIES}
    before = design_beam(section, rect, plain, **keys)
    after = design_beam(section, rect, twisted, **keys)
    assert before.ok and after.ok
    assert before.side is None and after.side is not None
    assert before.stirrups_end.spacing is not None and after.stirrups_end.spacing is not None
    legs = [
        x.stirrups_end.bar.area * x.stirrups_end.legs / x.stirrups_end.spacing
        for x in (before, after)
    ]
    assert legs[1] > legs[0]
    # The bars it gives pass the check of the station.
    assert after.plus_y.bar is not None and after.minus_y.bar is not None
    bars = beam_bars(
        rect,
        (after.plus_y.bar, after.plus_y.counts[0]),
        (after.minus_y.bar, after.minus_y.counts[0]),
        1e-3,
        after.side,
    )
    trial = with_bars(section, bars)
    curves = {"y": interaction_curve(trial, "y"), "z": interaction_curve(trial, "z")}
    tie = after.stirrups_end
    found = check_station(
        trial, curves, pu=0.0, m3=-250e3, m2=0.0, v2=180e3, v3=0.0, t=50e3,
        shear=ShearReinforcement(tie.bar.area * tie.legs, tie.spacing, 420e6, tie.legs),
        geometry=rect, mm=1e-3,
    )  # fmt: skip
    names = {c.name for c in found.checks}
    assert {"Torsion: longitudinal steel", "Shear and torsion: stirrups"} <= names
    assert max(c.ratio for c in found.checks) <= 1.0


def test_a_round_column_gets_a_ring_of_bars_and_a_spiral() -> None:
    section, circle = _rc(ConcreteSectionSpec(shape="circ", h=0.5), "spiral")
    assert isinstance(circle, CircGeometry)
    demands = np.array([[1500e3, 200e3, 100e3], [600e3, 150e3, 0.0]])
    found = design_round_column(
        section, circle, demands, (120e3, 600e3), fyt=420e6, mm=1e-3, bars=BARS, ties=TIES
    )
    assert found.ok and found.bar is not None and found.n_top >= 6
    assert 0.01 <= found.rho <= 0.04 and found.ratio <= 1.0
    ring = round_bars(circle, found.bar, found.n_top)
    assert np.hypot(ring[:, 0], ring[:, 1]) == pytest.approx(
        0.25 - circle.cover - found.bar.diameter / 2
    )
    # 25.7.3.3: ρs = 4 Ab / (Dc s) ≥ 0.45 (Ag/Ach - 1) f'c / fyt.
    pitch = spiral_pitch_limit(circle, TIES[0], section.fc, 420e6, 1e-3)
    assert pitch is not None
    core = 0.5 - 2 * (circle.cover - 0.01)
    assert 4 * TIES[0].area / (core * pitch) >= 0.45 * (0.25 / core**2 - 1) * 30 / 420
    assert found.ties.spacing is not None and found.ties.spacing <= pitch + 1e-12
