"""The development lengths and tie legs the concrete sheets print (ACI 318-19, mm and MPa)."""

from __future__ import annotations

import math

import pytest

from opensees_studio.services.drawings.rc_members import development, round_up, supported_bars

FC = 28.0
FY = 420.0


def test_straight_and_hooked_lengths() -> None:
    # 25.4.2.3: db ≤ 20 mm: fy ψt ψe ψg / (2.1 λ √f'c) db; ≥ 22 mm: / 1.7.
    small = development("φ20", 20.0, FC, FY, special=False)
    assert small.ld_bottom == round_up(FY / (2.1 * math.sqrt(FC)) * 20.0)
    assert small.ld_top == round_up(1.3 * FY / (2.1 * math.sqrt(FC)) * 20.0)
    large = development("φ25", 25.0, FC, FY, special=False)
    assert large.ld_bottom == round_up(FY / (1.7 * math.sqrt(FC)) * 25.0)
    # 25.4.3.1 with ψr = 1.6 and ψc = f'c/105 + 0.6; 18.8.5.1 in a special frame.
    psi_c = FC / 105.0 + 0.6
    assert small.ldh == round_up(FY * psi_c * 1.6 / (23.0 * math.sqrt(FC)) * 20.0**1.5)
    special = development("φ20", 20.0, FC, FY, special=True)
    assert special.ldh == round_up(max(FY * 20.0 / (5.4 * math.sqrt(FC)), 160.0, 150.0))
    assert small.hook == 240.0
    assert small.lap_top == round_up(1.3 * small.ld_top)


@pytest.mark.parametrize(
    ("count", "length", "expected"),
    [
        (2, 400.0, [0, 1]),
        (3, 300.0, [0, 2]),  # clear 130 mm: the middle bar may go unsupported
        (3, 400.0, [0, 1, 2]),  # clear 180 mm > 150
        (4, 420.0, [0, 2, 3]),  # alternate bars, clear 112 mm
        (5, 420.0, [0, 2, 4]),
        (3, 600.0, [0, 1, 2]),  # clear 280 mm > 150: every bar
    ],
)
def test_supported_bars_follow_25_7_2_3(count: int, length: float, expected: list[int]) -> None:
    assert supported_bars(count, length, 20.0) == expected
