"""Numbers on show: at most three decimals, or scientific notation."""

from __future__ import annotations

import math

import pytest

from opensees_studio.core.number_format import format_number, is_rounded


@pytest.mark.parametrize(
    ("value", "text", "rounded"),
    [
        (0.0, "0", False),
        (-0.0, "0", False),
        (6.5, "6.5", False),
        (29000.0, "29000", False),
        (0.05, "0.05", False),
        (0.001, "0.001", False),
        (-12.25, "-12.25", False),
        (10 / 3, "3.333", True),
        (0.12349, "0.123", True),
        (1234.5678, "1234.568", True),
        (999.9996, "1000", True),
        (0.000123456, "1.235e-4", True),
        (0.0456, "4.56e-2", False),
        (0.06 + 1e-12, "0.06", True),
        (0.0111111, "1.111e-2", True),
        (2e-4, "2e-4", False),
        (200e9, "2e11", False),
        (3.5e6, "3.5e6", False),
        (1234567.0, "1.235e6", True),
        (-9.99996e7, "-1e8", True),
        (1e-10, "1e-10", False),
    ],
)
def test_three_decimals_or_scientific(value: float, text: str, rounded: bool) -> None:
    assert format_number(value) == text
    assert is_rounded(value) is rounded


def test_no_more_than_three_decimals_anywhere() -> None:
    for exponent in range(-12, 13):
        for mantissa in (1.0, 1.23456789, 4.5, 9.87654321):
            text = format_number(mantissa * 10.0**exponent)
            number = text.split("e")[0]
            assert len(number.partition(".")[2]) <= 3, text


def test_not_a_number_and_infinity_show_as_python_writes_them() -> None:
    assert format_number(math.inf) == "inf"
    assert format_number(-math.inf) == "-inf"
    assert format_number(math.nan) == "nan"
    assert not is_rounded(math.nan)
