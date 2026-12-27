"""Design → Concrete Frame Check: the dialog runs the check and stores its settings."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("openseespy")

from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.verification.design_concrete import aci_beam_project


@pytest.mark.gui
def test_the_dialog_checks_the_beam(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.concrete_design import ConcreteDesignDialog

    project = aci_beam_project()
    results = {1: OpenSeesRunner(project).run(project.analyses[0])}
    dialog = ConcreteDesignDialog(project, results)
    qtbot.addWidget(dialog)
    dialog.run()
    report = dialog.report()
    # The D-15 beam is overloaded on purpose: 270 kN·m against φMn = 147 kN·m.
    assert report is not None and [m.status for m in report.members] == ["NG", "NG"]
    assert dialog._table.rowCount() == 2
    assert dialog._ratios.isEnabled()
    settings = dialog.settings()
    # Untouched, the defaults stay unset: the check reads them as the defaults.
    assert settings.concrete is None or settings.concrete.transverse == "tied"


@pytest.mark.gui
def test_the_edition_is_stored_cited_and_the_walls_are_kept(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
    from opensees_studio.core.design.wall_model import WallPier
    from opensees_studio.views.dialogs.concrete_design import ConcreteDesignDialog

    project = aci_beam_project()
    pier = WallPier.model_construct(name="W1", element_ids=[1])  # carried as is
    project.design = (project.design or DesignSettings()).model_copy(
        update={"concrete": ConcreteDesign.model_construct(code="ACI 318-19", walls=[pier])}
    )
    results = {1: OpenSeesRunner(project).run(project.analyses[0])}
    dialog = ConcreteDesignDialog(project, results)
    qtbot.addWidget(dialog)
    assert dialog._code.currentText() == "ACI 318-19"
    dialog._code.setCurrentText("ACI 318-25")
    dialog.run()
    report = dialog.report()
    assert report is not None and report.code == "ACI 318-25"
    settings = dialog.settings()
    assert settings.concrete is not None and settings.concrete.code == "ACI 318-25"
    assert settings.concrete.walls == [pier]


@pytest.mark.gui
def test_every_column_title_fits_its_column(qtbot) -> None:  # type: ignore[no-untyped-def]
    """Seven equal columns cut "Governing check" to "verning che" at 125 %."""
    from opensees_studio.views.dialogs.concrete_design import ConcreteDesignDialog

    project = aci_beam_project()
    dialog = ConcreteDesignDialog(project, {})
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitExposed(dialog)
    header = dialog._table.horizontalHeader()
    metrics = header.fontMetrics()
    for column in range(header.count()):
        title = dialog._table.horizontalHeaderItem(column).text()
        assert header.sectionSize(column) >= metrics.horizontalAdvance(title), title


@pytest.mark.gui
def test_no_value_of_the_check_is_cut(qtbot) -> None:  # type: ignore[no-untyped-def]
    """With rows in, "Governing check" got 56 px of a 485 px dialog and read "verning ch"."""
    from opensees_studio.views.dialogs.concrete_design import ConcreteDesignDialog

    project = aci_beam_project()
    dialog = ConcreteDesignDialog(project, {1: OpenSeesRunner(project).run(project.analyses[0])})
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitExposed(dialog)
    dialog.run()
    table = dialog._table
    header = table.horizontalHeader()
    for column in range(header.count()):
        assert header.sectionSize(column) >= max(
            table.sizeHintForColumn(column), header.sectionSizeHint(column)
        ), table.horizontalHeaderItem(column).text()


@pytest.mark.gui
def test_the_torsion_is_stored_and_the_rest_of_the_settings_is_kept(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.design.settings import ConcreteDesign, DesignSettings
    from opensees_studio.views.dialogs.concrete_design import ConcreteDesignDialog

    project = aci_beam_project()
    kept = {"coupling_beams": [object()], "piles": [object()]}  # carried as they are
    project.design = (project.design or DesignSettings()).model_copy(
        update={"concrete": ConcreteDesign.model_construct(**kept)}
    )
    dialog = ConcreteDesignDialog(project, {})
    qtbot.addWidget(dialog)
    assert dialog._torsion.currentData() == "equilibrium"
    dialog._torsion.setCurrentIndex(dialog._torsion.findData("compatibility"))
    dialog._slenderness.setCurrentIndex(dialog._slenderness.findData("neglected"))
    dialog._sustained.setValue(0.8)
    concrete = dialog.settings().concrete
    assert concrete is not None
    assert (concrete.slenderness, concrete.sustained_ratio) == ("neglected", 0.8)
    assert concrete is not None and concrete.torsion == "compatibility"
    assert concrete.coupling_beams == kept["coupling_beams"]
    assert concrete.piles == kept["piles"]
