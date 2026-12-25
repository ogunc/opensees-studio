"""AWWA D100-21 ground-supported flat-bottom tank calculator (core.tanks.ground)."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.tanks import awwa_d100 as awwa
from opensees_studio.core.tanks import ground
from opensees_studio.core.tanks.ground import (
    GroundSeismic,
    GroundTankSpec,
    GroundWind,
    ground_tank_report,
)

LB = 4.4482216152605
LB_FT = LB / awwa.FOOT
LB_IN = LB / 0.0254


def test_sloshing_period_eq_13_18_by_hand() -> None:
    # D = 12 m, H = 8 m: 2π √(12 / (3.68 g tanh(2.4533)))
    expected = 2 * math.pi * math.sqrt(12 / (3.68 * 9.80665 * math.tanh(3.68 * 8 / 12)))
    assert ground.sloshing_period(12.0, 8.0) == pytest.approx(expected)
    assert expected == pytest.approx(3.650, abs=1e-3)


def test_effective_weights_meet_at_d_over_h_1333() -> None:
    # Eqs 13-20/13-21 and 13-24/13-25 meet where D/H = 1.333.
    wi_a, _wc, xi_a, _xc = ground.effective_weights(1.3331, 1.0, 1.0)
    wi_b, _wc, xi_b, _xc = ground.effective_weights(1.3329, 1.0, 1.0)
    assert wi_a == pytest.approx(wi_b, rel=1e-3)
    assert xi_a == pytest.approx(xi_b, rel=2e-3)


def test_effective_weights_by_hand() -> None:
    wi, wc, xi, xc = ground.effective_weights(12.0, 8.0, 1.0)
    assert wi == pytest.approx(math.tanh(0.866 * 1.5) / (0.866 * 1.5))
    assert wc == pytest.approx(0.230 * 1.5 * math.tanh(3.67 * 8 / 12))
    assert xi == pytest.approx(3.0)
    k = 3.67 * 8 / 12
    assert xc == pytest.approx((1 - (math.cosh(k) - 1) / (k * math.sinh(k))) * 8)


def test_pressure_buckling_branches_meet_at_0064() -> None:
    # Eq 13-46 below 0.064 and 13-47 above meet within 0.2 %.
    below = 0.72 * 0.064**0.84
    above = 0.045 * math.log(0.064 + 0.0018) + 0.194
    assert below == pytest.approx(above, rel=2e-3)
    r, t = 6.0, 0.008
    p = 0.064 * awwa.E_STEEL / (r / t) ** 2
    assert ground.pressure_buckling_increase(p * 0.999, r, t) == pytest.approx(
        ground.pressure_buckling_increase(p * 1.001, r, t), rel=5e-3
    )


def test_metric_constants_match_the_us_equations() -> None:
    # Eq 13-33: wL = 7.9 tb √(Fy H G) lb/ft (in, psi, ft) against 99 tb √(Fy H G) N/m.
    tb, fy, h, d = 0.008, 250e6, 8.0, 40.0
    wl, width = ground.bottom_annulus(tb, fy, h, d)
    us = 7.9 * (tb / 0.0254) * math.sqrt(fy / awwa.PSI * h / awwa.FOOT) * LB_FT
    assert wl == pytest.approx(us, rel=2e-3)
    # Eq 13-34: L = 0.216 tb √(Fy / (H G)) ft.
    us_l = 0.216 * (tb / 0.0254) * math.sqrt(fy / awwa.PSI / (h / awwa.FOOT)) * awwa.FOOT
    assert width == pytest.approx(us_l, rel=2e-3)
    # Eq 13-39 and Nh = 2.6 G Y D lb/in (D, H, Y in ft).
    ni, _nc, nh = ground.hoop_forces(4.0, 12.0, 8.0, 0.3, 0.0)
    ft = awwa.FOOT
    ni_us = 4.5 * 0.3 * (12 / ft) * (8 / ft) * (0.5 - 0.5 * 0.25) * math.tanh(0.866 * 1.5) * LB_IN
    assert ni == pytest.approx(ni_us, rel=2e-3)
    assert nh == pytest.approx(2.6 * (4 / ft) * (12 / ft) * LB_IN, rel=2e-3)


def test_course_thickness_eq_3_37() -> None:
    report = ground_tank_report(GroundTankSpec())
    first = report.courses[0]
    # 4.9 hp D G / (s E): 8 m head, 12 m, 15 ksi, 0.85
    s = 15.0 * awwa.KSI / 1e6
    assert first.required == pytest.approx(4.9 * 8 * 12 / (s * 0.85) / 1000)
    # Upper courses take the least thickness of Table 12 (D ≤ 50 ft): 4.76 mm.
    assert report.courses[-1].required == pytest.approx(4.76e-3)
    assert first.hydrostatic == pytest.approx(1000 * 9.80665 * 8 * 12 / 2 / 0.008)


def test_self_anchored_tank_that_overturns_asks_for_anchors() -> None:
    report = ground_tank_report(GroundTankSpec(), GroundWind(45.0), GroundSeismic(1.0, 0.4))
    quake = report.seismic
    assert quake is not None
    assert quake.sds == pytest.approx(2 / 3 * 1.1)
    assert quake.ai == pytest.approx(0.7 * quake.sds * 1.5 / 2.5)
    assert quake.ac == pytest.approx(0.7 * 1.5 * quake.sd1 / quake.tc * 1.5 / 1.5)
    assert quake.j > ground.J_STABLE
    assert math.isinf(quake.sigma_c)
    assert any("not stable" in p.text() for p in report.problems)
    assert not report.ok


def test_anchored_tank_reports_uplift_per_anchor() -> None:
    spec = GroundTankSpec(anchored=True, anchors=16)
    report = ground_tank_report(spec, GroundWind(45.0), GroundSeismic(1.0, 0.4))
    quake = report.seismic
    assert quake is not None and report.wind is not None
    assert quake.ri == 3.0
    assert quake.uplift_per_anchor is not None and quake.uplift_per_anchor > 0.0
    assert (
        quake.ductility_per_anchor is not None
        and quake.ductility_per_anchor > quake.uplift_per_anchor
    )
    assert quake.sigma_e == pytest.approx(4 / 3 * awwa.shell_fl(6.0 / 0.008, 250e6))
    assert report.ok, report.problems


def test_small_earthquake_keeps_the_tank_self_anchored() -> None:
    report = ground_tank_report(GroundTankSpec(), None, GroundSeismic(0.3, 0.1, risk_category=2))
    quake = report.seismic
    assert quake is not None
    assert quake.j < ground.J_NO_UPLIFT
    assert quake.freeboard == 0.0
    assert report.ok, report.problems


def test_no_earthquake_design_below_the_thresholds() -> None:
    report = ground_tank_report(GroundTankSpec(), None, GroundSeismic(0.1, 0.03))
    assert report.seismic is None
    assert any("3.1.7.1" in n.template for n in report.notes)


def test_freeboard_table_25() -> None:
    assert ground.design_freeboard(1.0, 0.2, 2) == 0.0
    assert ground.design_freeboard(1.0, 0.5, 3) == pytest.approx(0.7)
    assert ground.design_freeboard(1.0, 0.2, 3) == 0.0
    assert ground.design_freeboard(1.0, 0.2, 4) == 1.0


def test_spec_refuses_water_above_the_shell() -> None:
    with pytest.raises(awwa.AwwaError):
        ground_tank_report(GroundTankSpec(water_depth=12.0))
