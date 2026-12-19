"""ACI 318-19 concrete frame check against hand calculations from the clauses.

Source: hand calculation from ACI 318-19 (SI version, ACI 318M-19) clauses
22.2.2 (stress block, beta1), 22.4.2 (P0, phi Pn,max), Table 21.2.2 (phi),
Table 22.5.5.1 with 22.5.5.1.1 to 22.5.5.1.3 (Vc), 22.5.1.2 (section limit),
22.5.3.1 (sqrt(f'c) limit), 9.6.3.4 (Av,min), 22.7.4.1 and 22.7.2.1 (torsion
threshold), 9.6.1.2 (As,min), 9.3.3.1 (epsilon_t), 10.6.1.1 (column steel) and
22.4.3 (axial tension). Each expected value is written out below in N, mm and
MPa, then converted into the family the section is built in: SI (m, N, Pa),
US (in, kip, ksi) and metric technical (cm, kgf, kgf/cm2).

The sections are fibre clouds as the application builds them, with thin
layers of concrete and a zero-area fibre on each face, so the depths h and d
the check measures from the outermost fibres are the true ones. Where the
stress block depth a = beta1 c falls on a layer boundary the block is exact and
values agree to 1e-9; elsewhere a layer of t = 0.01 mm limits agreement to
t / a (2e-4 is used). The design curve the dialog reads interpolates between
120 sampled neutral axis depths; a value read between two samples is compared
to 1e-3 (1.6e-4 found) and must be on the safe side.

Units: the check writes the sqrt(f'c) expressions in MPa (the ``mpa`` factor)
and so applies the SI coefficients of ACI 318M-19 in every unit family. The
in-lb edition rounds its coefficients differently (2 sqrt(f'c) psi against 0.17
sqrt(f'c) MPa, 2.4 % apart); ``test_us_customary_vc_uses_the_si_coefficients``
pins that choice.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from opensees_studio.core.design.aci318 import (
    RcSection,
    ShearReinforcement,
    beam_checks,
    check_station,
    column_checks,
    concrete_shear,
    design_moment_capacity,
    interaction_curve,
    nominal_point,
    point_at_axial_force,
)
from opensees_studio.core.units import UnitSystem, force_scale, length_scale, stress_scale

FAMILIES = {
    "SI": UnitSystem.SI_M_N,
    "US": UnitSystem.US_IN_KIP,
    "MKS": UnitSystem.MKS_CM_KGF,
}
MM = UnitSystem.SI_MM_N
EXACT = 1e-9
LAYER = 2e-4
INTERPOLATED = 1e-3


class Family:
    """One mm, one N and one MPa in the family's units."""

    def __init__(self, units: UnitSystem) -> None:
        self.mm = length_scale(MM, units)
        self.n = force_scale(MM, units)
        self.mpa = stress_scale(MM, units)

    def force(self, newtons: float) -> float:
        return newtons * self.n

    def moment(self, n_mm: float) -> float:
        return n_mm * self.n * self.mm


def rect(
    fam: Family,
    b: float,
    h: float,
    layers: list[tuple[float, float]],
    *,
    fc: float = 28.0,
    fy: float = 420.0,
    es: float = 200000.0,
    t: float = 0.01,
    transverse: str = "tied",
) -> RcSection:
    """b x h (mm) in thin concrete layers along y, bar layers ``(d from +y face, As)``."""
    n = round(h / t)
    ys = h / 2.0 - (np.arange(n) + 0.5) * t
    conc = np.column_stack([ys, np.zeros(n), np.full(n, b * t)])
    faces = np.array([[y, z, 0.0] for y in (h / 2, -h / 2) for z in (b / 2, -b / 2)])
    conc = np.vstack([conc, faces])
    bars = np.array([[h / 2.0 - d, 0.0, area] for d, area in layers])
    return RcSection(
        concrete=conc * [fam.mm, fam.mm, fam.mm**2],
        bars=bars * [fam.mm, fam.mm, fam.mm**2],
        fc=fc * fam.mpa,
        fy=fy * fam.mpa,
        es=es * fam.mpa,
        mpa=fam.mpa,
        mm=fam.mm,
        transverse=transverse,  # type: ignore[arg-type]
    )


def hand_point(
    c: float,
    b: float,
    h: float,
    layers: list[tuple[float, float]],
    fc: float = 28.0,
    fy: float = 420.0,
    es: float = 200000.0,
) -> tuple[float, float, float]:
    """(Pn [N], Mn [N mm] about mid-depth, epsilon_t) for neutral axis depth c (mm)."""
    beta1 = min(0.85, max(0.65, 0.85 - 0.05 * (fc - 28.0) / 7.0))  # 22.2.2.4.3
    a = min(beta1 * c, h)  # 22.2.2.4.1
    cc = 0.85 * fc * b * a  # 22.2.2.4.1: 0.85 f'c over a
    pn, mn = cc, cc * (h / 2 - a / 2)
    strains = []
    for d, area in layers:
        eps = 0.003 * (c - d) / c  # 22.2.2.1 epsilon_cu = 0.003, 22.2.1.2 linear strain
        fs = max(-fy, min(fy, es * eps))  # 20.2.2.1 elastic-perfectly plastic
        if d <= a:
            fs -= 0.85 * fc  # the bar displaces block concrete
        pn += area * fs
        mn += area * fs * (h / 2 - d)
        strains.append(eps)
    return pn, mn, -min(strains)


def hand_phi(eps_t: float, spiral: bool = False, eps_ty: float = 420.0 / 200000.0) -> float:
    """Table 21.2.2."""
    low = 0.75 if spiral else 0.65
    if eps_t <= eps_ty:
        return low
    if eps_t >= eps_ty + 0.003:
        return 0.90
    return low + (0.90 - low) * (eps_t - eps_ty) / 0.003


# ── Column 400 x 600, bars in three layers ──────────────────────────────────
B, H = 400.0, 600.0
BAR = 510.0
COLUMN = [(60.0, 3 * BAR), (300.0, 2 * BAR), (540.0, 3 * BAR)]
AST = 8 * BAR
AG = B * H
T = 0.01


def on_layer(c_target: float) -> float:
    """The c nearest ``c_target`` whose block a = 0.85 c ends on a layer boundary."""
    return round(0.85 * c_target / T) * T / 0.85


@pytest.mark.parametrize("family", FAMILIES)
def test_squash_load_and_maximum_axial_strength(family: str) -> None:
    fam = Family(FAMILIES[family])
    for transverse, phi, factor in (("tied", 0.65, 0.80), ("spiral", 0.75, 0.85)):
        section = rect(fam, B, H, COLUMN, transverse=transverse)
        p0 = 0.85 * 28.0 * (AG - AST) + 420.0 * AST  # 22.4.2.2
        assert p0 == pytest.approx(7328496.0)
        assert section.p0 == pytest.approx(fam.force(p0), rel=EXACT)
        assert section.pn_max == pytest.approx(fam.force(factor * phi * p0), rel=EXACT)  # 22.4.2.1
        # The deepest neutral axis the curve samples reaches P0.
        deep = nominal_point(section, "y", 1.0, 50.0 * H * fam.mm)
        assert deep.pn == pytest.approx(fam.force(p0), rel=EXACT)
        assert deep.phi == phi
        out = check_station(
            section,
            {},
            pu=fam.force(0.6 * factor * phi * p0),
            m3=0,
            m2=0,
            v2=0,
            v3=0,
            t=0,
            shear=None,
        )
        axial = next(c for c in out.checks if c.name == "Axial compression")
        assert axial.ratio == pytest.approx(0.6, rel=EXACT)


@pytest.mark.parametrize("family", FAMILIES)
def test_axial_tension(family: str) -> None:
    fam = Family(FAMILIES[family])
    section = rect(fam, B, H, COLUMN)
    tu = 1.0e6
    out = check_station(section, {}, pu=-fam.force(tu), m3=0, m2=0, v2=0, v3=0, t=0, shear=None)
    assert out.checks[0].ratio == pytest.approx(tu / (0.9 * 420.0 * AST), rel=EXACT)  # 22.4.3


# Points of the interaction diagram: (name, epsilon_t aimed at, phi tied, phi spiral).
EPS_TY = 420.0 / 200000.0
POINTS = [
    ("balanced", EPS_TY, 0.65, 0.75),
    ("compression side of eps_ty", EPS_TY - 1e-4, 0.65, 0.75),
    ("transition side of eps_ty", EPS_TY + 1e-4, None, None),
    ("transition", EPS_TY + 0.0015, None, None),
    ("transition side of eps_ty + 0.003", EPS_TY + 0.003 - 1e-4, None, None),
    ("tension-controlled side", EPS_TY + 0.003 + 1e-4, 0.90, 0.90),
    ("tension-controlled", 0.008, 0.90, 0.90),
]


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize(("name", "eps_aim", "phi_tied", "phi_spiral"), POINTS)
def test_interaction_points_by_strain_compatibility(
    family: str, name: str, eps_aim: float, phi_tied: float | None, phi_spiral: float | None
) -> None:
    fam = Family(FAMILIES[family])
    c = on_layer(0.003 * 540.0 / (0.003 + eps_aim))  # c from the extreme bar strain
    pn, mn, eps_t = hand_point(c, B, H, COLUMN)
    assert eps_t == pytest.approx(eps_aim, rel=2e-4)
    for spiral, phi_fixed in ((False, phi_tied), (True, phi_spiral)):
        section = rect(fam, B, H, COLUMN, transverse="spiral" if spiral else "tied")
        point = nominal_point(section, "y", 1.0, c * fam.mm)
        assert point.pn == pytest.approx(fam.force(pn), rel=EXACT, abs=fam.force(1e-3))
        assert point.mn == pytest.approx(fam.moment(mn), rel=EXACT)
        assert point.eps_t == pytest.approx(eps_t, rel=EXACT)
        phi = hand_phi(eps_t, spiral)
        if phi_fixed is not None:
            assert phi == phi_fixed
        assert point.phi == pytest.approx(phi, rel=EXACT)


def test_balanced_and_transition_points_written_out() -> None:
    """The balanced point and a transition point with every number by hand (N, mm)."""
    # Balanced: c = 0.003 / (0.003 + 0.0021) 540 = 317.647 mm, a = 0.85 c = 270 mm.
    c = 0.003 / (0.003 + 0.0021) * 540.0
    assert 0.85 * c == pytest.approx(270.0)
    cc = 0.85 * 28.0 * 400.0 * 270.0  # 2 570 400 N at 300 - 135 = 165 mm above mid-depth
    top = 1530.0 * (420.0 - 0.85 * 28.0)  # 0.003 (c - 60) / c = 0.002433 > eps_ty: yields
    mid = 1020.0 * 200000.0 * 0.003 * (c - 300.0) / c  # elastic, 33.33 MPa, under the block
    bottom = -1530.0 * 420.0  # epsilon_t = eps_ty
    pn = cc + top + mid + bottom
    mn = cc * 165.0 + top * 240.0 - bottom * 240.0
    assert pn == pytest.approx(2567986.0, rel=1e-9)
    assert mn == pytest.approx(723824640.0, rel=1e-9)
    section = rect(Family(UnitSystem.SI_MM_N), B, H, COLUMN)
    point = nominal_point(section, "y", 1.0, c)
    assert (point.pn, point.mn, point.phi) == pytest.approx((pn, mn, 0.65), rel=EXACT)
    # Transition: epsilon_t = eps_ty + 0.0015 = 0.0036, phi = 0.65 + 0.25 x 0.5 = 0.775.
    assert hand_phi(0.0036) == pytest.approx(0.775)
    assert section.phi(0.0036) == pytest.approx(0.775, rel=EXACT)
    spiral = rect(Family(UnitSystem.SI_MM_N), B, H, COLUMN, transverse="spiral")
    assert spiral.phi(0.0036) == pytest.approx(0.825, rel=EXACT)  # 0.75 + 0.15 x 0.5


@pytest.mark.parametrize("family", FAMILIES)
def test_pure_bending_of_the_column(family: str) -> None:
    """Pn = 0: the neutral axis by bisection on the hand Pn(c)."""
    fam = Family(FAMILIES[family])
    low, high = 1.0, 600.0
    for _ in range(200):
        mid = 0.5 * (low + high)
        if hand_point(mid, B, H, COLUMN)[0] < 0.0:
            low = mid
        else:
            high = mid
    _, mn, eps_t = hand_point(low, B, H, COLUMN)
    section = rect(fam, B, H, COLUMN)
    point = point_at_axial_force(section, "y", 1.0, 0.0)
    assert point.mn == pytest.approx(fam.moment(mn), rel=LAYER)
    assert point.eps_t == pytest.approx(eps_t, rel=LAYER)
    assert point.phi == 0.90 and hand_phi(eps_t) == 0.90
    # The dialog's path: phi Mn at Pu = 0 read off the sampled curve, on the safe side.
    capacity, phi = design_moment_capacity(interaction_curve(section, "y"), 0.0, section, 1.0)
    assert phi == 0.90
    assert capacity <= fam.moment(0.9 * mn) * (1 + LAYER)
    assert capacity == pytest.approx(fam.moment(0.9 * mn), rel=INTERPOLATED)


@pytest.mark.parametrize("family", FAMILIES)
def test_flexure_ratio_at_sampled_points(family: str) -> None:
    """At a sampled neutral axis depth the dialog's ratio Mu / phi Mn is the hand one."""
    fam = Family(FAMILIES[family])
    section = rect(fam, B, H, COLUMN)
    curves = {"y": interaction_curve(section, "y"), "z": interaction_curve(section, "z")}
    sampled = np.geomspace(1e-4 * H, 50.0 * H, 120)  # the curve's neutral axis depths, mm
    for c_aim in (150.0, 245.0, 320.0):
        c = float(sampled[np.argmin(abs(sampled - c_aim))])
        pn, mn, eps_t = hand_point(c, B, H, COLUMN)
        phi = hand_phi(eps_t)
        out = check_station(
            section,
            curves,
            pu=fam.force(phi * pn),
            m3=fam.moment(0.5 * phi * mn),
            m2=0,
            v2=0,
            v3=0,
            t=0,
            shear=None,
        )
        flexure = next(x for x in out.checks if x.name == "Flexure M3 with axial force")
        assert flexure.ratio == pytest.approx(0.5, rel=LAYER)


@pytest.mark.parametrize("family", FAMILIES)
def test_biaxial_method_changes_at_a_tenth_of_fc_ag(family: str) -> None:
    fam = Family(FAMILIES[family])
    # A 2D fibre grid so both axes bend: 40 x 60 fibres plus the corner bars.
    ny, nz = 60, 40
    ys = (np.arange(ny) + 0.5) / ny * H - H / 2
    zs = (np.arange(nz) + 0.5) / nz * B - B / 2
    y, z = np.meshgrid(ys, zs, indexing="ij")
    conc = np.column_stack([y.ravel(), z.ravel(), np.full(y.size, AG / (ny * nz))])
    bars = np.array([[sy * 240.0, sz * 140.0, BAR] for sy in (1, -1) for sz in (1, -1)])
    section = RcSection(
        concrete=conc * [fam.mm, fam.mm, fam.mm**2],
        bars=bars * [fam.mm, fam.mm, fam.mm**2],
        fc=28.0 * fam.mpa,
        fy=420.0 * fam.mpa,
        es=200000.0 * fam.mpa,
        mpa=fam.mpa,
        mm=fam.mm,
    )
    curves = {"y": interaction_curve(section, "y"), "z": interaction_curve(section, "z")}
    limit = 0.1 * section.fc * section.gross_area  # 0.1 f'c Ag in the family's units
    for pu, method in ((limit * (1 - 1e-6), "load contour"), (limit * (1 + 1e-6), "reciprocal")):
        out = check_station(
            section,
            curves,
            pu=pu,
            m3=fam.moment(50e6),
            m2=fam.moment(30e6),
            v2=0,
            v3=0,
            t=0,
            shear=None,
        )
        biaxial = next(c for c in out.checks if c.name == "Biaxial bending")
        assert method in biaxial.detail
        if method == "load contour":
            m3, m2 = (
                next(c for c in out.checks if c.name == f"Flexure {k} with axial force")
                for k in ("M3", "M2")
            )
            assert biaxial.ratio == pytest.approx(m3.ratio + m2.ratio, rel=EXACT)


# ── Beam 300 x 500, three 20 mm bars at d = 440 mm ───────────────────────────
BW, HB, DB = 300.0, 500.0, 440.0
AS3 = 3 * math.pi * 20.0**2 / 4
BEAM = [(DB, AS3)]


def shear_ratio(fam: Family, section: RcSection, vu: float, pu: float, shear, lam=1.0) -> float:
    out = check_station(
        section,
        {},
        pu=fam.force(pu),
        m3=0,
        m2=0,
        v2=fam.force(vu),
        v3=0,
        t=0,
        shear=shear,
        lam=lam,
    )
    return next(c.ratio for c in out.checks if c.name == "Shear V2")


def stirrups(fam: Family, av: float, s: float, fyt: float = 420.0) -> ShearReinforcement:
    return ShearReinforcement(av=av * fam.mm**2, spacing=s * fam.mm, fyt=fyt * fam.mpa)


def vc_a(fc: float, nu: float, lam: float = 1.0) -> float:
    """Table 22.5.5.1 (a) with 22.5.5.1.1 and 22.5.5.1.2, N."""
    term = min(nu / (6.0 * BW * HB), 0.05 * fc)
    vc = (0.17 * lam * math.sqrt(fc) + term) * BW * DB
    return min(max(vc, 0.0), 0.42 * lam * math.sqrt(fc) * BW * DB)


def vc_c(fc: float, nu: float, d: float = DB, lam: float = 1.0) -> float:
    """Table 22.5.5.1 (c), lambda_s of 22.5.5.1.3, sqrt(f'c) <= 8.3 MPa (22.5.3.1), N."""
    lam_s = min(1.0, math.sqrt(2.0 / (1.0 + 0.004 * d)))
    rho_w = AS3 / (BW * d)
    root = min(math.sqrt(fc), 8.3)
    term = min(nu / (6.0 * BW * HB), 0.05 * fc)
    vc = (0.66 * lam * lam_s * rho_w ** (1 / 3) * root + term) * BW * d
    return min(max(vc, 0.0), 0.42 * lam * math.sqrt(fc) * BW * d)


def vs(av: float, s: float, fc: float = 28.0) -> float:
    """Av fyt d / s, at most 0.66 sqrt(f'c) bw d (22.5.1.2)."""
    return min(av * 420.0 * DB / s, 0.66 * math.sqrt(fc) * BW * DB)


SHEAR_CASES = [
    # (name, f'c, Nu [N], Av [mm2], s [mm], expected phi Vn [N])
    ("stirrups over Av,min (a)", 28.0, 0.0, 157.0, 150.0, 0.75 * (vc_a(28, 0) + vs(157, 150))),
    ("stirrups under Av,min (c)", 28.0, 0.0, 30.0, 150.0, 0.75 * (vc_c(28, 0) + vs(30, 150))),
    ("no stirrups (c)", 28.0, 0.0, None, None, 0.75 * vc_c(28, 0)),
    ("axial compression", 28.0, 500e3, 157.0, 150.0, 0.75 * (vc_a(28, 500e3) + vs(157, 150))),
    ("Nu/6Ag at 0.05 f'c", 20.0, 2000e3, 157.0, 150.0, 0.75 * (vc_a(20, 2e6) + vs(157, 150, 20))),
    ("0.42 sqrt(f'c) ceiling", 28.0, 2000e3, 157.0, 150.0, 0.75 * (vc_a(28, 2e6) + vs(157, 150))),
    ("axial tension", 28.0, -300e3, 157.0, 150.0, 0.75 * (vc_a(28, -3e5) + vs(157, 150))),
    ("tension, Vc = 0", 28.0, -1000e3, 157.0, 150.0, 0.75 * vs(157, 150)),
    ("Vs at 0.66 sqrt(f'c) bw d", 28.0, 0.0, 452.0, 75.0, 0.75 * (vc_a(28, 0) + vs(452, 75))),
    ("sqrt(f'c) at 8.3 MPa (c)", 80.0, 0.0, None, None, 0.75 * vc_c(80, 0)),
]


def test_shear_cases_hit_their_branches() -> None:
    """The cases above reach the branch their name says (all in N, mm)."""
    assert vc_a(20, 2e6) < 0.42 * math.sqrt(20) * BW * DB  # the 0.05 f'c cap binds alone
    assert 2e6 / (6 * BW * HB) > 0.05 * 20
    assert vc_a(28, 2e6) == pytest.approx(0.42 * math.sqrt(28) * BW * DB)
    assert vc_a(28, -1e6) == 0.0
    vs_max = 0.66 * math.sqrt(28) * BW * DB
    assert vs_max < 452 * 420 * DB / 75
    assert 30 / 150 < max(0.062 * math.sqrt(28), 0.35) * BW / 420 < 157 / 150  # 9.6.3.4
    assert math.sqrt(80) > 8.3
    # Equation (c) by hand: lambda_s = sqrt(2 / 2.76) = 0.85126, rho_w = 0.0071400.
    assert vc_c(28, 0) == pytest.approx(
        0.66 * 0.851257 * 0.0071400 ** (1 / 3) * math.sqrt(28) * BW * DB, rel=1e-5
    )


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize(("name", "fc", "nu", "av", "s", "phi_vn"), SHEAR_CASES)
def test_one_way_shear(family, name, fc, nu, av, s, phi_vn) -> None:
    fam = Family(FAMILIES[family])
    section = rect(fam, BW, HB, BEAM, fc=fc, t=0.1)
    shear = None if av is None else stirrups(fam, av, s)
    vu = 100e3
    assert shear_ratio(fam, section, vu, nu, shear) == pytest.approx(vu / phi_vn, rel=EXACT)


@pytest.mark.parametrize("family", FAMILIES)
def test_vc_changes_equation_at_av_min(family: str) -> None:
    """Av,min / s = 0.35 bw / fyt = 0.25 mm2/mm (9.6.3.4): (a) at and above, (c) below."""
    fam = Family(FAMILIES[family])
    section = rect(fam, BW, HB, BEAM, t=0.1)
    av_min = 0.35 * BW / 420.0 * 150.0  # 37.5 mm2 at 150 mm
    for av, expected in (
        (av_min * (1 + 1e-6), vc_a(28, 0)),
        (av_min * (1 - 1e-6), vc_c(28, 0)),
    ):
        vc = concrete_shear(section, "y", 0.0, stirrups(fam, av, 150.0))
        assert vc == pytest.approx(fam.force(expected), rel=EXACT)


@pytest.mark.parametrize("family", FAMILIES)
def test_size_effect_is_one_for_shallow_members(family: str) -> None:
    """lambda_s = sqrt(2 / (1 + 0.004 d)) <= 1: 1 for d up to 250 mm (22.5.5.1.3)."""
    fam = Family(FAMILIES[family])
    section = rect(fam, BW, 300.0, [(240.0, AS3)], t=0.1)
    rho_w = AS3 / (BW * 240.0)
    expected = 0.66 * rho_w ** (1 / 3) * math.sqrt(28.0) * BW * 240.0
    assert concrete_shear(section, "y", 0.0, None) == pytest.approx(fam.force(expected), rel=EXACT)


def test_us_customary_vc_uses_the_si_coefficients() -> None:
    """A 4 ksi beam: Vc = 0.17 sqrt(f'c [MPa]) bw d, 2.37 % over 2 sqrt(f'c [psi]) bw d."""
    fam = Family(UnitSystem.US_IN_KIP)
    b, h, d = 12.0, 20.0, 17.5  # in
    section = RcSection(
        concrete=np.array([[h / 2, b / 2, 0.0], [-h / 2, -b / 2, 0.0], [0.0, 0.0, b * h]]),
        bars=np.array([[h / 2 - d, 0.0, 3 * 0.79]]),
        fc=4.0,
        fy=60.0,
        es=29000.0,
        mpa=fam.mpa,
        mm=fam.mm,
    )
    vc = concrete_shear(section, "y", 0.0, ShearReinforcement(av=0.22, spacing=8.0, fyt=60.0))
    si_form = 0.17 * math.sqrt(4.0 * 6.894757) / 6.894757 * b * d  # kip
    psi_form = 2.0 * math.sqrt(4000.0) * b * d / 1000.0  # kip, ACI 318-19 in-lb 22.5.5.1
    assert vc == pytest.approx(si_form, rel=1e-6)
    assert vc / psi_form == pytest.approx(1.02366, rel=1e-5)


TORSION_CASES = [
    # (name, f'c, lambda, Nu [N])
    ("no axial force", 28.0, 1.0, 0.0),
    ("compression", 28.0, 1.0, 500e3),
    ("tension", 28.0, 1.0, -100e3),
    ("lightweight", 28.0, 0.75, 0.0),
    ("sqrt(f'c) at 8.3 MPa", 80.0, 1.0, 0.0),
]


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize(("name", "fc", "lam", "nu"), TORSION_CASES)
def test_torsion_threshold(family, name, fc, lam, nu) -> None:
    fam = Family(FAMILIES[family])
    section = rect(fam, BW, HB, BEAM, fc=fc, t=0.1)
    acp, pcp = BW * HB, 2 * (BW + HB)
    root = min(math.sqrt(fc), 8.3)  # 22.7.2.1
    tth = 0.083 * lam * root * acp**2 / pcp * math.sqrt(1 + nu / (0.33 * acp * lam * root))
    tu = 5e6  # N mm
    out = check_station(
        section,
        {},
        pu=fam.force(nu),
        m3=0,
        m2=0,
        v2=0,
        v3=0,
        t=fam.moment(tu),
        shear=None,
        lam=lam,
    )
    torsion = next(c for c in out.checks if c.name == "Torsion threshold")
    assert torsion.ratio == pytest.approx(tu / (0.75 * tth), rel=EXACT)  # 22.7.4.1, phi 0.75


@pytest.mark.parametrize("family", FAMILIES)
def test_torsion_in_strong_tension_needs_design(family: str) -> None:
    """1 + Nu / (0.33 Ag sqrt(f'c)) < 0: no threshold, a torsion moment needs design."""
    fam = Family(FAMILIES[family])
    section = rect(fam, BW, HB, BEAM, t=0.1)
    nu = -0.4 * BW * HB * math.sqrt(28.0)
    out = check_station(
        section, {}, pu=fam.force(nu), m3=0, m2=0, v2=0, v3=0, t=fam.moment(1e3), shear=None
    )
    assert next(c for c in out.checks if c.name == "Torsion threshold").ratio == math.inf
    assert out.notes


BEAM_CASES = [
    # (name, f'c, bottom bars As [mm2]); As,min = max(0.25 sqrt(f'c), 1.4) / fy bw d
    ("light steel, 1.4/fy governs", 28.0, 2 * 113.1),
    ("0.25 sqrt(f'c)/fy governs", 40.0, 2 * 113.1),
    ("three 20 mm bars", 28.0, AS3),
    ("heavy steel, epsilon_t under 0.004", 28.0, 6 * 490.9),
]


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize(("name", "fc", "area"), BEAM_CASES)
def test_beam_minimum_steel_and_strain_limit(family, name, fc, area) -> None:
    fam = Family(FAMILIES[family])
    section = rect(fam, BW, HB, [(DB, area)], fc=fc, t=0.01)
    checks = {c.name: c.ratio for c in beam_checks(section, "y")}
    as_min = max(0.25 * math.sqrt(fc) / 420.0, 1.4 / 420.0) * BW * DB  # 9.6.1.2
    assert checks["Minimum flexural steel (+)"] == pytest.approx(as_min / area, rel=EXACT)
    assert "Minimum flexural steel (-)" not in checks  # no bars on the top half
    # Singly reinforced, bars yielding: a = As fy / (0.85 f'c b), c = a / beta1.
    beta1 = min(0.85, max(0.65, 0.85 - 0.05 * (fc - 28.0) / 7.0))
    c = area * 420.0 / (0.85 * fc * BW) / beta1
    eps_t = 0.003 * (DB - c) / c
    assert eps_t > 420.0 / 200000.0  # the assumption that the bars yield
    assert checks["Net tensile strain εt ≥ 0.004"] == pytest.approx(0.004 / eps_t, rel=LAYER)
    if name.startswith("heavy"):
        assert eps_t < 0.004
    else:
        assert eps_t > 0.004


@pytest.mark.parametrize("family", FAMILIES)
def test_tension_controlled_beam_flexure(family: str) -> None:
    """phi Mn = 0.9 As fy (d - a/2) at Pu = 0, read by the dialog off the sampled curve."""
    fam = Family(FAMILIES[family])
    section = rect(fam, BW, HB, BEAM)
    a = AS3 * 420.0 / (0.85 * 28.0 * BW)  # 55.44 mm
    c = a / 0.85
    assert 0.003 * (DB - c) / c > EPS_TY + 0.003  # tension-controlled: phi = 0.90
    phi_mn = 0.9 * AS3 * 420.0 * (DB - a / 2)
    exact = point_at_axial_force(section, "y", 1.0, 0.0)
    assert 0.9 * exact.mn == pytest.approx(fam.moment(phi_mn), rel=LAYER)
    capacity, phi = design_moment_capacity(interaction_curve(section, "y"), 0.0, section, 1.0)
    assert phi == 0.90
    assert capacity <= fam.moment(phi_mn) * (1 + LAYER)
    assert capacity == pytest.approx(fam.moment(phi_mn), rel=INTERPOLATED)


@pytest.mark.parametrize("family", FAMILIES)
def test_column_longitudinal_steel_limits(family: str) -> None:
    """10.6.1.1: 0.01 Ag <= Ast <= 0.08 Ag, one case on each side of each limit."""
    fam = Family(FAMILIES[family])
    for rho, low_ok, high_ok in (
        (0.0099, False, True),
        (0.0101, True, True),
        (0.0799, True, True),
        (0.0801, True, False),
    ):
        area = rho * AG / 2
        section = rect(fam, B, H, [(60.0, area), (540.0, area)], t=0.1)
        checks = {c.name: c.ratio for c in column_checks(section)}
        assert checks["Minimum longitudinal steel"] == pytest.approx(0.01 / rho, rel=EXACT)
        assert checks["Maximum longitudinal steel"] == pytest.approx(rho / 0.08, rel=EXACT)
        assert (checks["Minimum longitudinal steel"] <= 1.0) is low_ok
        assert (checks["Maximum longitudinal steel"] <= 1.0) is high_ok


@pytest.mark.parametrize("family", FAMILIES)
def test_stirrup_yield_strength_limit(family: str) -> None:
    """fyt in Vs is at most 420 MPa (22.5.3.3, Table 20.2.2.4(a)); Av,min takes fyt as given."""
    fam = Family(FAMILIES[family])
    section = rect(fam, BW, HB, BEAM, t=0.1)
    vu = 100e3
    shear = stirrups(fam, 157.0, 150.0, fyt=500.0)
    phi_vn = 0.75 * (vc_a(28, 0) + 157.0 * 420.0 * DB / 150.0)
    assert shear_ratio(fam, section, vu, 0.0, shear) == pytest.approx(vu / phi_vn, rel=EXACT)
