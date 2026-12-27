"""Ctrl+C on every table that rounds its numbers copies the full value (``views.table_copy``).

One test per table: it is filled the way its own dialog test fills it, then every
rounded cell is copied (``tests.gui.full_copy.assert_full_copy``) and at least one
copy is compared with the value the model or the report holds, a value that the
shown text rounds (its fourth decimal is not zero). A cell that is edited and
parsed back shows every digit itself, and Copy takes that text.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QTableWidget

from opensees_studio.views.table_copy import COPY_ROLE
from tests.gui.full_copy import (
    assert_full_copy,
    leading_number,
    press_copy,
    press_copy_at,
)

pytestmark = pytest.mark.gui

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def _rounded_by_three_decimals(value: float) -> float:
    """``value``, asserting that three decimals leave digits out."""
    assert round(value, 3) != value, value
    return value


def _row_of(table: QTableWidget, column: int, text: str) -> int:
    """The row whose ``column`` shows ``text``."""
    for row in range(table.rowCount()):
        item = table.item(row, column)
        if item is not None and item.text() == text:
            return row
    raise AssertionError(f"no row shows {text!r} in column {column}")


def _assert_editable_reads_back(table: QTableWidget, row: int, column: int, value: float) -> None:
    """An edited cell shows every digit of ``value``, and Ctrl+C copies that text."""
    item = table.item(row, column)
    assert item is not None
    assert float(item.text()) == value, (item.text(), value)
    assert float(press_copy(table, row, column)) == value


# ───────────────────────────── docks ─────────────────────────────
def test_reactions_panel(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.reactions import ReactionRow
    from opensees_studio.views.docks.reactions_panel import ReactionsPanel

    panel = ReactionsPanel()
    qtbot.addWidget(panel)
    fz = _rounded_by_three_decimals(-1234.56789)
    panel.set_rows(
        [ReactionRow(node_id=7, forces=(1.23456789, 0.0, fz), moments=(0.5, 1e-7 / 3, -2.0))]
    )
    table = panel._table
    assert table.item(0, 3).text() == "-1234.568"
    assert_full_copy(table, stored={(0, 1): 1.23456789, (0, 3): fz}, minimum=3)


def test_response_spectrum_participation_table(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core import ResponseSpectrum
    from opensees_studio.services.results import ResponseSpectrumResults
    from opensees_studio.services.spectrum import ModeContribution
    from opensees_studio.views.docks.response_spectrum import ResponseSpectrumView

    mode = ModeContribution(
        mode_number=1,
        period=_rounded_by_three_decimals(0.123456789),
        frequency=1.0 / 0.123456789,
        angular_frequency=2.0 * np.pi / 0.123456789,
        participation_factor=1.23456789,
        effective_mass=_rounded_by_three_decimals(12.3456789),
        mass_ratio=0.87654321,
        sa_at_period=0.456789123,
    )
    results = ResponseSpectrumResults(
        case_id=1,
        case_name="rs",
        direction=1,
        combination="CQC",
        combined_disp={1: np.array([0.02, 0.0, 0.0])},
        modes=[mode],
    )
    spectrum = ResponseSpectrum(
        id=1, name="code", periods=[0.01, 1.0, 2.0], accelerations=[0.4, 0.5, 0.2]
    )
    view = ResponseSpectrumView()
    qtbot.addWidget(view)
    view.set_results(results, spectrum)
    table = view._table
    assert table.item(0, 1).text() == "0.123"
    assert table.item(0, 3).text() == "+1.235"
    assert_full_copy(
        table,
        stored={(0, 1): mode.period, (0, 3): mode.participation_factor, (0, 4): 12.3456789},
        minimum=5,
    )


def test_project_dock_rows_and_tree(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core import Node, Project
    from opensees_studio.views.project_dock import ProjectDock

    x = _rounded_by_three_decimals(1.23456789)
    z = _rounded_by_three_decimals(3456.789123)
    project = Project(nodes=[Node(id=1, coords=(x, 0.0, z)), Node(id=2, coords=(0.0, 0.0, 0.0))])
    dock = ProjectDock()
    qtbot.addWidget(dock)
    dock.set_project(project)

    rows = dock._rows
    row = _row_of(rows, 0, "1")
    assert rows.item(row, 2).text().startswith("1.235, 0, 3456.789")
    assert_full_copy(rows, stored={(row, 2): x})
    copied = press_copy(rows, row, 2)
    assert [float(part) for part in copied.split("  ·  ")[0].split(", ")] == [x, 0.0, z]

    tree = dock._tree
    nodes = tree.topLevelItem(0)
    assert nodes is not None and nodes.childCount() == 2
    child = nodes.child(0)
    full = child.data(1, COPY_ROLE)
    assert isinstance(full, str) and full != child.text(1)
    copied = press_copy_at(tree, tree.indexFromItem(child, 1))
    assert copied == full
    assert leading_number(copied) == x
    assert leading_number(child.text(1)) != x


# ─────────────────────────── footings ───────────────────────────
def test_footings_tables(qtbot) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("openseespy")
    from opensees_studio.views.dialogs.footings import FootingsDialog
    from tests.integration.test_base_plates_run import _solved

    project, settings, results = _solved()
    project.design = settings
    dialog = FootingsDialog(project, results)
    qtbot.addWidget(dialog)
    dialog.run_check()

    table = dialog._table
    row = _row_of(table, 1, "1")
    report = dialog._reports[1]
    ratio = _rounded_by_three_decimals(report.ratio)
    assert table.item(row, 5).text() == f"{ratio:.3f}"
    assert_full_copy(table, stored={(row, 5): ratio})

    # Combined: the size and the ratio, then the columns it carries (edited, parsed back).
    dialog._table.selectAll()
    combined = dialog.combine_selected()
    assert combined is not None
    ctable = dialog._combined_table
    creport = dialog._combined_reports[0]
    cratio = _rounded_by_three_decimals(creport.ratio)
    assert_full_copy(ctable, stored={(0, 3): cratio})

    values = (0.123456789, 1234.56789, 0.987654321)
    design = dialog._combined[0]
    first = design.columns[0].model_copy(
        update={"column_x": values[0], "column_y": values[1], "pedestal_height": values[2]}
    )
    dialog._combined[0] = design.model_copy(update={"columns": [first, *design.columns[1:]]})
    ctable.selectRow(0)
    dialog._show_combined()
    columns = dialog._columns_table
    for column, value in zip((1, 2, 3), values, strict=True):
        _assert_editable_reads_back(columns, 0, column, value)
    (read, *_rest) = dialog._column_values(dialog._combined[0])
    assert (read.column_x, read.column_y, read.pedestal_height) == values


# ───────────────────────── steel design ─────────────────────────
def test_steel_design_table(qtbot) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("openseespy")
    from opensees_studio.views.dialogs import SteelDesignDialog
    from tests.gui.test_steel_design_gui import _beam_project, _results

    project = _beam_project()
    dialog = SteelDesignDialog(project, _results(project))
    qtbot.addWidget(dialog)
    report = dialog.run_check()
    table = dialog._table
    member = next(m for m in report.members if round(m.ratio, 3) != m.ratio)
    row = _row_of(table, 0, str(member.element_id))
    stored = {(row, 2): member.ratio}
    if round(member.station, 2) != member.station:
        stored[(row, 7)] = member.station
    assert_full_copy(table, stored=stored)


def test_drift_check_table(qtbot) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("openseespy")
    from opensees_studio.services.opensees_runner import OpenSeesRunner
    from opensees_studio.services.persistence import load_project
    from opensees_studio.views.dialogs import DriftCheckDialog

    project = load_project(EXAMPLES / "steel_frame_design.osmodel")
    assert project.storeys
    results = {case.id: OpenSeesRunner(project).run(case) for case in project.analyses}
    dialog = DriftCheckDialog(project, results)
    qtbot.addWidget(dialog)
    reports = dialog.run_check()
    rows = [(report, row) for report in reports for row in report.rows]
    assert rows
    k, (_report, drift_row) = next(
        (k, pair) for k, pair in enumerate(rows) if round(pair[1].ratio, 3) != pair[1].ratio
    )
    stored = {(k, 4): drift_row.ratio}
    if round(drift_row.drift[0], 3) != drift_row.drift[0]:
        stored[(k, 2)] = drift_row.drift[0]
    assert_full_copy(dialog._table, stored=stored)


# ──────────────────────── concrete design ────────────────────────
def test_concrete_design_table(qtbot) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("openseespy")
    from opensees_studio.services.opensees_runner import OpenSeesRunner
    from opensees_studio.services.verification.design_concrete import aci_beam_project
    from opensees_studio.views.dialogs.concrete_design import ConcreteDesignDialog

    project = aci_beam_project()
    results = {1: OpenSeesRunner(project).run(project.analyses[0])}
    dialog = ConcreteDesignDialog(project, results)
    qtbot.addWidget(dialog)
    dialog.run()
    report = dialog.report()
    assert report is not None
    member = next(m for m in report.members if round(m.ratio, 3) != m.ratio)
    row = _row_of(dialog._table, 0, str(member.element_id))
    assert_full_copy(dialog._table, stored={(row, 2): member.ratio})


# ───────────────────────── design basis ─────────────────────────
def test_design_basis_grades_and_direct_analysis_ratios(qtbot) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("openseespy")
    from opensees_studio.core.design.direct_analysis import is_direct_analysis_case
    from opensees_studio.core.design.steel_grades import grade_stresses
    from opensees_studio.core.units import UnitSystem
    from opensees_studio.services.opensees_runner import OpenSeesRunner
    from opensees_studio.views.dialogs.design_basis import DesignBasisDialog, DirectAnalysisDialog
    from tests.unit.test_direct_analysis import _portal

    # Grades in N and m: the stresses in Pa of a ksi grade are not whole numbers.
    project = _portal()
    project.meta = project.meta.model_copy(update={"units": UnitSystem.SI_M_N})
    basis = DesignBasisDialog(project)
    qtbot.addWidget(basis)
    basis.apply_manual_defaults()
    grades = basis._grades
    families = list(basis._grade_boxes)
    row = families.index("W")
    fy, fu = grade_stresses(basis._grade_boxes["W"].currentData(), "W", UnitSystem.SI_M_N)
    _rounded_by_three_decimals(fy)
    copied = press_copy(grades, row, 2)
    assert [float(part) for part in copied.split(" / ")] == [fy, fu]
    assert_full_copy(grades, stored={(row, 2): fy})

    project = _portal()
    first = DirectAnalysisDialog(project, {})
    qtbot.addWidget(first)
    project.analyses += first.cases()
    results = {
        c.id: OpenSeesRunner(project).run(c)
        for c in project.analyses
        if is_direct_analysis_case(c) and c.direct_analysis.lateral
    }
    dialog = DirectAnalysisDialog(project, results)
    qtbot.addWidget(dialog)
    ratios = dialog.ratios()
    k, found = next(
        (k, r)
        for k, r in enumerate(ratios)
        if round(r.first, 3) != r.first and r.ratio is not None and round(r.ratio, 3) != r.ratio
    )
    assert_full_copy(dialog._ratio_table, stored={(k, 2): found.first, (k, 4): found.ratio})


# ───────────────────────── seismic loads ─────────────────────────
def test_seismic_loads_table(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.seismic_loads import SeismicLoadsDialog
    from tests.gui.test_seismic_loads_gui import _vm

    dialog = SeismicLoadsDialog(_vm())
    qtbot.addWidget(dialog)
    rows = [row for result in dialog.results().values() for row in result.table()]
    assert len(rows) == dialog.table.rowCount()
    k, (_name, _height, weight, force) = next(
        (k, r) for k, r in enumerate(rows) if round(r[3], 3) != r[3]
    )
    stored = {(k, 3): force}
    if round(weight, 3) != weight:
        stored[(k, 2)] = weight
    assert_full_copy(dialog.table, stored=stored)


# ───────────────────────── auto select ─────────────────────────
def test_auto_select_table(qtbot) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("openseespy")
    from opensees_studio.views.dialogs.auto_select import AutoSelectDialog
    from tests.gui.test_auto_select_dialog import _project
    from tests.integration.test_auto_select_run import W_LIST, _solve

    project = _project()
    dialog = AutoSelectDialog(project, _solve(project))
    qtbot.addWidget(dialog)
    dialog.add_list("W", W_LIST)
    dialog.set_section_list(1, "W")
    proposal = dialog.run_proposal()
    (change,) = proposal.changes
    ratio = _rounded_by_three_decimals(change.proposed_ratio)
    assert dialog._table.item(0, 6).text() == change.proposed
    assert_full_copy(dialog._table, stored={(0, 7): ratio})


# ──────────────────── member classification ────────────────────
def test_member_classification_table(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.member_classification import MemberClassificationDialog
    from tests.unit.test_direct_analysis import _portal

    project = _portal()
    height = _rounded_by_three_decimals(144.123456789)
    for node in project.nodes[2:]:
        node.coords = (node.coords[0], node.coords[1], height)
    dialog = MemberClassificationDialog(project)
    qtbot.addWidget(dialog)
    table = dialog._table
    row = _row_of(table, 1, "1")  # the first column
    member_id = int(table.item(row, 0).text())
    length = dialog._members[member_id][0].length
    assert length == height
    assert table.item(row, 3).text() == "144.123"
    assert_full_copy(table, stored={(row, 3): length}, minimum=2)


# ──────────────────────── joint connections ────────────────────────
def test_joint_connections_table(qtbot) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("openseespy")
    from opensees_studio.views.dialogs.joint_connections import JointConnectionsDialog
    from tests.gui.test_joint_connections_gui import _solved

    project, results = _solved()
    dialog = JointConnectionsDialog(project, results)
    qtbot.addWidget(dialog)
    rows = dialog.run_check()
    k, tab = next(
        (k, r)
        for k, r in enumerate(rows)
        if r.status in ("OK", "NG") and round(r.ratio, 3) != r.ratio
    )
    stored = {(k, 6): tab.ratio}
    if round(tab.vu, 3) != tab.vu:
        stored[(k, 7)] = tab.vu
    assert_full_copy(dialog._table, stored=stored)


# ─────────────────────────── base plates ───────────────────────────
def test_base_plates_table(qtbot) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("openseespy")
    from opensees_studio.views.dialogs.base_plates import BasePlatesDialog
    from tests.integration.test_base_plates_run import _solved

    project, settings, results = _solved()
    project.design = settings
    dialog = BasePlatesDialog(project, results)
    qtbot.addWidget(dialog)
    dialog._table.selectAll()
    dialog.size_selected()
    dialog._fields["n_length"].setValue(22.123456789)
    dialog.apply_to_selected()
    found = dialog.run_check()
    by_node = {r.node_id: r for r in found}
    row = _row_of(dialog._table, 0, "1")
    ratio = _rounded_by_three_decimals(by_node[1].ratio)
    n_length = dialog.designs()[1].n_length
    assert n_length == 22.123456789
    assert dialog._table.item(row, 3).text().startswith("22.123 × ")
    assert_full_copy(dialog._table, stored={(row, 3): n_length, (row, 4): ratio})


# ─────────────────────────── duplicates ───────────────────────────
def test_duplicates_nodes_table(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core import Node, Project
    from opensees_studio.views.dialogs import DuplicatesDialog

    x = _rounded_by_three_decimals(1.23456789)
    project = Project(
        ndm=3,
        ndf=6,
        nodes=[Node(id=1, coords=(x, 2.5, 0.0)), Node(id=2, coords=(x, 2.5, 0.0))],
    )
    dialog = DuplicatesDialog(project)
    qtbot.addWidget(dialog)
    table = dialog._nodes_table
    assert table.rowCount() == 1
    cluster = dialog._report.node_clusters[0]
    assert cluster.coords[0] == x
    assert table.item(0, 2).text() == "1.235, 2.5, 0"
    assert_full_copy(table, stored={(0, 2): x})
    assert [float(v) for v in press_copy(table, 0, 2).split(", ")] == list(cluster.coords)


# ─────────────────────────── AISC library ───────────────────────────
def test_aisc_library_table(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.units import UnitSystem
    from opensees_studio.views.dialogs.aisc_library import AiscLibraryDialog

    dialog = AiscLibraryDialog(units=UnitSystem.SI_M_N, materials=[], next_id=1)
    qtbot.addWidget(dialog)
    dialog._filter.setText("W10X12")
    shapes = dialog._shapes
    row = next(k for k, s in enumerate(shapes) if s.name == "W10X12")
    ry = shapes[row].ry
    assert ry == 0.785  # the database's value, shown with two decimals
    shown = dialog._table.item(row, 7).text()
    assert shown == "0.79" and float(shown) != ry
    assert_full_copy(dialog._table, stored={(row, 7): ry})


# ─────────────────────────── performance ───────────────────────────
def test_performance_table(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.diagnostics.performance import perf
    from opensees_studio.views.dialogs.performance import PerformanceDialog

    was_enabled = perf.enabled
    perf.disable()
    perf.reset()
    try:
        dialog = PerformanceDialog(None)
        qtbot.addWidget(dialog)
        dialog._on_enable()
        duration = 1.23456789
        perf.record("test.copy", duration)
        dialog._refresh()
        table = dialog._table
        row = _row_of(table, 0, "test.copy")
        # The monitor keeps the duration as measured; the table shows two decimals
        # and Copy gives every digit. Three decimals were stored (1.235), so Copy
        # gave no more and the cell showed 1.24, rounded twice.
        total = perf.snapshot()["metrics"]["test.copy"]["total_ms"]
        assert total == duration
        assert table.item(row, 2).text() == "1.23"
        assert float(press_copy(table, row, 2)) == duration
        assert_full_copy(table, stored={(row, 1): duration, (row, 2): duration})
        dialog.close()
    finally:
        perf.reset()
        perf.disable()
        if was_enabled:
            perf.enable()


# ─────────────────────────── batch run ───────────────────────────
def test_batch_run_seconds(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.services import batch
    from opensees_studio.services.batch import BatchOutcome
    from opensees_studio.views.dialogs.batch_run import BatchRunDialog

    dialog = BatchRunDialog()
    qtbot.addWidget(dialog)
    table = dialog.table()
    table.insertRow(0)
    seconds = _rounded_by_three_decimals(12.3456789)
    dialog._on_job_finished(
        0, BatchOutcome(project="frame.osmodel", status=batch.OK, seconds=seconds, cases=["DEAD"])
    )
    assert table.item(0, 3).text() == "12.35"
    assert_full_copy(table, stored={(0, 3): seconds})


# ─────────────────────────── built-up shapes ───────────────────────────
def test_built_up_shapes_outputs_and_inputs(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.design.built_up import built_up_ishape
    from opensees_studio.core.design.built_up_model import BuiltUpShape
    from opensees_studio.views.dialogs.built_up_shapes import BuiltUpShapesDialog
    from tests.gui.test_built_up_shapes_gui import _project

    dialog = BuiltUpShapesDialog(_project())
    qtbot.addWidget(dialog)
    shape = BuiltUpShape(
        name="PG", d=36.123456789, bf=12.3456789, tf=1.0123456789, tw=0.5123456789,
        stiffener_spacing=48.123456789,
    )  # fmt: skip
    dialog.add_shape(shape)
    table = dialog._table
    for column, value in enumerate(
        (shape.d, shape.bf, shape.tf, shape.tw, shape.stiffener_spacing), start=1
    ):
        assert value is not None
        _assert_editable_reads_back(table, 0, column, value)
    (read,) = dialog.settings().built_up
    assert read == shape

    area = _rounded_by_three_decimals(built_up_ishape(shape).A)
    assert_full_copy(table, stored={(0, 6): area}, minimum=4)


# ─────────────────────────── masonry ───────────────────────────
def test_masonry_simplified_tables(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.masonry_simplified import SimplifiedCheckDialog
    from tests.gui.test_masonry_simplified import _vm

    vm = _vm()
    dialog = SimplifiedCheckDialog(vm.project)
    qtbot.addWidget(dialog)
    result = dialog.check()
    assert result is not None
    storey = result.storeys[0]
    held = [storey.floor, storey.weight, storey.shear, storey.ratio(0), storey.ratio(1)]
    column, value = next((c, v) for c, v in enumerate(held, start=1) if round(v, 3) != v)
    assert_full_copy(dialog.storeys, stored={(0, column): value})

    walls = [w for s in result.storeys for w in s.walls]
    k, wall = next((k, w) for k, w in enumerate(walls) if round(w.ratio, 3) != w.ratio)
    stored = {(k, 11): wall.ratio}
    if round(wall.demand, 3) != wall.demand:
        stored[(k, 8)] = wall.demand
    assert_full_copy(dialog.walls, stored=stored)


# ─────────────────────────── ground motions ───────────────────────────
def test_ground_motions_table(qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.viewmodels import ProjectViewModel
    from opensees_studio.views.dialogs.ground_motions import GroundMotionsDialog

    dt = 0.0123456789
    npts = 200
    values = 0.3456789 * np.sin(2.0 * np.pi * np.arange(npts) * dt)
    lines = [
        "PEER NGA STRONG MOTION DATABASE RECORD",
        "Synthetic sine, station TEST, component 000",
        "ACCELERATION TIME SERIES IN UNITS OF G",
        f"{npts}   {dt!r}   NPTS, DT",
    ]
    for i in range(0, npts, 5):
        lines.append("  ".join(f"{v: .7E}" for v in values[i : i + 5]))
    at2 = tmp_path / "synthetic.AT2"
    at2.write_text("\n".join(lines) + "\n")

    vm = ProjectViewModel()
    vm.new_project()
    dialog = GroundMotionsDialog(vm)
    qtbot.addWidget(dialog)
    assert dialog.import_file(str(at2))
    (record,) = vm.project.ground_motions
    assert record.dt == dt
    table = dialog._table
    assert table.item(0, 1).text() == f"{dt:g}"
    metadata = dialog._catalog.metadata_for(record)
    assert metadata is not None
    pga = _rounded_by_three_decimals(metadata.pga)
    assert_full_copy(table, stored={(0, 1): dt, (0, 3): pga})


# ───────────────────── editable, parsed back ─────────────────────
def test_pile_springs_layers(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.piles import SoilLayer
    from opensees_studio.views.dialogs.pile_springs import PileSpringsDialog
    from tests.gui.test_pile_springs_gui import _pile

    dialog = PileSpringsDialog(_pile(), {1, 2, 3, 4, 5})
    qtbot.addWidget(dialog)
    layer = SoilLayer(
        top=0.123456789, bottom=1234.56789, kind="sand", unit_weight=9876.54321,
        su=12.3456789, phi=31.23456789, k=24012.3456789,
    )  # fmt: skip
    dialog.add_layer(layer)
    row = dialog._table.rowCount() - 1
    expected = {0: layer.top, 1: layer.bottom, 3: layer.unit_weight, 4: layer.su}
    expected.update({5: layer.phi, 6: layer.k})
    for column, value in expected.items():
        _assert_editable_reads_back(dialog._table, row, column, value)
    assert dialog.layers()[row] == layer


def test_influence_line_axles(qtbot) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("openseespy")
    from opensees_studio.core import InfluenceLineCase
    from opensees_studio.core.analysis import Axle
    from opensees_studio.services.opensees_runner import OpenSeesRunner
    from opensees_studio.views.dialogs import InfluenceLineDialog
    from tests.integration.test_influence_line_run import PIN, ROLLER, _beam

    project = _beam({1: PIN, 3: ROLLER}, [0.0, 5.0, 10.0])
    axles = [Axle(load=123.456789), Axle(load=0.123456789, offset=1.23456789)]
    case = InfluenceLineCase(id=1, name="Girder", path=[1, 2], stations=10, axles=axles)
    project.analyses.append(case)
    dialog = InfluenceLineDialog(project, OpenSeesRunner(project).run(case))
    qtbot.addWidget(dialog)
    table = dialog._axles
    _assert_editable_reads_back(table, 0, 0, 123.456789)
    _assert_editable_reads_back(table, 1, 0, 0.123456789)
    _assert_editable_reads_back(table, 1, 1, 1.23456789)
    assert dialog.axles() == axles


def test_staged_case_stage_duration(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core import ConstructionStage, StagedCase
    from opensees_studio.views.dialogs.case_forms import form_for

    duration = 1234.56789
    case = StagedCase(
        id=2,
        name="Creep",
        time_dependent=True,
        start_time=14.0,
        stages=[ConstructionStage(name="Load", pattern_ids=[1], duration=duration)],
    )
    form = form_for(case, [], [])
    qtbot.addWidget(form)
    _assert_editable_reads_back(form._table, 0, 5, duration)
    assert form.read() == case


def test_joint_pattern_values(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.views.dialogs.joint_patterns import JointPatternsDialog
    from tests.unit.test_joint_patterns import _wall

    values = {1: 1234.56789, 2: 0.123456789}
    dialog = JointPatternsDialog(_wall(pattern_values=values))
    qtbot.addWidget(dialog)
    table = dialog._table
    for node_id, value in values.items():
        _assert_editable_reads_back(table, _row_of(table, 0, str(node_id)), 1, value)
    (pattern,) = dialog.patterns()
    assert {n: pattern.value(n) for n in values} == values


@pytest.mark.gui
def test_ctrl_c_in_a_docked_table_copies_the_table_not_the_model(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """In the main window Edit > Copy also answers Ctrl+C; a table with the focus wins."""
    from PySide6.QtWidgets import QDockWidget

    from opensees_studio.core.reactions import ReactionRow
    from opensees_studio.views.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    copied_model: list[bool] = []
    monkeypatch.setattr(window.transforms, "copy", lambda: copied_model.append(True))
    window.action("edit.copy").setEnabled(True)
    panel = window.results_view.reactions_panel
    panel.set_rows([ReactionRow(node_id=3, forces=(1.23456789, 0.0, 0.0), moments=(0, 0, 0))])
    dock = panel.parent()
    while dock is not None and not isinstance(dock, QDockWidget):
        dock = dock.parent()
    assert dock is not None
    dock.show()
    dock.raise_()
    qtbot.waitExposed(panel._table)
    assert press_copy(panel._table, 0, 1) == "1.23456789"
    assert not copied_model


def test_every_dialog_with_a_table_copies_every_digit(qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The base classes attach the full Copy when a dialog shows, so a new one has it."""
    from PySide6.QtGui import QShowEvent
    from PySide6.QtWidgets import QAbstractItemView, QDialog, QTableView, QTreeView

    from opensees_studio.views.table_copy import _CopyFilter
    from tests.gui.interface_probe import build_every_widget

    built, _failed = build_every_widget()
    missing: dict[str, int] = {}
    seen = 0
    try:
        for widget in built:
            if not isinstance(widget, QDialog):
                continue
            views: list[QAbstractItemView] = [
                *widget.findChildren(QTableView),
                *widget.findChildren(QTreeView),
            ]
            if not views:
                continue
            seen += 1
            widget.showEvent(QShowEvent())  # what showing it does, without a window
            without = [
                v for v in views if not any(isinstance(c, _CopyFilter) for c in v.children())
            ]
            if without:
                missing[type(widget).__name__] = len(without)
    finally:
        for widget in built:
            widget.deleteLater()
    assert seen > 40
    assert not missing


def test_a_result_table_model_copies_a_shown_text_in_full(qtbot) -> None:  # type: ignore[no-untyped-def]
    from opensees_studio.core.number_format import shown_number
    from opensees_studio.services.result_tables import ResultTable
    from opensees_studio.views.docks.results_panel import ResultTableModel
    from opensees_studio.views.table_copy import COPY_ROLE

    model = ResultTableModel(ResultTable("T", ["Demand"], [[shown_number(1234.56789)]]))
    assert model.data(model.index(0, 0)) == "1234.568"
    assert model.data(model.index(0, 0), COPY_ROLE) == "1234.56789"


def test_editable_cells_read_back_every_digit(qtbot) -> None:  # type: ignore[no-untyped-def]
    """Opened and accepted, these rounded the project's own values to six digits."""
    from opensees_studio.core import Project
    from opensees_studio.core.design.double_angle_model import DoubleAngle
    from opensees_studio.core.design.settings import DesignSettings
    from opensees_studio.views.dialogs.double_angles import DoubleAnglesDialog
    from opensees_studio.views.dialogs.ground_tank import GroundTankDialog

    tank = GroundTankDialog()
    qtbot.addWidget(tank)
    tank._courses.setRowCount(0)
    tank._set_courses(1, ((2.4381234567, 6.3501234567),))
    assert tank._course_row(0) == (2.4381234567, 6.3501234567)

    pair = DoubleAngle(
        name="2L", angle="L4X4X1/4", gap=0.0095251234567, connector_spacing=0.61234567
    )
    project = Project(ndm=3, ndf=6, design=DesignSettings(double_angles=[pair]))
    angles = DoubleAnglesDialog(project)
    qtbot.addWidget(angles)
    assert angles.pair_at(0).gap == pair.gap
    assert angles.pair_at(0).connector_spacing == pair.connector_spacing
