"""The material form says Bilin is deprecated and points to IMKBilin; IMKBilin has no note."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from opensees_studio.core import Bilin, IMKBilin
from opensees_studio.views.dialogs.material_forms import form_for


def test_bilin_shows_the_deprecation_and_points_to_imkbilin(qtbot) -> None:  # type: ignore[no-untyped-def]
    form = form_for(Bilin(id=1))
    qtbot.addWidget(form)
    note = form.deprecation_note  # type: ignore[attr-defined]
    assert note is not None
    assert "Deprecated" in note.text() and "IMKBilin" in note.text()


def test_imkbilin_edits_its_21_parameters_without_a_note(qtbot) -> None:  # type: ignore[no-untyped-def]
    form = form_for(IMKBilin(id=1))
    qtbot.addWidget(form)
    assert form.deprecation_note is None  # type: ignore[attr-defined]
    assert len(form.widgets) == 21  # type: ignore[attr-defined]
    model = form.read(1)
    assert isinstance(model, IMKBilin) and len(model.opensees_args()) == 21
