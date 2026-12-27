"""AISC Design Guide 11, 2nd ed., Section 4.3: pinned by Example 4.6 (linear stair)."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.design.footfall import (
    descent_acceleration,
    stair_frequency,
    stair_vibration,
)

# Example 4.6: two HSS20x12x3/8 stringers, Ws = 15,500 lb, Ls = 36.9 ft, β = 0.03,
# θ = atan(17.5 / 32.5); units lb and in.
E = 29e6  # psi
G = 386.0  # in./s²
WS = 15_500.0
LS = 36.9 * 12.0
THETA = math.atan(17.5 / 32.5)


def test_example_4_6_frequencies() -> None:
    assert stair_frequency(E * 2 * 1200.0, WS, LS, G) == pytest.approx(7.02, abs=0.005)
    assert stair_frequency(E * 2 * 547.0, WS, LS, G) == pytest.approx(4.73, abs=0.01)


def test_example_4_6_descents() -> None:
    fn = 7.02
    phis = {"phi_w": 0.995, "phi_r": 0.960}
    normal = descent_acceleration(fn, WS, THETA, 0.03, walker=168.0, **phis)
    rapid = descent_acceleration(fn, WS, THETA, 0.03, walker=168.0, rapid=True, **phis)
    assert normal == pytest.approx(0.0144, abs=5e-5)
    assert rapid == pytest.approx(0.0208, abs=5e-5)
    assert 3 * rapid == pytest.approx(0.0623, abs=2e-4)


def test_r_is_0_7_above_8_hz_for_a_rapid_descent() -> None:
    low = descent_acceleration(8.0, WS, THETA, 0.03, walker=168.0, rapid=True)
    high = descent_acceleration(8.0 + 1e-9, WS, THETA, 0.03, walker=168.0, rapid=True)
    assert high / low == pytest.approx(0.7 / 0.5, rel=1e-6)


def test_the_checks_of_a_flight() -> None:
    result = stair_vibration(
        vertical_stiffness=E * 2400.0,
        lateral_stiffness=E * 1090.0,
        weight=WS,
        length=LS,
        inclination=THETA,
        damping=0.03,
        g=G,
        walker=168.0,
    )
    assert result.group == pytest.approx(3 * result.rapid)
    assert result.failures() == []
    soft = stair_vibration(
        vertical_stiffness=E * 600.0,
        lateral_stiffness=E * 200.0,
        weight=WS,
        length=LS,
        inclination=THETA,
        damping=0.01,
        g=G,
        walker=168.0,
    )
    assert "vertical frequency below 5 Hz" in soft.failures()
    assert "lateral frequency below 2.5 Hz" in soft.failures()
    with pytest.raises(ValueError):
        stair_frequency(0.0, WS, LS, G)
