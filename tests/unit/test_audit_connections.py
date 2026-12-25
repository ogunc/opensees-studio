"""Connection checks of the Design menu against independent hand calculations.

Sources: no published worked example is reproduced here. Every expected value
is a hand calculation written out below from the clauses:

* AISC Design Guide 1, 3rd ed. (base plates): J8 bearing ``fp,max``, 3.1.2
  concentric (``m``, ``n``, ``X``, ``lambda n'``), 3.3.1 small and 3.3.2 large
  eccentricity (``e,crit``, ``Y``, ``T``), the plate from
  ``phi Fy tp^2 / 4 >= Mpl``; ACI 318-19 17.6.1 (rod steel), 17.6.2 (breakout,
  ``Nb = 10 lambda sqrt(f'c) hef^1.5`` in N and mm), 17.7.1 (rod steel in
  shear), 17.8.3 (interaction); uplift from the statics of a rigid plate.
* AISC 360-16 Chapter J: J2.4 fillet weld, J3.6 bolt shear, J3.8 slip,
  J3.10 bearing and tearout (``lc`` against ``2 d``), J4.2 plate shear, J4.3
  block shear (yield and rupture paths), J10.2 and J10.3; Table J3.3 / J3.3M.
* AISC Manual 15th ed. Part 7 (elastic bolt group), Part 9 (prying), Part 10
  (single-plate conventional configuration).
* AISC 341-22 F2.6b, F2.6c, F2.6d (SCBF connections, Whitmore width,
  gusset buckling with K = 0.65 and E3); AISC 358-22 5.7 (RBS).

Each check goes through the path its dialog uses (the service that converts
the project's units) in US (in, kip), SI (mm, N), SI (m, kN) and Metric
(cm, kgf); ratios agree to 1e-9 and match the hand values to 1e-6.
"""

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest

from opensees_studio.core.design.base_plate import BasePlateDesign, check_base_plate
from opensees_studio.core.design.bolt_groups import eccentric_bolt_group, prying_action
from opensees_studio.core.design.brace_connections import (
    brace_connection_demands,
    gusset_weld_check,
)
from opensees_studio.core.design.chapter_j import web_local_crippling, web_local_yielding
from opensees_studio.core.design.chapter_j_model import ChapterJCheck
from opensees_studio.core.design.connections import (
    RbsConnection,
    rbs_flexure_ratio,
    rbs_geometry,
    rbs_mf,
    rbs_mpe,
    rbs_mpr,
)
from opensees_studio.core.design.gussets import gusset_checks
from opensees_studio.core.design.rbs_web import web_connection_checks
from opensees_studio.core.design.scbf_joints import column_splice_demand, scbf_beam_column_moment
from opensees_studio.core.design.shear_tab import ShearTabDesign, check_shear_tab
from opensees_studio.core.units import UnitSystem, force_scale, length_scale, stress_scale
from opensees_studio.services.base_plates import ColumnBase, plate_for
from opensees_studio.services.chapter_j_check import chapter_j_strength as _chapter_j_strength

FAMILIES = (
    UnitSystem.US_IN_KIP,
    UnitSystem.SI_MM_N,
    UnitSystem.SI_M_KN,
    UnitSystem.MKS_CM_KGF,
)
FAMILY_IDS = ("in-kip", "mm-N", "m-kN", "cm-kgf")
REL = 1e-6

# Exact conversions, written out (not taken from the application).
KIP_N = 4448.2216152605
IN_MM = 25.4
KSI_MPA = KIP_N / IN_MM**2


def _scales(units: UnitSystem) -> tuple[float, float, float]:
    """(length, force, stress) factors from US (in, kip) to ``units``."""
    us = UnitSystem.US_IN_KIP
    return length_scale(us, units), force_scale(us, units), stress_scale(us, units)


def test_the_conversion_factors_are_the_exact_ones() -> None:
    length, force, stress = _scales(UnitSystem.SI_MM_N)
    assert length == pytest.approx(IN_MM, rel=1e-12)
    assert force == pytest.approx(KIP_N, rel=1e-12)
    assert stress == pytest.approx(KSI_MPA, rel=1e-12)


# ── Base plates: AISC DG1 3rd ed. + ACI 318-19 Chapter 17 ─────────────────────
# A 12 x 12 in column on a 20 x 20 x 1.5 in A36 plate, f'c = 4 ksi, A2 = A1;
# four (or six) 1 in F1554 Gr. 36 rods, f = 7.5 in, 14 in apart, hef = 12 in,
# 12 in from the edge of the concrete.
FY, FC, FUTA = 36.0, 4.0, 58.0
D_COL = BF_COL = 12.0
FP_MAX = 0.65 * 0.85 * FC  # J8-1 with A2 = A1: 2.21 ksi
ASE = 0.75 * math.pi * 1.0**2 / 4.0  # DG1: Ase = 0.75 Ab
ROD_STEEL = 0.75 * ASE * FUTA  # 17.6.1: phi Nsa per rod
ROD_SHEAR = 0.65 * 0.6 * ASE * FUTA  # 17.7.1.2b: phi Vsa per rod


def _nb_kip(hef_in: float) -> float:
    """ACI 318-19 17.6.2.2.1 (SI): Nb = 10 lambda sqrt(f'c) hef^1.5, N and mm."""
    nb_n = 10.0 * 1.0 * math.sqrt(FC * KSI_MPA) * (hef_in * IN_MM) ** 1.5
    return nb_n / KIP_N


def _breakout(
    hef: float, ca: float, rods: int, spacing: float, depth: float | None = None
) -> float:
    """17.6.2.1: phi Ncbg of one row of ``rods`` (or a group ``depth`` deep), kip."""
    side = min(ca, 1.5 * hef)
    width = 2.0 * side + (rods - 1) * spacing
    anc = min(width * (2.0 * side if depth is None else depth), rods * 9.0 * hef**2)
    psi_ed = 1.0 if ca >= 1.5 * hef else 0.7 + 0.3 * ca / (1.5 * hef)  # 17.6.2.4.1
    return 0.70 * anc / (9.0 * hef**2) * psi_ed * _nb_kip(hef)


def _tp(mpl: float) -> float:
    """DG1 3.1.2 / 3.3: phi Fy tp^2 / 4 >= Mpl per unit width, phi = 0.90."""
    return math.sqrt(4.0 * mpl / (0.90 * FY))


def _bearing_side_mpl(fp: float, length: float, y: float) -> float:
    """Moment per unit width at the cantilever line l from a block Y long."""
    return fp * length**2 / 2.0 if y >= length else fp * y * (length - y / 2.0)


def _design(**overrides: float) -> dict[str, float]:
    values = {
        "n_length": 20.0,
        "b_width": 20.0,
        "tp": 1.5,
        "fc": FC,
        "rod_diameter": 1.0,
        "rod_offset": 7.5,
        "rod_spacing": 14.0,
        "edge_distance": 12.0,
        "embedment": 12.0,
        "rods_total": 4,
        "rods_tension": 2,
    }
    values.update(overrides)
    return values


def _plate_check(units: UnitSystem, design: dict[str, float], pu: float, mu: float, vu: float):  # type: ignore[no-untyped-def]
    """The service path of Design -> Base Plates, every input converted from US."""
    length, force, stress = _scales(units)
    base = ColumnBase(
        node_id=1,
        element_id=1,
        shape="test",
        kind="W",
        d=D_COL * length,
        bf=BF_COL * length,
        support="fixed",
        major_axis=None,
    )
    lengths = {"n_length", "b_width", "tp", "rod_diameter", "rod_offset"}
    lengths |= {"rod_spacing", "edge_distance", "embedment"}
    converted = {
        k: v * length if k in lengths else v * stress if k == "fc" else v for k, v in design.items()
    }
    plate = plate_for(
        base,
        BasePlateDesign(node_id=1, plate_grade="A36", rod_grade="F1554-36", **converted),
        units,
    )
    return check_base_plate(plate, pu=pu * force, mu=mu * force * length, vu=vu * force)


def _ratios(result) -> dict[str, float]:  # type: ignore[no-untyped-def]
    return {c.name: c.ratio for c in result.checks}


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
def test_concentric_plate_with_n_governing(units: UnitSystem) -> None:
    pu = 500.0
    result = _plate_check(units, _design(tp=3.0), pu, 0.0, 0.0)
    a1 = 20.0 * 20.0
    fp = pu / a1
    m = (20.0 - 0.95 * D_COL) / 2.0  # 4.3 in
    n = (20.0 - 0.80 * BF_COL) / 2.0  # 5.2 in
    x = 4.0 * D_COL * BF_COL / (D_COL + BF_COL) ** 2 * pu / (FP_MAX * a1)  # 3.1.2
    lam = min(1.0, 2.0 * math.sqrt(x) / (1.0 + math.sqrt(1.0 - x)))
    length = max(m, n, lam * math.sqrt(D_COL * BF_COL) / 4.0)
    assert length == n
    tp_req = length * math.sqrt(2.0 * pu / (0.90 * FY * 20.0 * 20.0))
    ratios = _ratios(result)
    assert ratios["Concrete bearing"] == pytest.approx(fp / FP_MAX, rel=REL)
    assert ratios["Plate thickness (bearing)"] == pytest.approx(tp_req / 3.0, rel=REL)
    assert result.governing is not None and result.governing.name == "Concrete bearing"


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
@pytest.mark.parametrize("x_target", [0.5, 0.8], ids=["lambda<1", "lambda=1"])
def test_concentric_plate_with_lambda_n_prime_governing(units: UnitSystem, x_target: float) -> None:
    # A 13 x 13 in plate: m = 0.8, n = 1.7 in, so lambda n' governs. X = 0.64 is
    # where lambda reaches 1 (2 x 0.8 / (1 + 0.6)); one case each side.
    a1 = 13.0 * 13.0
    pu = x_target * FP_MAX * a1  # d = bf, so X = Pu / (phi Pp)
    result = _plate_check(units, _design(n_length=13.0, b_width=13.0), pu, 0.0, 0.0)
    lam = 2.0 * math.sqrt(x_target) / (1.0 + math.sqrt(1.0 - x_target))
    lam = min(lam, 1.0)
    assert (lam < 1.0) == (x_target < 0.64)
    length = lam * math.sqrt(D_COL * BF_COL) / 4.0
    assert length > (13.0 - 0.80 * BF_COL) / 2.0
    tp_req = length * math.sqrt(2.0 * pu / (0.90 * FY * a1))
    ratios = _ratios(result)
    assert ratios["Concrete bearing"] == pytest.approx(x_target, rel=REL)
    assert ratios["Plate thickness (bearing)"] == pytest.approx(tp_req / 1.5, rel=REL)


def _q_max(b: float = 20.0) -> float:
    return FP_MAX * b


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
def test_small_eccentricity_with_y_at_least_l(units: UnitSystem) -> None:
    pu, mu = 500.0, 1000.0
    result = _plate_check(units, _design(), pu, mu, 0.0)
    length, _force, _stress = _scales(units)
    e = mu / pu  # 2 in
    e_crit = 20.0 / 2.0 - pu / (2.0 * _q_max())  # DG1 3.3.1
    assert e < e_crit
    y = 20.0 - 2.0 * e  # 16 in
    q = pu / y
    fp = q / 20.0
    ratios = _ratios(result)
    assert result.eccentricity == pytest.approx(e * length, rel=REL)
    assert result.bearing_length == pytest.approx(y * length, rel=REL)
    assert ratios["Concrete bearing"] == pytest.approx(q / _q_max(), rel=REL)
    tp_req = _tp(_bearing_side_mpl(fp, 5.2, y))
    assert ratios["Plate thickness"] == pytest.approx(tp_req / 1.5, rel=REL)
    assert "small e" in next(c.reference for c in result.checks if c.name == "Concrete bearing")
    assert result.anchor_tension == 0.0


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
def test_small_eccentricity_with_y_below_l(units: UnitSystem) -> None:
    pu, mu = 100.0, 800.0
    result = _plate_check(units, _design(), pu, mu, 0.0)
    e = mu / pu  # 8 in, e,crit = 8.869 in
    assert e < 10.0 - pu / (2.0 * _q_max())
    y = 20.0 - 2.0 * e  # 4 in < l = 5.2 in
    fp = pu / y / 20.0
    tp_req = _tp(_bearing_side_mpl(fp, 5.2, y))
    assert _ratios(result)["Plate thickness"] == pytest.approx(tp_req / 1.5, rel=REL)


def _large_e(pu: float, mu: float, f: float = 7.5) -> tuple[float, float]:
    """DG1 3.3.2: (Y, T) from forces and moments about the rods."""
    q = _q_max()
    term = (f + 10.0) ** 2 - 2.0 * pu * (mu / pu + f) / q
    y = (f + 10.0) - math.sqrt(term)
    return y, q * y - pu


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
def test_large_eccentricity_rods_bearing_and_breakout(units: UnitSystem) -> None:
    pu, mu = 100.0, 1200.0
    result = _plate_check(units, _design(), pu, mu, 0.0)
    length, force, _stress = _scales(units)
    assert mu / pu > 10.0 - pu / (2.0 * _q_max())
    y, t = _large_e(pu, mu)
    assert result.bearing_length == pytest.approx(y * length, rel=REL)
    assert result.anchor_tension == pytest.approx(t * force, rel=REL)
    x = 7.5 - 0.95 * D_COL / 2.0  # 1.8 in, the tension-side cantilever
    tp_req = max(_tp(_bearing_side_mpl(FP_MAX, 5.2, y)), _tp(t * x / 20.0))
    ratios = _ratios(result)
    assert ratios["Concrete bearing"] == 1.0
    assert ratios["Plate thickness"] == pytest.approx(tp_req / 1.5, rel=REL)
    assert ratios["Anchor rod steel in tension"] == pytest.approx(t / 2.0 / ROD_STEEL, rel=REL)
    # ca = 12 in < 1.5 hef = 18 in: psi_ed = 0.9; ANc = 38 x 24 in.
    breakout = _breakout(12.0, 12.0, 2, 14.0)
    assert breakout == pytest.approx(0.70 * (38.0 * 24.0) / 1296.0 * 0.9 * _nb_kip(12.0), rel=1e-12)
    assert ratios["Concrete breakout of the rods in tension"] == pytest.approx(
        t / breakout, rel=REL
    )


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
@pytest.mark.parametrize("edge", [12.0, 18.0, 24.0], ids=["ca<1.5hef", "ca=1.5hef", "ca>1.5hef"])
def test_breakout_on_each_side_of_the_edge_distance_limit(units: UnitSystem, edge: float) -> None:
    pu, mu = 100.0, 1200.0
    _y, t = _large_e(pu, mu)
    result = _plate_check(units, _design(edge_distance=edge), pu, mu, 0.0)
    assert _ratios(result)["Concrete breakout of the rods in tension"] == pytest.approx(
        t / _breakout(12.0, edge, 2, 14.0), rel=REL
    )


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
@pytest.mark.parametrize("side", [-1e-6, 0.0, 1e-6], ids=["below", "at", "above"])
def test_the_critical_eccentricity_boundary(units: UnitSystem, side: float) -> None:
    """At e,crit the two DG1 methods meet: Y = Pu / q,max, T = 0, q = q,max."""
    pu = 100.0
    e_crit = 10.0 - pu / (2.0 * _q_max())
    mu = pu * e_crit * (1.0 + side)
    result = _plate_check(units, _design(), pu, mu, 0.0)
    length, force, _stress = _scales(units)
    e = mu / pu
    if e <= e_crit:
        y, t = 20.0 - 2.0 * e, 0.0
        bearing = pu / y / _q_max()
    else:
        y, t = _large_e(pu, mu)
        bearing = 1.0
    assert y == pytest.approx(pu / _q_max(), rel=1e-5)
    assert result.bearing_length == pytest.approx(y * length, rel=REL)
    assert result.anchor_tension == pytest.approx(t * force, rel=REL, abs=1e-6 * force)
    ratios = _ratios(result)
    assert ratios["Concrete bearing"] == pytest.approx(bearing, rel=REL)
    fp = pu / y / 20.0 if t == 0.0 else FP_MAX
    assert ratios["Plate thickness"] == pytest.approx(
        _tp(_bearing_side_mpl(fp, 5.2, y)) / 1.5, rel=REL
    )


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
def test_each_anchor_limit_state_governs_once(units: UnitSystem) -> None:
    # Rod steel: deep rods far from the edge, a thick plate.
    deep = _design(tp=3.0, embedment=30.0, edge_distance=45.0)
    _y, t = _large_e(50.0, 1500.0)
    steel = _plate_check(units, deep, 50.0, 1500.0, 0.0)
    assert steel.governing is not None
    assert steel.governing.name == "Anchor rod steel in tension"
    assert steel.governing.ratio == pytest.approx(t / 2.0 / ROD_STEEL, rel=REL)
    # Breakout: 4 in embedment, 3 in from the edge (psi_ed = 0.85).
    shallow = _design(tp=3.0, embedment=4.0, edge_distance=3.0)
    breakout = _plate_check(units, shallow, 50.0, 1500.0, 0.0)
    assert breakout.governing is not None
    assert breakout.governing.name == "Concrete breakout of the rods in tension"
    expected = 0.70 * (20.0 * 6.0) / 144.0 * 0.85 * _nb_kip(4.0)
    assert breakout.governing.ratio == pytest.approx(t / expected, rel=REL)
    # Plate thickness: the same demand on a 0.75 in plate.
    thin = _plate_check(units, _design(tp=0.75), 100.0, 1200.0, 0.0)
    assert thin.governing is not None and thin.governing.name == "Plate thickness"


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
def test_shear_by_friction_by_the_rods_and_the_interaction(units: UnitSystem) -> None:
    rods = 4 * ROD_SHEAR
    # Friction governs (DG1 3.5: phi mu Pu, 0.75 x 0.55).
    friction = _plate_check(units, _design(), 500.0, 0.0, 100.0)
    assert _ratios(friction)["Shear (friction or the rods)"] == pytest.approx(
        100.0 / (0.75 * 0.55 * 500.0), rel=REL
    )
    # The rods govern (ACI 17.7.1.2b), no tension so no interaction.
    by_rods = _plate_check(units, _design(), 50.0, 0.0, 30.0)
    assert rods > 0.75 * 0.55 * 50.0
    assert _ratios(by_rods)["Shear (friction or the rods)"] == pytest.approx(30.0 / rods, rel=REL)
    assert "Rod tension-shear interaction" not in _ratios(by_rods)
    assert any("17.7.2" in note for note in by_rods.notes)
    # Large e with friction short of the shear: 17.8.3, (N + V) / 1.2.
    _y, t = _large_e(100.0, 1200.0)
    both = _ratios(_plate_check(units, _design(), 100.0, 1200.0, 45.0))
    tension = max(t / 2.0 / ROD_STEEL, t / _breakout(12.0, 12.0, 2, 14.0))
    assert both["Rod tension-shear interaction"] == pytest.approx(
        (tension + 45.0 / rods) / 1.2, rel=REL
    )


# Uplift on six rods: two at +f, two at -f, two on the centre line.
SIX = {"rods_total": 6, "rods_tension": 2}


def _uplift_by_hand(u: float, m: float) -> tuple[float, float, float]:
    """(near row, far row, bearing C) by statics of a rigid plate, f = 7.5 in."""
    f, n, nt = 7.5, 6, 2
    if m <= 2.0 * f * u * nt / n:  # every rod in tension, symmetric rows
        return u * nt / n + m / (2.0 * f), u * nt / n - m / (2.0 * f), 0.0
    if m <= u * f:  # far row slack: near x f = M, centre = U - M / f
        return m / f, 0.0, 0.0
    # Far and centre rods dropped, block at q,max: T = C + U, T f + C (N/2 - Y/2) = M.
    q = _q_max()
    y = (f + 10.0) - math.sqrt((f + 10.0) ** 2 - 2.0 * (m - u * f) / q)
    return q * y + u, 0.0, q * y


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
@pytest.mark.parametrize(
    "moment",
    [
        0.0,
        200.0,
        300.0 * (1 - 1e-6),
        300.0 * (1 + 1e-6),
        400.0,
        450.0 * (1 - 1e-6),
        450.0 * (1 + 1e-6),
        600.0,
    ],
    ids=["U", "rods", "rods|", "|centre", "centre", "centre|", "|bearing", "bearing"],
)
def test_uplift_regimes_with_centre_rods(units: UnitSystem, moment: float) -> None:
    u = 60.0  # kip; regime limits 2 f U nt / n = 300 and U f = 450 kip-in
    result = _plate_check(units, _design(**SIX), -u, moment, 0.0)
    _length, force, _stress = _scales(units)
    near, far, c = _uplift_by_hand(u, moment)
    assert result.row_tension == pytest.approx(
        (near * force, far * force), rel=REL, abs=1e-9 * force
    )
    assert result.bearing_force == pytest.approx(c * force, rel=REL, abs=1e-6 * force)
    ratios = _ratios(result)
    assert ratios["Anchor rod steel in tension"] == pytest.approx(near / 2.0 / ROD_STEEL, rel=REL)
    if moment > 0.0:
        x = 7.5 - 0.95 * D_COL / 2.0
        assert ratios["Plate thickness (tension side)"] == pytest.approx(
            _tp(near * x / 20.0) / 1.5, rel=REL
        )
    if 300.0 < moment < 450.0:
        # Near row and centre line as one group, 7.5 in deep plus the cones.
        group = _breakout(12.0, 12.0, 2, 14.0, depth=2.0 * 12.0 + 7.5)
        name = "Concrete breakout of the rod group (near row and centre line)"
        assert ratios[name] == pytest.approx(u / group, rel=REL)


# ── AISC 360-16 Chapter J through the Connection Checks service ───────────────


def _chapter_j(units: UnitSystem, kind: str, **values: float | bool | int):  # type: ignore[no-untyped-def]
    length, force, stress = _scales(units)
    lengths = {"weld_leg", "weld_length", "bolt_diameter", "thickness", "edge_distance"}
    lengths |= {"hole_diameter", "member_depth", "fillet_k", "bearing_length"}
    lengths |= {"distance_to_end", "web_thickness", "flange_thickness"}
    areas = {"agv", "anv", "ant"}
    stresses = {"fexx", "fn", "fu", "fy"}
    converted: dict[str, float | bool | int] = {}
    for key, value in values.items():
        if key in lengths:
            converted[key] = float(value) * length
        elif key in areas:
            converted[key] = float(value) * length**2
        elif key in stresses:
            converted[key] = float(value) * stress
        elif key == "tb":
            converted[key] = float(value) * force
        else:
            converted[key] = value
    check = ChapterJCheck(id=1, check_type=kind, demand=1.0, **converted)  # type: ignore[arg-type]
    strength = _chapter_j_strength(check, "LRFD", units=units)
    return strength, force


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
def test_fillet_weld_j2_4(units: UnitSystem) -> None:
    strength, force = _chapter_j(units, "fillet_weld", fexx=70.0, weld_leg=0.3125, weld_length=10.0)
    nominal = 0.60 * 70.0 * (0.3125 / math.sqrt(2.0)) * 10.0 * 2.0  # J2-4, both sides
    assert strength.nominal == pytest.approx(nominal * force, rel=REL)
    assert strength.available == pytest.approx(0.75 * nominal * force, rel=REL)
    assert strength.equation == "J2-4 fillet weld shear"


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
def test_bolt_shear_and_slip(units: UnitSystem) -> None:
    shear, force = _chapter_j(units, "bolt_shear", fn=54.0, bolt_diameter=0.75, bolt_count=4)
    assert shear.available == pytest.approx(
        0.75 * 4 * 54.0 * math.pi * 0.75**2 / 4 * force, rel=REL
    )
    for hole, phi in (("standard", 1.00), ("oversized", 0.85), ("long_slotted", 0.70)):
        slip, force = _chapter_j(
            units, "slip_critical", mu=0.30, tb=28.0, slip_planes=1, bolt_count=4, hole_type=hole
        )
        assert slip.available == pytest.approx(phi * 4 * 0.30 * 1.13 * 1.0 * 28.0 * force, rel=REL)


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
@pytest.mark.parametrize(
    "edge",
    [1.25, 1.5 + 0.40625, 2.5],
    ids=["tearout", "lc=2d", "bearing"],
)
@pytest.mark.parametrize("deformation", [True, False], ids=["deform", "no-deform"])
def test_bolt_bearing_and_tearout_j3_10(units: UnitSystem, edge: float, deformation: bool) -> None:
    d, t, fu, hole = 0.75, 0.5, 58.0, 0.8125
    strength, force = _chapter_j(
        units,
        "bolt_bearing",
        fu=fu,
        thickness=t,
        bolt_diameter=d,
        bolt_count=2,
        edge_distance=edge,
        hole_diameter=hole,
        deformation=deformation,
    )
    lc = edge - hole / 2.0
    bearing = (2.4 if deformation else 3.0) * d * t * fu  # J3-6a / J3-6b
    tearout = (1.2 if deformation else 1.5) * lc * t * fu  # J3-6c / J3-6d
    assert (tearout < bearing) == (lc < 2.0 * d) or lc == pytest.approx(2.0 * d)
    assert strength.available == pytest.approx(0.75 * 2 * min(bearing, tearout) * force, rel=REL)
    steps = {s.label: s.value for s in strength.steps}
    assert steps["Bearing"] == pytest.approx(bearing * force, rel=REL)
    assert steps["Tearout"] == pytest.approx(tearout * force, rel=REL)


@pytest.mark.parametrize(
    ("units", "hole"),
    [
        (UnitSystem.US_IN_KIP, 0.75 + 1 / 16),
        (UnitSystem.US_FT_KIP, (0.75 + 1 / 16) / 12.0),
        (UnitSystem.SI_MM_N, 0.75 * IN_MM + 2.0),
        (UnitSystem.SI_M_KN, (0.75 * IN_MM + 2.0) / 1000.0),
        (UnitSystem.MKS_CM_KGF, (0.75 * IN_MM + 2.0) / 10.0),
    ],
    ids=["in", "ft", "mm", "m", "cm"],
)
def test_a_bearing_check_without_hole_takes_the_standard_hole(
    units: UnitSystem, hole: float
) -> None:
    """Table J3.3 (US systems) and J3.3M (the others: d + 2 mm up to M22)."""
    length, _force, stress = _scales(units)
    check = ChapterJCheck(
        id=1,
        check_type="bolt_bearing",
        demand=1.0,
        fu=58.0 * stress,
        thickness=0.5 * length,
        bolt_diameter=0.75 * length,
        bolt_count=1,
        edge_distance=1.25 * length,
    )
    strength = _chapter_j_strength(check, "LRFD", units=units)
    tearout = 1.2 * (1.25 * length - hole / 2.0) * 0.5 * length * 58.0 * stress
    steps = {s.label: s.value for s in strength.steps}
    assert steps["Tearout"] == pytest.approx(tearout, rel=REL)


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
@pytest.mark.parametrize(
    ("anv", "ubs"), [(3.0, True), (2.0, True), (2.0, False)], ids=["yield", "rupture", "Ubs=0.5"]
)
def test_block_shear_j4_5_both_paths(units: UnitSystem, anv: float, ubs: bool) -> None:
    fy, fu, agv, ant = 36.0, 58.0, 4.0, 1.0
    strength, force = _chapter_j(
        units, "block_shear", fy=fy, fu=fu, agv=agv, anv=anv, ant=ant, uniform_tension=ubs
    )
    u = 1.0 if ubs else 0.5
    rupture = 0.60 * fu * anv + u * fu * ant  # J4-5 left
    yielding = 0.60 * fy * agv + u * fu * ant  # J4-5 limit
    assert (yielding < rupture) == (fy * agv < fu * anv)
    assert strength.available == pytest.approx(0.75 * min(rupture, yielding) * force, rel=REL)
    steps = {s.label: s.value for s in strength.steps}
    assert steps["Shear rupture path"] == pytest.approx(rupture * force, rel=REL)
    assert steps["Shear yield path"] == pytest.approx(yielding * force, rel=REL)


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
def test_plate_shear_yielding_and_rupture_j4_2(units: UnitSystem) -> None:
    yielding, force = _chapter_j(units, "plate_shear_yielding", fy=36.0, agv=4.5)
    rupture, _ = _chapter_j(units, "plate_shear_rupture", fu=58.0, anv=3.2)
    assert yielding.available == pytest.approx(1.00 * 0.60 * 36.0 * 4.5 * force, rel=REL)
    assert rupture.available == pytest.approx(0.75 * 0.60 * 58.0 * 3.2 * force, rel=REL)


@pytest.mark.parametrize("distance", [11.9, 12.1], ids=["<=d", ">d"])
def test_web_local_yielding_each_side_of_d(distance: float) -> None:
    s = web_local_yielding(fyw=50.0, tw=0.3, k=0.8, lb=4.0, d=12.0, distance_to_end=distance)
    k_factor = 5.0 if distance > 12.0 else 2.5  # J10-2 / J10-3
    assert s.available == pytest.approx(1.0 * 50.0 * 0.3 * (k_factor * 0.8 + 4.0), rel=REL)


@pytest.mark.parametrize(
    ("distance", "lb", "equation"),
    [(7.0, 3.0, "J10-4"), (5.0, 2.0, "J10-5a"), (5.0, 2.4, "J10-5a"), (5.0, 3.6, "J10-5b")],
)
def test_web_local_crippling_regimes(distance: float, lb: float, equation: str) -> None:
    tw, tf, d, fyw, e = 0.3, 0.5, 12.0, 50.0, 29000.0
    s = web_local_crippling(fyw=fyw, e=e, tw=tw, tf=tf, d=d, lb=lb, distance_to_end=distance)
    r = lb / d
    root = math.sqrt(e * fyw * tf / tw)
    if distance >= d / 2.0:
        rn = 0.80 * tw**2 * (1 + 3 * r * (tw / tf) ** 1.5) * root
    elif r <= 0.2:
        rn = 0.40 * tw**2 * (1 + 3 * r * (tw / tf) ** 1.5) * root
    else:
        rn = 0.40 * tw**2 * (1 + (4 * r - 0.2) * (tw / tf) ** 1.5) * root
    assert s.equation.startswith(equation)
    assert s.available == pytest.approx(0.75 * rn, rel=REL)


# ── Bolt groups and prying: AISC Manual Parts 7 and 9 ─────────────────────────


def test_elastic_bolt_group_two_by_three() -> None:
    # Two columns 3 in apart, three rows 3 in apart, Py = 30 kip at 6 in from the
    # group's centroid: Ip = 6 x 1.5^2 + 4 x 3^2 = 49.5 in^2.
    bolts = [(x, y) for x in (0.0, 3.0) for y in (0.0, 3.0, 6.0)]
    g = eccentric_bolt_group(bolts, px=0.0, py=30.0, ex=1.5 + 6.0, ey=3.0)
    m = 30.0 * 6.0
    ip = 6 * 1.5**2 + 4 * 3.0**2
    corner = math.hypot(m * 3.0 / ip, 30.0 / 6 + m * 1.5 / ip)
    assert g.max_force == pytest.approx(corner, rel=1e-9)
    assert bolts[g.governing][0] == 3.0


@pytest.mark.parametrize("t", [1.25, 0.75, 0.40], ids=["alpha'<0", "0<alpha'<1", "alpha'>1"])
def test_prying_each_alpha_regime(t: float) -> None:
    fu, b, a, db, hole, p, bolt, demand = 65.0, 2.0, 1.75, 0.75, 0.8125, 3.5, 29.8, 20.0
    r = prying_action(
        t=t, fu=fu, b=b, a=a, db=db, hole=hole, pitch=p, bolt_tension=bolt, demand=demand
    )
    b_p = b - db / 2.0  # Manual 9-21
    a_p = min(a, 1.25 * b) + db / 2.0  # 9-27
    rho, delta = b_p / a_p, 1.0 - hole / p  # 9-26, 9-24
    tc = math.sqrt(4.0 * bolt * b_p / (0.90 * p * fu))  # 9-30a
    alpha = ((tc / t) ** 2 - 1.0) / (delta * (1.0 + rho))  # 9-35
    alpha_used = min(max(alpha, 0.0), 1.0)
    q = 1.0 if alpha < 0.0 else (t / tc) ** 2 * (1.0 + delta * alpha_used)  # 9-34
    assert r.tc == pytest.approx(tc, rel=1e-9)
    assert r.alpha_prime == pytest.approx(alpha_used, rel=1e-9)
    assert r.q == pytest.approx(min(q, 1.0), rel=1e-9)
    assert r.available == pytest.approx(bolt * min(q, 1.0), rel=1e-9)
    # No prying (alpha' = 0): the flange a cantilever b' long, phi Fu p t^2 / 4 = T b'.
    assert r.t_no_prying == pytest.approx(math.sqrt(4.0 * demand * b_p / (0.90 * p * fu)), rel=1e-9)


# ── Single-plate shear connection: AISC Manual Part 10 ────────────────────────


def _tab_by_hand(
    n: int, d: float, s: float, lev: float, leh: float, a: float, vu: float
) -> dict[str, float]:
    tp, tw, fyp, fup, fuw, fnv, fexx, w = 0.375, 0.30, 36.0, 58.0, 65.0, 54.0, 70.0, 0.25
    hole = d + (1 / 8 if d >= 1.0 else 1 / 16)  # Table J3.3
    net = hole + 1 / 16  # B4.3b
    length = (n - 1) * s + 2.0 * lev
    # Elastic method (Manual Part 7), bolts on one line, the shear a from it.
    ys = [k * s - (n - 1) * s / 2.0 for k in range(n)]
    ip = sum(y * y for y in ys)
    forces = [math.hypot(vu * a * y / ip, vu / n) for y in ys]
    rn_shear = 0.75 * fnv * math.pi * d**2 / 4.0

    def bearing(t: float, fu: float) -> float:
        worst = 0.0
        for k, force in enumerate(forces):
            lc = lev - hole / 2.0 if k in (0, n - 1) else s - hole  # J3.10
            rn = min(2.4 * d * t * fu, 1.2 * lc * t * fu)
            worst = max(worst, force / (0.75 * rn))
        return worst

    agv = (length - lev) * tp
    anv = agv - (n - 0.5) * net * tp
    ant = (leh - 0.5 * net) * tp
    block = 0.75 * min(0.6 * fup * anv + fup * ant, 0.6 * fyp * agv + fup * ant)
    return {
        "Bolt shear (most loaded bolt, e = a)": max(forces) / rn_shear,
        "Bolt bearing on the plate": bearing(tp, fup),
        "Bolt bearing on the beam web": bearing(tw, fuw),
        "Plate shear yielding": vu / (1.0 * 0.6 * fyp * length * tp),
        "Plate shear rupture": vu / (0.75 * 0.6 * fup * (length - n * net) * tp),
        "Plate block shear": vu / block,
        "Fillet welds to the support": vu / (0.75 * 0.6 * fexx * w / math.sqrt(2) * length * 2),
        "Weld detailing w >= 5/8 tp": 0.625 * tp / w,
        "Ductility tp <= d/2 + 1/16 in": tp / (d / 2.0 + 1 / 16),
    }


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
@pytest.mark.parametrize(
    ("n", "d", "s", "lev", "a", "governs"),
    [
        (3, 0.75, 3.0, 1.25, 3.0, "Bolt bearing on the beam web"),
        (3, 0.75, 2.0, 3.0, 1.0, "Weld detailing w >= 5/8 tp"),
        (4, 1.0, 3.0, 1.5, 3.0, "Weld detailing w >= 5/8 tp"),
    ],
    ids=["edge tearout", "interior tearout", "1 in bolts"],
)
def test_shear_tab_by_hand(
    units: UnitSystem, n: int, d: float, s: float, lev: float, a: float, governs: str
) -> None:
    length, force, stress = _scales(units)
    vu = 30.0
    tab = ShearTabDesign(
        element_id=1,
        end="i",
        bolts=n,
        bolt_diameter=d * length,
        spacing=s * length,
        edge_vertical=lev * length,
        edge_horizontal=1.5 * length,
        weld_to_bolts=a * length,
        tp=0.375 * length,
        weld_leg=0.25 * length,
        fexx=70.0 * stress,
    )
    result = check_shear_tab(
        tab,
        vu=vu * force,
        fnv=54.0 * stress,
        plate_fy=36.0 * stress,
        plate_fu=58.0 * stress,
        web_thickness=0.30 * length,
        web_fu=65.0 * stress,
        hole_extra=length / 16.0,
        inch=length,
    )
    expected = _tab_by_hand(n, d, s, lev, 1.5, a, vu)
    got = {c.name: c.ratio for c in result.checks}
    assert set(got) == set(expected)
    for name, value in expected.items():
        assert got[name] == pytest.approx(value, rel=REL), name
    assert max(expected, key=expected.__getitem__) == governs
    if s == 2.0:
        # The middle bolt (lc = s - dh) governs over the end ones.
        hole = d + 1 / 16
        mid = vu / n / (0.75 * 1.2 * (s - hole) * 0.30 * 65.0)
        assert got["Bolt bearing on the beam web"] == pytest.approx(mid, rel=REL)
    assert any("J3.4" in note for note in result.notes)


# ── AISC 341-22 gussets, brace connections, SCBF joints ───────────────────────


@pytest.mark.parametrize("free_length", [10.0, 30.0], ids=["inelastic", "elastic"])
def test_gusset_whitmore_yielding_and_buckling(free_length: float) -> None:
    fy, e, b, t, lw, tb, demand = 50.0, 29000.0, 12.0, 0.5, 10.0, 0.5, 200.0
    checks = {c.name: c for c in gusset_checks(
        fy=fy, e=e, width=b, thickness=t, whitmore_length=lw, free_length=free_length,
        demand=demand, brace_thickness=tb,
    )}  # fmt: skip
    bw = 2.0 * lw * math.tan(math.radians(30.0)) + tb
    assert checks["Gusset Whitmore width"].ratio == pytest.approx(bw / b, rel=REL)
    assert checks["Gusset yielding"].capacity == pytest.approx(0.90 * fy * b * t, rel=REL)
    slender = 0.65 * free_length / (t / math.sqrt(12.0))
    fe = math.pi**2 * e / slender**2  # E3-4
    fcr = 0.658 ** (fy / fe) * fy if fy / fe <= 2.25 else 0.877 * fe  # E3-2 / E3-3
    assert (fy / fe <= 2.25) == (free_length == 10.0)
    assert checks["Gusset buckling"].capacity == pytest.approx(0.90 * fcr * b * t, rel=REL)
    assert checks["Gusset buckling"].ratio == pytest.approx(demand / (0.90 * fcr * b * t), rel=REL)


@pytest.mark.parametrize("method", ["LRFD", "ASD"])
def test_brace_connection_demands_and_gusset_weld(method: str) -> None:
    alpha = 1.0 if method == "LRFD" else 1.5  # 341-22 D1.1b
    demand = brace_connection_demands(
        ry=1.4, fy=46.0, ag=10.0, expected_compression=300.0, plastic_modulus=30.0, method=method
    )  # type: ignore[arg-type]
    assert demand.tension == pytest.approx(1.4 * 46.0 * 10.0 / alpha, rel=REL)
    assert demand.compression == pytest.approx(300.0 / alpha, rel=REL)
    assert demand.flexure == pytest.approx(1.1 * 1.4 * 46.0 * 30.0 / alpha, rel=REL)
    weld = gusset_weld_check(
        ry=1.5,
        fy=36.0,
        thickness=0.5,
        fexx=70.0,
        leg=0.3125,
        method=method,  # type: ignore[arg-type]
    )
    phi = 0.75 if method == "LRFD" else 1 / 2.0
    capacity = 2 * phi * 0.6 * 70.0 * 0.3125 / math.sqrt(2)
    assert weld.ratio == pytest.approx(0.6 * 1.5 * 36.0 * 0.5 / alpha / capacity, rel=REL)


@pytest.mark.parametrize("beam_z", [100.0, 400.0], ids=["beam governs", "columns govern"])
def test_scbf_beam_column_moment_and_splice(beam_z: float) -> None:
    columns = [(50.0, 150.0), (50.0, 120.0)]
    j = scbf_beam_column_moment(ry=1.1, beam_fy=50.0, beam_z=beam_z, columns=columns)
    beam = 1.1 * 1.1 * 50.0 * beam_z
    column = 1.1 * 1.1 * (50.0 * 150.0 + 50.0 * 120.0)
    assert j.required == pytest.approx(min(beam, column), rel=REL)
    assert (j.required == j.beam_moment) == (beam < column)
    splice = column_splice_demand(
        top_fy=50.0, top_z=120.0, bottom_fy=50.0, bottom_z=150.0, clear_height=144.0
    )
    assert splice.moment == pytest.approx(0.5 * 50.0 * 120.0, rel=REL)
    assert splice.shear == pytest.approx((50.0 * 120.0 + 50.0 * 150.0) / 144.0, rel=REL)


# ── AISC 358-22 RBS ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("units", (*FAMILIES, UnitSystem.US_FT_KIP), ids=(*FAMILY_IDS, "ft-kip"))
def test_rbs_hand_values_and_a_cut_at_its_limits(units: UnitSystem) -> None:
    length, force, stress = _scales(units)
    d, bf, tf, zx = 24.0, 9.0, 0.75, 200.0
    shape = SimpleNamespace(d=d * length, bf=bf * length, tf=tf * length, Zx=zx * length**3)
    # b = 0.85 d and c = 0.25 bf, exactly at the upper limits of 5.7-2 and 5.7-3.
    a, b, c = 5.0, 0.85 * d, 0.25 * bf
    rbs = RbsConnection(
        id=1, beam_element_id=1, column_element_id=2, a=a * length, b=b * length, c=c * length
    )
    geometry = rbs_geometry(rbs, shape)  # type: ignore[arg-type]
    z_rbs = zx - 2.0 * c * tf * (d - tf)  # 5.8-4
    assert geometry.z_rbs == pytest.approx(z_rbs * length**3, rel=REL)
    assert geometry.sh == pytest.approx((a + b / 2.0) * length, rel=REL)
    fy, fu, ry, vh = 50.0, 65.0, 1.1, 60.0
    cpr = min(1.2, (fy + fu) / (2.0 * fy))  # 2.4-2
    mpr = rbs_mpr(geometry, ry=ry, fy=fy * stress, fu=fu * stress)
    assert mpr == pytest.approx(cpr * ry * fy * z_rbs * force * length, rel=REL)
    mf = rbs_mf(geometry, mpr, vh * force)
    assert mf == pytest.approx(
        (cpr * ry * fy * z_rbs + vh * (a + b / 2.0)) * force * length, rel=REL
    )
    mpe = rbs_mpe(ry, fy * stress, zx * length**3)
    assert rbs_flexure_ratio(mf, mpe) == pytest.approx(
        (cpr * ry * fy * z_rbs + vh * (a + b / 2.0)) / (ry * fy * zx), rel=REL
    )


@pytest.mark.parametrize("units", FAMILIES, ids=FAMILY_IDS)
def test_rbs_bolted_web_plate_net_section(units: UnitSystem) -> None:
    length, force, stress = _scales(units)
    checks, _notes = web_connection_checks(
        vu=100.0 * force,
        plate_thickness=0.5 * length,
        plate_height=12.0 * length,
        bolt_count=4,
        bolt_diameter=0.75 * length,
        bolt_fnv=54.0 * stress,
        hole_allowance=length / 16.0,
        weld_leg=0.375 * length,
        weld_fexx=70.0 * stress,
        fy=50.0 * stress,
        fu=65.0 * stress,
        min_thickness=0.375 * length,
    )
    by_name = {c.name: c.ratio for c in checks}
    anv = 0.5 * (12.0 - 4 * (0.75 + 1 / 16 + 1 / 16))  # B4.3b
    assert by_name["Web plate shear rupture (5.5)"] == pytest.approx(
        100.0 / (0.75 * 0.6 * 65.0 * anv), rel=REL
    )
    assert by_name["Web plate shear yielding (5.5)"] == pytest.approx(
        100.0 / (0.6 * 50.0 * 0.5 * 12.0), rel=REL
    )
    weld = 0.75 * 2 * 0.6 * 70.0 * 0.375 / math.sqrt(2) * 12.0
    assert by_name["Web plate fillet weld (5.5)"] == pytest.approx(100.0 / weld, rel=REL)
