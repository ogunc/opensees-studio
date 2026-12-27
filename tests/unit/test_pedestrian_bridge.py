"""AASHTO Guide Specifications for Pedestrian Bridges, pinned to the Guide's Design Example (Sec. 9)."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.bridges import pedestrian as ped
from opensees_studio.core.bridges.aashto_lrfd import FOOT, KIP, AashtoError

INCH = FOOT / 12.0
KSI = KIP / INCH**2
PLF = KIP / 1000.0 / FOOT


def test_pedestrian_load_of_the_example_truss() -> None:
    # 90 psf x 10 ft / 2 = 450 plf per truss.
    assert pytest.approx(450.0) == ped.PEDESTRIAN_LOAD * 10.0 * FOOT / 2.0 / PLF


def test_maintenance_vehicles_of_table_3_2_1() -> None:
    assert ped.maintenance_vehicle(6.9 * FOOT) is None
    h5 = ped.maintenance_vehicle(10.0 * FOOT)
    assert h5 is not None and h5.name == "H5"
    assert [a.load / KIP for a in h5.axles] == pytest.approx([2.0, 8.0])
    assert h5.axles[1].offset == pytest.approx(14.0 * FOOT)
    h10 = ped.maintenance_vehicle(12.0 * FOOT)
    assert h10 is not None and h10.name == "H10"
    assert h10.weight / KIP == pytest.approx(20.0)
    assert ped.MAINTENANCE_VEHICLES == ("H5", "H10")
    assert ped.vehicle_named("H10") == h10
    with pytest.raises(KeyError):
        ped.vehicle_named("H20")


def test_wind_of_the_example() -> None:
    # 100 mph, Kz 1.00, G 1.14, Ir 1.00, Cd 2.0: Pz = 58.4 psf.
    pz = ped.signs_wind_pressure(100.0 * ped.MPH, kz=1.0, gust=1.14, importance=1.0, drag=2.0)
    assert pz / ped.PSF == pytest.approx(58.4, abs=0.05)
    # Ir defaults to 1.15 (Art. 3.4).
    assert ped.signs_wind_pressure(100.0 * ped.MPH) == pytest.approx(1.15 * pz)
    # 169 plf on 2 x 1.03 + 0.83 ft2 per ft; vertical 0.020 ksf x 10 ft = 200 plf.
    assert (2 * 1.03 + 0.83) * FOOT * pz / PLF == pytest.approx(169.0, abs=0.5)
    assert ped.vertical_wind_line(10.0 * FOOT) / PLF == pytest.approx(200.0)
    with pytest.raises(AashtoError):
        ped.signs_wind_pressure(40.0, gust=1.0)


def test_vibration_of_the_example() -> None:
    g = 32.2 * FOOT
    vertical = ped.beam_frequency(0.0444 * FOOT, g)
    lateral = ped.beam_frequency(0.0844 * FOOT, g)
    assert vertical == pytest.approx(4.85, abs=0.005)
    assert lateral == pytest.approx(3.52, abs=0.005)
    weight = 2 * 0.20 * KIP / FOOT * 72.0 * FOOT  # 28.8 kips
    assert ped.vibration_limit_frequency(weight) == pytest.approx(5.24, abs=0.005)
    check = ped.vibration_check(vertical, weight, lateral)
    # Above 3.0 Hz: met, although 4.85 Hz is under the 5.24 Hz of Eq. 6-1.
    assert check.vertical_ok and check.lateral_ok
    assert not ped.vibration_check(2.5, weight).vertical_ok
    assert ped.vibration_limit_weight(2.5) / KIP == pytest.approx(180.0 * math.exp(-0.875))


def test_half_through_truss_of_the_example() -> None:
    c = ped.u_frame_stiffness(
        29000.0 * KSI, 54.0 * INCH, 126.0 * INCH, 12.6 * INCH**4, 30.8 * INCH**4
    )
    assert c / (KIP / INCH) == pytest.approx(2.863, abs=0.0005)
    k = ped.top_chord_k(c, 72.0 * INCH, 134.57 * KIP, 12)
    assert k == pytest.approx(1.47, abs=0.005)
    assert ped.lateral_frame_force(k, 134.57 * KIP) / KIP == pytest.approx(0.91, abs=0.005)
    assert ped.end_post_force(34.27 * KIP) / KIP == pytest.approx(0.34, abs=0.005)


def test_table_7_1_2_1_rows_and_limits() -> None:
    kip_in = KIP / INCH
    # A row of the table: n = 8, C L / Pc = 1.047 gives 1/K = 0.500.
    assert ped.top_chord_k(1.047 * kip_in, 1.0 * INCH, 1.0 / 1.33 * KIP, 8) == pytest.approx(2.0)
    # Stiff U-frames: K = 1.
    assert ped.top_chord_k(50.0 * kip_in, 1.0 * INCH, 1.0 / 1.33 * KIP, 6) == 1.0
    # Between columns: n = 9 is midway between 8 and 10.
    mid = ped.top_chord_k(1.0 * kip_in, 1.0 * INCH, 1.0 / 1.33 * KIP, 9)
    eight = ped.top_chord_k(1.0 * kip_in, 1.0 * INCH, 1.0 / 1.33 * KIP, 8)
    ten = ped.top_chord_k(1.0 * kip_in, 1.0 * INCH, 1.0 / 1.33 * KIP, 10)
    assert 1.0 / mid == pytest.approx((1.0 / eight + 1.0 / ten) / 2.0)
    with pytest.raises(AashtoError):
        ped.top_chord_k(1.0, 1.0, 1.0, 20)
    assert ped.lateral_frame_force(5.0, 100.0) == pytest.approx(0.3)
