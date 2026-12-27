"""Build the dialogs and panels of the views and read the text they show.

:func:`build_every_widget` constructs every widget class of ``opensees_studio.views``
whose constructor arguments it can make up from an example project (by parameter
name and annotation). :func:`visible_texts` collects what a user would read in one.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QTabBar,
    QTableView,
    QTableWidget,
    QTabWidget,
    QTextEdit,
    QToolBox,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

#: Windows with their own tests, or that start a render window or a process.
SKIPPED = {"MainWindow", "ModelCanvas", "StartupSplash", "ViewWindow"}

#: What the probe cannot make up: each needs the results of an analysis.
NEEDS_RESULTS = {
    "DesignSheetWindow": "a member's design sheet, built from a solved case's steel check",
    "ElementDiagramWindow": "an ElementDiagramBundle, the forces of a solved case",
    "ExportAnimationDialog": "TransientShapes, the deformed shapes of a transient run",
    "InfluenceLineDialog": "InfluenceLineResults, a solved influence line case",
}


#: What the probe cannot make up: each needs the window's ribbon (its own tests are
#: ``tests/gui/test_ribbon_customize.py`` and ``test_ribbon.py``).
NEEDS_THE_RIBBON = {
    "CustomizeRibbonDialog": "the ribbon's tabs, items and preferences",
    "_Popup": "the ribbon whose collapsed tab it shows",
}

#: Everything the walk does not build, with why.
NOT_BUILDABLE = {**NEEDS_RESULTS, **NEEDS_THE_RIBBON}


def sample_project() -> Any:
    from opensees_studio.services.persistence import load_project

    return load_project(EXAMPLES / "building_office.osmodel")


def _arguments(project: Any) -> dict[str, Any]:
    """A value per constructor parameter name the views use."""
    from opensees_studio.core.units import UnitSystem
    from opensees_studio.viewmodels import ProjectViewModel

    vm = ProjectViewModel()
    vm.adopt(project)
    nodes = [n.id for n in project.nodes]
    elements = [e.id for e in project.elements]
    return {
        "project": project,
        "vm": vm,
        "project_vm": vm,
        "ndm": project.ndm,
        "ndf": project.ndf,
        "patterns": list(project.load_patterns),
        "analyses": list(project.analyses),
        "cases": list(project.analyses),
        "sections": list(project.sections),
        "materials": list(project.materials),
        "material_ids": [m.id for m in project.materials],
        "results": {},
        "grid": project.grid_system,
        "meta": project.meta,
        "units": UnitSystem.SI_M_N,
        "title": "Title",
        "intro": "Intro",
        "note": "Note",
        "axis": "X",
        "topic": "file.open",
        "ok_text": "OK",
        "scope_label": "Selection",
        "selected": set(nodes[:2]),
        "selected_nodes": set(nodes[:2]),
        "selected_elements": set(elements[:2]),
        "node_ids": nodes[:2],
        "nodes": tuple(nodes[:2]),
        "element_ids": set(elements[:2]),
        "systems": [],
        "existing": [],
        "panels": [],
        "rows": [],
        "reports": [],
        "tabs": [],
        "actions": {},
        "offset": (0.0, 0.0, 0.0),
        "tolerance": 0.001,
        "into_shells": False,
        "show_node_labels": True,
        "show_element_labels": True,
        "frequencies_hz": [1.0, 2.0],
        # The design dialogs of the fork open on the results of the cases run so
        # far: none here, so each says what to run first.
        "case_results": {},
        "tables": [],
        "parent": None,
    }


def _reach(node: Any) -> float:
    return sum(abs(c) for c in node.coords)


def _class_arguments(project: Any) -> dict[str, dict[str, Any]]:
    """Values for the parameters whose name means something else in another class."""
    from opensees_studio.core.model_tables import joint_table
    from opensees_studio.core.number_format import with_copy_text
    from opensees_studio.core.object_info import node_info
    from opensees_studio.core.slab_outline import SlabOutline, rectangle
    from opensees_studio.core.units import UnitSystem
    from opensees_studio.core.view_settings import ViewSettings
    from opensees_studio.services.engines import SolverSettings
    from opensees_studio.services.ifc_import import IfcInventory
    from opensees_studio.services.report import report_sections
    from opensees_studio.viewmodels import AnalysisRunner
    from opensees_studio.viewmodels.ground_motion_catalog_vm import (
        GroundMotionCatalogViewModel,
    )
    from opensees_studio.views.start_page import RecentFiles

    named = [(p.id, p.name or f"Pattern {p.id}") for p in project.load_patterns]
    runner = AnalysisRunner()
    return {
        "AreaMeshDialog": {"current": None, "default": 1.0},
        "AppurtenanceEditor": {"elevation": 10.0},
        "CombinationsPage": {"preview": lambda: None},
        "ConductorLoadsDialog": {"heights": {"Conductor": 20.0}},
        "CouplingBeamsTab": {
            "beams": [],
            "selected": [],
            "defaults": {},
            "length": "m",
            "stress": "Pa",
        },
        "DrawingsExportDialog": {"sheets": lambda _language: [("S-001", "Plan")]},
        "RowTable": {"columns": ["Name", "Value"], "add_text": "Add", "blank": ["", "0"]},
        "SagTensionDialog": {"diameter": 0.02, "weight": 10.0, "pressure": 500.0, "ice": 0.0},
        "TankBeamTab": {"common": lambda: (28e6, 420e6, "normal")},
        "StoreyChecksView": {
            "table_view": lambda _table: QTableView(),
            "updates": {},
            "apply": None,
        },
        "ExtrudeDialog": {
            "sections": [(s.id, s.name or f"Section {s.id}") for s in project.sections]
        },
        "GenerateExcitationDialog": {"catalog": GroundMotionCatalogViewModel(project, EXAMPLES)},
        "IfcImportDialog": {
            "inventory": IfcInventory(
                path=EXAMPLES / "model.ifc",
                schema="IFC4",
                length_unit="m",
                force_unit="N",
                suggested_units=UnitSystem.SI_M_N,
            )
        },
        "LoadDisplayDialog": {"view_settings": ViewSettings()},
        "LoadTargetBox": {"patterns": named},
        # The joint farthest from the origin: its coordinates are not all zero.
        "ObjectInfoDialog": {
            "info": with_copy_text(lambda: node_info(project, max(project.nodes, key=_reach).id))
        }
        if project.nodes
        else {},
        "ReportOptionsDialog": {"sections": report_sections(project)},
        "RunAnalysisDialog": {"runner": runner},
        "RunStatusWidget": {"runner": runner},
        "SolverSettingsDialog": {"settings": SolverSettings()},
        "SpreadsheetTable": {"table": joint_table(project)},
        "SlabOutlineDialog": {
            "slab": SlabOutline(0.0, tuple(rectangle((3.0, 3.0), 6.0, 6.0)), 1, 1.0)
        },
        "StartPage": {"recent": RecentFiles()},
        "SupportSpringDialog": {"kind": "area"},
        "VerificationDialog": {"log": lambda _text: None},
        "ViewColorsDialog": {"settings": ViewSettings()},
        "WallLabelsDialog": {"shells": [], "labels": {"pier": ["P1"], "spandrel": ["S1"]}},
        "_DirectionRow": {"direction": 2},
        "_Form": {"kind": "flange_plate"},
    }


def _call_arguments(cls: type, known: dict[str, Any]) -> dict[str, Any]:
    kwargs = {}
    for name, parameter in list(inspect.signature(cls.__init__).parameters.items())[1:]:
        if parameter.kind in (parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD):
            continue
        if parameter.default is not parameter.empty:
            continue
        if name in known:
            kwargs[name] = known[name]
        elif name.startswith(("n_", "next_")):
            kwargs[name] = 2
        else:
            raise LookupError(f"no value for {name}: {parameter.annotation}")
    return kwargs


def widget_classes() -> Iterator[type[QWidget]]:
    """Every widget class of the views the walk builds (all but :data:`SKIPPED` and windows)."""
    import opensees_studio.views as views

    for module_info in pkgutil.walk_packages(views.__path__, views.__name__ + "."):
        module = importlib.import_module(module_info.name)
        for name, cls in inspect.getmembers(module, inspect.isclass):
            if (
                cls.__module__ == module.__name__
                and issubclass(cls, QWidget)
                and not issubclass(cls, QMainWindow)
                and name not in SKIPPED
            ):
                yield cls


def probe_arguments(project: Any) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """The values the walk passes by parameter name, and those it passes to one class only."""
    return _arguments(project), _class_arguments(project)


def construct(cls: type, known: dict[str, Any], by_class: dict[str, dict[str, Any]]) -> Any:
    """``cls`` built from the walk's values; raises when one of its arguments has none."""
    return cls(**_call_arguments(cls, {**known, **by_class.get(cls.__name__, {})}))


def build_every_widget(project: Any = None) -> tuple[list[QWidget], list[tuple[str, str]]]:
    """What could be built from ``project`` (the sample), and ``(class, why)`` for what could not."""
    project = sample_project() if project is None else project
    known, by_class = probe_arguments(project)
    built: list[QWidget] = []
    failed: list[tuple[str, str]] = []
    for cls in widget_classes():
        try:
            built.append(construct(cls, known, by_class))
        except Exception as error:  # an argument the sample cannot make up
            failed.append((cls.__name__, f"{type(error).__name__}: {error}"))
    return built, failed


def _tree_texts(item: QTreeWidgetItem, columns: int) -> Iterator[str]:
    for column in range(columns):
        yield item.text(column)
        yield item.toolTip(column)
    for index in range(item.childCount()):
        yield from _tree_texts(item.child(index), columns)


def _own_texts(widget: QWidget) -> Iterator[str]:
    yield widget.windowTitle()
    yield widget.toolTip()
    yield widget.whatsThis()
    yield widget.statusTip()
    for action in widget.actions():
        yield from (action.text(), action.toolTip(), action.statusTip())
    if isinstance(widget, QLabel | QAbstractButton):
        yield widget.text()
    elif isinstance(widget, QGroupBox | QMenu):
        yield widget.title()
    elif isinstance(widget, QLineEdit):
        yield from (widget.placeholderText(), widget.text())
    elif isinstance(widget, QTextEdit | QPlainTextEdit):
        yield from (widget.placeholderText(), widget.toPlainText())
    elif isinstance(widget, QComboBox):
        for index in range(widget.count()):
            yield widget.itemText(index)
    elif isinstance(widget, QTabBar | QTabWidget):
        for index in range(widget.count()):
            yield from (widget.tabText(index), widget.tabToolTip(index))
    elif isinstance(widget, QToolBox):
        for index in range(widget.count()):
            yield widget.itemText(index)
    elif isinstance(widget, QListWidget):
        for index in range(widget.count()):
            yield from (widget.item(index).text(), widget.item(index).toolTip())
    elif isinstance(widget, QTreeWidget):
        yield from _tree_texts(widget.headerItem(), widget.columnCount())
        for index in range(widget.topLevelItemCount()):
            yield from _tree_texts(widget.topLevelItem(index), widget.columnCount())
    elif isinstance(widget, QTableWidget):
        for column in range(widget.columnCount()):
            header = widget.horizontalHeaderItem(column)
            if header is not None:
                yield from (header.text(), header.toolTip())
            for row in range(min(widget.rowCount(), 200)):
                item = widget.item(row, column)
                if item is not None:
                    yield from (item.text(), item.toolTip())


def visible_texts(root: QWidget) -> set[str]:
    """Every text ``root`` and the widgets and actions inside it show."""
    out: set[str] = set()
    for widget in [root, *root.findChildren(QWidget)]:
        out.update(_own_texts(widget))
    for action in root.findChildren(QAction):
        out.update((action.text(), action.toolTip(), action.statusTip()))
    return {text for text in out if text.strip()}
