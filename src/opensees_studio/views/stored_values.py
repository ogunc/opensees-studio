"""What a dialog gives back when it shows only part of what is stored.

A window builds the settings from its fields. A value it has no field for (one a script
or a newer window wrote) must come back as it was stored, not as the class default.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableWidgetItem

STORED = Qt.ItemDataRole.UserRole + 20
"""Where a table row keeps, on its first cell, the object it was filled from."""


def edited[Model: BaseModel](stored: Model, **shown: Any) -> Model:
    """``stored`` with the values the dialog shows, validated; the rest as it was stored."""
    values = {name: getattr(stored, name) for name in type(stored).model_fields}
    return type(stored)(**{**values, **shown})


def keep_stored(item: QTableWidgetItem, stored: BaseModel | None) -> None:
    item.setData(STORED, stored)


def stored_of[Model: BaseModel](item: QTableWidgetItem | None, default: Model) -> Model:
    """The object the row of ``item`` was filled from, or ``default`` for a row added here."""
    found = item.data(STORED) if item is not None else None
    return found if isinstance(found, type(default)) else default


__all__ = ["STORED", "edited", "keep_stored", "stored_of"]
