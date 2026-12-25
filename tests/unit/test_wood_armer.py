"""Wood-Armer and sandwich design forces of a shell (core.design.wood_armer)."""

from __future__ import annotations

import math
import random

import pytest

from opensees_studio.core.design.wood_armer import (
    orthogonal_demand,
    sandwich,
    wood_armer,
    wood_armer_field,
)


def _row(n11=0.0, n22=0.0, n12=0.0, m11=0.0, m22=0.0, m12=0.0):  # type: ignore[no-untyped-def]
    return (n11, n22, n12, m11, m22, m12, 0.0, 0.0)


def test_no_twist_gives_the_moments_themselves() -> None:
    demand = wood_armer(_row(m11=10.0, m22=-4.0))
    assert (demand.plus.along_1, demand.plus.along_2) == (10.0, 0.0)
    assert (demand.minus.along_1, demand.minus.along_2) == (0.0, 4.0)


def test_pure_twist_needs_both_layers_on_both_faces() -> None:
    demand = wood_armer(_row(m12=5.0))
    for layer in (demand.plus, demand.minus):
        assert (layer.along_1, layer.along_2) == (5.0, 5.0)


def test_the_correction_when_one_direction_comes_out_negative() -> None:
    # m11 + |m12| = -2 < 0: M1* = 0, M2* = m22 + m12² / |m11|.
    layer = orthogonal_demand(-5.0, 1.0, 3.0)
    assert layer.along_1 == 0.0
    assert layer.along_2 == pytest.approx(1.0 + 9.0 / 5.0)
    layer = orthogonal_demand(1.0, -5.0, 3.0)
    assert layer.along_1 == pytest.approx(1.0 + 9.0 / 5.0)
    assert layer.along_2 == 0.0


def test_compression_everywhere_needs_nothing() -> None:
    assert orthogonal_demand(-5.0, -4.0, 1.0) == orthogonal_demand(0.0, 0.0, 0.0)
    # Both corrected values negative too.
    layer = orthogonal_demand(-5.0, -1.0, 2.0)
    assert (layer.along_1, layer.along_2) == (0.0, 0.0)


def test_the_layers_resist_the_moment_in_every_direction() -> None:
    """The defining property: M1* cos² θ + M2* sin² θ ≥ m_n(θ) for all θ."""
    rng = random.Random(7)
    for _ in range(300):
        a, b, ab = (rng.uniform(-10.0, 10.0) for _ in range(3))
        layer = orthogonal_demand(a, b, ab)
        assert layer.along_1 >= 0.0 and layer.along_2 >= 0.0
        for k in range(180):
            t = math.radians(k)
            c, s = math.cos(t), math.sin(t)
            acting = a * c * c + b * s * s + 2.0 * ab * s * c
            provided = layer.along_1 * c * c + layer.along_2 * s * s
            assert provided >= acting - 1e-9


def test_the_sandwich_splits_membrane_and_bending_between_the_faces() -> None:
    # Pure axial tension: half to each face.
    demand = sandwich(_row(n11=100.0), lever_arm=0.2)
    assert demand.plus.along_1 == pytest.approx(50.0)
    assert demand.minus.along_1 == pytest.approx(50.0)
    # Pure bending: M/z at the face in tension, nothing at the other.
    demand = sandwich(_row(m11=10.0), lever_arm=0.2)
    assert demand.plus.along_1 == pytest.approx(50.0)
    assert demand.minus.along_1 == 0.0
    with pytest.raises(ValueError):
        sandwich(_row(), lever_arm=0.0)


def test_contour_fields() -> None:
    row = _row(m11=-6.0, m22=2.0, m12=1.0)
    # -3 face: (6, -2, 1) -> M2* = -1 < 0, so M1* = 6 + 1²/2.
    assert wood_armer_field(row, "MW1-") == pytest.approx(6.5)
    assert wood_armer_field(row, "MW2-") == 0.0
    # +3 face: (-6, 2, 1) -> M1* = -5 < 0, so M2* = 2 + 1²/6.
    assert wood_armer_field(row, "MW1+") == 0.0
    assert wood_armer_field(row, "MW2+") == pytest.approx(2.0 + 1.0 / 6.0)
