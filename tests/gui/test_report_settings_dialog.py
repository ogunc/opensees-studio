"""Report → Report Settings: tabs, section order, views, running texts, and the Report tab."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialog, QFileDialog

from opensees_studio.services.report_layout import ReportOptions, ReportSection

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

SECTIONS = [
    ReportSection("model", "Model", 2, None, 1),
    ReportSection("results-dead", "Results — Dead", 2, None, 0),
    ReportSection("results-dead/peaks", "Peaks", 3, "results-dead", 1),
    ReportSection("results-dead/reactions", "Reactions", 3, "results-dead", 1),
]


@pytest.fixture(autouse=True)
def _clean_settings():  # type: ignore[no-untyped-def]
    QSettings().remove("report")
    yield
    QSettings().remove("report")


@pytest.mark.gui
def test_moving_sections_changes_the_order(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.report_options import ReportOptionsDialog

    dialog = ReportOptionsDialog(SECTIONS, ReportOptions())
    qtbot.addWidget(dialog)
    assert dialog.options().order == ()  # untouched: the program's order
    dialog.select("results-dead")
    dialog.move_current(-1)
    dialog.select("results-dead/reactions")
    dialog.move_current(-1)
    dialog.move_current(-1)  # already first in its chapter: stays
    assert dialog.options().order == (
        "results-dead",
        "results-dead/reactions",
        "results-dead/peaks",
        "model",
    )
    dialog.reset_order()
    assert dialog.options().order == ()
    assert dialog.order()[0] == "model"


@pytest.mark.gui
def test_every_tab_round_trips_through_the_settings(qtbot, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.units import UnitSystem
    from opensees_studio.views.dialogs.report_options import (
        ReportOptionsDialog,
        load_options,
        save_options,
    )

    dialog = ReportOptionsDialog(SECTIONS, ReportOptions(), export=False, project_name="Shed")
    qtbot.addWidget(dialog)
    assert [dialog._tabs.tabText(i) for i in range(dialog._tabs.count())] == [
        "General",
        "Sections",
        "Views",
        "Cover",
        "Header and Footer",
        "Numbering",
    ]
    assert dialog._title.placeholderText() == "Shed"
    dialog._views["plan"].setChecked(True)
    dialog._views["isometric"].setChecked(True)
    dialog._title.setText("Nave 1")
    dialog._subtitle.setText("Memoria")
    dialog._header_left.setText("{project}")
    dialog._footer_left.setText("Rev A")
    dialog._page_format.setCurrentIndex(1)
    dialog._units.setCurrentIndex(dialog._units.findData(UnitSystem.SI_MM_KN.value))
    dialog.select("model")
    dialog.move_current(1)
    options = dialog.options()
    assert options.views == ("isometric", "plan")
    assert options.title == "Nave 1" and options.subtitle == "Memoria"
    assert options.header_left == "{project}" and options.footer_left == "Rev A"
    assert options.page_format == "{page} / {pages}"
    assert options.units == UnitSystem.SI_MM_KN.value
    assert options.order[0] == "results-dead"

    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    save_options(options, settings)
    assert load_options(settings) == options

    again = ReportOptionsDialog(SECTIONS, options)
    qtbot.addWidget(again)
    assert again.order()[0] == "results-dead"
    assert again._views["plan"].isChecked() and not again._views["side"].isChecked()
    assert again.options() == options


@pytest.mark.gui
def test_the_preview_button_shows_the_page(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.report_options import ReportOptionsDialog

    seen: list[ReportOptions] = []
    shown: list[str] = []

    def preview(options: ReportOptions) -> str:
        seen.append(options)
        return "<h1>Shed</h1>"

    monkeypatch.setattr(QDialog, "exec", lambda self: shown.append(self.windowTitle()) or 0)
    dialog = ReportOptionsDialog(SECTIONS, ReportOptions(), preview=preview)
    qtbot.addWidget(dialog)
    dialog._show_preview()
    assert len(seen) == 1 and shown == ["Report Preview"]


def _window(qtbot):  # type: ignore[no-untyped-def]
    from opensees_studio.views.main_window import MainWindow

    mw = MainWindow()
    qtbot.addWidget(mw)
    mw._vm.open(EXAMPLES / "cantilever.osmodel")
    return mw


@pytest.mark.gui
def test_the_report_tab_and_menu_hold_the_report_commands(qtbot) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot)
    menu = next(a.menu() for a in mw.menuBar().actions() if a.text() == "&Report")
    assert [a for a in menu.actions() if not a.isSeparator()] == [
        mw._act_report_settings,
        mw._act_preview_report,
        mw._act_export_report,
        mw._act_calc_memory,
        mw._act_export_results_workbook,
    ]
    mw._ribbon.setCurrentTab("report")
    assert mw._act_report_settings.isEnabled()


@pytest.mark.gui
def test_report_settings_saves_and_export_uses_them(qtbot, monkeypatch, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.report_options import ReportOptionsDialog, load_options

    def run(self):  # type: ignore[no-untyped-def]
        self._views["front"].setChecked(True)
        self._title.setText("Puente")
        return QDialog.DialogCode.Accepted.value

    monkeypatch.setattr(ReportOptionsDialog, "exec", run)
    mw = _window(qtbot)
    mw.action("file.report_settings").trigger()
    saved = load_options(QSettings())
    assert saved.views == ("front",) and saved.title == "Puente"

    monkeypatch.setattr(ReportOptionsDialog, "exec", lambda self: QDialog.DialogCode.Accepted.value)
    target = tmp_path / "r.html"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: (str(target), "HTML page (*.html)")),
    )
    mw.exports.report()
    page = target.read_text(encoding="utf-8")
    assert "Front elevation (X-Z)</a></h3>" in page
    assert '<h1 class="cover-title">Puente</h1>' in page


@pytest.mark.gui
def test_preview_report_opens_a_window(qtbot) -> None:  # type: ignore[no-untyped-def]
    mw = _window(qtbot)
    mw.action("file.preview_report").trigger()
    window = mw.exports._preview_window
    assert window.isVisible() and window.windowTitle() == "Report Preview"
    window.close()
