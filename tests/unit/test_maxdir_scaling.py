"""ASCE 7-16 16.2.3 scaling: maximum-direction spectrum of a pair, 0.2-2 T1, 90 % floor."""

from __future__ import annotations

import numpy as np
import pytest

from opensees_studio.core.response_spectrum import maxdir_spectrum, response_spectrum
from opensees_studio.core.scaling import (
    ASCE7_16_RANGE_PRESET,
    RANGE_PRESETS,
    period_range_scale_factors,
)
from opensees_studio.core.target_spectrum import TargetSpectrum

DT = 0.01
T = np.arange(0.0, 15.0, DT)
PERIODS = np.array([0.0, 0.2, 0.5, 1.0, 2.0])


def _motion(freq: float, phase: float = 0.0) -> np.ndarray:
    return 0.3 * np.sin(2 * np.pi * freq * T + phase) * np.exp(-0.15 * T)


def test_a_pair_along_one_direction_gives_that_direction_s_spectrum() -> None:
    a = _motion(1.3)
    c, s = np.cos(0.6), np.sin(0.6)
    single = response_spectrum(DT, a, periods=PERIODS).sa
    assert maxdir_spectrum(DT, c * a, s * a, PERIODS) == pytest.approx(single, rel=1e-12)


def test_the_maximum_direction_lies_between_the_larger_component_and_the_srss() -> None:
    a, b = _motion(1.3), _motion(0.7, 1.0)
    one = response_spectrum(DT, a, periods=PERIODS).sa
    two = response_spectrum(DT, b, periods=PERIODS).sa
    rotd100 = maxdir_spectrum(DT, a, b, PERIODS)
    assert np.all(rotd100 >= np.maximum(one, two) * (1 - 1e-12))
    assert np.all(rotd100 <= np.hypot(one, two) * (1 + 1e-12))


def test_the_asce_preset_scales_the_mean_to_ninety_percent() -> None:
    preset, combine = RANGE_PRESETS["asce7_16"]
    assert preset is ASCE7_16_RANGE_PRESET
    assert (preset.a, preset.b, preset.alpha, combine) == (0.2, 2.0, 0.9, "maxdir")
    target = TargetSpectrum(id=1, kind="user", periods=[0.05, 0.1, 5.0], sa=[0.6, 1.0, 0.2])
    records = {1: (DT, _motion(1.3)), 2: (DT, _motion(0.7, 1.0))}
    result = period_range_scale_factors(
        records,
        target,
        1.0,
        a=preset.a,
        b=preset.b,
        alpha=preset.alpha,
        pairs=[(1, 2)],
        combine=combine,
        standard="ASCE 7-16",
    )
    assert result.factors[1] == result.factors[2]
    assert result.min_ratio == pytest.approx(0.9)
    assert "ASCE 7-16" in result.warnings[0]
