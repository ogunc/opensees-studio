"""How many steps a pushover takes to its target."""

from __future__ import annotations

import pytest

from opensees_studio.core.analysis import pushover_steps


@pytest.mark.parametrize(
    ("target", "step", "steps"),
    [
        (0.3, 0.1, 3),  # 2.9999999999999996: used to run 2 steps and stop at 0.2
        (-0.3, 0.1, 3),
        (0.15, 0.001, 150),  # 149.99999999999997
        (0.15, 0.003, 50),  # 50.00000000000001
        (0.5, 1e-4, 5000),
        (1.0, 0.3, 3),  # not a whole number of steps: the last whole step before
        (0.05, 0.1, 0),
    ],
)
def test_a_decimal_target_takes_its_whole_number_of_steps(
    target: float, step: float, steps: int
) -> None:
    assert pushover_steps(target, step) == steps
