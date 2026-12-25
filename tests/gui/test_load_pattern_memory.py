"""The load dialogs offer the last pattern used, but not another project's (audit H6)."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from opensees_studio.views.dialogs import load_target
from opensees_studio.views.dialogs.load_target import LoadTargetBox


@pytest.mark.gui
def test_the_last_pattern_is_offered_while_it_is_the_same_pattern(qtbot) -> None:  # type: ignore[no-untyped-def]
    patterns = [(1, "DEAD"), (2, "LIVE")]
    load_target.remember_pattern(2, "LIVE")
    box = LoadTargetBox(patterns)
    qtbot.addWidget(box)
    assert box.pattern_id() == 2


@pytest.mark.gui
def test_another_projects_pattern_with_the_same_id_is_not_offered(qtbot) -> None:  # type: ignore[no-untyped-def]
    load_target.remember_pattern(2, "LIVE")
    # Another project: its pattern 2 is the wind, not the live load.
    other = [(1, "DEAD"), (2, "WIND")]
    assert load_target.last_pattern_id(other) is None
    box = LoadTargetBox(other)
    qtbot.addWidget(box)
    assert box.pattern_id() == 1


@pytest.mark.gui
def test_the_assign_load_dialog_remembers_the_name_with_the_id(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.assign_load import AssignLoadDialog

    dlg = AssignLoadDialog(1, existing_patterns=[(1, "DEAD"), (3, "SNOW")])
    qtbot.addWidget(dlg)
    dlg._pattern_cb.setCurrentIndex(dlg._pattern_cb.findData(3))
    dlg._spinboxes["Fz"].setValue(-1.0)  # a zero load is refused with a message box
    dlg._on_accept()
    assert load_target.last_pattern_id([(3, "SNOW")]) == 3
    assert load_target.last_pattern_id([(3, "LIVE")]) is None
    again = AssignLoadDialog(1, existing_patterns=[(1, "DEAD"), (3, "SNOW")])
    qtbot.addWidget(again)
    assert again.selected_pattern_id() == 3
