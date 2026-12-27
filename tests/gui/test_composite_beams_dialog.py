"""Design → Composite Beams: slabs, beams from the selection, settings, check."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from opensees_studio.core import (
    ElasticBeamColumn,
    Node,
    Project,
    ProjectMeta,
    UnitSystem,
)
from opensees_studio.core.aisc import get_shape, shape_to_elastic_section
from opensees_studio.core.design.composite_model import CompositeDeck, CompositeSettings
from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.views.dialogs.composite_beams import CompositeBeamsDialog

DECK = CompositeDeck(name="Deck", hr=3.0, wr=6.0, pitch=12.0, tc=4.5, fc=4.0, wc=145.0 / 1728e3)


def _project() -> Project:
    units = UnitSystem.US_IN_KIP
    section = shape_to_elastic_section(
        get_shape("W21X50"), elastic_modulus=29000.0, shear_modulus=11200.0, units=units, ndm=3
    ).model_copy(update={"id": 1, "name": "W21X50"})
    project = Project(
        meta=ProjectMeta(units=units),
        ndm=3,
        ndf=6,
        nodes=[Node(id=1, coords=(0.0, 0.0, 0.0)), Node(id=2, coords=(540.0, 0.0, 0.0))],
        sections=[section],
        elements=[ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1)],
    )
    project.design = DesignSettings(composite=CompositeSettings(decks=[DECK]))
    return project


@pytest.mark.gui
def test_selected_members_become_composite_beams_on_the_first_slab(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = CompositeBeamsDialog(_project(), {}, {1})
    qtbot.addWidget(dialog)
    assert dialog.deck_list() == [DECK]
    dialog._on_add_selected()
    dialog._on_add_selected()  # a beam is listed once
    settings = dialog.settings()
    assert settings.composite is not None
    assert [(b.element_id, b.deck) for b in settings.composite.beams] == [(1, "Deck")]
    assert settings.composite.decks == [DECK]


@pytest.mark.gui
def test_without_results_the_check_says_so_per_beam(qtbot) -> None:  # type: ignore[no-untyped-def]
    dialog = CompositeBeamsDialog(_project(), {}, {1})
    qtbot.addWidget(dialog)
    dialog._on_add_selected()
    dialog.check()
    report = dialog.report()
    assert report is not None
    assert dialog.table.rowCount() == len(report.rows)


@pytest.mark.gui
def test_an_empty_dialog_leaves_no_composite_settings(qtbot) -> None:  # type: ignore[no-untyped-def]
    project = _project()
    project.design = None
    dialog = CompositeBeamsDialog(project, {})
    qtbot.addWidget(dialog)
    assert dialog.settings().composite is None
