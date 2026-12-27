"""AISC 358-22 Chapter 6 end plates against AISC Design Guide 4 (2nd ed.) Chapter 4.

The examples connect a W21×55 beam to a W14×109 column (A992, A572 Gr. 50
plates). DG4 sizes with the 2003 procedure (φ = 0.75 bolts, φb = 0.9 plates,
Mpe = 1.1 Ry Fy Zx), so the comparisons are with the quantities both editions
share: the yield-line parameters, the bolt heights and the column web.
"""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design import end_plate as ep
from opensees_studio.core.design.wuf_w import WufWPlate, check_wuf_w

W21X55 = ep.Member(d=20.8, bf=8.22, tf=0.522, tw=0.375, fy=50.0, fu=65.0, zx=126.0, k=1.02)
W14X109 = ep.Member(d=14.3, bf=14.6, tf=0.860, tw=0.525, fy=50.0, fu=65.0, zx=192.0, k=1.46)


def _plate(kind: ep.Kind, **changes: float) -> ep.EndPlate:
    values: dict[str, float] = {
        "bp": 9.0,
        "tp": 1.25,
        "g": 5.5,
        "pfi": 2.0,
        "pfo": 2.0,
        "de": 1.625,
        "fyp": 50.0,
        "fup": 65.0,
        "db": 1.25,
        "fnt": 113.0,
        "fnv": 68.0,
    }
    values.update(changes)
    return ep.EndPlate(kind, **values)  # type: ignore[arg-type]


def test_4e_example_a() -> None:
    plate = _plate("4E", weld=5 / 16)
    assert ep.bolt_heights(plate, W21X55) == pytest.approx([22.54, 18.02], abs=0.005)
    assert ep.plate_yield_parameter(plate, W21X55) == pytest.approx(148.2, rel=0.001)
    assert ep.column_yield_parameter(plate, W21X55, W14X109, stiffened=False) == pytest.approx(
        170.1, rel=0.001
    )
    assert ep.hinge_offset(plate, W21X55) == pytest.approx(10.4)
    result = ep.check_end_plate(
        plate, W21X55, W14X109, mpr=7623.0, vh=40.0, vu=40.0, e=29000.0, inch=1.0
    )
    assert result.mf == pytest.approx(8039.0)
    assert result.ffu == pytest.approx(396.0, rel=0.002)
    checks = {c.name: c for c in result.checks}
    # φRn = (6 kc + N + 2 tp) Fyc twc = 326 kips (DG4 step 16).
    assert checks["Column web local yielding Ffu"].capacity == pytest.approx(326.0, rel=0.002)
    # DG4 step 15: the column flange needs stiffeners.
    assert result.continuity_plates_required
    assert checks["Column flange tcf,req ≤ tcf"].ratio > 1.0
    # Eq. 6.7-8: An = tp [bp - 2 (db + 1/8)] = 7.81 in.² (DG4 step 9).
    an = 1.25 * (9.0 - 2 * (1.25 + 0.125))
    assert an == pytest.approx(7.81, abs=0.005)
    rupture = checks["Extension shear rupture Ffu/2"]
    assert rupture.capacity == pytest.approx(0.9 * 0.6 * 65.0 * an)
    # Eq. 6.7-3 with φn = 0.9: db,req = sqrt(2 Mf / (π φn Fnt (h1 + h2))).
    db_req = math.sqrt(2 * 8039.0 / (math.pi * 0.9 * 113.0 * (22.539 + 18.017)))
    assert checks["Bolt diameter db,req ≤ db"].demand == pytest.approx(db_req, rel=1e-4)
    assert all(limit.ratio <= 1.0 for limit in result.limits)


def test_column_web_crippling_as_dg4_with_its_bearing_length() -> None:
    # DG4 step 18 takes N = tbf + 2w (no 2tp): 0.75 Rn = 284 kips.
    rn = ep.web_crippling(W21X55, W14X109, 0.522 + 2 * 5 / 16, near_end=False, e=29000.0)
    assert 0.75 * rn == pytest.approx(284.0, rel=0.005)


def test_4es_follows_table_6_3() -> None:
    plate = _plate("4ES", tp=1.125, ts=0.375)
    h1, h2 = ep.bolt_heights(plate, W21X55)
    s = 0.5 * math.sqrt(9.0 * 5.5)
    expected = 9.0 / 2 * (h2 * (1 / 2.0 + 1 / s) + h1 * (1 / 2.0 + 1 / (2 * 1.625))) + 2 / 5.5 * (
        h2 * (2.0 + s) + h1 * (1.625 + 2.0)
    )
    assert ep.plate_yield_parameter(plate, W21X55) == pytest.approx(expected)
    # DG4's 194.6 in. takes 1/(2s) where Table 6.3 Case 1 (de ≤ s) has 1/(2de).
    dg4 = 9.0 / 2 * (h2 * (1 / 2.0 + 1 / s) + h1 * (1 / 2.0 + 1 / (2 * s))) + 2 / 5.5 * (
        h2 * (2.0 + s) + h1 * (1.625 + 2.0)
    )
    assert dg4 == pytest.approx(194.6, rel=0.001)
    # Lst = hst / tan 30° = 3.625 / tan 30° = 6.3 in.; Sh = Lst + tp.
    assert ep.hinge_offset(plate, W21X55) == pytest.approx(3.625 / math.tan(math.pi / 6) + 1.125)
    result = ep.check_end_plate(
        plate, W21X55, W14X109, mpr=7623.0, vh=40.0, vu=40.0, e=29000.0, inch=1.0
    )
    checks = {c.name: c for c in result.checks}
    assert checks["Stiffener hst/ts"].demand == pytest.approx(9.67, abs=0.01)
    assert checks["Stiffener hst/ts"].capacity == pytest.approx(13.5, abs=0.05)


def test_8es_example() -> None:
    plate = _plate("8ES", tp=0.875, pfi=1.75, pfo=1.75, de=1.25, pb=3.0, db=1.0, fnt=90.0, fnv=54.0)
    plate = ep.EndPlate(**{**plate.__dict__, "ts": 0.5, "tcp": 0.5})
    assert ep.bolt_heights(plate, W21X55) == pytest.approx([25.29, 22.29, 18.27, 15.27], abs=0.005)
    assert ep.plate_yield_parameter(plate, W21X55) == pytest.approx(277.6, rel=0.001)
    assert ep.column_yield_parameter(plate, W21X55, W14X109, stiffened=False) == pytest.approx(
        224.6, rel=0.001
    )
    # DG4: pso = psi = (c - ts) / 2 = 1.76 in., Yc = 377.7 in.
    assert ep.continuity_pitches(plate, W21X55) == pytest.approx((1.761, 1.761), abs=0.001)
    assert ep.column_yield_parameter(plate, W21X55, W14X109, stiffened=True) == pytest.approx(
        377.7, rel=0.001
    )
    result = ep.check_end_plate(
        plate, W21X55, W14X109, mpr=7623.0, vh=40.0, vu=40.0, e=29000.0, inch=1.0
    )
    names = [c.name for c in result.checks]
    assert "Column flange tcf,req (stiffened) ≤ tcf" in names
    assert "Extension shear yielding Ffu/2" not in names


def test_table_6_1_flags_a_plate_out_of_range() -> None:
    plate = _plate("4E", tp=2.5)
    limits = {c.name: c for c in ep.prequalification_limits(plate, W21X55, 1.0)}
    assert limits["tp ≤ maximum"].ratio > 1.0
    in_mm = ep.prequalification_limits(
        _plate("4E", bp=9.0 * 25.4), ep.Member(**{**W21X55.__dict__, "bf": 8.22 * 25.4}), 25.4
    )
    assert any(c.name == "bp ≤ maximum" and c.capacity == pytest.approx(273.05) for c in in_mm)


def test_probable_moment() -> None:
    assert ep.probable_moment(1.1, 50.0, 65.0, 126.0) == pytest.approx(1.15 * 1.1 * 50 * 126)
    assert ep.probable_moment(1.1, 36.0, 65.0, 100.0) == pytest.approx(1.2 * 1.1 * 36 * 100)


def test_wuf_w() -> None:
    result = check_wuf_w(
        W21X55,
        W14X109,
        ry=1.1,
        vu=100.0,
        shear_strength=234.0,
        clear_span=280.0,
        beam_weight_plf=55.0,
        plate=WufWPlate(tp=0.375, hp=15.0, fyp=50.0, weld_leg=0.3125, fexx=70.0),
        e=29000.0,
        inch=1.0,
        beam_nominal_depth=21.0,
        column_nominal_depth=14.0,
    )
    assert result.mpr == pytest.approx(1.4 * 1.1 * 50 * 126)
    assert result.mf == result.mpr
    checks = {c.name: c for c in result.checks}
    assert checks["Column flange local bending Ffu"].capacity == pytest.approx(
        0.9 * 6.25 * 50 * 0.86**2
    )
    assert checks["Column web local yielding Ffu"].capacity == pytest.approx(
        (5 * 1.46 + 0.522) * 50 * 0.525
    )
    assert result.continuity_plates_required
    limits = {c.name: c for c in result.limits}
    assert limits["Clear span / depth ≥ 7"].ratio < 1.0
    assert limits["Beam weight ≤ 150 lb/ft"].ratio < 1.0
