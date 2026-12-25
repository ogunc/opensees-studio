"""Base plate (PB-k) and shear tab (PC-k) details: sheets S-5xx after the footing details.

From what Design → Base Plates and Design → Connections saved
(``DesignSettings.base_plates`` and ``shear_tabs``): nothing is drawn that was
not designed. Equal designs share a mark. Four details per sheet.

* **Base plate**: plan (plate ``N`` along the column depth by ``B``, the column
  outline when its shape is an AISC I-shape or HSS, the rods as DG1 places
  them: ``nt`` at ``+f``, ``min(nt, n - nt)`` at ``-f``, the rest on the centre
  line, ``rod_spacing`` apart) and section (plate, column, rods with their
  embedment). The plate-to-column weld, the grout, the plate holes and the rods'
  projection are not designed here and read ``POR DEFINIR``.
* **Shear tab**: elevation of the plate on the support face with its bolts
  (standard holes, as the check assumes), the dimensions ``Lev``, ``s``, ``a``,
  ``Leh`` and the AWS A2.4 fillet weld symbol on both sides with its electrode
  in the tail. The joint type (snug-tight or pretensioned) reads ``POR DEFINIR``.

Lengths on the sheets are in millimetres. No Qt.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

from ezdxf import bbox

from opensees_studio.core.design.aisc360 import IShape
from opensees_studio.core.design.aisc360_shapes import RectHSS, RoundHSS
from opensees_studio.core.design.base_plate import ROD_GRADES
from opensees_studio.core.design.shear_tab_model import BOLT_GRADES
from opensees_studio.core.drawings.foundations import bar_name, detail_sheets
from opensees_studio.core.drawings.general_notes import PENDING, title_block
from opensees_studio.core.i18n import resource
from opensees_studio.core.units import UnitSystem, length_scale, stress_scale
from opensees_studio.services.drawings import template as t
from opensees_studio.services.drawings.framing import DrawingError, free_area

_TEXT = resource("es_drawings")
"""Its Spanish words, data (``data/i18n/es_drawings.json``)."""

PER_SHEET = 4
SCALES = (5, 10, 20)
CELL_TITLE = 34.0
"""Paper height under a detail for its title and notes, mm."""


@dataclass
class PlateType:
    mark: str
    nodes: list[int]
    design: Any
    shape: Any = None
    """The column's AISC shape in mm (IShape, RectHSS, RoundHSS) or None."""
    column: str = ""


@dataclass
class TabType:
    mark: str
    ends: list[tuple[int, str]]
    design: Any
    beam: str = ""


@dataclass
class ConnectionSheet:
    sheet: str
    title: str
    plates: list[PlateType] = field(default_factory=list)
    tabs: list[TabType] = field(default_factory=list)


def _mm_shape(name: str) -> Any:
    from opensees_studio.services.steel_design import shape_in_units

    try:
        return shape_in_units(name, UnitSystem.SI_MM_N)
    except (KeyError, ValueError):
        return None


def plate_types(project: Any) -> list[PlateType]:
    design = getattr(project, "design", None)
    if design is None or not design.base_plates:
        return []
    from opensees_studio.services.base_plates import column_bases

    columns = {base.node_id: base.shape for base in column_bases(project, design)}
    out: dict[tuple[Any, ...], PlateType] = {}
    for plate in design.base_plates:
        column = columns.get(plate.node_id, "")
        fields = plate.model_dump(exclude={"node_id"})
        key = (
            column,
            tuple(
                sorted((k, round(v, 9) if isinstance(v, float) else v) for k, v in fields.items())
            ),
        )
        if key in out:
            out[key].nodes.append(plate.node_id)
            continue
        shape = _mm_shape(column) if column else None
        out[key] = PlateType(f"PB-{len(out) + 1}", [plate.node_id], plate, shape, column)
    return list(out.values())


def tab_types(project: Any) -> list[TabType]:
    design = getattr(project, "design", None)
    if design is None or not design.shear_tabs:
        return []
    sections = {s.id: s for s in project.sections}
    elements = {e.id: e for e in project.elements}
    out: dict[tuple[Any, ...], TabType] = {}
    for tab in design.shear_tabs:
        element = elements.get(tab.element_id)
        section = sections.get(getattr(element, "section_id", -1))
        beam = (section.name if section is not None else "") or ""
        fields = tab.model_dump(exclude={"element_id", "end"})
        key = (
            beam,
            tuple(
                sorted((k, round(v, 9) if isinstance(v, float) else v) for k, v in fields.items())
            ),
        )
        if key in out:
            out[key].ends.append((tab.element_id, tab.end))
            continue
        out[key] = TabType(f"PC-{len(out) + 1}", [(tab.element_id, tab.end)], tab, beam)
    return list(out.values())


def connection_sheets(project: Any) -> list[ConnectionSheet]:
    """The base plate then shear tab detail sheets, numbered after the footing details."""
    number = 501 + len(detail_sheets(project))
    out = []
    plates = plate_types(project)
    for k in range(0, len(plates), PER_SHEET):
        group = plates[k : k + PER_SHEET]
        title = "Detalles de placas base " + ", ".join(p.mark for p in group)
        out.append(ConnectionSheet(f"S-{number}", title, plates=group))
        number += 1
    tabs = tab_types(project)
    for k in range(0, len(tabs), PER_SHEET):
        tab_group = tabs[k : k + PER_SHEET]
        title = _TEXT["shear_connection_details_title"] + ", ".join(p.mark for p in tab_group)
        out.append(ConnectionSheet(f"S-{number}", title, tabs=tab_group))
        number += 1
    return out


def bolt_grade_text(grade: str) -> str:
    """``A325-N`` as ``ASTM F3125 A325 (ROSCA INCLUIDA)``; another name as saved."""
    if grade not in BOLT_GRADES:
        return grade
    name, threads = grade.split("-")
    where = "ROSCA INCLUIDA" if threads == "N" else "ROSCA EXCLUIDA"
    standard = "ASTM F3148" if name == "F3148" else f"ASTM F3125 {name}"
    return f"{standard} ({where} EN EL PLANO DE CORTE)"


def _rect(msp: Any, x0: float, y0: float, x1: float, y1: float, layer: str) -> None:
    msp.add_lwpolyline(
        [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": layer}
    )


def rod_positions(design: Any, mm: float) -> list[tuple[float, float]]:
    """Plan positions of the rods (x along N from the plate centre), mm (DG1 rows)."""
    f = design.rod_offset * mm
    s = design.rod_spacing * mm
    n = design.rods_total
    nt = min(design.rods_tension, n)
    nc = min(nt, n - nt)
    rest = n - nt - nc
    out = []
    for x, count in ((f, nt), (-f, nc), (0.0, rest)):
        for k in range(count):
            out.append((x, (k - (count - 1) / 2.0) * s))
    return out


def _column_plan(msp: Any, shape: Any, ox: float) -> None:
    if isinstance(shape, IShape):
        d, bf, tf, tw = shape.d, shape.bf, shape.tf, shape.tw
        pts = [
            (-d / 2, -bf / 2), (-d / 2 + tf, -bf / 2), (-d / 2 + tf, -tw / 2),
            (d / 2 - tf, -tw / 2), (d / 2 - tf, -bf / 2), (d / 2, -bf / 2),
            (d / 2, bf / 2), (d / 2 - tf, bf / 2), (d / 2 - tf, tw / 2),
            (-d / 2 + tf, tw / 2), (-d / 2 + tf, bf / 2), (-d / 2, bf / 2),
        ]  # fmt: skip
        msp.add_lwpolyline(
            [(ox + x, y) for x, y in pts], close=True, dxfattribs={"layer": "S-COLS"}
        )
    elif isinstance(shape, RectHSS):
        _rect(msp, ox - shape.H / 2, -shape.B / 2, ox + shape.H / 2, shape.B / 2, "S-COLS")
        ti = shape.t
        _rect(
            msp,
            ox - shape.H / 2 + ti,
            -shape.B / 2 + ti,
            ox + shape.H / 2 - ti,
            shape.B / 2 - ti,
            "S-COLS",
        )
    elif isinstance(shape, RoundHSS):
        msp.add_circle((ox, 0.0), shape.D / 2, dxfattribs={"layer": "S-COLS"})


def _plate_detail(
    msp: Any, doc: Any, ptype: PlateType, units: UnitSystem, esc: float, ox: float
) -> list[str]:
    mm = length_scale(units, UnitSystem.SI_MM_N)
    p = ptype.design
    N, B, tp = p.n_length * mm, p.b_width * mm, p.tp * mm
    dia = p.rod_diameter * mm
    _rect(msp, ox - N / 2, -B / 2, ox + N / 2, B / 2, "S-METL")
    _column_plan(msp, ptype.shape, ox)
    rods = rod_positions(p, mm)
    for x, y in rods:
        msp.add_circle((ox + x, y), dia / 2, dxfattribs={"layer": "S-ABLT"})
    t.cota(msp, doc, (ox - N / 2, -B / 2), (ox + N / 2, -B / 2), -8.0, esc)
    t.cota(msp, doc, (ox - N / 2, -B / 2), (ox - N / 2, B / 2), -8.0, esc, 90)
    xs = sorted({x for x, _ in rods})
    if len(xs) > 1:
        t.cota(msp, doc, (ox + xs[0], B / 2), (ox + xs[-1], B / 2), 8.0, esc)
    row = sorted(y for x, y in rods if x == xs[-1])
    if len(row) > 1:
        t.cota(msp, doc, (ox + N / 2, row[0]), (ox + N / 2, row[-1]), 8.0, esc, 90)
    t.texto(
        msp,
        "PLANTA",
        (ox, B / 2 + 20.0 * esc),
        h=3.5,
        esc=esc,
        capa="S-ANNO-TITL",
        alin=t.TA.MIDDLE_CENTER,
    )
    # Section along N: concrete top at y = 0.
    hef = p.embedment * mm
    sx = ox + N / 2 + 30.0 * esc + N / 2
    msp.add_line(
        (sx - N / 2 - 10 * esc, 0.0), (sx + N / 2 + 10 * esc, 0.0), dxfattribs={"layer": "S-FNDN"}
    )
    _rect(msp, sx - N / 2, 0.0, sx + N / 2, tp, "S-METL")
    shape = ptype.shape
    height = max(N, 200.0)
    if isinstance(shape, IShape):
        for x in (-shape.d / 2, -shape.d / 2 + shape.tf, shape.d / 2 - shape.tf, shape.d / 2):
            msp.add_line((sx + x, tp), (sx + x, tp + height), dxfattribs={"layer": "S-COLS"})
    elif isinstance(shape, RectHSS | RoundHSS):
        w = shape.H if isinstance(shape, RectHSS) else shape.D
        for x in (-w / 2, w / 2):
            msp.add_line((sx + x, tp), (sx + x, tp + height), dxfattribs={"layer": "S-COLS"})
    for x in xs:
        msp.add_line((sx + x, tp + 2.0 * dia), (sx + x, -hef), dxfattribs={"layer": "S-ABLT"})
    t.cota(msp, doc, (sx - N / 2, 0.0), (sx - N / 2, tp), -8.0, esc, 90)
    t.cota(msp, doc, (sx + xs[-1], -hef), (sx + xs[-1], 0.0), 8.0, esc, 90)
    t.texto(
        msp,
        "CORTE",
        (sx, tp + height + 6.0 * esc),
        h=3.5,
        esc=esc,
        capa="S-ANNO-TITL",
        alin=t.TA.MIDDLE_CENTER,
    )
    grade = ROD_GRADES.get(p.rod_grade, (p.rod_grade, 0.0))[0]
    return [
        f"PL {tp:.0f}x{B:.0f}x{N:.0f} {p.plate_grade}",
        f"{p.rods_total} ANCLAS {bar_name(dia, units)} {grade}, EMB. {hef:.0f}",
        _TEXT["column_heading"].format(ptype.column or PENDING),
        _TEXT["anchor_projection_line"].format(PENDING),
        _TEXT["column_plate_weld"].format(PENDING),
    ]


def _tab_detail(
    msp: Any, doc: Any, ttype: TabType, units: UnitSystem, esc: float, ox: float
) -> list[str]:
    mm = length_scale(units, UnitSystem.SI_MM_N)
    tab = ttype.design
    L = tab.length * mm
    a, leh, lev, s = (
        tab.weld_to_bolts * mm,
        tab.edge_horizontal * mm,
        tab.edge_vertical * mm,
        tab.spacing * mm,
    )
    width = a + leh
    dia = tab.bolt_diameter * mm
    # Support face (column flange or girder web) and the plate.
    msp.add_line(
        (ox, -L / 2 - 40.0 * esc / 5), (ox, L / 2 + 40.0 * esc / 5), dxfattribs={"layer": "S-COLS"}
    )
    _rect(msp, ox, -L / 2, ox + width, L / 2, "S-METL")
    ys = [L / 2 - lev - k * s for k in range(tab.bolts)]
    for y in ys:
        msp.add_circle((ox + a, y), dia / 2, dxfattribs={"layer": "S-METL-BOLT"})
        for dx, dy in ((dia * 0.7, 0.0), (0.0, dia * 0.7)):
            msp.add_line(
                (ox + a - dx, y - dy), (ox + a + dx, y + dy), dxfattribs={"layer": "S-METL-BOLT"}
            )
    chain = [(ox + width, L / 2), *[(ox + width, y) for y in ys], (ox + width, -L / 2)]
    for p1, p2 in itertools.pairwise(chain):
        t.cota(msp, doc, p1, p2, 8.0, esc, 90)
    t.cota(msp, doc, (ox + width, -L / 2), (ox + width, L / 2), 16.0, esc, 90)
    t.cota(msp, doc, (ox, -L / 2), (ox + a, -L / 2), -8.0, esc)
    t.cota(msp, doc, (ox + a, -L / 2), (ox + width, -L / 2), -8.0, esc)
    fexx = tab.fexx * stress_scale(units, UnitSystem.US_IN_KIP)
    t.soldadura_filete(
        msp,
        (ox, L / 2 - lev / 2),
        (ox - 10.0 * esc, L / 2 + 8.0 * esc),
        esc,
        tam=f"{tab.weld_leg * mm:.0f}",
        lado="ambos",
        cola=f"E{round(fexx)}XX",
    )
    t.texto(
        msp,
        _TEXT["elevation_upper"],
        (ox + width / 2, L / 2 + 20.0 * esc),
        h=3.5,
        esc=esc,
        capa="S-ANNO-TITL",
        alin=t.TA.MIDDLE_CENTER,
    )
    grade = bolt_grade_text(tab.bolt_grade)
    bolt = bar_name(dia, units)
    if units.name.startswith("US_"):
        bolt = f'Ø{Fraction(dia / 25.4).limit_denominator(16)}"'
    return [
        f"PL {tab.tp * mm:.0f}x{width:.0f}x{L:.0f} {tab.plate_grade}",
        f"{tab.bolts} PERNOS {bolt} {grade}, AGUJEROS STD",
        _TEXT["beam_short_heading"].format(ttype.beam or PENDING),
        f"TIPO DE JUNTA (APRETADA O PRETENSADA): {PENDING}",
    ]


def connection_sheet(project: Any, sheet: str, size: str) -> tuple[Any, list[str]]:
    """One base plate or shear tab detail sheet."""
    found = {c.sheet: c for c in connection_sheets(project)}
    if sheet not in found:
        raise KeyError(sheet)
    content = found[sheet]
    units = project.meta.units
    x0, y0, x1, y1 = free_area(size)
    cell_w, cell_h = (x1 - x0) / 2.0, (y1 - y0) / 2.0
    doc = t.nuevo_plano()
    msp = doc.modelspace()
    items: list[tuple[str, Any]] = [("plate", p) for p in content.plates]
    items += [("tab", tab) for tab in content.tabs]
    placed = []
    origin = 0.0
    for kind, item in items:
        for esc in SCALES:
            start = len(msp)
            draw = _plate_detail if kind == "plate" else _tab_detail
            notes = draw(msp, doc, item, units, esc, origin)
            entities = list(msp)[start:]
            box = bbox.extents(entities)
            if (
                box.size.x / esc + 8.0 <= cell_w - 8.0
                and box.size.y / esc + 8.0 <= cell_h - CELL_TITLE
            ):
                placed.append((entities, esc, item, notes))
                origin = box.extmax.x + 1.0e5
                break
            for entity in entities:
                msp.delete_entity(entity)
        else:
            raise DrawingError(f"{sheet}: detail {item.mark} does not fit on {size}.")
    scales = sorted({esc for _, esc, _, _ in placed})
    scale = f"1:{scales[0]:g}" if len(scales) == 1 else "VARIAS"
    psp, _area = t.lamina(doc, sheet, size, title_block(project, sheet, content.title, scale))
    for k, (entities, esc, item, notes) in enumerate(placed):
        col, row = k % 2, k // 2
        left = x0 + col * cell_w
        top = y1 - row * cell_h
        centre = (left + cell_w / 2.0, top - (cell_h - CELL_TITLE) / 2.0)
        _w, h = t.vista(psp, centre, entities, esc)
        title_at = (left + 10.0, centre[1] - h / 2.0 - 10.0)
        name = "PLACA BASE" if isinstance(item, PlateType) else _TEXT["shear_connection"]
        t.titulo_vista(psp, title_at, str(k + 1), f"{name} {item.mark}", esc)
        places = (
            [f"N{n}" for n in item.nodes]
            if isinstance(item, PlateType)
            else [f"B{e} ({end})" for e, end in item.ends]
        )
        where = ", ".join(places[:6]) + (", ..." if len(places) > 6 else "")
        lines = [f"EN: {where}", *notes]
        for j, line in enumerate(lines):
            t.texto(
                psp,
                line,
                (title_at[0] + 3.0, title_at[1] - 9.0 - 4.0 * j),
                capa="S-ANNO-NOTE",
                mayus=False,
            )
    undefined = []
    for item in content.plates:
        undefined.append(_TEXT["weld_grout_holes_anchors"].format(item.mark))
    for item in content.tabs:
        undefined.append(_TEXT["bolt_joint_type"].format(item.mark))
    return doc, undefined


def connection_sheet_list(project: Any) -> list[tuple[str, str]]:
    return [(c.sheet, c.title) for c in connection_sheets(project)]


__all__ = [
    "ConnectionSheet",
    "PlateType",
    "TabType",
    "bolt_grade_text",
    "connection_sheet",
    "connection_sheet_list",
    "connection_sheets",
    "plate_types",
    "rod_positions",
    "tab_types",
]
