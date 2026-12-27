"""The frame every parametric structure wizard shares (``views/dialogs/parametric_wizard``)."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QLabel, QWizard, QWizardPage

from opensees_studio.core.help import TOPIC_PROPERTY
from opensees_studio.core.units import UnitSystem
from opensees_studio.views.dialogs.parametric_wizard import (
    CompletablePage,
    ParametricWizard,
    cannot_text,
    check_text,
)

pytestmark = pytest.mark.gui


def test_the_frame_sets_title_help_style_and_pages(qtbot) -> None:  # type: ignore[no-untyped-def]
    preview = QLabel("preview")
    wizard = ParametricWizard(
        title="Test Wizard", topic="define.warehouse", units=UnitSystem.SI_M_N, preview=preview
    )
    qtbot.addWidget(wizard)
    assert wizard.windowTitle() == "Test Wizard"
    assert wizard.property(TOPIC_PROPERTY) == "define.warehouse"
    assert wizard.wizardStyle() == QWizard.WizardStyle.ModernStyle
    assert wizard.sideWidget() is preview
    pages = [QWizardPage(), QWizardPage()]
    wizard.add_pages(pages)
    assert wizard.pageIds() == [0, 1]
    assert wizard.page(1) is pages[1]


def test_fields_are_in_the_project_units(qtbot) -> None:  # type: ignore[no-untyped-def]
    wizard = ParametricWizard(title="T", topic="x", units=UnitSystem.SI_MM_N)
    qtbot.addWidget(wizard)
    length = wizard.length_field(6.0)
    assert length.value() == pytest.approx(6000.0)
    assert length.suffix().strip() == "mm"
    pressure = wizard.pressure_field(1.0)
    assert pressure.value() == pytest.approx(1e-3)  # 1 kPa in N/mm²


def test_a_page_follows_its_check(qtbot) -> None:  # type: ignore[no-untyped-def]
    page = CompletablePage()
    qtbot.addWidget(page)
    assert page.isComplete()
    page.complete_check = lambda: False
    assert not page.isComplete()


def test_the_dry_run_summarises_or_says_why_not() -> None:
    text, error = ParametricWizard.dry_run(lambda: 3, lambda n: f"{n} members", cannot="No:")
    assert (text, error) == ("3 members", "")

    def refuse() -> int:
        raise ValueError("ids taken")

    text, error = ParametricWizard.dry_run(refuse, str, cannot="Cannot create the building:")
    assert error == "ids taken"
    assert text == cannot_text("Cannot create the building:", "ids taken")
    assert "ids taken" in check_text("ids taken")
