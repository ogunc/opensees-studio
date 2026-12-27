"""Design → Footings against hand calculations from the clauses of ACI 318-19.

Isolated footings (:mod:`opensees_studio.core.design.footing`), combined footings
(:mod:`opensees_studio.core.design.combined_footing`) and the service that feeds
them from the project's units (:mod:`opensees_studio.services.footings`).

No published worked example is used: every expected value is a hand
calculation written out below from the clauses (ACI 318-19 13.2.7.1, 13.2.7.2,
13.3.1.2, 13.3.3.3, 21.2.2, 22.2, 22.5.5.1, 22.6.5.2, 8.4.4.2.3, 22.8.3.2,
24.4.3.2, 25.4.2.3, 25.4.10.1, 7.7.2.3) and from the statics of a rigid footing
on a compression-only soil (the kern, the closed form of one-way eccentricity
outside it, overturning and sliding). The only numerical solution of the
application, two-way eccentricity outside the kern, is checked by equilibrium
against an independent fine integration.

Every boundary of the check (kern ``e = L/6``, the 50 % contact, overturning
FS = 1.5, sliding FS = 1.5, q,max = qa, d = 150 mm, spacing = 450 mm, the side
count of αs, fy = 420 MPa) is put through the service in every unit system of
the application (SI, US and metric technical), written as a user would.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from opensees_studio.core import Node, StaticCase, UnitSystem
from opensees_studio.core.design.combined_footing import (
    CombinedColumn,
    CombinedFooting,
    CombinedFootingDesign,
    CombinedLoad,
    FootingColumn,
    check_combined_footing,
)
from opensees_studio.core.design.footing import (
    Footing,
    FootingDesign,
    FootingLoad,
    check_footing,
    soil_pressure,
)
from opensees_studio.core.design.settings import ConcreteDesign, DesignLoadSet, DesignSettings
from opensees_studio.core.units import force_scale, length_scale, stress_scale
from opensees_studio.services.footings import check_combined_footings, check_footings
from opensees_studio.services.results import StaticResults
from tests.unit.test_direct_analysis import _portal

REL = 1e-6
SI = UnitSystem.SI_MM_N
#: SI, US and metric technical, each with a large and a small unit.
FAMILIES = list(UnitSystem)


# ───────────────────────────── hand formulas ─────────────────────────────
def lam_s(d: float) -> float:
    """22.5.5.1.3: λs = √(2 / (1 + d/250)) ≤ 1 (d in mm)."""
    return min(math.sqrt(2.0 / (1.0 + d / 250.0)), 1.0)


def phi_vc_one_way(steel: float, b: float, d: float, fc: float, lam: float = 1.0) -> float:
    """22.5.5.1 (c) with no axial force, capped by 22.5.5.1.1; φ = 0.75 (21.2.1)."""
    rho = steel / (b * d)
    vc = 0.66 * lam_s(d) * lam * rho ** (1.0 / 3.0) * math.sqrt(fc)
    return 0.75 * min(vc, 0.42 * lam * math.sqrt(fc)) * b * d


def vc_two_way(beta: float, alpha_s: float, b0: float, d: float, fc: float) -> tuple[float, str]:
    """22.6.5.2: the least of (a), (b) and (c), times λs λ √f'c; and which governs."""
    options = {
        "a": 0.33,
        "b": 0.17 * (1.0 + 2.0 / beta),
        "c": 0.083 * (2.0 + alpha_s * d / b0),
    }
    key = min(options, key=options.__getitem__)
    return options[key] * lam_s(d) * math.sqrt(fc), key


def beta_1(fc: float) -> float:
    """22.2.2.4.3."""
    return max(0.65, min(0.85, 0.85 - 0.05 * (fc - 28.0) / 7.0))


def phi_mn(steel: float, b: float, d: float, fc: float, fy: float) -> tuple[float, float]:
    """22.2 rectangular stress block, φ from εt (Table 21.2.2, Es = 200 GPa)."""
    a = steel * fy / (0.85 * fc * b)
    c = a / beta_1(fc)
    eps_t = 0.003 * (d - c) / c
    eps_ty = fy / 200_000.0
    if eps_t >= eps_ty + 0.003:
        phi = 0.90
    elif eps_t <= eps_ty:
        phi = 0.65
    else:
        phi = 0.65 + 0.25 * (eps_t - eps_ty) / 0.003
    return phi * steel * fy * (d - a / 2.0), phi


def as_required(mu: float, b: float, d: float, fc: float, fy: float) -> float:
    """As with 0.9 Mn = Mu: Mu = 0.9 As fy (d - As fy / (1.7 f'c b)), solved for As."""
    # 0.9 fy² / (1.7 fc b) As² - 0.9 fy d As + Mu = 0, the smaller root.
    qa = 0.9 * fy**2 / (1.7 * fc * b)
    qb = -0.9 * fy * d
    return (-qb - math.sqrt(qb * qb - 4.0 * qa * mu)) / (2.0 * qa)


def rho_min(fy: float) -> float:
    """Table 24.4.3.2."""
    return 0.0020 if fy < 420.0 else max(0.0018 * 420.0 / fy, 0.0014)


def ld(db: float, fc: float, fy: float) -> float:
    """Table 25.4.2.3 (ψt = ψe = 1), ψg of Table 25.4.2.5, ≥ 300 mm (25.4.2.1)."""
    psi_g = 1.0 if fy <= 420.0 else (1.15 if fy <= 550.0 else 1.3)
    k = 2.1 if db <= 20.0 else 1.7  # No. 19 and smaller, No. 22 and larger
    return max(fy * psi_g / (k * math.sqrt(fc)) * db, 300.0)


def bar_area(db: float) -> float:
    return math.pi * db**2 / 4.0


def ratio(result, name: str) -> float:  # type: ignore[no-untyped-def]
    return result.ratio(name)


# ───────────────────────────── the base footing ─────────────────────────────
#: 2 m square, 500 mm, 400 mm column, f'c 28, Grade 420, 16 mm at 200 both ways.
BASE = Footing(
    length_x=2000.0, width_y=2000.0, thickness=500.0, cx=400.0, cy=400.0,
    fc=28.0, fy=420.0, cover=75.0,
    bar_x_diameter=16.0, bar_x_spacing=200.0, bar_y_diameter=16.0, bar_y_spacing=200.0,
    concrete_weight=23.6e-6, soil_weight=18.0e-6, bearing_allowable=0.25,
)  # fmt: skip
PU = 1.0e6
"""Factored column load, N."""


def down(p: float, mx: float = 0.0, my: float = 0.0, hx: float = 0.0) -> FootingLoad:
    """A support reaction (on the structure): up by ``p``, the footing takes it reversed."""
    return FootingLoad(force=(-hx, 0.0, p), moment=(-mx, -my, 0.0), label="L")


def test_concentric_footing_every_strength_check() -> None:
    f = BASE
    result = check_footing(f, [], [down(PU)])
    dx = 500.0 - 75.0 - 8.0  # bottom layer
    dy = 500.0 - 75.0 - 16.0 - 8.0  # on top of it
    q = PU / (2000.0 * 2000.0)
    As = bar_area(16.0) * 2000.0 / 200.0

    # One-way shear at d from the face (22.5.5.1), each direction.
    vu_x = q * 2000.0 * (1000.0 - 200.0 - dx)
    vu_y = q * 2000.0 * (1000.0 - 200.0 - dy)
    assert ratio(result, "One-way shear (X direction)") == pytest.approx(
        vu_x / phi_vc_one_way(As, 2000.0, dx, 28.0), rel=REL
    )
    assert ratio(result, "One-way shear (Y direction)") == pytest.approx(
        vu_y / phi_vc_one_way(As, 2000.0, dy, 28.0), rel=REL
    )
    assert lam_s(dx) < 1.0  # d > 250 mm: the size effect acts

    # Flexure at the face (13.2.7.1): Mu = q B (L/2 - c/2)² / 2.
    mu = q * 2000.0 * 800.0**2 / 2.0
    for name, d in (("Flexure (X bars)", dx), ("Flexure (Y bars)", dy)):
        strength, phi = phi_mn(As, 2000.0, d, 28.0, 420.0)
        assert phi == 0.90
        assert ratio(result, name) == pytest.approx(mu / strength, rel=REL)

    # Two-way shear at d/2 (22.6.5.2): square column, (a) governs.
    d = (dx + dy) / 2.0
    b0 = 4.0 * (400.0 + d)
    vu = (PU - q * (400.0 + d) ** 2) / (b0 * d)
    vc, which = vc_two_way(1.0, 40.0, b0, d, 28.0)
    assert which == "a"
    assert ratio(result, "Two-way shear (punching)") == pytest.approx(vu / (0.75 * vc), rel=REL)
    check = next(c for c in result.checks if c.name == "Two-way shear (punching)")
    assert "αs = 40" in check.value

    # Bearing (22.8.3.2): A2/A1 large, √ capped at 2, φ = 0.65.
    assert ratio(result, "Bearing on the footing") == pytest.approx(
        PU / (0.65 * 0.85 * 28.0 * 400.0**2 * 2.0), rel=REL
    )
    # Minimum depth 13.3.1.2, minimum steel 24.4.3.2, spacing 7.7.2.3.
    assert ratio(result, "Minimum depth") == pytest.approx(150.0 / dy, rel=REL)
    assert ratio(result, "Minimum steel (X bars)") == pytest.approx(
        0.0018 * 2000.0 * 500.0 / As, rel=REL
    )
    assert ratio(result, "Bar spacing") == pytest.approx(200.0 / 450.0, rel=REL)
    # Development (25.4.2.3) past the face: L/2 - c/2 - cover.
    assert ratio(result, "Development (X bars)") == pytest.approx(
        ld(16.0, 28.0, 420.0) / (1000.0 - 200.0 - 75.0), rel=REL
    )


def test_service_soil_checks_of_a_concentric_footing() -> None:
    p = 700.0e3
    result = check_footing(BASE, [down(p)], [])
    weight = 2000.0 * 2000.0 * 500.0 * 23.6e-6
    n = p + weight
    assert result.q_max == pytest.approx(n / 4.0e6, rel=REL)
    assert ratio(result, "Soil bearing") == pytest.approx(n / 4.0e6 / 0.25, rel=REL)
    assert ratio(result, "Soil contact") == pytest.approx(0.5, rel=REL)
    assert ratio(result, "Overturning about Y") == 0.0
    assert ratio(result, "Sliding") == 0.0
    # A pull larger than the weight: uplift.
    lifted = check_footing(BASE, [down(-weight * 1.01)], [])
    assert ratio(lifted, "Uplift of the footing") == math.inf


def test_one_way_shear_without_size_effect_and_phi_in_transition() -> None:
    # h = 300: d < 250 mm, λs = 1; 25 mm at 100 mm along X: εt between εty and εty + 0.003.
    f = replace(BASE, thickness=300.0, bar_x_diameter=25.0, bar_x_spacing=100.0)
    result = check_footing(f, [], [down(PU)])
    dx = 300.0 - 75.0 - 12.5
    As = bar_area(25.0) * 2000.0 / 100.0
    assert lam_s(dx) == 1.0
    q = PU / 4.0e6
    assert ratio(result, "One-way shear (X direction)") == pytest.approx(
        q * 2000.0 * (800.0 - dx) / phi_vc_one_way(As, 2000.0, dx, 28.0), rel=REL
    )
    strength, phi = phi_mn(As, 2000.0, dx, 28.0, 420.0)
    assert 0.65 < phi < 0.90
    check = next(c for c in result.checks if c.name == "Flexure (X bars)")
    assert check.ratio == pytest.approx(q * 2000.0 * 800.0**2 / 2.0 / strength, rel=REL)
    assert f"φ = {phi:.2f}" in check.value


def test_two_way_shear_beta_and_alpha_s_governing() -> None:
    d = (417.0 + 401.0) / 2.0
    # 300 x 900 column: β = 3, (b) governs.
    f = replace(BASE, cx=300.0, cy=900.0)
    result = check_footing(f, [], [down(PU)])
    b1, b2 = 300.0 + d, 900.0 + d
    b0 = 2.0 * (b1 + b2)
    vc, which = vc_two_way(3.0, 40.0, b0, d, 28.0)
    assert which == "b"
    vu = (PU - PU / 4.0e6 * b1 * b2) / (b0 * d)
    assert ratio(result, "Two-way shear (punching)") == pytest.approx(vu / (0.75 * vc), rel=REL)

    # A 2 m column on a 5 m footing: b0/d > 20, (c) governs.
    f = replace(BASE, length_x=5000.0, width_y=5000.0, cx=2000.0, cy=2000.0)
    load = 8.0e6
    result = check_footing(f, [], [down(load)])
    b0 = 4.0 * (2000.0 + d)
    vc, which = vc_two_way(1.0, 40.0, b0, d, 28.0)
    assert which == "c"
    vu = (load - load / 25.0e6 * (2000.0 + d) ** 2) / (b0 * d)
    assert ratio(result, "Two-way shear (punching)") == pytest.approx(vu / (0.75 * vc), rel=REL)


def test_punching_with_moment_transfer_on_an_interior_perimeter() -> None:
    m = 100.0e6  # 100 kN·m about Y
    result = check_footing(BASE, [], [down(PU, my=m)])
    d = (417.0 + 401.0) / 2.0
    b1 = b2 = 400.0 + d
    b0 = 4.0 * b1
    # The linear part of the pressure cancels over the centred perimeter.
    vu = (PU - PU / 4.0e6 * b1 * b2) / (b0 * d)
    # 8.4.4.2.2: γv = 1 - 1 / (1 + (2/3) √(b1/b2)); R8.4.4.2.3: Jc and c = b1/2.
    gamma_v = 1.0 - 1.0 / (1.0 + 2.0 / 3.0 * math.sqrt(b1 / b2))
    jc = d * b1**3 / 6.0 + b1 * d**3 / 6.0 + d * b2 * b1**2 / 2.0
    vu += gamma_v * m * (b1 / 2.0) / jc
    vc, _which = vc_two_way(1.0, 40.0, b0, d, 28.0)
    assert ratio(result, "Two-way shear (punching)") == pytest.approx(vu / (0.75 * vc), rel=REL)
    # One-way shear on the heavy side, inside the kern: q = N/A + M x / I.
    dx = 417.0
    i_y = 2000.0 * 2000.0**3 / 12.0
    x0 = 200.0 + dx
    vu_x = PU / 4.0e6 * 2000.0 * (1000.0 - x0) + m / i_y * 2000.0 * (1000.0**2 - x0**2) / 2.0
    As = bar_area(16.0) * 10.0
    assert ratio(result, "One-way shear (X direction)") == pytest.approx(
        vu_x / phi_vc_one_way(As, 2000.0, dx, 28.0), rel=REL
    )


def _edge_punching(offset: float, d: float) -> tuple[float, float]:
    """(vu, b0) of a 400 mm column whose +X side of the perimeter is at the edge or out."""
    hx = 1000.0
    b = 400.0 + d
    x0, x1 = offset - b / 2.0, min(offset + b / 2.0, hx)
    b0 = b + 2.0 * (x1 - x0)
    # One-way eccentricity outside the kern: contact length lc = 3 (L/2 - e),
    # q,max = 2N / (B lc), q(x) = q,max (x - (hx - lc)) / lc.
    lc = 3.0 * (hx - offset)
    q_max = 2.0 * PU / (2000.0 * lc)
    start = hx - lc
    inside = q_max / lc * ((x1 - start) ** 2 - (x0 - start) ** 2) / 2.0 * b
    return (PU - inside) / (b0 * d), b0


def test_edge_punching_alpha_s_30() -> None:
    d = (417.0 + 401.0) / 2.0
    f = replace(BASE, offset_x=600.0)
    result = check_footing(f, [], [down(PU)])
    vu, b0 = _edge_punching(600.0, d)
    vc, which = vc_two_way(1.0, 30.0, b0, d, 28.0)
    assert which == "a"
    check = next(c for c in result.checks if c.name == "Two-way shear (punching)")
    assert check.ratio == pytest.approx(vu / (0.75 * vc), rel=REL)
    assert "αs = 30" in check.value


def test_short_direction_band_and_minimum_steel_by_grade() -> None:
    # 3 m by 2 m: the Y bars are the short direction (13.3.3.3).
    f = replace(BASE, length_x=3000.0)
    result = check_footing(f, [], [down(PU)])
    dy = 401.0
    q = PU / 6.0e6
    mu = q * 3000.0 * (1000.0 - 200.0) ** 2 / 2.0
    need = max(as_required(mu, 3000.0, dy, 28.0, 420.0), 0.0018 * 3000.0 * 500.0)
    beta = 1.5
    as_y = bar_area(16.0) * 3000.0 / 200.0
    assert ratio(result, "Short-direction band (Y bars)") == pytest.approx(
        need * 2.0 / (beta + 1.0) / (as_y * 2000.0 / 3000.0), rel=REL
    )
    # Table 24.4.3.2 below and above Grade 420, and ψg = 1.15 of Grade 550 (25.4.2.5).
    for fy in (280.0, 500.0):
        g = check_footing(replace(BASE, fy=fy, bar_x_diameter=25.0), [], [])
        As = bar_area(25.0) * 10.0
        assert ratio(g, "Minimum steel (X bars)") == pytest.approx(
            rho_min(fy) * 2000.0 * 500.0 / As, rel=REL
        )
        assert ratio(g, "Development (X bars)") == pytest.approx(
            ld(25.0, 28.0, fy) / 725.0, rel=REL
        )


def test_a_steel_column_on_a_plate_measures_shear_from_halfway_to_the_plate_edge() -> None:
    # 300 mm steel column on a 500 mm plate: the critical section for moment is
    # halfway, 400 mm wide (13.2.7.1), and shear is measured from it (13.2.7.2).
    f = replace(BASE, cx=500.0, cy=500.0, flex_cx=400.0, flex_cy=400.0)
    result = check_footing(f, [], [down(PU)])
    reference = check_footing(BASE, [], [down(PU)])
    for name in (
        "One-way shear (X direction)",
        "One-way shear (Y direction)",
        "Two-way shear (punching)",
        "Flexure (X bars)",
        "Flexure (Y bars)",
    ):
        assert ratio(result, name) == pytest.approx(ratio(reference, name), rel=REL), name
    # Bearing still on the plate (A1 = 500²).
    assert ratio(result, "Bearing on the footing") == pytest.approx(
        PU / (0.65 * 0.85 * 28.0 * 500.0**2 * 2.0), rel=REL
    )


# ───────────────────────────── soil pressure ─────────────────────────────
def test_pressure_inside_the_kern_and_on_its_line() -> None:
    n, length, width = 1.0e6, 2000.0, 3000.0
    for ex, ey in ((100.0, 150.0), (length / 12.0, width / 12.0), (length / 6.0, 0.0)):
        p = soil_pressure(length, width, n, ex, ey)
        assert p is not None
        # q = N/A (1 ± 6 ex/L ± 6 ey/B)
        q_max = n / (length * width) * (1.0 + 6.0 * ex / length + 6.0 * ey / width)
        q_min = n / (length * width) * (1.0 - 6.0 * ex / length - 6.0 * ey / width)
        assert p.q_max == pytest.approx(q_max, rel=REL)
        assert float(p.at(-length / 2.0, -width / 2.0)) == pytest.approx(q_min, abs=1e-15)
        assert p.contact() == pytest.approx(1.0, rel=REL)


def test_pressure_outside_the_kern_one_way_and_either_side_of_e_l6() -> None:
    n, length, width = 1.0e6, 2000.0, 1500.0
    for e in (length / 4.0, length / 3.0, -length / 4.0):
        p = soil_pressure(length, width, n, e, 0.0)
        assert p is not None
        lc = 3.0 * (length / 2.0 - abs(e))
        assert p.q_max == pytest.approx(2.0 * n / (width * lc), rel=REL)
        assert p.contact() == pytest.approx(lc / length, rel=REL)
    # Continuous across e = L/6: q,max = 2N/A on both sides of the line.
    for e in (length / 6.0 * (1.0 - 1e-12), length / 6.0, length / 6.0 * (1.0 + 1e-12)):
        p = soil_pressure(length, width, n, e, 0.0)
        assert p is not None
        assert p.q_max == pytest.approx(2.0 * n / (length * width), rel=1e-9)
        assert p.contact() == pytest.approx(1.0, rel=1e-9)
    assert soil_pressure(length, width, n, length / 2.0, 0.0) is None


def test_two_way_eccentricity_outside_the_kern_is_in_equilibrium() -> None:
    # Solved numerically by the application; checked by an independent fine
    # integration of its plane: the soil force and its moments are N, N ex, N ey.
    n, length, width = 1.0e6, 2000.0, 1500.0
    ex, ey = length / 5.0, width / 7.0
    p = soil_pressure(length, width, n, ex, ey)
    assert p is not None
    k = 1200
    xs = -length / 2.0 + (np.arange(k) + 0.5) * length / k
    ys = -width / 2.0 + (np.arange(k) + 0.5) * width / k
    x, y = np.meshgrid(xs, ys, indexing="ij")
    q = np.maximum(p.a + p.b * x + p.c * y, 0.0)
    da = length * width / k**2
    force = q.sum() * da
    assert force == pytest.approx(n, rel=2e-4)
    assert (q * x).sum() * da / force == pytest.approx(ex, rel=2e-3)
    assert (q * y).sum() * da / force == pytest.approx(ey, rel=2e-3)
    assert p.contact() == pytest.approx(float((q > 0.0).mean()), abs=2e-3)
    assert p.contact() < 1.0


def test_contact_just_under_half_is_ng() -> None:
    # Contact 49.7 %: e = L/2 - 0.497 L/3. The grid of cells read it as 50 %.
    length = 2000.0
    for share, ng in ((0.497, True), (0.5, False), (0.503, False)):
        e = length / 2.0 - share * length / 3.0
        p = soil_pressure(length, 2000.0, 1.0e6, e, 0.0)
        assert p is not None
        assert p.contact() == pytest.approx(share, rel=1e-12)
        f = replace(BASE, fs_overturning=1.0)
        weight = 2000.0**2 * 500.0 * 23.6e-6
        n = 1.0e6
        load = down(n - weight, my=n * e / 1.0)
        result = check_footing(f, [load], [])
        assert (ratio(result, "Soil contact") > 1.0) is ng
        assert ratio(result, "Soil contact") == pytest.approx(0.5 / share, rel=1e-12)


def test_overturning_and_sliding_by_hand() -> None:
    f = replace(BASE, pedestal_height=600.0, soil_cover=400.0)
    p, h, m = 500.0e3, 40.0e3, 60.0e6
    result = check_footing(f, [down(p, my=m, hx=h)], [])
    weight = (
        2000.0**2 * 500.0 * 23.6e-6
        + 400.0**2 * 600.0 * 23.6e-6
        + (2000.0**2 - 400.0**2) * 400.0 * 18.0e-6
    )
    n = p + weight
    moment = m + h * (600.0 + 500.0)  # the horizontal force down to the underside
    fs_ot = n * 1000.0 / moment
    assert ratio(result, "Overturning about Y") == pytest.approx(1.5 / fs_ot, rel=REL)
    fs_sl = 0.45 * n / h
    assert ratio(result, "Sliding") == pytest.approx(1.5 / fs_sl, rel=REL)
    e = moment / n
    assert e < 2000.0 / 6.0
    assert result.q_max == pytest.approx(n / 4.0e6 * (1.0 + 6.0 * e / 2000.0), rel=REL)


# ───────────────────────────── combined footing ─────────────────────────────
#: 6 m by 2 m, 508 mm (d = 425 mm along X), two 400 mm columns at x = ±2 m.
COMBINED = CombinedFooting(
    length_x=6000.0, width_y=2000.0, thickness=508.0,
    columns=(
        FootingColumn(x=-2000.0, y=0.0, cx=400.0, cy=400.0, label="A"),
        FootingColumn(x=2000.0, y=0.0, cx=400.0, cy=400.0, label="B"),
    ),
    fc=28.0, fy=420.0, cover=75.0,
    bar_x_diameter=16.0, bar_x_spacing=200.0, bar_y_diameter=16.0, bar_y_spacing=200.0,
    top_bar_diameter=16.0, top_bar_spacing=200.0, bearing_allowable=0.2,
)  # fmt: skip


def _pair(p: float) -> CombinedLoad:
    return CombinedLoad((down(p), down(p)), "L")


def test_combined_footing_beam_transverse_punching_by_hand() -> None:
    p = 800.0e3
    result = check_combined_footing(COMBINED, [_pair(600.0e3)], [_pair(p)])
    w = 2.0 * p / 6000.0  # uniform line load from the soil, N/mm
    d_bot = 508.0 - 75.0 - 8.0  # 425
    d_y = 508.0 - 75.0 - 16.0 - 8.0  # 409
    d_top = 508.0 - 75.0 - 8.0
    As = bar_area(16.0) * 2000.0 / 200.0

    # Statics along X: the cantilever to the outer face, and the hog at mid-span.
    sag = w * 800.0**2 / 2.0
    hog = -(w * 3000.0**2 / 2.0 - p * 2000.0)
    assert hog == pytest.approx(500.0 * p)
    assert ratio(result, "Flexure, bottom (X bars)") == pytest.approx(
        sag / phi_mn(As, 2000.0, d_bot, 28.0, 420.0)[0], rel=REL
    )
    assert ratio(result, "Flexure, top (X bars)") == pytest.approx(
        hog / phi_mn(As, 2000.0, d_top, 28.0, 420.0)[0], rel=REL
    )
    # One-way shear at d from each face: inner side (hogging, top bars) and outer.
    s_in = -2000.0 + 200.0 + d_bot
    v_in = abs(w * (s_in + 3000.0) - p)
    s_out = -2000.0 - 200.0 - d_bot
    v_out = w * (s_out + 3000.0)
    cap_in = phi_vc_one_way(As, 2000.0, d_top, 28.0)
    cap_out = phi_vc_one_way(As, 2000.0, d_bot, 28.0)
    assert ratio(result, "One-way shear (X direction)") == pytest.approx(
        max(v_in / cap_in, v_out / cap_out), rel=REL
    )
    # Transverse beam c + d wide, cantilever B/2 - c/2.
    band = 400.0 + d_y
    mu_t = p / 2000.0 * 800.0**2 / 2.0
    assert ratio(result, "Transverse flexure under the columns (Y bars)") == pytest.approx(
        mu_t / phi_mn(bar_area(16.0) * band / 200.0, band, d_y, 28.0, 420.0)[0], rel=REL
    )
    # Punching of an interior column.
    d = (d_bot + d_y) / 2.0
    b0 = 4.0 * (400.0 + d)
    vu = (p - p / 6.0e6 * (400.0 + d) ** 2) / (b0 * d)
    vc, _which = vc_two_way(1.0, 40.0, b0, d, 28.0)
    assert ratio(result, "Two-way shear (punching)") == pytest.approx(vu / (0.75 * vc), rel=REL)
    # Bearing, √(A2/A1) = 2.
    assert ratio(result, "Bearing on the footing") == pytest.approx(
        p / (0.65 * 0.85 * 28.0 * 400.0**2 * 2.0), rel=REL
    )
    # Long bottom bars past the outer face with As,req / As,prov (25.4.10.1).
    need = as_required(sag, 2000.0, d_bot, 28.0, 420.0)
    ld_eff = max(ld(16.0, 28.0, 420.0) * need / As, 300.0)
    assert ratio(result, "Development (X bars)") == pytest.approx(ld_eff / 725.0, rel=REL)
    assert ratio(result, "Development (Y bars)") == pytest.approx(
        ld(16.0, 28.0, 420.0) / 725.0, rel=REL
    )
    # Soil: the service resultant is concentric.
    n = 1.2e6 + 6000.0 * 2000.0 * 508.0 * 23.6e-6
    assert ratio(result, "Soil bearing") == pytest.approx(n / 12.0e6 / 0.2, rel=REL)


# ───────────────────────────── every unit system ─────────────────────────────
def _scale(units: UnitSystem) -> tuple[float, float, float]:
    """(mm, N, MPa) in the project's units: what one of each is worth there."""
    return (
        1.0 / length_scale(units, SI),
        1.0 / force_scale(units, SI),
        1.0 / stress_scale(units, SI),
    )


def _project(units: UnitSystem, row: tuple[float, ...], x2: float = 0.0):  # type: ignore[no-untyped-def]
    """A 3D project in ``units`` with supports 1 and 2 and one case of ``row`` reactions."""
    project = _portal(ndm=3)
    project.meta = project.meta.model_copy(update={"units": units})
    nodes = list(project.nodes)
    nodes[1] = Node(id=2, coords=(x2, 0.0, 0.0), restraint=nodes[1].restraint)
    project.nodes = nodes
    project.analyses.append(StaticCase(id=101, name="R", pattern_ids=[1]))
    reaction = np.array([row])
    results = {
        101: StaticResults(
            case_id=101, case_name="R", n_steps=1, node_reaction={1: reaction, 2: reaction}
        )
    }
    sets = [DesignLoadSet(source="case", ref_id=101)]
    # The references below are the core checks of ACI 318-19 (Footing's default edition).
    settings = DesignSettings(
        footing_service_sets=sets,
        footing_strength_sets=sets,
        concrete=ConcreteDesign(code="ACI 318-19"),
    )
    return project, results, settings


def _design(units: UnitSystem, **si: float) -> FootingDesign:
    """A footing written in ``units`` from values in mm, MPa and N/mm³."""
    mm, newton, mpa = _scale(units)
    lengths = dict(
        length_x=2000.0, width_y=2000.0, thickness=500.0, column_x=400.0, column_y=400.0,
        cover=75.0, bar_x_diameter=16.0, bar_x_spacing=200.0,
        bar_y_diameter=16.0, bar_y_spacing=200.0, offset_x=0.0,
    )  # fmt: skip
    stresses = dict(fc=28.0, fy=420.0, bearing_allowable=0.25)
    for key, value in si.items():
        (lengths if key in lengths else stresses)[key] = value
    return FootingDesign(
        node_id=1,
        **{k: v * mm for k, v in lengths.items()},
        **{k: v * mpa for k, v in stresses.items()},
        concrete_weight=23.6e-6 * newton / mm**3,
        soil_weight=18.0e-6 * newton / mm**3,
    )


def _report(units: UnitSystem, design: FootingDesign, p: float, my: float = 0.0, h: float = 0.0):  # type: ignore[no-untyped-def]
    """The service's report of ``design`` under a reaction up ``p`` N, moment ``my`` N·mm."""
    mm, newton, _mpa = _scale(units)
    row = (-h * newton, 0.0, p * newton, 0.0, -my * newton * mm, 0.0)
    project, results, settings = _project(units, row)
    (report,) = check_footings(project, results, settings, designs={1: design}, nodes={1})
    return report


def _ratios(report) -> dict[str, float]:  # type: ignore[no-untyped-def]
    return {c.name: c.ratio for c in report.checks}


@pytest.mark.parametrize("units", FAMILIES, ids=lambda u: u.name)
def test_the_concentric_footing_through_the_service(units: UnitSystem) -> None:
    report = _report(units, _design(units), PU)
    reference = check_footing(BASE, [down(PU)], [down(PU)])
    expected = {c.name: c.ratio for c in reference.checks}
    got = _ratios(report)
    assert got.keys() == expected.keys()
    for name, value in expected.items():
        assert got[name] == pytest.approx(value, rel=REL), name
    q = (PU + 2000.0**2 * 500.0 * 23.6e-6) / 4.0e6
    assert report.q_max == pytest.approx(q * _scale(units)[2], rel=REL)


@pytest.mark.parametrize("units", FAMILIES, ids=lambda u: u.name)
def test_limits_of_the_code_met_exactly_pass_in_every_unit_system(units: UnitSystem) -> None:
    # h = 249 mm: d_y = 249 - 75 - 16 - 8 = 150 mm (13.3.1.2); spacing 450 mm =
    # min(3h, 450) (7.7.2.3); fy = 420 MPa (Table 24.4.3.2: 0.0018).
    design = _design(units, thickness=249.0, bar_x_spacing=450.0, bar_y_spacing=450.0)
    report = _report(units, design, 100.0e3)
    got = _ratios(report)
    assert got["Minimum depth"] == 1.0
    assert got["Bar spacing"] == 1.0
    As = bar_area(16.0) * 2000.0 / 450.0
    assert got["Minimum steel (X bars)"] == pytest.approx(0.0018 * 2000.0 * 249.0 / As, rel=REL)
    # One mm less is NG in every system.
    thin = _report(units, _design(units, thickness=248.0), 100.0e3)
    assert _ratios(thin)["Minimum depth"] == pytest.approx(150.0 / 149.0, rel=REL)


@pytest.mark.parametrize("units", FAMILIES, ids=lambda u: u.name)
def test_soil_limits_met_exactly_pass_in_every_unit_system(units: UnitSystem) -> None:
    weight = 2000.0**2 * 500.0 * 23.6e-6
    # q,max = qa exactly: concentric, N = qa A.
    qa = 0.25
    report = _report(units, _design(units), qa * 4.0e6 - weight)
    assert _ratios(report)["Soil bearing"] == 1.0
    assert report.status == "OK"
    # e = L/3: contact exactly 50 % and overturning FS = N (L/2) / M = 1.5.
    n = 600.0e3
    e = 2000.0 / 3.0
    design = _design(units, bearing_allowable=1.0)
    report = _report(units, design, n - weight, my=n * e)
    got = _ratios(report)
    assert got["Soil contact"] == 1.0
    assert got["Overturning about Y"] == 1.0
    assert report.q_max == pytest.approx(
        2.0 * n / (3.0 * 2000.0 * (1000.0 - e)) * _scale(units)[2], rel=REL
    )
    # Sliding FS = μ N / H = 1.5 exactly, H = 0.3 N, its moment kept inside the kern.
    h = 0.45 * n / 1.5
    report = _report(units, design, n - weight, my=-h * 500.0, h=h)
    got = _ratios(report)
    assert got["Sliding"] == 1.0
    assert got["Overturning about Y"] == pytest.approx(0.0, abs=1e-12)
    # Just past those limits it is NG.
    report = _report(units, design, n - weight, my=n * 2000.0 * 0.34)
    assert _ratios(report)["Soil contact"] > 1.0 and report.status == "NG"


@pytest.mark.parametrize("units", FAMILIES, ids=lambda u: u.name)
def test_kern_line_in_every_unit_system(units: UnitSystem) -> None:
    weight = 2000.0**2 * 500.0 * 23.6e-6
    n = 600.0e3
    report = _report(units, _design(units, bearing_allowable=1.0), n - weight, my=n * 2000.0 / 6.0)
    assert _ratios(report)["Soil contact"] == pytest.approx(0.5, rel=REL)
    assert report.q_max == pytest.approx(2.0 * n / 4.0e6 * _scale(units)[2], rel=REL)


@pytest.mark.parametrize("units", FAMILIES, ids=lambda u: u.name)
def test_a_punching_perimeter_on_the_edge_counts_three_sides_in_every_unit_system(
    units: UnitSystem,
) -> None:
    # d = 409 mm, b1 = 809 mm: at offset 595.5 mm the +X side of the perimeter lies
    # on the footing's edge (22.6.5.3: an edge column, αs = 30).
    d = 409.0
    report = _report(units, _design(units, offset_x=595.5), PU)
    check = next(c for c in report.checks if c.name == "Two-way shear (punching)")
    assert "αs = 30" in check.value
    vu, b0 = _edge_punching(595.5, d)
    vc, _which = vc_two_way(1.0, 30.0, b0, d, 28.0)
    assert check.ratio == pytest.approx(vu / (0.75 * vc), rel=REL)


@pytest.mark.parametrize("units", FAMILIES, ids=lambda u: u.name)
def test_the_combined_footing_through_the_service(units: UnitSystem) -> None:
    mm, newton, mpa = _scale(units)
    p = 800.0e3
    project, results, settings = _project(units, (0.0, 0.0, p * newton, 0.0, 0.0, 0.0), 4000.0 * mm)
    columns = [CombinedColumn(node_id=n, column_x=400.0 * mm, column_y=400.0 * mm) for n in (1, 2)]
    design = CombinedFootingDesign(
        name="CF", columns=columns, center_x=2000.0 * mm, center_y=0.0,
        length_x=6000.0 * mm, width_y=2000.0 * mm, thickness=508.0 * mm,
        fc=28.0 * mpa, fy=420.0 * mpa, cover=75.0 * mm,
        bar_x_diameter=16.0 * mm, bar_x_spacing=200.0 * mm,
        bar_y_diameter=16.0 * mm, bar_y_spacing=200.0 * mm,
        top_bar_diameter=16.0 * mm, top_bar_spacing=200.0 * mm,
        concrete_weight=23.6e-6 * newton / mm**3, soil_weight=18.0e-6 * newton / mm**3,
        bearing_allowable=0.2 * mpa,
    )  # fmt: skip
    (report,) = check_combined_footings(project, results, settings, designs=[design])
    reference = check_combined_footing(COMBINED, [_pair(p)], [_pair(p)])
    got = _ratios(report)
    for c in reference.checks:
        assert got[c.name] == pytest.approx(c.ratio, rel=REL), c.name
    assert got["Flexure, top (X bars)"] == pytest.approx(
        500.0 * p / phi_mn(bar_area(16.0) * 10.0, 2000.0, 425.0, 28.0, 420.0)[0], rel=REL
    )
