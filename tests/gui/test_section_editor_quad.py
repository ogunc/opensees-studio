"""Quadrilateral patches in the Fiber Section Editor."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from opensees_studio.core import FiberSection, QuadPatch
from opensees_studio.views.dialogs.section_editor import FiberSectionEditor

TRAPEZOID = (-0.2, 0.15, -0.16, 0.11, 0.16, 0.11, 0.2, 0.15)
"""A cover strip of the RC frame example: outer face, then the core's edge."""


def _set_corners(editor: FiberSectionEditor, values: tuple[float, ...]) -> None:
    for field, value in zip(editor._quad_corners, values, strict=True):
        field.setValue(value)


@pytest.mark.gui
def test_a_quadrilateral_is_added_drawn_and_kept(qtbot) -> None:  # type: ignore[no-untyped-def]
    editor = FiberSectionEditor([1, 2])
    qtbot.addWidget(editor)
    editor.show()
    editor._patch_type.setCurrentIndex(2)
    assert editor._quad_corners[0].isVisible()
    assert not editor._rect_yi.isVisible()
    _set_corners(editor, TRAPEZOID)
    editor._quad_nij.setValue(2)
    editor._quad_njk.setValue(8)
    editor._add_patch_btn.click()

    (patch,) = editor.result_section().patches
    assert isinstance(patch, QuadPatch)
    assert patch.corners == ((-0.2, 0.15), (-0.16, 0.11), (0.16, 0.11), (0.2, 0.15))
    assert (patch.n_fib_ij, patch.n_fib_jk) == (2, 8)
    assert editor._item_list.item(0).text().startswith("Quad patch")
    assert "Fibres: 16" in editor._props_label.text()

    reopened = FiberSectionEditor([1, 2], existing=editor.result_section())
    qtbot.addWidget(reopened)
    assert reopened.result_section().patches == [patch]
    assert reopened._item_list.item(0).text() == editor._item_list.item(0).text()


@pytest.mark.gui
def test_a_clockwise_quadrilateral_is_refused_with_the_reason(qtbot) -> None:  # type: ignore[no-untyped-def]
    editor = FiberSectionEditor([1])
    qtbot.addWidget(editor)
    editor._patch_type.setCurrentIndex(2)
    _set_corners(editor, (-0.2, -0.2, -0.2, 0.2, 0.2, 0.2, 0.2, -0.2))
    editor._add_patch_btn.click()
    assert editor.result_section() == FiberSection(id=1, name="", patches=[])
    assert "counter-clockwise" in editor._patch_error.text()
