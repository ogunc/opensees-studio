"""The Model Explorer's right-click menu: select, hide, isolate, show; edit what is not drawn."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtWidgets import QMenu

from opensees_studio.core import (
    ElasticBeamColumn,
    ElasticSection,
    LinearTimeSeries,
    Node,
    PlainLoadPattern,
    Project,
    StaticCase,
)
from opensees_studio.views.main_window import MainWindow

pytestmark = pytest.mark.gui


def _project() -> Project:
    return Project(
        ndm=3,
        ndf=6,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0)),
            Node(id=2, coords=(6.0, 0.0, 0.0)),
            Node(id=3, coords=(12.0, 0.0, 0.0)),
        ],
        sections=[ElasticSection(id=1, name="W14X30", E=200e9, A=5.7e-3, Iz=1.21e-4)],
        elements=[
            ElasticBeamColumn(id=1, nodes=(1, 2), section_id=1),
            ElasticBeamColumn(id=2, nodes=(2, 3), section_id=1),
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[PlainLoadPattern(id=1, name="DEAD", time_series_id=1)],
        analyses=[StaticCase(id=1, name="DEAD", pattern_ids=[1])],
    )


@pytest.fixture
def window(qtbot):  # type: ignore[no-untyped-def]
    win = MainWindow()
    qtbot.addWidget(win)
    win._vm.adopt(_project())
    return win


def _texts(menu: QMenu) -> list[str]:
    return [a.text() for a in menu.actions() if not a.isSeparator()]


def _trigger(menu: QMenu, text: str) -> None:
    next(a for a in menu.actions() if a.text() == text).trigger()


def test_an_element_row_selects_hides_isolates_and_shows(window) -> None:  # type: ignore[no-untyped-def]
    canvas = window._canvas
    menu = window.explorer.menu("Elements", (1,))
    assert _texts(menu) == ["Select", "Deselect", "Isolate", "Hide", "Show"]

    _trigger(menu, "Select")
    assert canvas.selection.elements == {1}
    _trigger(window.explorer.menu("Elements", (2,)), "Select")
    assert canvas.selection.elements == {1, 2}
    _trigger(window.explorer.menu("Elements", (1,)), "Deselect")
    assert canvas.selection.elements == {2}

    _trigger(window.explorer.menu("Elements", (1,)), "Isolate")
    assert canvas.hidden == (frozenset({3}), frozenset({2}))
    _trigger(window.explorer.menu("Elements", (2,)), "Show")
    assert canvas.hidden == (frozenset(), frozenset())

    _trigger(window.explorer.menu("Nodes", (3,)), "Hide")
    assert canvas.hidden == (frozenset({3}), frozenset())
    # On the branch it is every node.
    _trigger(window.explorer.menu("Nodes", None), "Show")
    assert canvas.hidden == (frozenset(), frozenset())


def test_a_right_click_on_a_selected_row_takes_the_other_selected_rows(window) -> None:  # type: ignore[no-untyped-def]
    tree = window._tree
    elements = tree.categories["Elements"]
    elements.child(0).setSelected(True)
    elements.child(1).setSelected(True)
    assert tree.target(elements.child(0)) == ("Elements", (1, 2))
    tree.clearSelection()
    assert tree.target(elements.child(1)) == ("Elements", (2,))
    assert tree.target(elements) == ("Elements", None)


def test_rows_that_are_not_drawn_open_their_editor(window, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    opened: list[tuple[str, int | None]] = []
    monkeypatch.setitem(window.explorer._edit, "Sections", lambda i: opened.append(("S", i)))
    monkeypatch.setitem(window.explorer._edit, "Analyses", lambda i: opened.append(("A", i)))

    menu = window.explorer.menu("Sections", (1,))
    assert _texts(menu) == ["Edit…"]
    _trigger(menu, "Edit…")
    _trigger(window.explorer.menu("Analyses", None), "Define…")
    window.explorer.edit("Sections", 1)
    assert opened == [("S", 1), ("A", None), ("S", 1)]


def test_a_pattern_shows_its_loads_and_offers_the_add_commands(window) -> None:  # type: ignore[no-untyped-def]
    menu = window.explorer.menu("Patterns", (1,))
    texts = _texts(menu)
    assert texts[0] == "Show Loads"
    assert any("Plain Load Pattern" in t for t in texts)
    _trigger(menu, "Show Loads")
    settings = window._canvas.view_settings
    assert settings.load_pattern_id == 1 and settings.show_loads
    assert any("Linear TimeSeries" in t for t in _texts(window.explorer.menu("Time Series", (1,))))


def test_the_library_dialog_opens_on_the_row(window, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.section_library import SectionLibraryDialog

    shown: list[int | None] = []
    monkeypatch.setattr(
        SectionLibraryDialog,
        "exec",
        lambda self: shown.append(self._list.currentItem().data(0x0100)) or 0,
    )
    window.library.edit_section(1)
    assert shown == [1]
