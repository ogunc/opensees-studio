"""ACI 318-19 Chapter 18 (special moment frames): the hand formulas, in N and mm."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design import aci318_ch18 as ch18

MM = 1.0  # lengths in mm
MPA = 1.0  # stresses in N/mm²


def test_beam_hoops_and_capacity_shear() -> None:
    # 18.6.4.4: min(d/4, 6 db, 150 mm); a 600 mm beam (d 540) with φ25 bars.
    assert ch18.beam_hoop_spacing(540.0, 25.0, MM) == pytest.approx(135.0)
    assert ch18.beam_hoop_spacing(540.0, 16.0, MM) == pytest.approx(96.0)
    # 18.6.5.1: (Mpr+ at i + Mpr- at j) / ln + Vg, the larger sway sense.
    ve = ch18.beam_capacity_shear((300e6, 450e6), (280e6, 420e6), 5000.0, 60e3)
    assert ve == pytest.approx((450e6 + 280e6) / 5000.0 + 60e3)


def test_beam_rules_of_18_6() -> None:
    checks = ch18.beam_checks_ch18(
        clear_span=4450.0,
        d=540.0,
        b=250.0,
        h=600.0,
        rho_faces=(0.012, 0.008),
        face_strengths=[(200e6, 300e6), (150e6, 120e6), (200e6, 500e6)],
        hoop_spacing_end=100.0,
        hoop_limit=135.0,
        mm=MM,
    )
    by = {c.name: c.ratio for c in checks}
    assert by["SMF beam: clear span ≥ 4 d"] == pytest.approx(4 * 540 / 4450)
    assert by["SMF beam: width"] == pytest.approx(180.0 / 250.0)
    assert by["SMF beam: ρ ≤ 0.025"] == pytest.approx(0.48)
    assert by["SMF beam: Mn+ ≥ Mn- / 2 at the faces"] == pytest.approx(250e6 / 200e6)
    assert by["SMF beam: Mn ≥ Mn,max / 4 anywhere"] == pytest.approx(125e6 / 120e6)
    assert by["SMF beam: hoop spacing at the ends"] == pytest.approx(100 / 135)


def test_column_confinement_of_table_18_7_5_4() -> None:
    # 550 x 550, cover to the bars 50 mm, φ10 hoops, φ25 bars, hx 200, ln 2100.
    c = ch18.confinement(
        b=550.0,
        h=550.0,
        cover=50.0,
        tie=10.0,
        bar=25.0,
        hx=200.0,
        clear_height=2100.0,
        fc=28.0,
        fyt=420.0,
        pu=1.0e6,
        supported=8,
        mpa=MPA,
        mm=MM,
    )
    assert c.length == pytest.approx(550.0)  # max(h, ln/6, 450)
    assert c.spacing_limit == pytest.approx(min(550 / 4, 6 * 25, 100 + 150 / 3))
    bc = 550.0 - 2 * 40.0
    ratio = max(0.3 * (550**2 / bc**2 - 1) * 28 / 420, 0.09 * 28 / 420)
    assert c.ash_per_s == pytest.approx((ratio * bc, ratio * bc))
    # Pu > 0.3 Ag f'c adds (c): 0.2 kf kn Pu / (fyt Ach).
    big = ch18.confinement(
        b=550.0,
        h=550.0,
        cover=50.0,
        tie=10.0,
        bar=25.0,
        hx=200.0,
        clear_height=2100.0,
        fc=28.0,
        fyt=420.0,
        pu=4.0e6,
        supported=8,
        mpa=MPA,
        mm=MM,
    )
    assert big.ash_per_s[0] == pytest.approx(0.2 * (8 / 6) * 4.0e6 / (420 * bc * bc) * bc)


def test_strong_column_and_joint_shear() -> None:
    assert ch18.strong_column_ratio(600e6, 400e6) == pytest.approx(0.8)
    assert ch18.strong_column_ratio(600e6, 0.0) == 0.0
    assert ch18.strong_column_ratio(0.0, 1.0) == math.inf
    assert ch18.joint_gamma(True, True, True) == 1.7
    assert ch18.joint_gamma(True, True, False) == 1.3
    assert ch18.joint_gamma(False, True, True) == 1.3
    assert ch18.joint_gamma(True, False, False) == 1.0
    assert ch18.joint_gamma(False, False, False) == 0.7
    # Vj = ΣT - Vcol against 0.85 γ √f'c Aj.
    ratio = ch18.joint_shear_ratio(
        tension_forces=1.5e6, column_shear=2.0e5, gamma=1.2, fc=28.0, aj=550.0 * 550.0, mpa=MPA
    )
    assert ratio == pytest.approx(1.3e6 / (0.85 * 1.2 * math.sqrt(28.0) * 550.0**2))


def test_column_rules_of_18_7() -> None:
    by = {
        c.name: c.ratio
        for c in ch18.column_checks_ch18(
            b=550.0, h=550.0, rho=0.0162, hx=200.0, hx_max=350.0, mm=MM
        )
    }
    assert by["SMF column: least dimension ≥ 300 mm"] == pytest.approx(300 / 550)
    assert by["SMF column: ρ ≥ 0.01"] == pytest.approx(0.01 / 0.0162)
    assert by["SMF column: hx"] == pytest.approx(200 / 350)
    assert ch18.column_capacity_shear(500e6, 2100.0) == pytest.approx(1e9 / 2100)
