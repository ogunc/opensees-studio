"""ASCE 7-16 Section 17.5 against SEAOC 2012 SSDM Vol. 5 Design Example 1 (lead-rubber).

The manual works ASCE 7-10, where DM is the MCE displacement of the same
Eq. 17.5-3 (7-16 Eq. 17.5-1) with the same Table 17.5-1. Its converged MCE
values (p. 42): kMmin = 150.2 k/in, βM = 10 %, BM = 1.20, TM = 2.8 s, DM =
20.8 in, W = 11,770 kips, SM1 = 0.9 g.
"""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design import asce7_isolation as iso
from opensees_studio.core.design.isolation_model import (
    IsolationDesign,
    IsolationStorey,
    IsolatorType,
)

G = 386.1  # in/s²
W = 11_770.0


def test_damping_factor_is_table_17_5_1() -> None:
    assert iso.damping_factor(0.01) == 0.8
    assert iso.damping_factor(0.05) == 1.0
    assert iso.damping_factor(0.10) == pytest.approx(1.2)
    assert iso.damping_factor(0.16) == pytest.approx(1.38)  # βD of p. 42
    assert iso.damping_factor(0.25) == pytest.approx(1.6)
    assert iso.damping_factor(0.60) == 2.0


def test_lambda_limits_of_eqs_17_2_1_and_17_2_2() -> None:
    assert iso.lambda_max(1.1, 1.2, 1.15) == 1.8
    assert iso.lambda_max(1.1, 1.2, 1.15, limit=False) == pytest.approx(1.075 * 1.2 * 1.15)
    assert iso.lambda_min(0.9, 0.95, 0.85) == 0.60
    assert iso.lambda_min(0.9, 0.95, 0.85, limit=False) == pytest.approx(0.925 * 0.95 * 0.85)
    assert iso.lambda_min(0.4, 0.9, 0.9) == pytest.approx(0.55 * 0.81)


def test_the_manuals_converged_dm() -> None:
    """p. 42: kMmin 150.2 k/in and βM 10 % give TM 2.8 s and DM 20.8 in."""
    tm, dm = iso.chain_displacement(150.2, 0.10, W, 0.9, G)
    assert tm == pytest.approx(2.83, abs=0.01)
    assert dm == pytest.approx(20.8, abs=0.05)


def _system(lam: float = 0.05) -> list[IsolatorType]:
    """Table 1-1 bearings (8 LRB, 24 NR) with the manual's ±5 % bounds."""
    hi, lo = 1.0 + lam, 1.0 - lam
    bounds = {
        "lambda_qd_max": hi,
        "lambda_qd_min": lo,
        "lambda_k2_max": hi,
        "lambda_k2_min": lo,
    }
    return [
        IsolatorType(name="LRB", count=8, qd=81.1, k2=3.5, dy=81.1 / (82.2 - 3.5), **bounds),
        IsolatorType(name="NR", count=24, qd=0.0, k2=3.9, **bounds),
    ]


def test_iteration_reaches_its_own_fixed_point() -> None:
    m = iso.maximum_displacement(iso.loops(_system(), "lower"), W, 0.9, G)
    tm, dm = iso.chain_displacement(m.km, m.beta, W, 0.9, G)
    assert dm == pytest.approx(m.dm, rel=1e-5)
    assert tm == pytest.approx(m.tm, rel=1e-5)
    k = 0.95 * (8 * 81.1 / m.dm + 8 * 3.5 + 24 * 3.9)
    assert m.km == pytest.approx(k, rel=1e-9)


def test_lower_bound_dm_is_within_8_percent_of_the_manual() -> None:
    """7-16 takes βM with the same bound's kM; the manual (7-10 practice) took βM
    with kMmax and TM with kMmin, and its composite loop dissipates 6 % less than
    4 Qd (D - Dy): its DM is 20.8 in, the code's own lower bound 19.3 in."""
    m = iso.maximum_displacement(iso.loops(_system(), "lower"), W, 0.9, G)
    assert m.dm == pytest.approx(20.8, rel=0.08)
    assert m.dm < 20.8


def _design(**extra: object) -> IsolationDesign:
    data: dict[str, object] = {
        "isolators": _system(),
        "weight": W,
        "sms": 1.5,
        "sm1": 0.9,
        "r": 6.0,
        "period_fixed": 0.53,
        "plan_short": 1800.0,
        "plan_long": 1800.0,
        "storeys": [
            IsolationStorey(name=f"L{i}", weight=2000.0, height=162.0 * i) for i in (1, 2, 3, 4)
        ],
        "weight_above": 8000.0,
    }
    data.update(extra)
    return IsolationDesign.model_validate(data)


def test_forces_and_torsion_follow_section_17_5() -> None:
    report = iso.isolation_elf(_design(), G, 39.37)
    assert report.ri == 2.0
    for b in (report.upper, report.lower):
        assert b.vb == pytest.approx(b.km * b.dm)
        assert b.vst == pytest.approx(b.vb * (8000.0 / W) ** (1.0 - 2.5 * b.beta))
        assert b.vs_eq == pytest.approx(b.vst / 2.0)
        assert b.vs == max(b.limits.values())
        assert b.f1 == pytest.approx((b.vb - b.vst) / 2.0)
        assert sum(f.force for f in b.forces) == pytest.approx(b.vs)
        assert b.k_exponent == pytest.approx(14.0 * b.beta * 0.53)
        # y = d/2, e = 0.05 d on a square plan: 1 + 0.9 * 12 * 0.05 / 2 = 1.27
        assert b.dtm == pytest.approx(b.dm * (1.0 + 900.0 * 12.0 * 90.0 / (2 * 1800.0**2)))
    assert report.upper.vb > report.lower.vb
    assert report.lower.dm > report.upper.dm
    assert all(c.ok for c in report.elf)


def test_limits_on_vs() -> None:
    report = iso.isolation_elf(_design(wind_shear=5000.0), G, 39.37)
    assert report.upper.governing_limit == "17.5.4.3 (2) wind"
    assert report.upper.vs == 5000.0
    cs = iso.fixed_base_cs(1.0, 0.6, 0.0, report.lower.tm, 8.0, 6.0, 1.0)
    assert cs == pytest.approx(max(0.6 / (report.lower.tm * 6.0), 0.044))
    # S1 ≥ 0.6: the floor 0.5 S1 / (R/Ie)
    assert iso.fixed_base_cs(1.0, 0.6, 0.8, 4.0, 8.0, 6.0, 1.0) == pytest.approx(0.4 / 6.0)


def test_total_displacement_is_at_least_1_15_dm() -> None:
    assert iso.total_displacement(10.0, 0.0, 0.0, 100.0, 100.0, 1.0) == pytest.approx(11.5)
    assert iso.total_displacement(10.0, 50.0, 5.0, 100.0, 100.0, 0.5) == pytest.approx(
        10.0 * (1.0 + 50.0 * 12.0 * 5.0 / 20_000.0)
    )
    assert iso.response_modification(8.0) == 2.0
    assert iso.response_modification(2.0) == 1.0
    assert iso.response_modification(4.0) == pytest.approx(1.5)


def test_elf_conditions_fail_for_a_tall_soft_building() -> None:
    storeys = [IsolationStorey(name=f"L{i}", weight=1000.0, height=150.0 * i) for i in range(1, 7)]
    report = iso.isolation_elf(_design(storeys=storeys, site_class="E", period_fixed=1.5), G, 39.37)
    failed = {c.item for c in report.elf if not c.ok}
    assert "1. Site Class A to D" in failed
    assert "3. At most 4 storeys and 19.8 m (65 ft) above the base level" in failed
    assert "5. TM > 3 Tfb" in failed


def test_the_design_saves_only_what_is_given() -> None:
    design = IsolationDesign(
        isolators=[IsolatorType(name="FP", count=4, qd=50.0, k2=10.0)],
        weight=1000.0,
        sms=1.5,
        sm1=0.9,
        r=3.0,
        period_fixed=0.5,
        plan_short=100.0,
        plan_long=200.0,
    )
    dumped = design.model_dump(mode="json")
    assert "lambda_qd_max" not in dumped["isolators"][0]
    assert "storeys" not in dumped and "pt" not in dumped
    assert IsolationDesign.model_validate(dumped) == design
    assert math.isfinite(iso.isolation_elf(design, G).upper.dm)


def test_dynamic_minimums_of_17_6_4_for_response_history() -> None:
    report = iso.isolation_elf(
        _design(procedure="RHA", dynamic_vb=1000.0, dynamic_vs=1000.0, dynamic_dtm=30.0), G, 39.37
    )
    assert [d.bound for d in report.dynamic] == ["upper", "lower"]
    for b, d in zip((report.upper, report.lower), report.dynamic, strict=True):
        assert d.dm0 == pytest.approx(b.dm / math.sqrt(1.0 + (0.53 / b.tm) ** 2))
        ratio = b.dtm / b.dm
        assert d.dtm_min == pytest.approx(0.8 * d.dm0 * ratio)
        assert d.vb_min == pytest.approx(0.9 * b.vb)
        limits = [v for k, v in b.limits.items() if k.startswith("17.5.4.3")]
        assert d.vs_min == pytest.approx(max(0.8 * b.vb / report.ri, *limits))
        assert d.vb_scale == pytest.approx(d.vb_min / 1000.0)
        assert d.vs_scale == pytest.approx(max(1.0, d.vs_min / (1000.0 / report.ri)))
        assert d.drift_limit == 0.020
        assert d.pdelta_drift == pytest.approx(0.010 / report.ri)
        assert d.dtm_ok is True
    irregular = iso.isolation_elf(_design(procedure="RHA", irregular=True), G, 39.37)
    assert irregular.dynamic[0].vs_min >= report.dynamic[0].vs_min  # type: ignore[operator]


def test_response_spectrum_has_no_single_vs_floor() -> None:
    report = iso.isolation_elf(_design(procedure="RS"), G, 39.37)
    assert all(d.vs_min is None and d.drift_limit == 0.015 for d in report.dynamic)
    assert all(d.vb_scale is None and d.dtm_ok is None for d in report.dynamic)
    assert any("17.5-9" in n for n in report.notes)
    assert iso.isolation_elf(_design(), G, 39.37).dynamic == []
