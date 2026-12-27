"""The tables of the whole structure: reaction totals and material quantities.

:mod:`services.result_tables` tabulates one result joint by joint and member by
member; these are the sums over the structure, built from
:mod:`services.reaction_totals` and :mod:`services.material_quantities`. A cell
keeps the full value (the views round for display only).

Reaction totals are in the project's display units, like every result table.
Material quantities are in SI whatever the units (m, m², m³, kg), the units a
takeoff is priced in.

No Qt.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from opensees_studio.services.material_quantities import (
    MaterialQuantities,
    QuantityRow,
    material_quantities,
)
from opensees_studio.services.reaction_totals import (
    COMPONENTS,
    PLANE_COMPONENTS,
    ReactionTotals,
    TotalsRow,
    case_rows,
    combination_rows,
)
from opensees_studio.services.result_tables import Cell, Layout, ResultTable
from opensees_studio.services.results import (
    CombinationResults,
    ResponseSpectrumResults,
    StaticResults,
)

TOTALS_TITLE = "Reaction totals (about the origin)"


# ─────────────────────────── reaction totals ───────────────────────────
def _components(project: Any) -> tuple[int, ...]:
    return PLANE_COMPONENTS if project.ndm == 2 else tuple(range(6))


def reaction_totals_table(
    project: Any, rows: list[TotalsRow], notes: list[str] | None = None
) -> ResultTable:
    """One row per case, combination or bound: ΣF and ΣM about the origin, in display units."""
    layout = Layout.of(project)
    labels = layout.labels
    force = layout.converter.factor("force")
    moment = layout.converter.factor("moment")
    picked = _components(project)
    columns = ["Case or combination", "Type", "Bound"] + [
        f"{COMPONENTS[k]} [{labels.force if k < 3 else labels.moment}]" for k in picked
    ]
    governed = any(r.governing for r in rows)
    if governed:
        columns += [f"{COMPONENTS[k]} from" for k in picked]
    table = ResultTable(TOTALS_TITLE, columns, notes=list(notes or []))
    for row in rows:
        cells: list[Cell] = [row.name, row.kind, row.bound]
        cells += [row.values[k] * (force if k < 3 else moment) for k in picked]
        if governed:
            cells += [row.governing[k] if row.governing else "" for k in picked]
        table.rows.append(cells)
    return table


def totals_table(project: Any, totals: ReactionTotals) -> ResultTable:
    """The table of :func:`services.reaction_totals.reaction_totals`."""
    return reaction_totals_table(project, totals.rows, totals.notes)


def totals_for_result(
    project: Any, results: Any, case_results: Mapping[int, Any] | None = None
) -> ResultTable | None:
    """The totals of the result on screen; ``None`` for a kind that has none.

    A combination needs ``case_results`` (the current case results), from which
    it combines the totals with its own rule.
    """
    if project is None:
        return None
    if isinstance(results, StaticResults | ResponseSpectrumResults):
        rows = case_rows(project, results)
    elif isinstance(results, CombinationResults):
        try:
            rows = combination_rows(project, results.combination_id, case_results or {})
        except (ValueError, LookupError):
            return None
    else:
        return None
    if not rows:
        return None
    return reaction_totals_table(project, rows)


# ─────────────────────────── material quantities ───────────────────────────
QUANTITY_COLUMNS = [
    "Material kind",
    "Material",
    "Section",
    "Element",
    "Count",
    "Length [m]",
    "Area [m²]",
    "Volume [m³]",
    "Mass [kg]",
    "Density from",
]


def _quantity_cells(row: QuantityRow) -> list[Cell]:
    return [
        row.kind,
        row.material,
        row.section,
        row.element,
        row.count,
        float(row.length),
        float(row.area),
        float(row.volume),
        "" if row.mass is None else float(row.mass),
        row.density_source,
    ]


def quantity_tables(
    project: Any, quantities: MaterialQuantities | None = None
) -> list[tuple[str, ResultTable]]:
    """``(tab name, table)``: by section, by material, and the floor areas when there are panels."""
    q = quantities if quantities is not None else material_quantities(project)
    by_section = ResultTable(
        "Material quantities by section", list(QUANTITY_COLUMNS), notes=list(q.notes)
    )
    by_section.rows = [_quantity_cells(r) for r in q.rows]
    by_material = ResultTable(
        "Material quantities by material",
        [c for c in QUANTITY_COLUMNS if c not in ("Section", "Element")],
    )
    for row in q.by_material():
        cells = _quantity_cells(row)
        by_material.rows.append(cells[:2] + cells[4:])
    tabs = [("Quantities", by_section), ("By material", by_material)]
    if q.floors:
        floors = ResultTable(
            "Floor areas (floor load panels)", ["Elevation [m]", "Panels", "Area [m²]"]
        )
        floors.rows = [[f.elevation, f.panels, f.area] for f in q.floors]
        floors.rows.append(
            ["Total", sum(f.panels for f in q.floors), sum(f.area for f in q.floors)]
        )
        tabs.append(("Floor areas", floors))
    return tabs
