"""How a number is shown: at most three decimals, or scientific notation.

One rule for the interface and the reports (:func:`format_number`):

* a value that needs no more than three decimals shows as it is: ``0.05``,
  ``6.5``, ``29000``;
* a value from ``0.1`` up to a million shows rounded to three decimals, without
  trailing zeros: ``3.33333`` shows ``3.333``, ``0.12349`` shows ``0.123``;
* a value under ``0.1`` whose three decimals are within 0.05 % of it shows
  fixed too: ``0.0600000001`` shows ``0.06``;
* any other smaller or larger value shows in scientific notation with at most three
  decimals in the mantissa and no ``+`` or leading zeros in the exponent:
  ``0.000123456`` shows ``1.235e-4``, ``200000000`` shows ``2e8``.

Nothing is stored rounded: the value keeps every digit and only its text is
shortened. :func:`is_rounded` says when that text no longer reads back to the
exact value, which a numeric field marks with a yellowish background.

Pure Python: no Qt, safe to use from a script or a headless backend.
"""

from __future__ import annotations

import math

__all__ = ["DECIMALS", "format_number", "is_rounded"]

DECIMALS = 3
"""Most decimals a number shows, in fixed or scientific notation."""

_FIXED_MIN = 0.1
"""Below this a rounded value goes to scientific notation, so it keeps three significant digits."""

_FIXED_MAX = 1e6
"""From this up every value shows in scientific notation."""


def _strip(text: str) -> str:
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _scientific(value: float, decimals: int) -> str:
    mantissa, exponent = f"{value:.{decimals}e}".split("e")
    mantissa = _strip(mantissa)
    if mantissa in ("10", "-10"):  # 9.9996e4 rounds up to 10.000e4
        mantissa, exponent = mantissa[:-1], str(int(exponent) + 1)
    return f"{mantissa}e{int(exponent)}"


def format_number(value: float, decimals: int = DECIMALS) -> str:
    """The text of ``value`` with at most ``decimals`` decimals, or in scientific notation.

    ``0`` and ``-0`` show ``0``; ``nan`` and ``inf`` show as Python writes them.
    ``decimals`` (at least 1) is three everywhere except where the user chooses
    more, as in the Results panel.
    """
    decimals = max(1, int(decimals))
    value = float(value)
    if value == 0.0:
        return "0"
    if not math.isfinite(value):
        return repr(value)
    magnitude = abs(value)
    if magnitude >= _FIXED_MAX:
        return _scientific(value, decimals)
    fixed = _strip(f"{value:.{decimals}f}")
    # Half a unit of the next decimal: 0.05 % of the value for three decimals.
    close_enough = 5.0 * 10.0 ** -(decimals + 1)
    if magnitude >= _FIXED_MIN or abs(float(fixed) - value) <= close_enough * magnitude:
        return fixed
    return _scientific(value, decimals)


def is_rounded(value: float) -> bool:
    """Whether :func:`format_number` shows ``value`` with fewer digits than it has."""
    value = float(value)
    if not math.isfinite(value):
        return False
    return float(format_number(value)) != value
