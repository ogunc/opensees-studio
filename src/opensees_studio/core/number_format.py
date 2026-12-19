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

Text that ``core`` composes for a table (Object Information, the typical
materials, the applied loads, the masonry conditions, the Check Model messages)
is built through :func:`format_number` too. :func:`with_copy_text` builds it a
second time with every number at full precision and gives each text that
differs its full twin (:class:`Shown`), which the views' Copy puts on the
clipboard instead of the rounded text.

Pure Python: no Qt, safe to use from a script or a headless backend.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

__all__ = [
    "DECIMALS",
    "Shown",
    "fill",
    "format_number",
    "full_digits",
    "is_rounded",
    "shown_number",
    "with_copy_text",
]

_FULL_DIGITS: ContextVar[bool] = ContextVar("full_digits", default=False)
"""While set, :func:`format_number` writes every digit (see :func:`with_copy_text`)."""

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
    if _FULL_DIGITS.get():
        return full_digits(value)
    magnitude = abs(value)
    if magnitude >= _FIXED_MAX:
        return _scientific(value, decimals)
    fixed = _strip(f"{value:.{decimals}f}")
    if abs(float(fixed)) >= _FIXED_MAX:  # 999999.9996 rounds up to a million
        return _scientific(value, decimals)
    # Half a unit of the next decimal: 0.05 % of the value for three decimals.
    close_enough = 5.0 * 10.0 ** -(decimals + 1)
    if magnitude >= _FIXED_MIN or abs(float(fixed) - value) <= close_enough * magnitude:
        return fixed
    return _scientific(value, decimals)


def full_digits(value: float) -> str:
    """Every digit of ``value``: the shortest text that reads back to the same double.

    ``29000.0`` writes ``29000``, ``0.1`` writes ``0.1``, ``1e-10`` writes ``1e-10``.
    """
    value = float(value)
    if value == 0.0:
        return "0"
    text = repr(value)
    return text[:-2] if text.endswith(".0") else text


class Shown(str):
    """The text a cell shows, carrying in :attr:`full` the text Copy puts on the clipboard."""

    full: str

    def __new__(cls, shown: str, full: str) -> Shown:
        text = super().__new__(cls, shown)
        text.full = full
        return text

    def __reduce__(self) -> Any:
        return (Shown, (str(self), self.full))


def shown_number(value: float) -> Shown:
    """:func:`format_number` of ``value``, carrying every digit in :attr:`Shown.full`."""
    return Shown(format_number(value), full_digits(value))


def _full(value: Any) -> Any:
    return getattr(value, "full", value)


def fill(template: str, *args: Any, **values: Any) -> str:
    """``template.format(...)``; a :class:`Shown` when an argument carries a full text.

    ``fill("r = {r}", r=shown_number(0.123456))`` shows ``r = 0.123`` and copies
    ``r = 0.123456``.
    """
    shown = template.format(*args, **values)
    full = template.format(*map(_full, args), **{k: _full(v) for k, v in values.items()})
    return Shown(shown, full) if full != shown else shown


def _twin(shown: Any, full: Any) -> Any:
    """``shown`` with each text that differs from its counterpart in ``full`` made a :class:`Shown`."""
    if isinstance(shown, str):
        if isinstance(full, str) and full != shown:
            return Shown(shown, getattr(full, "full", full))
        return shown
    if isinstance(shown, tuple) and isinstance(full, tuple) and len(shown) == len(full):
        twins = [_twin(a, b) for a, b in zip(shown, full, strict=True)]
        return type(shown)(*twins) if hasattr(shown, "_fields") else tuple(twins)
    if isinstance(shown, list) and isinstance(full, list) and len(shown) == len(full):
        return [_twin(a, b) for a, b in zip(shown, full, strict=True)]
    if isinstance(shown, dict) and isinstance(full, dict) and shown.keys() == full.keys():
        return {key: _twin(value, full[key]) for key, value in shown.items()}
    if (
        dataclasses.is_dataclass(shown)
        and not isinstance(shown, type)
        and type(shown) is type(full)
    ):
        changes = {
            f.name: _twin(getattr(shown, f.name), getattr(full, f.name))
            for f in dataclasses.fields(shown)
            if f.init
        }
        return dataclasses.replace(shown, **changes)
    return shown


def with_copy_text[T](build: Callable[[], T]) -> T:
    """What ``build`` returns, each text in it carrying its full-precision twin for Copy.

    ``build`` runs twice: as it is, and with :func:`format_number` writing every
    digit. The two results have the same shape (only the numbers in their texts
    differ); every text of the first that differs from the second becomes a
    :class:`Shown` whose :attr:`Shown.full` is the second. Texts, tuples (named
    or not), lists, dicts and dataclasses are followed; anything else is kept.
    """
    shown = build()
    token = _FULL_DIGITS.set(True)
    try:
        full = build()
    finally:
        _FULL_DIGITS.reset(token)
    return _twin(shown, full)  # type: ignore[no-any-return]


def is_rounded(value: float) -> bool:
    """Whether :func:`format_number` shows ``value`` with fewer digits than it has."""
    value = float(value)
    if not math.isfinite(value):
        return False
    return float(format_number(value)) != value
