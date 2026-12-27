"""ACI 318-19 reinforcement design (``core.design.rc_design``) against hand calculations."""

from __future__ import annotations

import math

import numpy as np
import pytest

from opensees_studio.core.design.aci318 import RcSection
from opensees_studio.core.design.rc_design import (
    Bar,
    BeamDemand,
    RectGeometry,
    bars_fitting,
    beam_layers,
    choose_face,
    column_bars,
    column_candidates,
    column_ratio,
    design_beam,
    design_column,
    minimum_steel,
    required_steel,
    stirrup_spacing,
    with_bars,
)

MPA, MM = 1e6, 1e-3  # SI: N and m
FC, FY = 28e6, 420e6


def _bar(d_mm: int) -> Bar:
    d = d_mm * MM
    return Bar(f"φ{d_mm}", d, math.pi * d * d / 4.0)


BARS = [_bar(d) for d in (12, 16, 20, 25, 28, 32)]
TIES = [_bar(10), _bar(12)]


def _concrete(b: float, h: float, n: int = 40) -> RcSection:
    """A plain rectangle of fibres (no bars yet), depth h along y."""
    ys = (np.arange(n) + 0.5) / n * h - h / 2.0
    zs = (np.arange(8) + 0.5) / 8 * b - b / 2.0
    cells = [(y, z, (h / n) * (b / 8)) for y in ys for z in zs]
    return RcSection(
        concrete=np.asarray(cells), bars=np.zeros((0, 3)), fc=FC, fy=FY, es=200e9, mpa=MPA
    )


def test_required_steel_is_the_closed_form_of_the_stress_block() -> None:
    b, d, mu = 0.3, 0.44, 150e3
    found = required_steel(mu, b, d, FC, FY, MPA)
    assert found is not None
    a = found * FY / (0.85 * FC * b)
    assert 0.9 * found * FY * (d - a / 2.0) == pytest.approx(mu, rel=1e-9)
    assert required_steel(5e6, b, d, FC, FY, MPA) is None  # past εt = 0.005


def test_minimum_steel_of_9612() -> None:
    # 1.4 / fy governs below f'c = 31.4 MPa.
    assert minimum_steel(0.3, 0.44, FC, FY, MPA) == pytest.approx(1.4 / 420.0 * 0.3 * 0.44)


def test_bars_in_a_layer_follow_the_clear_spacing() -> None:
    # 170 mm between the outer bars' faces: 4 φ20 need 4·20 + 3·25 = 155 mm, 5 need 205.
    assert bars_fitting(0.170, _bar(20), MM) == 4
    # Columns: max(40 mm, 1.5 db).
    assert bars_fitting(0.170, _bar(20), MM, column=True) == 3
    face = choose_face([600e-6, 300e-6, 600e-6], 0.170, BARS, MM)
    assert face.bar is not None
    assert all(
        n * face.bar.area >= a for n, a in zip(face.counts, (600e-6, 300e-6, 600e-6), strict=True)
    )
    assert min(face.counts) >= 2


def test_a_face_too_full_for_one_layer_goes_into_two() -> None:
    geometry = RectGeometry(h=0.6, b=0.25, yc=0.0, zc=0.0, cover=0.05)
    assert beam_layers(geometry, _bar(25), 5, MM) == [3, 2]
    assert beam_layers(geometry, _bar(25), 4, MM) == [2, 2]  # never one bar alone


def test_stirrup_spacing_for_shear_and_its_limits() -> None:
    b, d = 0.3, 0.44
    sqrt_fc = math.sqrt(28.0) * MPA
    vc = 0.17 * sqrt_fc * b * d
    tie = _bar(10)
    vu = 0.75 * (vc + 2 * tie.area * 420e6 * d / 0.12)  # needs s = 120 mm exactly
    assert stirrup_spacing(vu, b, d, FC, 420e6, MPA, MM, tie, 2) == pytest.approx(0.1)
    # No shear: d/2 = 220 mm, in steps of 25 mm.
    assert stirrup_spacing(0.0, b, d, FC, 420e6, MPA, MM, tie, 2) == pytest.approx(0.2)
    # Over 0.66 √f'c bw d: too small.
    too_much = 0.75 * (vc + 0.7 * sqrt_fc * b * d)
    assert stirrup_spacing(too_much, b, d, FC, 420e6, MPA, MM, tie, 2) is None


def test_a_designed_beam_carries_its_moments_by_strain_compatibility() -> None:
    geometry = RectGeometry(h=0.5, b=0.3, yc=0.0, zc=0.0, cover=0.05)
    section = _concrete(0.3, 0.5)
    demand = BeamDemand(
        m_pos=(40e3, 180e3, 40e3), m_neg=(220e3, 30e3, 200e3), v=(160e3, 60e3, 150e3)
    )
    beam = design_beam(section, geometry, demand, fyt=420e6, mm=MM, bars=BARS, stirrups=TIES)
    assert beam.ok, beam.notes
    assert beam.plus_y.counts[0] > beam.plus_y.counts[1]  # top steel over the supports
    assert beam.minus_y.counts[1] >= beam.minus_y.counts[0]
    assert beam.stirrups_end.spacing is not None and beam.stirrups_middle.spacing is not None
    assert beam.stirrups_end.spacing <= beam.stirrups_middle.spacing
    assert beam.end_length == pytest.approx(1.0)


def test_a_designed_column_carries_every_demand_with_the_least_steel() -> None:
    geometry = RectGeometry(h=0.5, b=0.5, yc=0.0, zc=0.0, cover=0.05)
    section = _concrete(0.5, 0.5)
    demands = np.array([[2.0e6, 250e3, 120e3], [1.2e6, -300e3, -80e3], [0.4e6, 200e3, 200e3]])
    column = design_column(
        section,
        geometry,
        demands,
        (150e3, 120e3, 0.4e6),
        fyt=420e6,
        mm=MM,
        bars=BARS[1:],
        stirrups=TIES,
    )
    assert column.ok, column.notes
    assert column.bar is not None and 0.01 <= column.rho <= 0.04
    chosen = with_bars(section, column_bars(geometry, column.bar, column.n_top, column.n_side))
    assert column_ratio(chosen, demands) == pytest.approx(column.ratio)
    # Every lighter layout fails (the candidates go by weighted steel, so check by area).
    lighter = [
        c
        for c in column_candidates(geometry, BARS[1:], MM, 0.04)
        if c[0] < column.rho * 0.25 - 1e-12
    ]
    for _steel, bar, n_top, n_side in lighter[:5]:
        trial = with_bars(section, column_bars(geometry, bar, n_top, n_side))
        assert column_ratio(trial, demands) > 1.0
    assert column.ties.spacing is not None
    assert column.ties.spacing <= min(16 * column.bar.diameter, 48 * 0.010, 0.5) + 1e-12


def test_a_column_beyond_four_percent_says_so() -> None:
    geometry = RectGeometry(h=0.3, b=0.3, yc=0.0, zc=0.0, cover=0.05)
    column = design_column(
        _concrete(0.3, 0.3),
        geometry,
        np.array([[5e6, 300e3, 300e3]]),
        (0.0, 0.0, 0.0),
        fyt=420e6,
        mm=MM,
        bars=BARS[1:],
        stirrups=TIES,
    )
    assert not column.ok and column.notes
