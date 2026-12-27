"""Anchor rods of a base plate after ACI 318-25 (Table 21.2.1, 17.5.4.1, 17.8.3, 17.8.4)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from opensees_studio.core.design.base_plate import BasePlate, BasePlateDesign, check_base_plate

PLATE = BasePlate(
    d=0.30, bf=0.30, n_length=0.50, b_width=0.50, tp=0.04, fy=250e6, fc=28e6,
    rods_tension=2, rod_diameter=0.024, rod_futa=400e6, rod_offset=0.20, rod_spacing=0.40,
    edge_distance=0.60, embedment=0.40,
)  # fmt: skip


def _ratios(plate: BasePlate, vu: float = 0.0) -> dict[str, float]:
    found = check_base_plate(plate, pu=-80e3, mu=20e3, vu=vu)
    return {c.name: c.ratio for c in found.checks}


@pytest.mark.parametrize(
    ("redundant", "supplementary", "factor"),
    [(False, False, 0.6175), (False, True, 0.65), (True, False, 0.7125), (True, True, 0.75)],
)
def test_breakout_takes_phi_and_psi_a(redundant: bool, supplementary: bool, factor: float) -> None:
    latest = replace(
        PLATE,
        code="ACI 318-25",
        redundant=redundant,
        supplementary_reinforcement=supplementary,
    )
    name = "Concrete breakout of the rods in tension"
    assert _ratios(latest)[name] == pytest.approx(_ratios(PLATE)[name] * 0.70 / factor)
    steel = "Anchor rod steel in tension"
    assert _ratios(latest)[steel] == pytest.approx(_ratios(PLATE)[steel])


def test_interaction_is_apart_for_steel_and_concrete() -> None:
    old, new = _ratios(PLATE, 60e3), _ratios(replace(PLATE, code="ACI 318-25"), 60e3)
    shear = new["Shear (friction or the rods)"]  # uplift: no friction
    steel = new["Anchor rod steel in tension"]
    concrete = max(v for k, v in new.items() if k.startswith("Concrete breakout"))
    assert new["Rod tension-shear interaction (steel)"] == pytest.approx(
        (steel**2 + shear**2) ** 0.5
    )
    assert new["Rod tension-shear interaction (concrete)"] == pytest.approx(
        (concrete ** (5 / 3) + shear ** (5 / 3)) ** 0.6
    )
    assert "Rod tension-shear interaction" in old
    assert "Rod tension-shear interaction" not in new


def test_a_saved_plate_without_the_options_does_not_change() -> None:
    design = BasePlateDesign(
        node_id=1, n_length=0.5, b_width=0.5, tp=0.04, fc=28e6, rod_diameter=0.024,
        rod_offset=0.2, rod_spacing=0.4, edge_distance=0.6, embedment=0.4,
    )  # fmt: skip
    assert "redundant" not in design.model_dump()
    assert "supplementary_reinforcement" not in design.model_dump()
    kept = design.model_copy(update={"redundant": True})
    assert BasePlateDesign.model_validate(kept.model_dump()) == kept
