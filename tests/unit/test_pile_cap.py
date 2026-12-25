"""Pile caps (core.design.pile_cap): published examples, statics and the sizing.

ACI MNL-17(21) Volume 2, Strut-and-tie Example 5 (five piles), and the
StructurePoint pile cap on eight piles are also cases of the verification
manual (D-45, D-46); here are the pieces they do not reach.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from opensees_studio.core.design.footing import FootingLoad
from opensees_studio.core.design.pile_cap import (
    PileCap,
    arrangement,
    check_pile_cap,
    pile_perimeter,
    shear_share,
    size_pile_cap,
    strut_and_tie,
)
from opensees_studio.services.verification import design_foundations as manual


def _cap(count: int = 4, **options) -> PileCap:  # type: ignore[no-untyped-def]
    values = {
        "piles": tuple(arrangement(count, 1200.0)),
        "pile_size": 400.0,
        "edge": 400.0,
        "thickness": 900.0,
        "cx": 500.0,
        "cy": 500.0,
        "allowable_compression": 900e3,
    }
    return PileCap(**{**values, **options})


def _named(result, name):  # type: ignore[no-untyped-def]
    return next(c for c in result.checks if c.name == name)


@pytest.mark.parametrize("case", [manual._five_pile_cap, manual._eight_pile_cap])
def test_the_published_examples(case) -> None:  # type: ignore[no-untyped-def]
    for check in case():
        assert check.computed == pytest.approx(check.reference, rel=check.tolerance), check


@pytest.mark.parametrize("count", range(2, 13))
def test_standard_arrangements_keep_the_spacing_and_the_centre(count: int) -> None:
    cap = _cap(count)
    assert len(cap.piles) == count
    assert np.abs(np.mean(cap.piles, axis=0)).max() < 1e-9
    # The middle pile of five is nearer than the four of the square.
    nearest = 1200.0 / math.sqrt(2.0) * (1.0 if count == 5 else math.sqrt(2.0))
    assert cap.min_spacing() >= min(nearest, 1200.0) - 1e-6
    hull = replace(cap, outline="hull")
    assert hull.area <= cap.area + 1e-6
    # Every pile is at least the edge distance inside either outline.
    for shape in (cap, hull):
        x0, x1, y0, y1 = shape.bounds()
        for x, y in shape.piles:
            assert min(x - x0, x1 - x, y - y0, y1 - y) >= shape.edge - 1e-6


def test_the_reactions_balance_the_load_the_weight_and_the_moments() -> None:
    cap = _cap(7, offset_x=80.0, offset_y=-50.0, pedestal_height=600.0, soil_cover=500.0)
    load = FootingLoad((60e3, -40e3, 2.0e6), (90e6, 150e6, 20e6), "S")
    result = check_pile_cap(cap, [load], [])
    forces = np.array([p.service_max for p in result.piles])
    xy = np.array(cap.piles)
    assert forces.sum() == pytest.approx(2.0e6 + cap.weight())
    # The action on the cap is the reversed reaction, moved down to the piles' heads.
    fx, fy, fz = -60e3, 40e3, -2.0e6
    drop = cap.pedestal_height + cap.thickness
    weight = cap.weight() - cap.slab_weight()  # the pedestal, under the column
    my = -150e6 + fx * drop - cap.offset_x * (fz - weight)
    mx = -90e6 - fy * drop + cap.offset_y * (fz - weight)
    assert (forces * xy[:, 0]).sum() == pytest.approx(my, rel=1e-6)
    assert -(forces * xy[:, 1]).sum() == pytest.approx(mx, rel=1e-6)


def test_the_weight_of_a_cap_off_the_centre_of_its_piles_tilts_it() -> None:
    # The rectangle round three piles has its centre 1200 √3 / 12 above theirs.
    result = check_pile_cap(_cap(3), [FootingLoad((0.0, 0.0, 0.0), label="S")], [])
    low, other, top = (p.service_max for p in result.piles)
    arm = 1200.0 * math.sqrt(3.0) / 2.0
    assert low + other + top == pytest.approx(_cap(3).weight())
    assert top * 2.0 * arm / 3.0 - 2.0 * low * arm / 3.0 == pytest.approx(
        _cap(3).weight() * arm / 6.0
    )


def test_the_lateral_force_is_shared_with_the_torsion() -> None:
    cap = _cap(4, allowable_lateral=50e3)
    result = check_pile_cap(cap, [FootingLoad((100e3, 0.0, 1.0e6), (0.0, 0.0, 0.0), "S")], [])
    assert [p.lateral for p in result.piles] == pytest.approx([25e3] * 4)
    assert _named(result, "Pile lateral force").ratio == pytest.approx(0.5)
    twisted = check_pile_cap(cap, [FootingLoad((0.0, 0.0, 1.0e6), (0.0, 0.0, 96e6), "S")], [])
    arm = 600.0 * math.sqrt(2.0)
    assert [p.lateral for p in twisted.piles] == pytest.approx([96e6 / (4 * arm)] * 4)


def test_two_piles_cannot_take_a_moment_about_their_line() -> None:
    cap = _cap(2)
    along = check_pile_cap(cap, [FootingLoad((0.0, 0.0, 1e6), (0.0, 50e6, 0.0), "S")], [])
    assert not along.requires_verification
    across = check_pile_cap(cap, [FootingLoad((0.0, 0.0, 1e6), (50e6, 0.0, 0.0), "S")], [])
    assert "one line" in across.requires_verification


def test_a_pulled_pile_needs_tension_capacity_and_top_bars() -> None:
    cap = _cap(4, with_weight=False)
    load = FootingLoad((0.0, 0.0, 100e3), (0.0, 900e6, 0.0), "U")
    result = check_pile_cap(cap, [load], [load])
    assert _named(result, "Pile tension").ratio == math.inf
    assert _named(result, "Flexure (top bars)").ratio == math.inf
    held = check_pile_cap(
        replace(cap, allowable_tension=500e3, top_bar_diameter=20.0), [load], [load]
    )
    assert _named(held, "Pile tension").ratio < 1.0
    assert _named(held, "Flexure (top bars)").ratio < 1.0
    assert any("tension" in note for note in held.notes)


def test_a_pile_counts_for_shear_by_its_distance_to_the_section() -> None:
    assert [shear_share(d, 400.0) for d in (-300.0, -200.0, 0.0, 100.0, 200.0, 900.0)] == [
        0.0, 0.0, 0.5, 0.75, 1.0, 1.0,
    ]  # fmt: skip


def test_the_perimeter_of_a_corner_pile_is_shorter_than_the_round_one() -> None:
    cap = _cap(4)
    corner, _alpha = pile_perimeter(cap, cap.piles[0], 700.0)
    assert corner < math.pi * 1100.0
    middle, alpha = pile_perimeter(_cap(9), (0.0, 0.0), 700.0)
    assert middle == pytest.approx(math.pi * 1100.0)
    assert alpha == 40.0


def test_the_truss_is_in_equilibrium() -> None:
    cap = _cap(4)
    truss = strut_and_tie(cap, [500e3] * 4)
    assert truss is not None
    for strut in truss.struts:
        run = math.hypot(strut.hx, strut.hy)
        assert strut.force * math.sin(math.radians(strut.angle)) == pytest.approx(500e3)
        assert math.tan(math.radians(strut.angle)) == pytest.approx(truss.z / run)
    # Two piles on each side, run from the quarter of the column.
    assert truss.tie_x == pytest.approx(2 * 500e3 * (600.0 - 125.0) / truss.z)
    # The upper node is inside the cap: its middle is z above the bars.
    d = (cap.d_x + cap.d_y) / 2.0
    assert truss.z + truss.node_depth / 2.0 == pytest.approx(d, rel=1e-4)
    # A column too small for its load has no such node.
    assert strut_and_tie(replace(cap, cx=150.0, cy=150.0), [5000e3] * 4) is None


def test_the_method_chooses_what_is_checked() -> None:
    load = FootingLoad((0.0, 0.0, 2.4e6), label="U")
    names = {
        method: {c.name for c in check_pile_cap(_cap(method=method), [], [load]).checks}
        for method in ("auto", "sectional", "strut_and_tie")
    }
    assert "Strut at the pile" in names["auto"] & names["strut_and_tie"]
    assert "Strut at the pile" not in names["sectional"]
    assert "Two-way shear at the column" in names["auto"] & names["sectional"]
    assert "Two-way shear at the column" not in names["strut_and_tie"]
    # Far piles leave the critical sections alone: auto keeps to the sections.
    far = _cap(piles=tuple(arrangement(4, 3600.0)))
    assert not check_pile_cap(far, [], [load]).strut_and_tie


def test_aci_318_25_drops_the_size_effect_of_close_piles() -> None:
    load = FootingLoad((0.0, 0.0, 2.4e6), label="U")
    old = check_pile_cap(_cap(), [], [load])
    new = check_pile_cap(_cap(code="ACI 318-25"), [], [load])
    name = "Two-way shear at the column"
    d = 900.0 - 150.0 - 20.0
    size = math.sqrt(2.0 / (1.0 + 0.004 * d))
    assert _named(new, name).ratio == pytest.approx(_named(old, name).ratio * size, rel=1e-3)
    assert "318-25" in _named(new, name).reference
    assert "13.4.6.2" in _named(new, "Minimum depth").reference
    # Beyond four diameters the size effect stays.
    wide = tuple(arrangement(4, 1700.0))
    a, b = (
        check_pile_cap(_cap(piles=wide, code=code), [], [load]) for code in
        ("ACI 318-19", "ACI 318-25")
    )  # fmt: skip
    assert _named(a, name).ratio == pytest.approx(_named(b, name).ratio)


def test_sizing_finds_the_fewest_piles_and_a_cap_that_passes() -> None:
    cap = _cap(4, edge=450.0, allowable_compression=600e3, allowable_tension=200e3)
    service = [FootingLoad((50e3, 0.0, 2500e3), (0.0, 300e6, 0.0), "S")]
    strength = [FootingLoad((70e3, 0.0, 3600e3), (0.0, 450e6, 0.0), "U")]
    sized = size_pile_cap(cap, service, strength, spacing=1200.0)
    assert sized is not None
    result = check_pile_cap(sized, service, strength)
    assert max(c.ratio for c in result.checks) <= 1.0
    fewer = replace(sized, piles=tuple(arrangement(len(sized.piles) - 1, 1200.0)))
    assert _named(check_pile_cap(fewer, service, []), "Pile compression").ratio > 1.0
    thinner = replace(sized, thickness=sized.thickness - 50.0)
    assert max(c.ratio for c in check_pile_cap(thinner, service, strength).checks) > 1.0
    kept = size_pile_cap(cap, service, strength, spacing=1200.0, keep_piles=True)
    assert kept is None or kept.piles == cap.piles
    assert size_pile_cap(replace(cap, allowable_compression=50e3), service, strength,
                         spacing=1200.0) is None  # fmt: skip
