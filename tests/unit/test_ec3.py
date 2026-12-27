"""EN 1993-1-1:2022 member check (core.design.ec3), in N and mm."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design import ec3
from opensees_studio.core.design.aisc360 import BuiltUpIShape, Demand, IShape, Steel
from opensees_studio.core.design.aisc360_shapes import RoundHSS

# IPE 300 (Arcelor catalogue): r = 15 mm.
IPE300 = IShape(
    name="IPE300",
    A=5381.0,
    d=300.0,
    bf=150.0,
    tw=7.1,
    tf=10.7,
    Ix=83.56e6,
    Iy=6.038e6,
    Zx=628.4e3,
    Zy=125.2e3,
    Sx=557.1e3,
    Sy=80.5e3,
    rx=124.6,
    ry=33.5,
    J=201.2e3,
    Cw=125.9e9,
)
S275 = Steel(Fy=275.0, E=210000.0, G=81000.0, Fu=430.0)


def _check(demand: Demand, length: float = 5000.0, **kwargs: object) -> dict[str, float]:
    return ec3.check_member(
        IPE300,
        S275,
        demand,
        length_x=length,
        length_y=length,
        length_ltb=length,
        mpa=1.0,
        mm=1.0,
        **kwargs,  # type: ignore[arg-type]
    ).ratios


@pytest.mark.parametrize(
    ("slenderness", "curve", "expected"),
    # EN 1993-1-1 buckling curves at lambda = 0.5 and 1.0 (published tables).
    [(1.0, "a0", 0.7253), (1.0, "a", 0.6656), (1.0, "b", 0.5970), (1.0, "c", 0.5399),
     (1.0, "d", 0.4671), (0.5, "b", 0.8842), (0.2, "d", 1.0)],
)  # fmt: skip
def test_chi_matches_the_buckling_curves(slenderness: float, curve: str, expected: float) -> None:
    assert ec3.chi(slenderness, curve) == pytest.approx(expected, abs=5e-5)


def test_the_root_radius_comes_from_the_tabulated_area() -> None:
    assert ec3.fillet_radius(IPE300) == pytest.approx(15.0, abs=0.05)


def test_classification_of_an_ipe_300_in_s275() -> None:
    sec = ec3.section_of(IPE300)
    # Web c/t = (300 - 2*10.7 - 2*15)/7.1 = 35.0: over 34 eps (class 2), under 38 eps.
    assert ec3.section_class(sec, 275.0, 275.0, 500e3, 0.0, 0.0) == 3
    assert ec3.section_class(sec, 275.0, 275.0, 0.0, 100e6, 0.0) == 1
    # S460 makes the flange outstand (c/tf = 5.9) class 1 still, the web in compression 4.
    assert ec3.section_class(sec, 460.0, 460.0, 500e3, 0.0, 0.0) == 4


def test_mcr_of_a_doubly_symmetric_i_with_forks() -> None:
    sec = ec3.section_of(IPE300)
    length = 5000.0
    euler = math.pi**2 * 210000.0 * 6.038e6 / length**2
    torsion = 125.9e9 / 6.038e6 + length**2 * 81000.0 * 201.2e3 / (math.pi**2 * 210000.0 * 6.038e6)
    assert ec3.mcr(sec, S275, length, 1.0) == pytest.approx(euler * math.sqrt(torsion))
    assert ec3.mcr(sec, S275, length, 1.13) == pytest.approx(1.13 * euler * math.sqrt(torsion))


def test_section_resistances_with_the_partial_factors() -> None:
    ratios = _check(Demand(axial=200e3, moment_major=0.0, moment_minor=0.0, shear_major=100e3,
                           shear_minor=0.0))  # fmt: skip
    assert ratios["Tension (8.2.3)"] == pytest.approx(200e3 / (5381.0 * 275.0))
    sec = ec3.section_of(IPE300)
    # Av = A - 2 b tf + (tw + 2r) tf, about 2568 mm2 for an IPE 300.
    assert sec.Av_z == pytest.approx(2568.0, abs=5.0)
    assert ratios["Shear Vz (8.2.6)"] == pytest.approx(100e3 / (sec.Av_z * 275.0 / math.sqrt(3)))
    strict = _check(
        Demand(axial=200e3, moment_major=0.0, moment_minor=0.0, shear_major=0.0, shear_minor=0.0),
        factors=ec3.PartialFactors(m0=1.05),
    )
    assert strict["Tension (8.2.3)"] == pytest.approx(1.05 * 200e3 / (5381.0 * 275.0))


def test_lateral_torsional_buckling_of_the_doubly_symmetric_i() -> None:
    moment = 80e6
    ratios = _check(Demand(axial=0.0, moment_major=moment, moment_minor=0.0, shear_major=0.0,
                           shear_minor=0.0))  # fmt: skip
    sec = ec3.section_of(IPE300)
    m_cr = ec3.mcr(sec, S275, 5000.0, 1.0)
    lam_lt = math.sqrt(628.4e3 * 275.0 / m_cr)
    lam_z = math.sqrt(5381.0 * 275.0 / (math.pi**2 * 210000.0 * 6.038e6 / 5000.0**2))
    # Table 8.5: rolled, h/b = 2 > 1.2, tf <= 40: aLT = 0.12 sqrt(Wel,y/Wel,z) <= 0.34.
    a_lt = min(0.12 * math.sqrt(557.1 / 80.5), 0.34)
    phi = 0.5 * (1.0 + (lam_lt / lam_z) ** 2 * a_lt * (lam_z - 0.2) + lam_lt**2)
    chi_lt = 1.0 / (phi + math.sqrt(phi**2 - lam_lt**2))
    assert ratios["Lateral-torsional buckling (8.3.2)"] == pytest.approx(
        moment / (chi_lt * 628.4e3 * 275.0)
    )


def test_bending_and_compression_eq_8_88_and_8_89() -> None:
    n_ed, m_y = 300e3, 80e6
    ratios = _check(Demand(axial=-n_ed, moment_major=m_y, moment_minor=0.0, shear_major=0.0,
                           shear_minor=0.0))  # fmt: skip
    n_rk = 5381.0 * 275.0
    lam_y = math.sqrt(n_rk / (math.pi**2 * 210000.0 * 83.56e6 / 5000.0**2))
    lam_z = math.sqrt(n_rk / (math.pi**2 * 210000.0 * 6.038e6 / 5000.0**2))
    chi_y, chi_z = ec3.chi(lam_y, "a"), ec3.chi(lam_z, "b")
    n_y, n_z = n_ed / (chi_y * n_rk), n_ed / (chi_z * n_rk)
    b_y = ratios["Lateral-torsional buckling (8.3.2)"]
    # Class 2 under this axial force: plastic factors, Cm = CmLT = 1, LTB-susceptible.
    k_yy = 1.0 + (min(lam_y, 1.0) - 0.2) * n_y
    k_zy = 1.0 - 0.1 * min(lam_z, 1.0) * n_z / 0.75
    assert ratios["Bending and compression (8.3.3, Eq. 8.88)"] == pytest.approx(n_y + k_yy * b_y)
    assert ratios["Bending and compression (8.3.3, Eq. 8.89)"] == pytest.approx(n_z + k_zy * b_y)
    assert ratios["Flexural buckling z (8.3.1)"] == pytest.approx(n_z)


def test_a_class_4_section_is_not_covered() -> None:
    plate = BuiltUpIShape(
        name="PG",
        A=1000.0 * 8.0 + 2 * 300.0 * 20.0,
        d=1040.0,
        bf=300.0,
        tw=8.0,
        tf=20.0,
        Ix=4.0e9,
        Iy=9.0e7,
        Zx=8.5e6,
        Zy=9.1e5,
        Sx=7.7e6,
        Sy=6.0e5,
        rx=400.0,
        ry=60.0,
        J=1.8e6,
        Cw=2.3e13,
    )
    check = ec3.check_member(
        plate,
        S275,
        Demand(axial=-500e3, moment_major=0.0, moment_minor=0.0, shear_major=0.0, shear_minor=0.0),
        length_x=4000.0,
        length_y=4000.0,
        length_ltb=4000.0,
        mpa=1.0,
        mm=1.0,
    )
    assert math.isinf(check.ratios["Class 4 section (EN 1993-1-5 not covered)"])


def test_circular_hollow_classification_and_curves() -> None:
    chs = RoundHSS(name="Pipe8STD", A=4.0e3, D=219.1, t=8.0, Ix=2.3e7, Z=2.8e5, S=2.1e5,
                   r=76.0, J=4.6e7)  # fmt: skip
    sec = ec3.section_of(chs)
    # d/t = 27.4 <= 50 eps^2 = 42.7 (S275): class 1; a pipe is hot finished: curve a.
    assert ec3.section_class(sec, 275.0, 275.0, 1e5, 0.0, 0.0) == 1
    assert ec3.buckling_curves(sec, 275.0, 1.0) == ("a", "a")
    assert not ec3.supported(object())
