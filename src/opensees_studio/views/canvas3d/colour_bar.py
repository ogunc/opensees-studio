"""The colour bar of a result drawn on the model, the same in every renderer.

PyVista's default label format is VTK's ``%-#6.3g``, which keeps the decimal point
("357.", "0.00"), and with the labels above a horizontal bar its title sat on the
middle label at 125 %. The labels go under the bar, with the title below them, and
read "357", "0".
"""

from __future__ import annotations

from typing import Any

#: Three significant digits, no forced decimal point.
LABEL_FORMAT = "%.3g"


def bar_args(title: str) -> dict[str, Any]:
    """``scalar_bar_args`` for ``add_mesh``."""
    return {"title": title, "n_labels": 5, "fmt": LABEL_FORMAT}


def labels_under_bar(plotter: Any, title: str) -> None:
    """Put the labels of ``title``'s bar under it, away from its title."""
    bars = getattr(plotter, "scalar_bars", None)  # PyVista's ScalarBars: no .get()
    try:
        bar = bars[title] if bars is not None and title in bars else None
    except TypeError:  # a stand-in plotter of the tests
        bar = None
    if bar is not None and hasattr(bar, "SetTextPositionToPrecedeScalarBar"):
        bar.SetTextPositionToPrecedeScalarBar()
