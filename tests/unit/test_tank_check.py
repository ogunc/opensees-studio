"""AWWA D100-21 check of an elevated tank's columns, struts and rods, by hand."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.tanks import awwa_d100 as d100
from opensees_studio.core.tanks.check import (
    LoadSet,
    PipeProperties,
    check_pipe,
    check_rod,
    group_role,
    pipe_allowables,
)

KSI = d100.KSI
IN = 0.0254

# Pipe12STD: OD 12.75 in., t 0.375 in. (nominal), A 14.6 in², I 279 in⁴.
PIPE = PipeProperties(od=12.75 * IN, t=0.375 * IN, area=14.6 * IN**2, inertia=279.0 * IN**4)


def test_group_roles():
    assert group_role("Columns Pipe12STD") == "column"
    assert group_role("Puntales Pipe5STD") == "strut"
    assert group_role("Tensores Ø25.4 mm") == "rod"
    assert group_role("Legs L4X4") is None


def test_pipe_allowables_take_the_lesser_fl():
    fy = 36 * KSI
    length = 6.67
    klr, fa, fb = pipe_allowables(PIPE, fy, length)
    r = math.sqrt(279.0 / 14.6) * IN
    assert klr == pytest.approx(length / r)
    # R/t = 6.375 / 0.375 = 17: Method 1 gives Fy/2 = 18 ksi, the structural FL 18 ksi.
    assert fb == pytest.approx(18 * KSI)
    cc = math.sqrt(math.pi**2 * d100.E_STEEL / fb)
    assert fa == pytest.approx(fb * (1 - 0.5 * (klr / cc) ** 2))
    # A thin wall: R/t = 200 -> 233 x 36 / (2 x 366) = 11.46 ksi governs.
    thin = PipeProperties(od=40 * IN, t=0.1 * IN, area=12.5 * IN**2, inertia=2500.0 * IN**4)
    assert pipe_allowables(thin, fy, 1.0)[2] == pytest.approx(233 * fy / (2 * 366))


def test_check_pipe_eq_3_6_and_the_increase():
    fy = 36 * KSI
    _klr, fa_allow, fb_allow = pipe_allowables(PIPE, fy, 6.67)
    p = -200e3  # N, compression
    m = 20e3  # N·m
    sets = [LoadSet("gravity", p, m, False), LoadSet("wind", 1.5 * p, 1.5 * m, True)]
    check = check_pipe(1, "column", "Pipe12STD", PIPE, fy, 6.67, sets)
    assert check is not None
    fa = -p / PIPE.area
    fb = m / PIPE.modulus
    gravity = fa / fa_allow + fb / fb_allow
    wind = 1.5 * gravity / (4 / 3)
    assert check.ratio == pytest.approx(max(gravity, wind))
    assert check.governing == ("wind" if wind > gravity else "gravity")
    assert check.limit == 120.0 and not check.slender
    tension = check_pipe(2, "strut", "Pipe12STD", PIPE, fy, 6.67, [LoadSet("t", 100e3, 0.0, False)])
    assert tension is not None
    assert tension.ratio == pytest.approx(100e3 / PIPE.area / (18 * KSI))
    assert tension.limit == 175.0
    assert check_pipe(3, "strut", "x", PIPE, fy, 6.67, []) is None


def test_check_rod_table_5():
    fy = 36 * KSI
    area = math.pi * (25.4e-3) ** 2 / 4
    sets = [LoadSet("D", -10.0, 0.0, False), LoadSet("W", 60e3, 0.0, True)]
    check = check_rod(7, "Ø25.4 mm", area, fy, 8.0, sets)
    assert check is not None
    assert check.ratio == pytest.approx(60e3 / area / (18 * KSI * 4 / 3))
    assert check.governing == "W" and check.lateral and check.ok == (check.ratio <= 1.0)
    class_1 = check_rod(7, "x", area, 33 * KSI, 8.0, [LoadSet("D", 60e3, 0.0, False)])
    assert class_1 is not None
    assert class_1.ratio == pytest.approx(60e3 / area / (15 * KSI))
