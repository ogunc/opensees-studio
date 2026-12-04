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


# ── full-precision twins for Copy ────────────────────────────────────────────


def test_full_digits_is_the_shortest_exact_text() -> None:
    from opensees_studio.core.number_format import full_digits

    assert full_digits(29000.0) == "29000"
    assert full_digits(0.1) == "0.1"
    assert full_digits(1e-10) == "1e-10"
    assert full_digits(-0.0) == "0"
    assert float(full_digits(1.23456789012345)) == 1.23456789012345


def test_with_copy_text_gives_each_rounded_text_its_full_twin() -> None:
    from dataclasses import dataclass

    from opensees_studio.core.number_format import Shown, format_number, with_copy_text

    @dataclass(frozen=True)
    class Row:
        label: str
        value: str

    value = 1.23456789012345
    rows = with_copy_text(lambda: [Row("x", format_number(value)), Row("n", format_number(2.0))])
    assert rows[0].value == "1.235"
    assert isinstance(rows[0].value, Shown) and rows[0].value.full == repr(value)
    assert not isinstance(rows[1].value, Shown)  # nothing left out: no twin
    assert format_number(value) == "1.235"  # the full mode ends with the build


def test_fill_and_shown_number_keep_every_digit_of_a_composed_text() -> None:
    import pickle

    from opensees_studio.core.number_format import fill, shown_number

    text = fill("r = {r} of {n}", r=shown_number(0.123456789), n=3)
    assert text == "r = 0.123 of 3"
    assert text.full == "r = 0.123456789 of 3"  # type: ignore[attr-defined]
    assert fill("{} apart", shown_number(2.0)) == "2 apart"
    assert not hasattr(fill("{} apart", shown_number(2.0)), "full")
    assert pickle.loads(pickle.dumps(text)).full == text.full  # type: ignore[attr-defined]
