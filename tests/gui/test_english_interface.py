"""Nothing but English on screen until the user picks another language.

``tests/unit/test_english_source.py`` reads the source; this builds the main window and
every dialog and panel :mod:`tests.gui.interface_probe` can construct, and reads them.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QLocale, QSettings

from opensees_studio.views.i18n import SETTINGS_KEY, current_language, stored_language
from tests.english import foreign_words
from tests.gui.interface_probe import (
    EXAMPLES,
    NEEDS_RESULTS,
    build_every_widget,
    visible_texts,
)

pytestmark = pytest.mark.gui

#: How many widget classes the probe builds; a lower number means it stopped reaching some.
BUILT_AT_LEAST = 201


@pytest.fixture(autouse=True)
def _default_language():  # type: ignore[no-untyped-def]
    assert QSettings().value(SETTINGS_KEY) in (None, "en")
    assert current_language() == "en"


def _report(texts: set[str]) -> list[str]:
    return [f"{words} in {text[:90]!r}" for text in sorted(texts) if (words := foreign_words(text))]


@pytest.mark.parametrize("example", ["", "building_office.osmodel", "rc_frame_gravity.osmodel"])
def test_the_main_window_is_english(qtbot, example) -> None:
    from opensees_studio.views.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    try:
        if example:
            window._vm.open(EXAMPLES / example)
        texts = visible_texts(window)
        for tab in window._ribbon.tabs():  # the Help page of each tab
            window._ribbon.setCurrentTab(tab.id)
            texts |= visible_texts(window._project_dock)
        window._project_dock.show_topic("no.such.page")
        texts |= visible_texts(window._project_dock)
        assert {"&File", "Home", "Project"} <= texts
        assert (f"Nodes  ({len(window._vm.project.nodes)})" in texts) if example else True
        assert not _report(texts)
    finally:
        window.close()


def test_every_dialog_that_can_be_built_is_english(qtbot) -> None:
    built, failed = build_every_widget()
    try:
        assert len(built) >= BUILT_AT_LEAST, failed
        assert {name for name, _why in failed} <= set(NEEDS_RESULTS), failed
        found = {type(w).__name__: report for w in built if (report := _report(visible_texts(w)))}
        assert not found, json.dumps(found, indent=1, ensure_ascii=False)
    finally:
        for widget in built:
            widget.deleteLater()  # not close(): a PlotWidget closes only once
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_a_member_design_sheet_is_english(qtbot) -> None:
    """The design sheet needs a solved case, so the probe cannot build it: built here."""
    import re

    from opensees_studio.services.calc_memory import member_sheet
    from opensees_studio.services.opensees_runner import OpenSeesRunner
    from opensees_studio.services.persistence import load_project
    from opensees_studio.services.steel_design import steel_frame_check
    from opensees_studio.views.dialogs.design_sheet import DesignSheetWindow

    project = load_project(EXAMPLES / "steel_frame_design.osmodel")
    results = {case.id: OpenSeesRunner(project).run(case) for case in project.analyses}
    member = steel_frame_check(project, results).members[0]
    pages: list[str] = []

    def build(language: str) -> str:
        pages.append(member_sheet(project, member, language="es" if language == "es" else "en"))
        return pages[-1]

    window = DesignSheetWindow(member.element_id, build, label="B1")
    qtbot.addWidget(window)
    try:
        page = build("en")
        text = re.sub(r"<[^>]+>", " ", page)
        assert member.shape in text
        assert not _report(visible_texts(window) | {text})
    finally:
        window.close()


def test_the_reports_are_english() -> None:
    from opensees_studio.views.dialogs.report_options import load_options

    assert load_options().language == "en"


@pytest.mark.parametrize("name", ["tr_TR", "es_NI", "de_DE"])
def test_the_language_does_not_follow_the_system(monkeypatch, name) -> None:
    before = QLocale()
    QLocale.setDefault(QLocale(name))
    try:
        assert stored_language() == "en"
    finally:
        QLocale.setDefault(before)
    for variable in ("LANG", "LC_ALL", "LANGUAGE"):
        monkeypatch.setenv(variable, f"{name}.UTF-8")
    code = (
        "import sys; from PySide6.QtCore import QSettings; "
        "QSettings.setDefaultFormat(QSettings.Format.IniFormat); "
        "QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, sys.argv[1]); "
        "from PySide6.QtWidgets import QApplication, QDialogButtonBox as B; "
        "app = QApplication(sys.argv[:1]); "
        "from opensees_studio.views import i18n, splash; i18n.install(app); "
        "box = B(B.StandardButton.Cancel | B.StandardButton.Save); "
        "print(i18n.current_language(), splash.translated(splash.STAGES[1]), "
        "*sorted(b.text().replace('&', '') for b in box.buttons()))"
    )
    run = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", code, os.path.join(os.getcwd(), "no-settings")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert run.stdout.strip() == "en Building the interface… Cancel Save", run.stderr
