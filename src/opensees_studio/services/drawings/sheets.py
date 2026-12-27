"""File → Export → Drawings: the sheets as DXF (R2013) and PDF files.

Each sheet is its own pair of files, named by its sheet number (``S-001.dxf``,
``S-001.pdf``), as the ``planos-estructurales-cad`` skill names them. The
content comes from :mod:`core.drawings`; the drawing primitives, layers and the
title block are the skill's template (:mod:`services.drawings.template`).

* **S-001 General notes and symbols**: the notes in columns, the symbols
  (grid line, member, brace, hidden line, grid bubble, view title, fillet
  weld) in the last column.
* **S-1xx plans, S-2xx elevations, S-601 member schedule**: those the model
  gives (:func:`available_sheets`), drawn by :mod:`services.drawings.framing`.
* **S-100 foundation plan, S-5xx footing details, S-602 footing schedule**:
  when footings were designed (:mod:`services.drawings.foundations`).
* **S-5xx base plate and shear tab details** after the footing details, when
  they were designed (:mod:`services.drawings.connections`).
* **S-3xx concrete beams, S-4xx column schedule**: when Design → Concrete
  Reinforcement Design saved bars (:mod:`services.drawings.concrete_beams`,
  :mod:`services.drawings.concrete_columns`).
* **S-603… bar bending schedule**, the steel to order on the last sheet, for the
  bars of those beams, columns and footings (:mod:`services.drawings.bending`).

No Qt. PyMuPDF only for the PDF.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ezdxf.fonts import fonts

from opensees_studio.core.drawings.foundations import (
    FOOTING_SCHEDULE,
    FOUNDATION_PLAN,
    foundation_sheets,
)
from opensees_studio.core.drawings.framing import framing_sheets
from opensees_studio.core.drawings.general_notes import GeneralNotes, general_notes, title_block
from opensees_studio.core.drawings.texts import TEXT as _TEXT
from opensees_studio.core.drawings.texts import current_drawing_language, drawing_language
from opensees_studio.services.bar_schedule import bar_schedule, has_bar_schedule
from opensees_studio.services.drawings import template as t
from opensees_studio.services.drawings.bending import (
    bending_sheet,
    bending_sheet_ids,
    bending_titles,
)
from opensees_studio.services.drawings.concrete_beams import PER_SHEET as BEAMS_PER_SHEET
from opensees_studio.services.drawings.concrete_beams import beam_sheet, beam_sheet_ids
from opensees_studio.services.drawings.concrete_columns import PER_SHEET as COLUMNS_PER_SHEET
from opensees_studio.services.drawings.concrete_columns import column_sheet, column_sheet_ids
from opensees_studio.services.drawings.connections import (
    connection_sheet,
    connection_sheet_list,
)
from opensees_studio.services.drawings.foundations import (
    detail_sheet,
    footing_schedule_sheet,
    foundation_plan_sheet,
)
from opensees_studio.services.drawings.framing import DrawingError, framing_sheet, schedule_sheet
from opensees_studio.services.drawings.rc_members import concrete_drawing, has_concrete_details

#: Sheet sizes offered (ISO 5457, landscape)
SIZES = ("A1", "A2", "A3")
#: The size that picks, sheet by sheet, the smallest of :data:`SIZES` the sheet fits on.
AUTO = "auto"

COLUMN_MIN = 150.0
GUTTER = 10.0
LINE = 4.5
"""Pitch of 2.5 mm text."""
TITLE_LINE = 6.0
SECTION_GAP = 3.0


@dataclass
class Sheet:
    id: str
    size: str
    doc: Any
    undefined: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    """What the user should know about the sheet (labels left out for room)."""


@dataclass
class ExportedDrawings:
    files: list[Path] = field(default_factory=list)
    undefined: list[str] = field(default_factory=list)
    """"To be defined" items of every sheet, once each."""
    pdf_skipped: bool = False
    """PyMuPDF is not installed: only the DXF files were written."""
    notes: list[str] = field(default_factory=list)


def _wrap(text: str, width: float, height: float) -> list[str]:
    font = fonts.make_font(t.FONT, height)
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        if current and font.text_width(trial) > width:
            lines.append(current)
            current = word
        else:
            current = trial
    if current:
        lines.append(current)
    return lines or [""]


def _columns(area: tuple[float, float, float, float]) -> list[tuple[float, float]]:
    x0, _, x1, _ = area
    usable = x1 - x0 - 2 * GUTTER
    count = max(int((usable + GUTTER) // (COLUMN_MIN + GUTTER)), 2)
    width = (usable - (count - 1) * GUTTER) / count
    return [(x0 + GUTTER + k * (width + GUTTER), width) for k in range(count)]


def _symbols(psp: Any, x: float, width: float, top: float) -> None:
    t.texto(psp, _TEXT["symbols"], (x, top), h=3.5, capa="S-ANNO-TITL")
    y = top - 12.0
    rows = [
        ("S-GRID", _TEXT["axis_upper"]),
        ("S-BEAM", _TEXT["main_member"]),
        ("S-BRAC", _TEXT["brace"]),
        ("S-DETL-HIDD", _TEXT["hidden_line"]),
    ]
    sample = min(40.0, width / 3.0)
    for layer, label in rows:
        psp.add_line((x, y), (x + sample, y), dxfattribs={"layer": layer})
        t.texto(psp, label, (x + sample + 5.0, y), alin=t.TA.MIDDLE_LEFT)
        y -= 10.0
    # Grid line with its bubble.
    t.eje(psp, (x, y), (x + sample - 10.0, y), "1", 1)
    t.texto(psp, _TEXT["axis_tag"], (x + sample + 5.0, y), alin=t.TA.MIDDLE_LEFT)
    y -= 16.0
    t.titulo_vista(psp, (x + 6.0, y), "1", _TEXT["title_upper"], 50)
    t.texto(psp, _TEXT["view_title_scale"], (x + sample + 5.0, y), alin=t.TA.MIDDLE_LEFT)
    y -= 24.0
    t.soldadura_filete(psp, (x + 2.0, y - 6.0), (x + 10.0, y), 1, tam="6")
    t.texto(
        psp,
        _TEXT["fillet_weld"],
        (x, y - 12.0),
        alin=t.TA.MIDDLE_LEFT,
    )
    y -= 20.0
    t.texto(psp, _TEXT["pending_legend"], (x, y), alin=t.TA.MIDDLE_LEFT)


def _notes(
    psp: Any, notes: GeneralNotes, columns: list[tuple[float, float]], top: float, bottom: float
) -> None:
    k = 0
    x, width = columns[k]
    y = top

    def need(height: float) -> None:
        nonlocal k, x, width, y
        if y - height >= bottom:
            return
        k += 1
        if k >= len(columns):
            raise DrawingError("The general notes do not fit on this sheet: choose a larger size.")
        x, width = columns[k]
        y = top

    for section in notes.sections:
        need(TITLE_LINE + LINE)
        t.texto(psp, section.title, (x, y), h=3.5, capa="S-ANNO-TITL")
        y -= TITLE_LINE
        for line in section.lines:
            for k_line, part in enumerate(_wrap(line, width - 4.0, 2.5)):
                need(LINE)
                indent = 0.0 if k_line == 0 else 4.0
                t.texto(psp, part, (x + indent, y), capa="S-ANNO-NOTE", mayus=False)
                y -= LINE
        y -= SECTION_GAP


def general_notes_sheet(project: Any, size: str = "A1") -> Sheet:
    """Sheet S-001 of ``project`` on ``size``."""
    if size not in SIZES:
        raise DrawingError(f"Sheet size {size!r} is not one of {', '.join(SIZES)}.")
    notes = general_notes(project)
    doc = t.nuevo_plano()
    data = title_block(project, "S-001", _TEXT["general_notes_title"], _TEXT["bending_no_scale"])
    psp, area = t.lamina(doc, "S-001", size, data)
    x0, y0, _x1, y1 = area
    columns = _columns(area)
    top = y1 - 18.0
    t.texto(psp, _TEXT["general_notes_upper"], (x0 + GUTTER, y1 - 10.0), h=5, capa="S-ANNO-TITL")
    _notes(psp, notes, columns[:-1], top, y0 + 8.0)
    sx, sw = columns[-1]
    _symbols(psp, sx, sw, top)
    return Sheet("S-001", size, doc, list(notes.undefined))


def _marks(marks: list[str]) -> str:
    return marks[0] if len(marks) == 1 else _TEXT["mark_range"].format(marks[0], marks[-1])


def concrete_sheets(project: Any) -> list[tuple[str, str]]:
    """(sheet, title) of the concrete beam and column sheets, when bars were designed."""
    drawing = concrete_drawing(project) if has_concrete_details(project) else None
    if drawing is None:
        return []
    out = []
    for k, sheet in enumerate(beam_sheet_ids(drawing)):
        marks = drawing.beams[k * BEAMS_PER_SHEET : (k + 1) * BEAMS_PER_SHEET]
        out.append((sheet, _TEXT["concrete_beams_title"].format(_marks([m.mark for m in marks]))))
    for k, sheet in enumerate(column_sheet_ids(drawing)):
        marks_c = drawing.columns[k * COLUMNS_PER_SHEET : (k + 1) * COLUMNS_PER_SHEET]
        out.append(
            (sheet, _TEXT["column_schedule_marks"].format(_marks([m.mark for m in marks_c])))
        )
    return out


def bending_sheets(project: Any) -> list[tuple[str, str]]:
    """(sheet, title) of the bar bending schedule, when there are designed bars."""
    return bending_titles(bar_schedule(project)) if has_bar_schedule(project) else []


def available_sheets(project: Any, language: str | None = None) -> list[tuple[str, str]]:
    """(sheet, title) of every sheet ``project`` gives, S-001 first.

    The titles are in ``language``, or in the current one (:func:`drawing_language`).
    """
    with drawing_language(language or current_drawing_language()):
        return _available(project)


def _available(project: Any) -> list[tuple[str, str]]:
    listed = [
        *foundation_sheets(project),
        *framing_sheets(project),
        *connection_sheet_list(project),
        *concrete_sheets(project),
        *bending_sheets(project),
    ]
    return [("S-001", _TEXT["general_notes_title"]), *sorted(listed, key=lambda item: item[0])]


def build_sheet(project: Any, sheet: str, size: str = "A1") -> Sheet:
    """One sheet of :func:`available_sheets` on ``size`` (or :data:`AUTO`)."""
    if size == AUTO:
        return _smallest_fit(project, sheet)
    if size not in SIZES:
        raise DrawingError(f"Sheet size {size!r} is not one of {', '.join(SIZES)}.")
    if sheet == "S-001":
        return general_notes_sheet(project, size)
    found = {s for s, _ in foundation_sheets(project)}
    if sheet == FOUNDATION_PLAN and sheet in found:
        doc, notes = foundation_plan_sheet(project, size)
        return Sheet(sheet, size, doc, notes=notes)
    if sheet == FOOTING_SCHEDULE and sheet in found:
        doc, _ = footing_schedule_sheet(project, size)
        return Sheet(sheet, size, doc)
    if sheet.startswith("S-5") and sheet in found:
        doc, undefined = detail_sheet(project, sheet, size)
        return Sheet(sheet, size, doc, undefined)
    if sheet in {s for s, _ in connection_sheet_list(project)}:
        doc, undefined = connection_sheet(project, sheet, size)
        return Sheet(sheet, size, doc, undefined)
    if sheet.startswith(("S-3", "S-4")) and sheet in {s for s, _ in concrete_sheets(project)}:
        drawing = concrete_drawing(project)
        assert drawing is not None
        if sheet.startswith("S-3"):
            return Sheet(sheet, size, beam_sheet(project, drawing, sheet, size))
        return Sheet(sheet, size, column_sheet(project, drawing, sheet, size))
    if sheet == "S-601" and any(s == "S-601" for s, _ in framing_sheets(project)):
        doc, undefined = schedule_sheet(project, size)
        return Sheet(sheet, size, doc, undefined)
    if sheet.startswith("S-6") and has_bar_schedule(project):
        schedule = bar_schedule(project)
        if sheet in bending_sheet_ids(schedule):
            return Sheet(sheet, size, bending_sheet(project, schedule, sheet, size))
    try:
        doc, notes = framing_sheet(project, sheet, size)
    except (KeyError, ValueError) as exc:
        if isinstance(exc, DrawingError):
            raise
        raise DrawingError(f"No sheet {sheet}.") from exc
    return Sheet(sheet, size, doc, notes=notes)


def _smallest_fit(project: Any, sheet: str) -> Sheet:
    """``sheet`` on A3, else A2, else A1: the first it fits on."""
    for size in reversed(SIZES):
        try:
            return build_sheet(project, sheet, size)
        except DrawingError:
            if size == SIZES[0]:
                raise
    raise AssertionError("unreachable")


def build_sheets(project: Any, sheets: Sequence[str] = ("S-001",), size: str = "A1") -> list[Sheet]:
    return [build_sheet(project, sheet, size) for sheet in sheets]


def pdf_available() -> bool:
    try:
        import pymupdf  # noqa: F401
    except ImportError:
        return False
    return True


def export_drawings(
    project: Any,
    folder: Path,
    *,
    sheets: Sequence[str] = ("S-001",),
    size: str = "A1",
    pdf: bool = True,
    language: str | None = None,
) -> ExportedDrawings:
    """Write each sheet as ``<sheet>.dxf`` (and ``<sheet>.pdf``) in ``folder``.

    ``size`` is one of :data:`SIZES`, or :data:`AUTO` for the smallest each
    sheet fits on (A3, then A2, then A1). ``language`` is that of the texts
    (``en`` or ``es``); without it, the current one (:func:`drawing_language`).

    Raises:
        DrawingError: a sheet does not fit, or its DXF has audit errors.
    """
    with drawing_language(language or current_drawing_language()):
        return _export(project, folder, sheets, size, pdf)


def _export(
    project: Any, folder: Path, sheets: Sequence[str], size: str, pdf: bool
) -> ExportedDrawings:
    folder.mkdir(parents=True, exist_ok=True)
    result = ExportedDrawings()
    with_pdf = pdf and pdf_available()
    result.pdf_skipped = pdf and not with_pdf
    for sheet in build_sheets(project, sheets, size):
        auditor = sheet.doc.audit()
        if auditor.has_errors:
            raise DrawingError(f"{sheet.id}: the DXF has {len(auditor.errors)} audit error(s).")
        dxf = folder / f"{sheet.id}.dxf"
        sheet.doc.saveas(dxf)
        result.files.append(dxf)
        if with_pdf:
            pdf_path = folder / f"{sheet.id}.pdf"
            t.a_pdf(sheet.doc, sheet.id, sheet.size, pdf_path)
            result.files.append(pdf_path)
        for item in sheet.undefined:
            if item not in result.undefined:
                result.undefined.append(item)
        result.notes += sheet.notes
    return result


__all__ = [
    "AUTO",
    "SIZES",
    "DrawingError",
    "ExportedDrawings",
    "Sheet",
    "available_sheets",
    "bending_sheets",
    "build_sheet",
    "build_sheets",
    "concrete_sheets",
    "export_drawings",
    "general_notes_sheet",
    "pdf_available",
]
