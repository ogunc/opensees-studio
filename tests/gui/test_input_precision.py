"""Every numeric input keeps every digit, typed in or shown again (slice 19).

:mod:`tests.gui.precision_probe` builds every dialog and panel the interface
probe can construct, from example projects whose floats have 15 significant
digits, and reads back what each would hand to the model or put on the
clipboard: no number may come back as one of those values rounded. Then it
types a 15-digit value into every float field, editable line edit and table
cell, commits it as the user would, and reads again: the typed value must come
back exactly. Each direction runs twice with different values, so a default or
a catalog number that happens to look like a rounded input is not mistaken for
one.

Integer spin boxes are left out: they hold counts (stations, modes, bars,
iterations, fibres), whole numbers by design. Combo boxes are enumerated choices.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

import pytest

from tests.gui.interface_probe import EXAMPLES, _widget_classes, build_every_widget
from tests.gui.precision_probe import Loss, dispose, inputs_of, scan

pytestmark = pytest.mark.gui

#: The examples scanned: the office building reaches most windows, the bridge
#: fills the influence line case (its axles), the cantilever a fibre section.
SCANNED = (
    "building_office.osmodel",
    "bridge_influence_line.osmodel",
    "ex3_canti2d_inelastic_fiber_section.osmodel",
)

#: Every widget class of the views, by name: one test each.
WINDOWS = sorted({cls.__name__ for cls in _widget_classes()})

#: The inventory may only grow; a lower count means the probe stopped reaching inputs.
INVENTORY_AT_LEAST = {
    "float fields": 650,
    "line edits": 90,
    "editable table cells": 1000,
    "integer spin boxes": 75,
}


@pytest.fixture(scope="module")
def losses(qapp) -> dict[str, list[Loss | str]]:  # type: ignore[no-untyped-def]
    from opensees_studio.services.persistence import load_project

    by_window: dict[str, list[Loss | str]] = {}
    for example in SCANNED:
        found, failures = scan(load_project(EXAMPLES / example))
        for loss in found:
            by_window.setdefault(loss.window, []).append(loss)
        for failure in failures:
            by_window.setdefault(failure.split(":", 1)[0], []).append(failure)
    return by_window


@pytest.mark.parametrize("window", WINDOWS)
def test_every_numeric_input_round_trips_at_full_precision(
    losses: dict[str, list[Any]], window: str
) -> None:
    assert not losses.get(window), "\n".join(map(str, losses[window]))


def test_the_inventory_reaches_every_kind_of_input(qapp) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.services.persistence import load_project

    built, _failed = build_every_widget(load_project(EXAMPLES / SCANNED[0]))
    try:
        total: Counter[str] = Counter()
        for widget in built:
            total.update(inputs_of(widget).counts())
        for kind, least in INVENTORY_AT_LEAST.items():
            assert total[kind] >= least, (kind, total)
    finally:
        dispose(built)
