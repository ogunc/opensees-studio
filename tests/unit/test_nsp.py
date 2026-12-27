"""ASCE 41-23 7.4.3: the idealized curve and the target displacement, against hand values."""

from __future__ import annotations

import math

import numpy as np
import pytest

from opensees_studio.core import nsp

G = 386.09  # in/s²


def _bilinear_curve(end: float = 5.0) -> tuple[np.ndarray, np.ndarray]:
    """Ke = 100, Vy = 50 (Δy = 0.5), then 5 per unit: a curve that is its own idealization."""
    d = np.linspace(0.0, end, 501)
    v = np.where(d <= 0.5, 100.0 * d, 50.0 + 5.0 * (d - 0.5))
    return d, v


def test_a_bilinear_curve_idealizes_to_itself() -> None:
    d, v = _bilinear_curve()
    curve = nsp.idealize(d, v, 3.0)
    assert curve.ke == pytest.approx(100.0, rel=1e-6)
    assert curve.vy == pytest.approx(50.0, rel=1e-6)
    assert curve.dy == pytest.approx(0.5, rel=1e-6)
    assert curve.vd == pytest.approx(62.5)
    assert curve.alpha1 == pytest.approx(0.05, rel=1e-6)
    assert curve.alpha2 is None


def test_target_displacement_by_hand() -> None:
    d, v = _bilinear_curve()
    result = nsp.target_displacement(
        d, v, ti=0.5, sa=lambda t: 1.0, weight=100.0, g=G, c0=1.2, cm=1.0, site_class="D"
    )
    # Te = Ti (Ke = Ki); μ = 1.0 / (50/100) = 2; C1 = 1 + 1/(60 · 0.25); C2 = 1 + (1/0.5)²/800.
    c1 = 1.0 + 1.0 / (60.0 * 0.25)
    c2 = 1.0 + (1.0 / 0.5) ** 2 / 800.0
    expected = 1.2 * c1 * c2 * 1.0 * 0.25 / (4.0 * math.pi**2) * G
    assert result.te == pytest.approx(0.5, rel=1e-6)
    assert result.mu_strength == pytest.approx(2.0, rel=1e-6)
    assert result.c1 == pytest.approx(c1, rel=1e-6)
    assert result.c2 == pytest.approx(c2, rel=1e-6)
    assert result.delta_t == pytest.approx(expected, rel=1e-4)
    assert result.permitted and not result.notes


def test_long_periods_take_c1_c2_of_one_and_softening_gives_alpha2() -> None:
    d = np.linspace(0.0, 10.0, 1001)
    v = np.where(d <= 1.0, 50.0 * d, np.maximum(50.0 - 8.0 * (d - 1.0), 0.0))
    result = nsp.target_displacement(
        d, v, ti=1.5, sa=lambda t: 0.4, weight=500.0, g=G, c0=1.3, cm=1.0, site_class="C"
    )
    assert result.c1 == 1.0 and result.c2 == 1.0
    assert result.curve.dd == pytest.approx(1.0, rel=1e-3)  # the peak comes first
    assert result.curve.alpha2 == pytest.approx(-8.0 / 50.0, rel=1e-2)
    assert result.mu_max is not None


def test_table_7_5_and_7_4() -> None:
    assert nsp.c0_from_table(1) == 1.0
    assert nsp.c0_from_table(4, "other") == pytest.approx(1.35)
    assert nsp.c0_from_table(20, "shear_triangular") == 1.3
    assert nsp.cm_from_table(2, "steel_moment_frame") == 1.0
    assert nsp.cm_from_table(5, "concrete_shear_wall", period=0.6) == 0.8
    assert nsp.cm_from_table(5, "concrete_shear_wall", period=1.2) == 1.0
