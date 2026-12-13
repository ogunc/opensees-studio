"""Write result tables to a spreadsheet: Office Open XML (``.xlsx``) or OpenDocument (``.ods``).

One sheet per table. A sheet opens with the table's title and its notes, then
the header row (units in brackets, frozen and with a filter in Excel) and the
rows. A number is written as a number with every digit (the shortest text that
reads back to the same double), so a formula or a chart in the spreadsheet
works on the analysis values, not on rounded copies.

Both formats are written here with the standard library (``zipfile`` and the
XML of the two specifications): no spreadsheet library is a dependency. The
legacy binary ``.xls`` of Excel 97-2003 is not written; every Excel since 2007
and LibreOffice open ``.xlsx``.

No Qt.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

from opensees_studio.services.result_tables import Cell, ResultTable, full_text

FORMATS = ("xlsx", "ods")
MAX_SHEET_NAME = 31
"""Excel's limit, kept for both formats so a file converts without renaming."""

_FORBIDDEN = re.compile(r"[\[\]:*?/\\]")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


@dataclass(frozen=True)
class Sheet:
    name: str
    table: ResultTable


def sheet_names(names: Sequence[str]) -> list[str]:
    """``names`` made valid and unique as sheet names (31 characters, no ``[]:*?/\\``)."""
    out: list[str] = []
    taken: set[str] = set()
    for raw in names:
        base = _FORBIDDEN.sub("-", raw).strip("' ") or "Sheet"
        base = base[:MAX_SHEET_NAME]
        name, k = base, 2
        while name.lower() in taken:
            suffix = f" ({k})"
            name = base[: MAX_SHEET_NAME - len(suffix)] + suffix
            k += 1
        taken.add(name.lower())
        out.append(name)
    return out


def _text(value: object) -> str:
    return escape(_CONTROL.sub("", str(value)), {'"': "&quot;"})


def _is_number(value: Cell) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _finite(value: float) -> bool:
    return value == value and value not in (float("inf"), float("-inf"))


def _layout(table: ResultTable) -> tuple[list[list[Cell]], int]:
    """The rows of the sheet (title, notes, a blank, header, data) and the header's row index."""
    head: list[list[Cell]] = [[table.title]]
    head += [[note] for note in table.notes]
    head.append([])
    header_row = len(head)
    return [*head, list(table.columns), *table.rows], header_row


def _width(table: ResultTable, column: int) -> float:
    longest = len(str(table.columns[column]))
    for row in table.rows[:200]:
        if column < len(row):
            value = row[column]
            longest = max(longest, 12 if _is_number(value) else len(str(value)))
    return float(min(max(longest + 2, 8), 60))


def write_workbook(sheets: Sequence[Sheet], path: Path | str) -> Path:
    """Write ``sheets`` to ``path``; the format is the file's extension (``.xlsx`` or ``.ods``)."""
    target = Path(path)
    kind = target.suffix.lower().lstrip(".")
    if kind not in FORMATS:
        raise ValueError(f"Unknown spreadsheet format {target.suffix!r}: use .xlsx or .ods.")
    names = sheet_names([s.name for s in sheets])
    named = [Sheet(n, s.table) for n, s in zip(names, sheets, strict=True)]
    data = xlsx_bytes(named) if kind == "xlsx" else ods_bytes(named)
    target.write_bytes(data)
    return target


# ─────────────────────────── xlsx ───────────────────────────
def _column_letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _xlsx_sheet(table: ResultTable) -> str:
    rows, header = _layout(table)
    out = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheetViews><sheetView workbookViewId="0">'
        f'<pane ySplit="{header + 1}" topLeftCell="A{header + 2}" activePane="bottomLeft" '
        'state="frozen"/></sheetView></sheetViews>'
    ]
    if table.columns:
        out.append("<cols>")
        for c in range(len(table.columns)):
            out.append(
                f'<col min="{c + 1}" max="{c + 1}" width="{_width(table, c)}" customWidth="1"/>'
            )
        out.append("</cols>")
    out.append("<sheetData>")
    for r, row in enumerate(rows):
        style = ' s="1"' if r == 0 or r == header else (' s="2"' if 0 < r < header else "")
        cells = []
        for c, value in enumerate(row):
            ref = f"{_column_letter(c)}{r + 1}"
            if value == "" or value is None:
                continue
            if _is_number(value) and _finite(float(value)):
                cells.append(f'<c r="{ref}"{style}><v>{full_text(value)}</v></c>')
            else:
                cells.append(
                    f'<c r="{ref}"{style} t="inlineStr"><is><t xml:space="preserve">'
                    f"{_text(value)}</t></is></c>"
                )
        out.append(f'<row r="{r + 1}">{"".join(cells)}</row>')
    out.append("</sheetData>")
    if table.columns and table.rows:
        last = f"{_column_letter(len(table.columns) - 1)}{header + 1 + len(table.rows)}"
        out.append(f'<autoFilter ref="A{header + 1}:{last}"/>')
    out.append("</worksheet>")
    return "".join(out)


def xlsx_bytes(sheets: Sequence[Sheet]) -> bytes:
    n = len(sheets)
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/'
        'vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/'
        'vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        + "".join(
            f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            for i in range(n)
        )
        + "</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        'relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'
    )
    defined = []
    for i, sheet in enumerate(sheets):
        _rows, header = _layout(sheet.table)
        if sheet.table.columns and sheet.table.rows:
            last = _column_letter(len(sheet.table.columns) - 1)
            end = header + 1 + len(sheet.table.rows)
            quoted = sheet.name.replace("'", "''")
            defined.append(
                f'<definedName name="_xlnm._FilterDatabase" localSheetId="{i}" hidden="1">'
                f"'{_text(quoted)}'!$A${header + 1}:${last}${end}</definedName>"
            )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
        + "".join(
            f'<sheet name="{_text(s.name)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>'
            for i, s in enumerate(sheets)
        )
        + "</sheets>"
        + (f"<definedNames>{''.join(defined)}</definedNames>" if defined else "")
        + "</workbook>"
    )
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(
            f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/'
            f'officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i + 1}.xml"/>'
            for i in range(n)
        )
        + f'<Relationship Id="rId{n + 1}" Type="http://schemas.openxmlformats.org/'
        'officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>'
    )
    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/></font>'
        '<font><i/><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>'
        "</cellStyleXfs>"
        '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        "</cellXfs>"
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        "</styleSheet>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml", content_types)
        package.writestr("_rels/.rels", root_rels)
        package.writestr("xl/workbook.xml", workbook)
        package.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        package.writestr("xl/styles.xml", styles)
        for i, sheet in enumerate(sheets):
            package.writestr(f"xl/worksheets/sheet{i + 1}.xml", _xlsx_sheet(sheet.table))
    return buffer.getvalue()


# ─────────────────────────── ods ───────────────────────────
_ODS_NS = (
    'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
    'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
    'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
    'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
    'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
    'xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" '
    'office:version="1.3"'
)


def _ods_cell(value: Cell, style: str) -> str:
    attr = f' table:style-name="{style}"' if style else ""
    if value == "" or value is None:
        return "<table:table-cell/>"
    if _is_number(value) and _finite(float(value)):
        text = full_text(value)
        return (
            f'<table:table-cell{attr} office:value-type="float" office:value="{text}">'
            f"<text:p>{text}</text:p></table:table-cell>"
        )
    return (
        f'<table:table-cell{attr} office:value-type="string">'
        f"<text:p>{_text(value)}</text:p></table:table-cell>"
    )


def _ods_table(index: int, sheet: Sheet) -> str:
    table = sheet.table
    rows, header = _layout(table)
    out = [f'<table:table table:name="{_text(sheet.name)}">']
    for c in range(len(table.columns)):
        out.append(f'<table:table-column table:style-name="co{index}_{c}"/>')
    if not table.columns:
        out.append("<table:table-column/>")
    for r, row in enumerate(rows):
        style = "bold" if r == 0 or r == header else ("note" if 0 < r < header else "")
        cells = "".join(_ods_cell(v, style) for v in row) or "<table:table-cell/>"
        if r == header:
            out.append(
                f"<table:table-header-rows><table:table-row>{cells}</table:table-row>"
                "</table:table-header-rows>"
            )
        else:
            out.append(f"<table:table-row>{cells}</table:table-row>")
    out.append("</table:table>")
    return "".join(out)


def ods_bytes(sheets: Sequence[Sheet]) -> bytes:
    column_styles = "".join(
        f'<style:style style:name="co{i}_{c}" style:family="table-column">'
        f'<style:table-column-properties style:column-width="{_width(s.table, c) * 0.19:.2f}cm"/>'
        "</style:style>"
        for i, s in enumerate(sheets)
        for c in range(len(s.table.columns))
    )
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<office:document-content {_ODS_NS}>"
        "<office:automatic-styles>"
        f"{column_styles}"
        '<style:style style:name="bold" style:family="table-cell">'
        '<style:text-properties fo:font-weight="bold"/></style:style>'
        '<style:style style:name="note" style:family="table-cell">'
        '<style:text-properties fo:font-style="italic"/></style:style>'
        "</office:automatic-styles>"
        "<office:body><office:spreadsheet>"
        + "".join(_ods_table(i, s) for i, s in enumerate(sheets))
        + "</office:spreadsheet></office:body></office:document-content>"
    )
    styles = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<office:document-styles {_ODS_NS}><office:styles/></office:document-styles>"
    )
    manifest = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" '
        'manifest:version="1.3">'
        '<manifest:file-entry manifest:full-path="/" manifest:version="1.3" '
        'manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>'
        '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
        '<manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>'
        "</manifest:manifest>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr(
            "mimetype",
            "application/vnd.oasis.opendocument.spreadsheet",
            compress_type=zipfile.ZIP_STORED,
        )
        package.writestr("META-INF/manifest.xml", manifest)
        package.writestr("content.xml", content)
        package.writestr("styles.xml", styles)
    return buffer.getvalue()
