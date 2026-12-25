"""AWWA D100-21 loads and allowable stresses, checked by hand against the text."""

from __future__ import annotations

import pytest

from opensees_studio.core.tanks import awwa_d100 as d100

FT = d100.FOOT
KSI = d100.KSI
PSF = d100.PSF


def test_exposure_coefficient_follows_table_2():
    assert d100.exposure_coefficient(0.0) == 0.85
    assert d100.exposure_coefficient(4.0) == 0.85
    assert d100.exposure_coefficient(100 * FT) == pytest.approx(1.26)
    assert d100.exposure_coefficient(200 * FT, "D") == pytest.approx(1.61)
    # 35 ft: halfway between 30 ft (0.98) and 40 ft (1.04).
    assert d100.exposure_coefficient(35 * FT) == pytest.approx(1.01)
    with pytest.raises(d100.AwwaError):
        d100.exposure_coefficient(310 * FT)
    with pytest.raises(d100.AwwaError):
        d100.exposure_coefficient(10.0, "B")


def test_velocity_pressure_is_eq_3_4_metric_and_matches_the_us_form():
    v = 100 * 0.44704  # 100 mph
    qz = d100.velocity_pressure(v, 100 * FT)
    assert qz == pytest.approx(0.6 * 0.613 * 1.26 * v**2)
    # US form: 0.6 x 0.00256 x 1.26 x 100² = 19.354 psf.
    assert qz / PSF == pytest.approx(19.354, rel=2e-3)
    assert d100.velocity_pressure(v, 100 * FT, kzt=1.2) == pytest.approx(1.2 * qz)


def test_design_wind_pressure_has_the_30_psf_floor():
    assert d100.design_wind_pressure(926.1, 0.6) == pytest.approx(1436 * 0.6)
    assert d100.design_wind_pressure(3000.0, 0.6) == pytest.approx(0.85 * 3000 * 0.6)


def test_force_coefficient_follows_table_3():
    big = {"diameter": 10.0, "qz": 926.0}  # d √qz = 32.8 x 4.4 = 144 > 2.5
    assert d100.force_coefficient("smooth", length=10.0, **big) == pytest.approx(0.5)
    assert d100.force_coefficient("smooth", length=40.0, **big) == pytest.approx(0.55)
    assert d100.force_coefficient("smooth", length=400.0, **big) == pytest.approx(0.7)
    assert d100.force_coefficient("rough", length=70.0, **big) == pytest.approx(0.8)
    assert d100.force_coefficient("very rough", length=250.0, **big) == pytest.approx(1.2)
    # A 0.1 m pipe: d √qz = 0.33 x 4.4 = 1.4 <= 2.5, the second row.
    assert d100.force_coefficient("smooth", length=0.1, diameter=0.1, qz=926.0) == 0.7
    assert d100.force_coefficient("smooth", length=2.5, diameter=0.1, qz=926.0) == 1.2
    assert d100.force_coefficient("double-curved") == 0.5
    assert d100.force_coefficient("flat") == 1.3
    assert d100.force_coefficient("structural") == 1.8
    with pytest.raises(d100.AwwaError):
        d100.force_coefficient("smooth")


def test_material_classes_and_unit_stresses():
    assert d100.material_class(30 * KSI) == 1
    assert d100.material_class(34 * KSI) == 1
    assert d100.material_class(36 * KSI) == 2
    with pytest.raises(d100.AwwaError):
        d100.material_class(25 * KSI)
    assert d100.allowable_tension(36 * KSI, "shell") == 15 * KSI
    assert d100.allowable_tension(33 * KSI, "structural") == 15 * KSI
    assert d100.allowable_tension(36 * KSI, "rod") == 18 * KSI
    assert d100.allowable_tension(50 * KSI, "anchor_f1554_55") == 18.75 * KSI
    assert d100.allowable_shear(36 * KSI) == pytest.approx(14.4 * KSI)
    assert d100.structural_fl(33 * KSI) == 15 * KSI
    assert d100.bending_allowable(36 * KSI, 400.0) == 18 * KSI
    assert d100.bending_allowable(33 * KSI, 900.0) == pytest.approx(10_000 * d100.PSI)
    assert d100.seismic_anchor_allowable(36 * KSI, 58 * KSI) == pytest.approx(28.8 * KSI)


def test_slenderness_factor_eqs_3_10_to_3_13():
    fl = 15 * KSI
    cc = (3.141592653589793**2 * d100.E_STEEL / fl) ** 0.5
    assert cc == pytest.approx(138.1, abs=0.2)  # √(π² 29,000 / 15)
    assert d100.slenderness_factor(25.0, fl) == 1.0
    assert d100.slenderness_factor(100.0, fl) == pytest.approx(1 - 0.5 * (100 / cc) ** 2)
    assert d100.slenderness_factor(160.0, fl) == pytest.approx(0.5 * (cc / 160) ** 2)
    # Both branches give 1/2 at Cc'.
    assert d100.slenderness_factor(cc, fl) == pytest.approx(0.5)
    assert d100.axial_allowable(100.0, fl) == pytest.approx(fl * (1 - 0.5 * (100 / cc) ** 2))


def test_shell_fl_method_1():
    fy = 36 * KSI
    assert d100.shell_fl(100.0, fy) == pytest.approx(233 * fy / (2 * 266))
    assert d100.shell_fl(10.0, fy) == pytest.approx(fy / 2)  # capped at Fy/2
    # Fy above 36 ksi is taken as 36 ksi.
    assert d100.shell_fl(100.0, 50 * KSI) == pytest.approx(d100.shell_fl(100.0, fy))
    # Co reaches its floor of 0.125: 0.125 x 29e6 / 2000 = 1,812.5 psi.
    assert d100.shell_fl(1000.0, fy) == pytest.approx(0.125 * d100.E_STEEL / 2000.0)


@pytest.mark.parametrize("fy_ksi", [30, 32, 34, 36])
def test_eq_3_14_and_3_15_meet_at_the_critical_ratio_of_table_10(fy_ksi):
    fy = fy_ksi * KSI
    rc = d100.critical_radius_ratio(fy)
    inelastic = d100.shell_fl(rc, fy)
    elastic = d100.shell_fl(rc + 1e-9, fy)
    assert elastic == pytest.approx(inelastic, rel=2e-3)


def test_shell_thickness_eq_3_37_and_table_12():
    # 10 m of head, 10 m diameter, 15 ksi, E = 0.85: t = 4.9 x 100 / (103.42 x 0.85).
    t = d100.shell_thickness(10.0, 10.0, 15 * KSI, 0.85)
    assert t * 1000 == pytest.approx(4.9 * 100 / (15 * KSI / 1e6 * 0.85))
    # US form: 2.6 x 32.81 x 32.81 / (15,000 x 0.85) in.
    assert t / 0.0254 == pytest.approx(2.6 * (10 / FT) ** 2 / 12750, rel=2e-3)
    assert d100.minimum_shell_thickness(5.0, 10.0, ground_supported=True) == 4.76e-3
    assert d100.minimum_shell_thickness(5.0, 10.0, ground_supported=False) == 6.35e-3
    assert d100.minimum_shell_thickness(12.0, 16.0, ground_supported=True) == 6.35e-3
    assert d100.minimum_shell_thickness(12.0, 12.0, ground_supported=True) == 4.76e-3
    assert d100.minimum_shell_thickness(40.0, 12.0, ground_supported=True) == 7.94e-3
    assert d100.minimum_shell_thickness(70.0, 12.0, ground_supported=False) == 9.52e-3


def test_site_coefficients_and_design_accelerations():
    assert d100.site_coefficients("D", 0.6, 0.25) == pytest.approx((1.32, 1.9))
    assert d100.site_coefficients("E", 1.5, 0.05) == pytest.approx((0.9, 3.5))
    sds, sd1 = d100.design_accelerations("D", 0.6, 0.25)
    assert sds == pytest.approx(2 / 3 * 1.32 * 0.6)
    assert sd1 == pytest.approx(2 / 3 * 1.9 * 0.25)
    with pytest.raises(d100.AwwaError):
        d100.site_coefficients("F", 0.6, 0.25)
    assert not d100.seismic_design_required(0.15, 0.04)
    assert d100.seismic_design_required(0.16, 0.04)
    assert d100.seismic_importance(4) == 1.5
    with pytest.raises(d100.AwwaError):
        d100.seismic_importance(1)


def test_impulsive_acceleration_eq_13_12():
    sds, sd1 = 0.528, 0.31667
    assert d100.impulsive_spectrum(0.3, sds, sd1, 8.0) == sds
    assert d100.impulsive_spectrum(1.0, sds, sd1, 8.0) == pytest.approx(sd1)
    assert d100.impulsive_spectrum(10.0, sds, sd1, 8.0) == pytest.approx(8 * sd1 / 100)
    ai = d100.impulsive_acceleration(1.0, sds, sd1, 0.25, 8.0, 1.0, 3.0)
    assert ai == pytest.approx(0.7 * sd1 / 3)
    # The floor 0.36 S1 IE / Ri, and the period capped at 4 s.
    low = d100.impulsive_acceleration(6.0, sds, sd1, 0.25, 8.0, 1.0, 3.0)
    assert low == pytest.approx(max(0.7 * sd1 / 4 / 3, 0.36 * 0.25 / 3))
    assert d100.vertical_acceleration(0.5, buckling=True) == pytest.approx(0.24)
    assert d100.vertical_acceleration(0.5, buckling=False) == pytest.approx(0.095)


def test_guided_cantilever_factor_and_uplift():
    assert d100.guided_cantilever_factor(4) == 0.379
    assert d100.guided_cantilever_factor(12) == 0.425
    assert d100.guided_cantilever_factor(24) == 0.416
    with pytest.raises(d100.AwwaError):
        d100.guided_cantilever_factor(3)
    assert d100.wind_uplift(1.0e6, 2.0e5, 4, 10.0) == pytest.approx(5.0e4)
    ps = d100.seismic_uplift(1.0e6, 2.0e5, 1.0e6, 4, 10.0, 0.2)
    assert ps == pytest.approx(1.0e5 - 0.92 * 1.2e6 / 4)
