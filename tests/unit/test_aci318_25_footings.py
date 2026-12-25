"""Footings and hooks of ACI 318-25: 13.2.6.2 and 25.4.3.1."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

from opensees_studio.core.design.combined_footing import (
    CombinedFooting,
    CombinedLoad,
    FootingColumn,
    check_combined_footing,
)
from opensees_studio.core.design.footing import (
    Footing,
    FootingLoad,
    check_footing,
    hooked_development_length,
)
from opensees_studio.services.drawings.rc_members import development, round_up

NEW = "ACI 318-25"
PSI = 0.006894757293168361  # MPa
INCH = 25.4


@pytest.mark.parametrize(
    ("number", "size_factor"),
    [(5, 1.0), (9, 1.0), (10, 1.15), (11, 1.15), (14, 1.3), (18, 1.5)],
)
def test_hook_is_that_of_the_inch_pound_edition(number: int, size_factor: float) -> None:
    db = {9: 1.128, 10: 1.27, 11: 1.41, 14: 1.693, 18: 2.257}.get(number, number / 8.0)
    inches = 60_000.0 * size_factor / (50.0 * math.sqrt(4000.0)) * db
    mm = hooked_development_length(db * INCH, 4000.0 * PSI, 60_000.0 * PSI, code=NEW)
    assert mm / INCH == pytest.approx(max(inches, 8.0 * db, 6.0), rel=2e-3)


def test_the_drawings_use_the_same_hook() -> None:
    ordinary = development("Ø20", 20.0, 28.0, 420.0, False, NEW)
    assert ordinary.ldh == round_up(420.0 * 20.0 / (4.15 * math.sqrt(28.0)))
    special = [development("Ø20", 20.0, 28.0, 420.0, True, code) for code in ("ACI 318-19", NEW)]
    assert special[0] == special[1]  # 18.8.5.1 did not change


def test_shear_of_a_rigid_footing() -> None:
    old = Footing(length_x=3000.0, width_y=3000.0, thickness=700.0, cx=500.0, cy=500.0, fc=28.0)
    new = replace(old, code=NEW)
    load = [FootingLoad((0.0, 0.0, 2.0e6))]
    before, after = check_footing(old, [], load), check_footing(new, [], load)

    d = old.d_x
    rho = old.steel_area("x") / (3000.0 * d)
    lam_s = math.sqrt(2.0 / (1.0 + 0.004 * d))
    name = "One-way shear (X direction)"
    assert before.ratio(name) / after.ratio(name) == pytest.approx(
        0.17 / (0.66 * lam_s * rho ** (1.0 / 3.0)), rel=1e-6
    )
    mean = (old.d_x + old.d_y) / 2.0
    punching = "Two-way shear (punching)"
    assert after.ratio(punching) / before.ratio(punching) == pytest.approx(
        math.sqrt(2.0 / (1.0 + 0.004 * mean)), rel=1e-6
    )
    by_name = {c.name: c.reference for c in after.checks}
    assert by_name[name] == "ACI 318-25 13.2.6.2"
    assert not any("318-19" in reference for reference in by_name.values())
    assert not any("318-25" in c.reference for c in before.checks)


def test_a_combined_footing_follows_the_edition() -> None:
    columns = tuple(
        FootingColumn(x=x, y=0.0, cx=400.0, cy=400.0, label=f"node {i}")
        for i, x in ((1, -1500.0), (2, 1500.0))
    )
    old = CombinedFooting(6000.0, 2500.0, 700.0, columns, fc=28.0, top_bar_diameter=16.0)
    zero = FootingLoad((0.0, 0.0, 1.2e6))
    load = [CombinedLoad((zero, zero))]
    before = check_combined_footing(old, [], load)
    after = check_combined_footing(replace(old, code=NEW), [], load)
    for name in ("One-way shear (X direction)", "Two-way shear (punching)"):
        assert 0.0 < after.ratio(name) < before.ratio(name)
    assert not any("318-19" in c.reference for c in after.checks)
