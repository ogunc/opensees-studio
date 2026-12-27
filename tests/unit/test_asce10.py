"""ASCE 10-15 member and bolt design values, pinned by the examples of its Appendix B."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design import asce10

E = 29_000.0  # ksi


def test_cc_of_36_and_50_ksi_steel() -> None:
    # Example 10 quotes Cc = 106.9 for 50 ksi; the 36 ksi value is 126 (Example 13).
    assert asce10.column_slenderness(50.0, E) == pytest.approx(106.9, abs=0.1)
    assert asce10.column_slenderness(36.0, E) == pytest.approx(126.1, abs=0.05)


def test_example_1_leg_angles() -> None:
    # L8x8x9/16, 36 ksi: w/t 12.1 under (w/t)lim 13.3, L/rz = 121/1.59 = 76 → Fa 29.5 ksi.
    assert asce10.limiting_wt(36.0) == pytest.approx(13.3, abs=0.05)
    fa = asce10.angle_compression_stress(76.0, 12.1, 36.0, E)
    assert fa == pytest.approx(29.5, abs=0.05)
    assert fa * 8.68 == pytest.approx(256.0, abs=0.5)
    # L = 238 in.: L/rz = 150 → Euler 12.7 ksi, 110 kip.
    fa = asce10.angle_compression_stress(150.0, 12.1, 36.0, E)  # 238/1.59 rounded
    assert fa == pytest.approx(12.7, abs=0.05)
    assert fa * 8.68 == pytest.approx(110.0, abs=0.5)
    # L6x6x5/16: w/t 16.6 over the limit → Fcr 30 ksi; L/rz 150 → 12.7 ksi, 46.4 kip.
    assert asce10.angle_local_stress(16.6, 36.0, E) == pytest.approx(30.0, abs=0.05)
    assert asce10.angle_compression_stress(150.0, 16.6, 36.0, E) * 3.65 == pytest.approx(
        46.4, abs=0.1
    )
    # 50 ksi: (w/t)lim 11.3 and Fcr 47.6 ksi.
    assert asce10.limiting_wt(50.0) == pytest.approx(11.3, abs=0.05)
    assert asce10.angle_local_stress(12.1, 50.0, E) == pytest.approx(47.6, abs=0.05)


def test_example_1_50_ksi_follows_the_text_not_the_printed_35_6() -> None:
    # The example prints 35.6 ksi, which is Cc from Fy; 3.7.3 replaces Fy in Eq. 3.6-3 too.
    fa = asce10.angle_compression_stress(76.0, 12.1, 50.0, E)
    fcr = asce10.angle_local_stress(12.1, 50.0, E)
    assert fa == pytest.approx((1 - 0.5 * (76.0 / asce10.column_slenderness(fcr, E)) ** 2) * fcr)
    assert asce10.column_stress(76.0, 50.0, E) * fcr / 50.0 == pytest.approx(35.6, abs=0.1)


def test_example_2_end_connections() -> None:
    # L1 3/4 x 1 1/4 x 3/16, 36 ksi, A 0.53 in.², rz 0.27 in.
    klr = asce10.bracing_klr(119.0, eccentricity="both_ends")
    assert klr == pytest.approx(119.5)
    fa = asce10.column_stress(klr, 36.0, E)
    assert fa == pytest.approx(19.8, abs=0.05)
    assert fa * 0.53 == pytest.approx(10.5, abs=0.05)
    # L/rz = 200, single bolt (Eq. 3.7-8) → 7.2 ksi; multiple bolts (3.7-10) → 10.0 ksi.
    fa = asce10.column_stress(asce10.bracing_klr(200.0), 36.0, E)
    assert fa == pytest.approx(7.2, abs=0.05)
    assert fa * 0.53 == pytest.approx(3.8, abs=0.05)
    fa = asce10.column_stress(asce10.bracing_klr(200.0, restraint="both_ends"), 36.0, E)
    assert fa == pytest.approx(10.0, abs=0.05)
    assert fa * 0.53 == pytest.approx(5.3, abs=0.05)


def test_example_4_varying_force() -> None:
    assert asce10.varying_force_k(5.6, 3.3) == pytest.approx(0.90, abs=0.005)
    k = asce10.varying_force_k(44.6, -2.2)
    assert k == pytest.approx(0.74, abs=0.005)
    l_over_r = 0.74 * 9.0 * 12.0 / 1.38
    assert l_over_r == pytest.approx(57.9, abs=0.05)
    assert asce10.bracing_klr(l_over_r) == pytest.approx(89.0, abs=0.05)
    with pytest.raises(ValueError):
        asce10.varying_force_k(3.0, 5.0)


def test_example_10_cold_formed_angle() -> None:
    # 3 x 3 x 0.135 in., inside radius 0.1875 in., 50 ksi, rz 0.586 in., A 0.777 in.²
    wt = asce10.angle_flat_width_ratio(3.0, 0.135, 0.1875)
    assert wt == pytest.approx(19.8, abs=0.05)
    assert 144.0 / math.sqrt(50.0) == pytest.approx(20.4, abs=0.05)
    fcr = asce10.angle_local_stress(wt, 50.0, E)
    # The example prints 24.6 ksi; its own (1.677 - 0.677 × 19.8/11.3) 50 is 24.54.
    assert fcr == pytest.approx(24.6, abs=0.1)
    assert asce10.column_slenderness(24.6, E) == pytest.approx(152.5, abs=0.2)
    # L = 117 in.: L/rz = 200; single bolt K = 1 → 5.6 kip, two bolts (3.7-10) → 7.8 kip.
    single = asce10.angle_compression_stress(asce10.bracing_klr(200.0), wt, 50.0, E)
    assert single * 0.777 == pytest.approx(5.6, abs=0.05)
    two = asce10.bracing_klr(200.0, restraint="both_ends")
    assert two == pytest.approx(169.2)
    assert asce10.angle_compression_stress(two, wt, 50.0, E) * 0.777 == pytest.approx(7.8, abs=0.05)
    # L = 58.5 in.: L/rz 100, eccentric both ends (3.7-7) → KL/r 110, Fa 18.2 ksi, 14.1 kip.
    klr = asce10.bracing_klr(100.0)
    assert klr == pytest.approx(110.0)
    fa = asce10.angle_compression_stress(klr, wt, 50.0, E)
    assert fa == pytest.approx(18.2, abs=0.05)
    assert fa * 0.777 == pytest.approx(14.1, abs=0.05)


def test_very_slender_legs_use_eq_3_7_3() -> None:
    wt = 22.0
    assert wt > 144.0 / math.sqrt(50.0)
    assert asce10.angle_local_stress(wt, 50.0, E) == pytest.approx(0.0332 * math.pi**2 * E / wt**2)


def test_bracing_equations_and_redundant_ranges() -> None:
    assert asce10.bracing_klr(100.0, eccentricity="concentric") == 100.0
    assert asce10.bracing_klr(100.0, eccentricity="one_end") == pytest.approx(105.0)
    assert asce10.bracing_klr(150.0, restraint="one_end") == pytest.approx(28.6 + 0.762 * 150)
    assert asce10.bracing_klr(150.0, restraint="none") == 150.0
    assert asce10.slenderness_limit("leg") == 150.0
    assert asce10.slenderness_limit("other") == 200.0
    assert asce10.slenderness_limit("redundant") == 250.0
    assert asce10.slenderness_limit("tension_only") == 500.0
    assert asce10.TENSION_ONLY_MIN == 300.0


def test_staggered_leg_bracing() -> None:
    assert asce10.staggered_leg_l_over_r(90.0, 1.5, 2.4, case="a") == pytest.approx(40.0)
    assert asce10.staggered_leg_l_over_r(90.0, 1.5, 2.4, case="b") == pytest.approx(45.0)
    with pytest.raises(ValueError):
        asce10.staggered_leg_l_over_r(90.0, 1.5, 2.4, case="d")


def test_metric_psi_matches_ksi() -> None:
    mpa = 6.894757
    assert asce10.limiting_wt(50.0 * mpa, ksi=mpa) == pytest.approx(asce10.limiting_wt(50.0))
    assert asce10.angle_local_stress(19.8, 50.0 * mpa, E * mpa, ksi=mpa) == pytest.approx(
        asce10.angle_local_stress(19.8, 50.0, E) * mpa
    )
    # Ψ = 2.62 for MPa in 3.7-1: 80 × 2.62 / √345 = 11.3.
    assert 80.0 * 2.62 / math.sqrt(345.0) == pytest.approx(
        asce10.limiting_wt(345.0, ksi=mpa), rel=3e-3
    )


def test_tension_and_connections() -> None:
    assert asce10.tension_stress(36.0) == 36.0
    assert asce10.tension_stress(36.0, one_leg=True) == pytest.approx(32.4)
    assert asce10.hole_diameter(0.6875) == pytest.approx(0.75)
    assert asce10.hole_diameter(0.6875, punched=False) == 0.6875
    assert asce10.hole_diameter(17.5, inch=25.4) == pytest.approx(17.5 + 1.5875)
    assert asce10.block_shear(1.0, 0.5, 36.0, 58.0) == pytest.approx(0.6 * 58 + 18.0)
    # 3/4-10 UNC: As = 0.334 in.²
    assert asce10.threaded_area(0.75, 10.0) == pytest.approx(0.334, abs=0.001)
    assert asce10.GUY_FACTOR == 0.65


def test_interaction() -> None:
    assert asce10.moment_factor(0.5) == pytest.approx(0.4)
    assert asce10.moment_factor(-1.0) == pytest.approx(1.0)
    assert asce10.moment_factor(None) == 0.85
    assert asce10.moment_factor(None, restrained_ends=False) == 1.0
    assert asce10.cb_factor(1.0) == 2.3
    assert asce10.cb_factor(-1.0) == pytest.approx(1.0)
    ratio = asce10.compression_interaction(10.0, 20.0, 40.0, 5.0, 20.0, pex=100.0, cmx=0.85)
    assert ratio == pytest.approx(0.5 + 0.85 * 5.0 / (20.0 * 0.9))
    assert asce10.compression_interaction(10.0, 20.0, 12.0, 5.0, 20.0) == pytest.approx(
        10.0 / 12.0 + 0.25
    )
    assert asce10.tension_interaction(10.0, 20.0, 5.0, 20.0, 2.0, 4.0) == pytest.approx(1.25)


def test_angle_bending() -> None:
    su, sz = asce10.angle_section_moduli(2.9, 0.2)
    assert su == pytest.approx(2.0 * sz)
    me = asce10.angle_elastic_moment(60.0, 2.9, 0.2, E)
    root = math.sqrt(1 + 0.78 * 60.0**2 * 0.2**2 / 2.9**4)
    assert me == pytest.approx(0.66 * E * 2.9**4 * 0.2 / 60.0**2 * (root + 1))
    # θ = 90° (load perpendicular to the z-axis, along u): 3.14-8 with cos θ = 0.
    me90 = asce10.angle_elastic_moment(60.0, 2.9, 0.2, E, theta=math.pi / 2, plus=False)
    root = math.sqrt(1 + 0.156 * 60.0**2 * 0.2**2 / 2.9**4)
    assert me90 == pytest.approx(2.33 * E * 2.9**4 * 0.2 / 60.0**2 * (root - 1))
    assert asce10.angle_buckling_moment(10.0, 30.0) == 10.0
    assert asce10.angle_buckling_moment(40.0, 30.0) == pytest.approx(30 * (1 - 30 / 160))


def test_redundant_force_bounds() -> None:
    assert asce10.redundant_force(100.0, 30.0) == pytest.approx(1.5)
    assert asce10.redundant_force(100.0, 120.0) == pytest.approx(2.3)
    assert asce10.redundant_force(100.0, 200.0) == pytest.approx(2.5)


def test_bolts() -> None:
    assert asce10.bolt_shear_stress(120.0) == pytest.approx(74.4)
    assert asce10.bolt_tension_stress(120.0) == pytest.approx(72.0)
    assert asce10.bolt_tension_stress(120.0, proof=85.0) == 85.0
    assert asce10.combined_tension_stress(72.0, 74.4, 0.0) == 72.0
    assert asce10.combined_tension_stress(72.0, 74.4, 74.4 * 0.6) == pytest.approx(72.0 * 0.8)
    assert asce10.combined_tension_stress(72.0, 74.4, 80.0) == 0.0
    assert asce10.bearing_strength(0.75, 0.25, 58.0) == pytest.approx(16.3125)
    # 3/4 in. bolt, 1/4 in. A36 plate, 10 kip: e = max(1.2·10/(58·0.25), 1.3·0.75, 0.25+0.375).
    assert asce10.min_end_distance(10.0, 58.0, 0.25, 0.75) == pytest.approx(0.975)
    assert asce10.min_end_distance(15.0, 58.0, 0.25, 0.75) == pytest.approx(1.2 * 15 / 14.5)
    assert asce10.min_end_distance(15.0, 58.0, 0.25, 0.75, redundant=True) == pytest.approx(0.9)
    assert asce10.min_end_distance(1.0, 58.0, 0.6, 0.75, drilled=True) == pytest.approx(0.975)
    assert asce10.min_end_distance(1.0, 58.0, 0.6, 0.75) == pytest.approx(0.975)
    assert asce10.min_end_distance(1.0, 58.0, 0.8, 0.75) == pytest.approx(1.175)
    assert asce10.min_spacing(10.0, 58.0, 0.25, 0.75) == pytest.approx(1.2 * 10 / 14.5 + 0.45)
    assert asce10.min_edge_distance(1.0) == pytest.approx(0.85)
    assert asce10.min_edge_distance(1.0, sheared=True) == pytest.approx(0.9125)
    assert asce10.attachment_hole_strength(1.5, 0.8125, 0.75, 0.25, 58.0) == pytest.approx(
        min(0.75 * (1.5 - 0.40625) * 0.25 * 58, 1.35 * 0.75 * 0.25 * 58)
    )
    with pytest.raises(ValueError):
        asce10.attachment_hole_strength(1.5, 2.0, 0.75, 0.25, 58.0)
