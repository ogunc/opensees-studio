"""Assign → Section and Material start from what the selected elements have.

The menu audit's second solved model (``portal_pushover`` with columns on one
section and the beam on another) found Assign → Section opening on the first
section of the library: an OK without an edit put the whole selection on it. The
dialogs now show the selection's own section or material, and with a mixed
selection offer first to keep each element's own, so an OK changes nothing.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from opensees_studio.views.dialogs.assign_property import (
    AssignMaterialDialog,
    AssignSectionDialog,
)

pytestmark = pytest.mark.gui

ITEMS = [SimpleNamespace(id=i, name=f"P{i}", type="Elastic") for i in (1, 2, 3)]


@pytest.mark.parametrize(
    ("dialog", "read"),
    [(AssignSectionDialog, "section_id"), (AssignMaterialDialog, "material_id")],
)
def test_the_dialog_starts_from_the_selection(qtbot, dialog, read) -> None:  # type: ignore[no-untyped-def]
    one = dialog(ITEMS, 2, current={2})
    qtbot.addWidget(one)
    assert getattr(one, read)() == 2
    assert one._combo.count() == 3

    mixed = dialog(ITEMS, 3, current={1, 3})
    qtbot.addWidget(mixed)
    assert getattr(mixed, read)() is None  # each element keeps its own
    assert mixed._combo.count() == 4
    assert mixed._combo.itemText(0).startswith("(keep each")
    mixed._combo.setCurrentIndex(3)
    assert getattr(mixed, read)() == 3

    unknown = dialog(ITEMS, 1)
    qtbot.addWidget(unknown)
    assert getattr(unknown, read)() == 1
