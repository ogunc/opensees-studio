"""Every result table of every case and combination in one workbook (File → Export → Results Workbook).

One sheet per kind of table, every case and combination stacked in it with its
name in the first column, so a filter on that column shows one of them and a
pivot table compares them:

* **Information**: the project, the units, the date and what the file holds;
* **Reaction totals**: ΣF and ΣM about the origin of every case and combination
  (:mod:`services.reaction_totals`);
* **Displacements**, **Reactions** (the joints with a restraint or a spring),
  **Element forces**: the final step of a static case, the peaks of a response
  spectrum case, the value or the maximum and minimum (and what governs them)
  of a combination, as the Results panel shows them;
* **Storeys**, **Section cuts**, **Pier and spandrel forces**, **Modal periods**, **Spectrum modes**,
  **Pushover curves** when the model has them;
* **Quantities**, **By material** and **Floor areas**
  (:mod:`services.material_quantities`), with or without results;
* **Bar bending schedule** and **Reinforcing steel** when concrete was designed
  (:mod:`services.bar_schedule`).

A transient case is left out (its histories are the HDF5 file of the run). The
writer is :mod:`services.workbook`. No Qt.
"""

from __future__ import annotations

import datetime as _dt
from collections.abc import Mapping, Sequence
from typing import Any

from opensees_studio import __version__
from opensees_studio.core.units import UnitSystem, unit_system_label
from opensees_studio.services.bar_schedule_tables import bar_tables
from opensees_studio.services.reaction_totals import reaction_totals, support_joints
from opensees_studio.services.result_tables import (
    Cell,
    ResultTable,
    accidental_torsion_table,
    combination_tables,
    modal_tables,
    pushover_tables,
    response_spectrum_tables,
    section_cut_table,
    static_tables,
    storey_table,
)
from opensees_studio.services.results import (
    CombinationResults,
    ModalResults,
    PushoverResults,
    ResponseSpectrumResults,
    StaticResults,
    TransientResults,
)
from opensees_studio.services.summary_tables import quantity_tables, totals_table
from opensees_studio.services.wall_forces import wall_force_table
from opensees_studio.services.workbook import Sheet

NAME_COLUMN = "Case or combination"

#: The sheets of a workbook, in order, by the kind of table that fills them.
SHEET_TITLES = {
    "disp": ("Displacements", "Displacements (final step, peaks or bounds)"),
    "reaction": ("Reactions", "Reactions at the supports"),
    "force": ("Element forces", "Element forces"),
    "storey": ("Storeys", "Storey response"),
    "cut": ("Section cuts", "Section cut forces"),
    "wall": ("Pier and spandrel forces", "Pier and spandrel forces"),
    "modal": ("Modal periods", "Modal periods and frequencies"),
    "modes": ("Spectrum modes", "Response spectrum modal contributions"),
    "torsion": ("Accidental torsion", "Accidental torsion of the response spectra"),
    "curve": ("Pushover curves", "Pushover curves"),
}


def stack(title: str, parts: Sequence[tuple[str, ResultTable]]) -> ResultTable:
    """The tables of ``parts`` one under another, each row led by its case's name.

    The columns are the union of theirs, a column a table lacks left blank; a
    column first met in a later table goes right after the one it follows there.
    """
    columns: list[str] = []
    for _name, table in parts:
        previous = -1
        for column in table.columns:
            if column in columns:
                previous = columns.index(column)
            else:
                columns.insert(previous + 1, column)
                previous += 1
    notes: list[str] = []
    out = ResultTable(title, [NAME_COLUMN, *columns])
    for name, table in parts:
        where = [columns.index(c) for c in table.columns]
        for row in table.rows:
            cells: list[Cell] = [""] * len(columns)
            for k, value in zip(where, row, strict=False):
                cells[k] = value
            out.rows.append([name, *cells])
        notes += [f"{name}: {n}" for n in table.notes if f"{name}: {n}" not in notes]
    out.notes = notes
    return out


def _supports_only(table: ResultTable, supports: set[int]) -> ResultTable:
    rows = [row for row in table.rows if row and row[0] in supports]
    return ResultTable(table.title, table.columns, rows, table.notes)


def _name(project: Any, results: Any) -> str:
    if isinstance(results, CombinationResults):
        return results.combination_name
    case_id = getattr(results, "case_id", None)
    case = next((c for c in project.analyses if c.id == case_id), None)
    return (
        (case.name if case is not None else "")
        or getattr(results, "case_name", "")
        or (f"case {case_id}")
    )


def _tables_of(project: Any, results: Any, supports: set[int]) -> dict[str, ResultTable]:
    """The tables of one result, by the sheet they go to."""
    out: dict[str, ResultTable] = {}
    if isinstance(results, StaticResults):
        disp, reactions, forces = static_tables(results, project)
        out.update(disp=disp, reaction=_supports_only(reactions, supports), force=forces)
    elif isinstance(results, CombinationResults):
        for tab, table in combination_tables(results, project):
            key = {"Displacements": "disp", "Reactions": "reaction"}.get(tab, "force")
            out[key] = _supports_only(table, supports) if key == "reaction" else table
    elif isinstance(results, ResponseSpectrumResults):
        tables = response_spectrum_tables(results, project)
        out["disp"], out["modes"] = tables[0], tables[-1]
        for table in tables[1:-1]:
            if "reactions" in table.title:
                out["reaction"] = _supports_only(table, supports)
            else:
                out["force"] = table
        torsion = accidental_torsion_table(results, project)
        if torsion is not None:
            out["torsion"] = torsion
    elif isinstance(results, ModalResults):
        out["modal"] = modal_tables(results)[0]
    elif isinstance(results, PushoverResults):
        curve, disp, forces = pushover_tables(results, project)
        out.update(curve=curve, disp=disp, force=forces)
    for key, extra in (
        ("storey", storey_table(results, project)),
        ("cut", section_cut_table(results, project)),
        ("wall", wall_force_table(results, project)),
    ):
        if extra is not None and (key == "wall" or not isinstance(results, CombinationResults)):
            out[key] = extra
    return out


def _info(
    project: Any, results: Sequence[Any], left_out: list[str], now: _dt.datetime | None
) -> ResultTable:
    meta = project.meta
    units = meta.units
    shown = meta.display_units or units
    table = ResultTable("Results workbook", ["Field", "Value"])
    table.rows = [
        ["Project", meta.name or ""],
        ["Author", meta.author or ""],
        ["Company", meta.company or ""],
        ["Date", (now or _dt.datetime.now()).strftime("%Y-%m-%d %H:%M")],
        ["Program", f"OpenSees Studio {__version__}"],
        ["Model units", unit_system_label(units) if isinstance(units, UnitSystem) else str(units)],
        [
            "Result units",
            unit_system_label(shown) if isinstance(shown, UnitSystem) else str(shown),
        ],
        ["Quantity units", "m, m², m³, kg"],
        ["Moments of the totals", "about the origin of the global axes"],
    ]
    for r in results:
        kind = "Combination" if isinstance(r, CombinationResults) else "Case"
        table.rows.append([kind, _name(project, r)])
    for name in left_out:
        table.rows.append(["Left out", name])
    return table


def evaluate_combinations(
    project: Any, case_results: Mapping[int, Any]
) -> tuple[list[CombinationResults], list[str]]:
    """Every combination of ``project`` from the case results, and the names of those that
    cannot be evaluated (some of their cases have not run), as the Results panel combines them."""
    from opensees_studio.core.combination_pruning import effective_project, prune
    from opensees_studio.services.combination import combine_results

    combinable = {
        cid: r
        for cid, r in case_results.items()
        if isinstance(r, StaticResults | ResponseSpectrumResults)
    }
    project_eff = effective_project(project, prune(project, combinable))
    done: list[CombinationResults] = []
    left_out: list[str] = []
    for combo in project.combinations:
        try:
            done.append(combine_results(project_eff, combo.id, combinable))
        except (ValueError, LookupError):
            left_out.append(f"{combo.name or combo.id} (some of its cases have no results)")
    return done, left_out


def workbook_sheets(
    project: Any,
    case_results: Mapping[int, Any],
    combinations: Sequence[CombinationResults] = (),
    *,
    left_out: Sequence[str] = (),
    quantities: bool = True,
    now: _dt.datetime | None = None,
) -> list[Sheet]:
    """The sheets of the workbook: information, totals, one per kind of table, quantities.

    ``case_results`` are the current results by case id (any kind), and
    ``combinations`` the combinations evaluated from them; ``left_out`` names
    what could not be included (a combination whose cases have not run).
    """
    order = {c.id: k for k, c in enumerate(project.analyses)}
    cases = [
        case_results[cid]
        for cid in sorted(case_results, key=lambda cid: (order.get(cid, len(order)), cid))
    ]
    skipped = [*left_out]
    kept: list[Any] = []
    for r in cases:
        if isinstance(r, TransientResults):
            skipped.append(f"{_name(project, r)} (transient: its histories are in the run's HDF5)")
        else:
            kept.append(r)
    everything = [*kept, *combinations]
    sheets = [Sheet("Information", _info(project, everything, skipped, now))]
    combinable = {
        cid: r
        for cid, r in case_results.items()
        if isinstance(r, StaticResults | ResponseSpectrumResults)
    }
    if combinable:
        totals = reaction_totals(project, combinable)
        totals.rows = [
            row
            for row in totals.rows
            if row.source == "case" or any(c.combination_name == row.name for c in combinations)
        ]
        sheets.append(Sheet("Reaction totals", totals_table(project, totals)))
    supports = support_joints(project)
    parts: dict[str, list[tuple[str, ResultTable]]] = {key: [] for key in SHEET_TITLES}
    for r in everything:
        for key, table in _tables_of(project, r, supports).items():
            parts[key].append((_name(project, r), table))
    for key, (sheet, title) in SHEET_TITLES.items():
        if parts[key]:
            sheets.append(Sheet(sheet, stack(title, parts[key])))
    if quantities:
        sheets += [Sheet(name, table) for name, table in quantity_tables(project)]
        sheets += [Sheet(name, table) for name, table in bar_tables(project)]
    return sheets
