"""Design → Ground Tank: the AWWA D100-21 calculator dialog."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from opensees_studio.views.dialogs.ground_tank import GroundTankDialog

pytestmark = pytest.mark.gui


def test_the_default_tank_is_reported(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = GroundTankDialog()
    qtbot.addWidget(dialog)
    report = dialog.report()
    assert report is not None
    assert len(report.courses) == 4
    assert report.wind is not None and report.seismic is not None
    # Self-anchored with Ss = 1.0 g, the default tank overturns: the page says so.
    assert not report.ok
    assert "Ms (Eq 13-19)" in dialog._page.toPlainText()


def test_anchoring_the_tank_clears_the_findings(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = GroundTankDialog()
    qtbot.addWidget(dialog)
    dialog._anchored.setChecked(True)
    report = dialog.report()
    assert report is not None and report.spec.anchored
    assert report.seismic is not None and report.seismic.uplift_per_anchor is not None
    assert report.ok, [m.text() for m in report.problems]


def test_courses_follow_the_count_and_a_bad_cell_is_refused(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = GroundTankDialog()
    qtbot.addWidget(dialog)
    dialog._course_count.setValue(5)
    assert dialog._courses.rowCount() == 5
    report = dialog.report()
    assert report is not None and len(report.courses) == 5
    dialog._courses.item(0, 1).setText("abc")
    assert dialog.report() is None
    assert "Course 1" in dialog.error()


def test_water_above_the_shell_is_an_error(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = GroundTankDialog()
    qtbot.addWidget(dialog)
    dialog._depth.setValue(50.0)
    assert dialog.report() is None
    assert dialog.error()
