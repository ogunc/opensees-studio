"""ASCE MOP 74 (4th ed.): pinned by the latticed suspension tower example of section 5.0."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.towers import mop74

FT = 0.3048
IN = 0.0254
LB = 4.4482216152605
PLF = LB / FT
PSF = LB / FT**2
MPH = 0.44704


def test_kz_matches_table_2_2() -> None:
    assert mop74.kz(10.0, "C") == pytest.approx(1.00, abs=0.005)
    assert mop74.kz(5.0, "B") == pytest.approx(0.72, abs=0.005)
    assert mop74.kz(100 * FT, "C") == pytest.approx(1.27, abs=0.005)
    assert mop74.kz(200 * FT, "D") == pytest.approx(1.62, abs=0.005)
    assert mop74.kz(60 * FT, "B") == pytest.approx(0.85, abs=0.005)


def test_example_wind_on_wires() -> None:
    # 5.0.2.1: zh 80 ft, Kz 1.21, Iz 0.17, Bw 0.394, Gw 0.64, 16.1 psf.
    zh = 80 * FT
    assert mop74.kz(zh, "C") == pytest.approx(1.21, abs=0.005)
    gw = mop74.gust_wire(zh, 1500 * FT, "C")
    assert gw == pytest.approx(0.64, abs=0.005)
    p = mop74.pressure(90 * MPH, zh, gw, "C")
    assert p / PSF == pytest.approx(16.1, abs=0.1)


def test_example_wire_loads() -> None:
    weather = mop74.LineWeather(
        speed=90 * MPH, wind_span=1500 * FT, weight_span=1800 * FT, line_angle=5.0
    )
    shield = mop74.Wire("G", 0.385 * IN, 0.262 * PLF, 2917 * LB, 50 * LB)
    conductor = mop74.Wire("C", 1.165 * IN, 1.075 * PLF, 8530 * LB, 200 * LB)
    g, c = mop74.attachment_loads([shield, conductor], weather, 80 * FT)
    # 5.0.2.2 and 5.0.2.3 (the example rounds the pressure to 16.1 psf).
    assert g.vertical / LB == pytest.approx(522, rel=0.002)
    assert g.transverse / LB == pytest.approx(1029, rel=0.005)
    assert c.vertical / LB == pytest.approx(2135, rel=0.002)
    assert c.transverse / LB == pytest.approx(3089, rel=0.005)
    # 5.0.3: 30° yaw, the tensions of that case.
    yawed = mop74.LineWeather(
        speed=90 * MPH, wind_span=1500 * FT, weight_span=1800 * FT, line_angle=5.0, yaw=30.0
    )
    shield30 = mop74.Wire("G", 0.385 * IN, 0.262 * PLF, 2472 * LB, 50 * LB)
    conductor30 = mop74.Wire("C", 1.165 * IN, 1.075 * PLF, 7396 * LB, 200 * LB)
    g30, c30 = mop74.attachment_loads([shield30, conductor30], yawed, 80 * FT)
    # The example rounds 16.1 cos² 30° up to 12.1 psf.
    assert g30.transverse / LB == pytest.approx(798, rel=0.01)
    assert c30.transverse / LB == pytest.approx(2407, rel=0.01)


def test_example_ice_with_wind() -> None:
    # 5.0.4: t100 0.25 in, 40 mph, tz 0.273 in, 3.17 psf.
    zh = 80 * FT
    assert mop74.ice_thickness(0.25, zh) == pytest.approx(0.273, abs=0.0005)
    gw = mop74.gust_wire(zh, 1500 * FT, "C")
    assert mop74.pressure(40 * MPH, zh, gw, "C") / PSF == pytest.approx(3.17, abs=0.02)
    weather = mop74.LineWeather(
        speed=40 * MPH, wind_span=1500 * FT, weight_span=1800 * FT, line_angle=5.0, ice=0.25 * IN
    )
    shield = mop74.Wire("G", 0.385 * IN, 0.262 * PLF, 2929 * LB, 50 * LB)
    conductor = mop74.Wire("C", 1.165 * IN, 1.075 * PLF, 8092 * LB, 200 * LB)
    g, c = mop74.attachment_loads([shield, conductor], weather, zh)
    assert g.iced_diameter / IN == pytest.approx(0.931, abs=0.001)
    assert c.iced_diameter / IN == pytest.approx(1.711, abs=0.001)
    # Eq. 2-18 in SI (0.0282) is 0.25 % above the example's 1.24 in customary units.
    assert g.vertical / LB == pytest.approx(923, rel=0.005)
    assert c.vertical / LB == pytest.approx(3012, rel=0.005)
    assert g.transverse / LB == pytest.approx(624, rel=0.01)
    assert c.transverse / LB == pytest.approx(1384, rel=0.01)


def test_example_wind_on_structure() -> None:
    # 5.0.2.4: 89 ft tower, zh 59.3 ft, Kz 1.13, Iz 0.18, Bt 0.932, Gt 0.844, 19.8 psf.
    gt = mop74.gust_structure(89 * FT, "C")
    assert gt == pytest.approx(0.844, abs=0.002)
    zh = 2 * 89 * FT / 3
    assert mop74.kz(zh, "C") == pytest.approx(1.13, abs=0.005)
    q = mop74.pressure(90 * MPH, zh, gt, "C")
    assert q / PSF == pytest.approx(19.8, abs=0.1)
    assert mop74.lattice_cf(0.69) == pytest.approx(1.83, abs=0.005)
    assert mop74.lattice_cf(0.17) == pytest.approx(3.11, abs=0.005)
    assert mop74.lattice_cf(0.26) == pytest.approx(2.74, abs=0.005)
    q_ex = 19.8 * PSF
    a = FT**2
    ft1 = mop74.face_force(q_ex, 0.0, (1.83, 34 * a), (2.74, 43 * a))
    assert ft1 / LB == pytest.approx(1232, rel=0.001)
    # 5.0.3, 30° yaw: Fd cos Ψ and Fd sin Ψ.
    fd = mop74.face_force(q_ex, 30.0, (1.83, 34 * a), (2.74, 43 * a))
    assert fd * math.cos(math.radians(30)) / LB == pytest.approx(1501, rel=0.002)
    assert fd * math.sin(math.radians(30)) / LB == pytest.approx(867, rel=0.002)
    fd3 = mop74.face_force(q_ex, 30.0, (3.21, 62 * a), (3.16, 67 * a))
    assert fd3 * math.cos(math.radians(30)) / LB == pytest.approx(3987, rel=0.002)


def test_factors_and_limits() -> None:
    assert mop74.yaw_magnification(45.0) == pytest.approx(1.2)
    assert mop74.yaw_magnification(0.0) == pytest.approx(1.0)
    assert mop74.round_member_factor(0.2) == pytest.approx(0.5904)
    assert mop74.round_member_factor(1.0) == 1.0
    assert mop74.ice_thickness(0.0, 30.0) == 0.0
    with pytest.raises(mop74.Mop74Error):
        mop74.kz(10.0, "A")
    with pytest.raises(mop74.Mop74Error):
        mop74.gust_wire(20.0, 0.0)
    with pytest.raises(mop74.Mop74Error):
        mop74.lattice_cf(0.0)
    with pytest.raises(mop74.Mop74Error):
        mop74.attachment_loads(
            [mop74.Wire("C", 0.0, 10.0, 1000.0)], mop74.LineWeather(30.0, 300.0, 300.0), 20.0
        )


def test_loads_in_kn_take_the_average_attachment_height() -> None:
    weather = mop74.LineWeather(speed=36.0, wind_span=350.0, weight_span=400.0)
    wires = [mop74.Wire("C1 +Y", 0.025, 15.0, 20_000.0), mop74.Wire("G +Y", 0.01, 4.0, 8_000.0)]
    out = mop74.attachment_loads_kn(wires, weather, {"C1 +Y": 20.0, "G +Y": 30.0})
    direct = mop74.attachment_loads(wires, weather, 25.0)
    assert out["C1 +Y"][1] == pytest.approx(direct[0].transverse / 1000.0)
    assert out["G +Y"][0] == pytest.approx(4.0 * 400.0 / 1000.0)
