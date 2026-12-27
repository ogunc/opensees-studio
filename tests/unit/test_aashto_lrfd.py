"""AASHTO LRFD 9th ed. Section 3 vehicular live load (core.bridges.aashto_lrfd)."""

from __future__ import annotations

import numpy as np
import pytest

from opensees_studio.core.bridges import aashto_lrfd as aashto
from opensees_studio.core.bridges.aashto_lrfd import FOOT, KIP

KIP_FT = KIP * FOOT


def _midspan_moment_line(span_ft: float, stops: int = 401) -> tuple[np.ndarray, np.ndarray]:
    x = np.linspace(0.0, span_ft * FOOT, stops)
    length = x[-1]
    eta = np.where(x <= length / 2, x / 2, (length - x) / 2)
    return x, eta


def test_hl93_midspan_moment_of_a_100_ft_simple_span() -> None:
    # Truck: middle axle at midspan, 32·25 + 32·18 + 8·18 = 1,520 kip-ft;
    # lane 0.64·100²/8 = 800 kip-ft; HL-93 = 1.33·1,520 + 800 = 2,821.6 kip-ft.
    x, eta = _midspan_moment_line(100.0)
    env = aashto.hl93_envelope(x, eta)
    assert env.maximum / KIP_FT == pytest.approx(1.33 * 1520.0 + 800.0, rel=1e-6)
    assert env.governs_maximum == "truck"
    assert env.minimum == 0.0


def test_hl93_end_shear_of_a_100_ft_simple_span() -> None:
    # Truck at the support: 32 + 32·0.86 + 8·0.72 = 65.28 kip; lane 0.64·50 = 32 kip.
    x = np.linspace(0.0, 100.0 * FOOT, 201)
    eta = 1.0 - x / x[-1]
    env = aashto.hl93_envelope(x, eta)
    assert env.maximum / KIP == pytest.approx(1.33 * 65.28 + 32.0, rel=1e-6)


def test_tandem_governs_a_short_span() -> None:
    # 20 ft span, midspan moment: tandem 25·5 + 25·3 = 200 > truck 32·5 = 160 kip-ft.
    x, eta = _midspan_moment_line(20.0)
    env = aashto.hl93_envelope(x, eta)
    lane = 0.64 * 20.0**2 / 8.0
    assert env.governs_maximum == "tandem"
    assert env.maximum / KIP_FT == pytest.approx(1.33 * 200.0 + lane, rel=1e-6)


def test_dual_trucks_govern_a_long_negative_line() -> None:
    # η = -1 over 200 ft: one truck 1.33·72 + 128 = 223.76; two trucks
    # 0.9 (1.33·144 + 128) = 287.568 kip.
    x = np.linspace(0.0, 200.0 * FOOT, 101)
    eta = -np.ones_like(x)
    env = aashto.hl93_envelope(x, eta, negative_moment=True)
    assert env.governs_minimum == "dual trucks"
    assert env.minimum / KIP == pytest.approx(-0.9 * (1.33 * 144.0 + 128.0), rel=1e-6)
    single = aashto.hl93_envelope(x, eta)
    assert single.minimum / KIP == pytest.approx(-(1.33 * 72.0 + 128.0), rel=1e-6)


def test_axles_of_the_wrong_sign_are_neglected() -> None:
    # A line that changes sign: the maximum takes only the positive part (the
    # half-foot ramp between +1 and -1 costs the lane 0.375 ft, hence rel 3e-3).
    x = np.linspace(0.0, 60.0 * FOOT, 121)
    eta = np.where(x < 30.0 * FOOT, 1.0, -1.0)
    env = aashto.hl93_envelope(x, eta)
    lane = 0.64 * 30.0
    assert env.maximum / KIP == pytest.approx(1.33 * 72.0 + lane, rel=3e-3)
    assert env.minimum / KIP == pytest.approx(-(1.33 * 72.0 + lane), rel=3e-3)


def test_deflection_takes_the_larger_of_truck_and_quarter_truck_plus_lane() -> None:
    x, eta = _midspan_moment_line(100.0)
    truck = 1520.0 * KIP_FT
    expected = max(1.33 * truck, 0.25 * 1.33 * truck + 800.0 * KIP_FT)
    assert aashto.deflection_envelope(x, eta) == pytest.approx(expected, rel=1e-6)


def test_design_lanes_and_multiple_presence() -> None:
    assert aashto.design_lanes(30.0 * FOOT) == (2, pytest.approx(12.0 * FOOT))
    assert aashto.design_lanes(22.0 * FOOT) == (2, pytest.approx(11.0 * FOOT))
    assert aashto.design_lanes(36.0 * FOOT)[0] == 3
    with pytest.raises(aashto.AashtoError):
        aashto.design_lanes(10.0 * FOOT)
    assert [aashto.multiple_presence(n) for n in (1, 2, 3, 4, 6)] == [1.2, 1.0, 0.85, 0.65, 0.65]


def test_vehicles_and_dynamic_allowance() -> None:
    truck = aashto.design_truck(30.0 * FOOT)
    assert [a.load / KIP for a in truck] == pytest.approx([8.0, 32.0, 32.0])
    assert [a.offset / FOOT for a in truck] == pytest.approx([0.0, 14.0, 44.0])
    assert [a.offset / FOOT for a in aashto.fatigue_truck()] == pytest.approx([0.0, 14.0, 44.0])
    with pytest.raises(aashto.AashtoError):
        aashto.design_truck(10.0 * FOOT)
    lane = aashto.LANE_LOAD  # 0.64 klf in N/m
    assert lane == pytest.approx(9340.6, rel=1e-4)
    assert aashto.dynamic_allowance() == 0.33
    assert aashto.dynamic_allowance("fatigue") == 0.15
    assert aashto.dynamic_allowance("deck joints") == 0.75


def test_braking_force() -> None:
    # 100 ft: 25 % of the truck (18 kip) beats 5 % of truck + lane (6.8 kip).
    assert aashto.braking_force(100.0 * FOOT) / KIP == pytest.approx(18.0)
    # 1,000 ft: 5 % (72 + 640) = 35.6 kip.
    assert aashto.braking_force(1000.0 * FOOT) / KIP == pytest.approx(35.6)


def test_load_combination_rows() -> None:
    strength = aashto.limit_state("Strength I")
    assert strength.ll == 1.75 and strength.dc is None
    assert aashto.limit_state("Service I").ws == 1.0
    assert aashto.PERMANENT_FACTORS["DW"] == (1.50, 0.65)
    with pytest.raises(aashto.AashtoError):
        aashto.limit_state("Strength IX")


def _two_span_moment_lines(
    span: float, fractions: tuple[float, ...], per_span: int = 90
) -> tuple[np.ndarray, dict[float, np.ndarray]]:
    """Influence lines of the moment at ``fractions`` of span 1 of two equal prismatic spans.

    A unit downward load at every node of a beam of cubic elements (exact for
    point loads at the nodes), one factorisation for every position.
    """
    n = 2 * per_span
    h = span / per_span
    x = np.linspace(0.0, 2.0 * span, n + 1)
    k = (
        np.array(
            [
                [12.0, 6.0 * h, -12.0, 6.0 * h],
                [6.0 * h, 4.0 * h * h, -6.0 * h, 2.0 * h * h],
                [-12.0, -6.0 * h, 12.0, -6.0 * h],
                [6.0 * h, 2.0 * h * h, -6.0 * h, 4.0 * h * h],
            ]
        )
        / h**3
    )
    size = 2 * (n + 1)
    stiffness = np.zeros((size, size))
    for e in range(n):
        dofs = np.arange(2 * e, 2 * e + 4)
        stiffness[np.ix_(dofs, dofs)] += k
    supports = {0, 2 * per_span, 2 * n}
    free = [i for i in range(size) if i not in supports]
    loads = np.zeros((size, n + 1))
    loads[2 * np.arange(n + 1), np.arange(n + 1)] = -1.0
    u = np.zeros((size, n + 1))
    u[free] = np.linalg.solve(stiffness[np.ix_(free, free)], loads[free])
    lines = {}
    for fraction in fractions:
        node = round(fraction * per_span)
        end = (k @ u[2 * node : 2 * node + 4])[1] if node < n else None
        assert end is not None
        lines[fraction] = -end  # sagging positive
    return x, lines


def test_hl93_matches_steel_bridge_design_handbook_example_2b() -> None:
    """SBDH 2022 Design Example 2B (two 90 ft spans), Table 3: unfactored,
    undistributed live load moments of one lane, kip-ft, 1.33 truck + lane."""
    x, lines = _two_span_moment_lines(90.0 * FOOT, (0.1, 0.4, 0.8, 0.9, 1.0))
    expected = {
        # fraction: (positive, standard negative, special negative)
        0.1: (847.0, -111.0, None),
        0.4: (1935.0, -446.0, None),
        0.8: (775.0, -891.0, None),
        0.9: (286.0, -1092.0, -1236.0),
        1.0: (0.0, -1438.0, -2004.0),
    }
    for fraction, (positive, negative, special) in expected.items():
        line = lines[fraction]
        standard = aashto.hl93_envelope(x, line)
        assert standard.maximum / KIP_FT == pytest.approx(positive, abs=2.5)
        assert standard.minimum / KIP_FT == pytest.approx(negative, abs=2.5)
        if special is not None:
            dual = aashto.hl93_envelope(x, line, negative_moment=True)
            assert dual.minimum / KIP_FT == pytest.approx(special, abs=2.5)
            assert dual.governs_minimum == "dual trucks"
