"""Reads back what the reports print, without the code that writes them.

The report and the calculation memory come as HTML, Word, Markdown, LaTeX and
OpenDocument, and the results workbook as ``.xlsx`` and ``.ods``. Each reader here
returns the tables of a file as rows of cell texts, so a verification case compares
the number a person reads with its reference.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterator, Sequence
from html.parser import HTMLParser
from xml.etree import ElementTree

Rows = list[list[str]]

_NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?")


class _HtmlTables(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[Rows] = []
        self.headings: list[str] = []
        self._heading: list[str] = []
        self._cell: list[str] | None = None
        self._in_heading = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self.tables.append([])
            self.headings.append("".join(self._heading))
        elif tag == "tr":
            self.tables[-1].append([])
        elif tag in ("td", "th"):
            self._cell = []
        elif re.fullmatch(r"h[1-4]", tag):
            self._heading, self._in_heading = [], True

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._cell is not None:
            self.tables[-1][-1].append("".join(self._cell))
            self._cell = None
        elif re.fullmatch(r"h[1-4]", tag):
            self._in_heading = False

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)
        elif self._in_heading:
            self._heading.append(data)


def html_tables(page: str) -> list[Rows]:
    parser = _HtmlTables()
    parser.feed(page)
    return parser.tables


def html_table(page: str, heading: str, *, nth: int = 0) -> Rows:
    """The ``nth`` table whose last heading before it contains ``heading``."""
    parser = _HtmlTables()
    parser.feed(page)
    found = [
        rows for title, rows in zip(parser.headings, parser.tables, strict=True) if heading in title
    ]
    return found[nth]


def markdown_tables(text: str) -> list[Rows]:
    tables: list[Rows] = []
    inside = False
    for line in text.splitlines():
        if not line.startswith("|"):
            inside = False
            continue
        if not inside:
            tables.append([])
            inside = True
        if set(line) <= set("|-"):
            continue
        tables[-1].append([cell.strip() for cell in line.strip()[1:-1].split(" | ")])
    return tables


def latex_tables(text: str) -> list[Rows]:
    tables = []
    for body in re.findall(r"\\begin\{longtable\}\{l+\}(.*?)\\end\{longtable\}", text, re.DOTALL):
        lines = [line.strip() for line in body.splitlines() if line.strip()]
        rows = []
        for line in lines:
            cells = re.split(
                r"(?<!\\)&", line.removesuffix(r"\toprule").strip().removesuffix(r"\\")
            )
            rows.append([re.sub(r"\\([&%$#_{}])", r"\1", cell).strip() for cell in cells])
        tables.append(rows)
    return tables


def _name(element: ElementTree.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _attribute(element: ElementTree.Element, name: str) -> str | None:
    return next((v for k, v in element.attrib.items() if k.rsplit("}", 1)[-1] == name), None)


def _find(element: ElementTree.Element, *names: str) -> Iterator[ElementTree.Element]:
    return (item for item in element.iter() if _name(item) in names)


def _part(package: bytes, name: str) -> ElementTree.Element:
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        return ElementTree.fromstring(archive.read(name))


def _cells(table: ElementTree.Element, row: str, cell: str) -> Rows:
    return [["".join(c.itertext()) for c in _find(r, cell)] for r in _find(table, row)]


def odt_tables(package: bytes) -> list[Rows]:
    content = _part(package, "content.xml")
    return [_cells(t, "table-row", "table-cell") for t in _find(content, "table")]


def docx_tables(package: bytes) -> list[Rows]:
    return [_cells(t, "tr", "tc") for t in _find(_part(package, "word/document.xml"), "tbl")]


def _column(reference: str) -> int:
    index = 0
    for letter in re.match(r"[A-Z]+", reference)[0]:  # type: ignore[index]
        index = index * 26 + ord(letter) - 64
    return index - 1


def xlsx_sheets(package: bytes) -> dict[str, Rows]:
    """Every sheet by name; a blank cell is an empty text."""
    names = [str(s.get("name")) for s in _find(_part(package, "xl/workbook.xml"), "sheet")]
    sheets = {}
    for number, name in enumerate(names, start=1):
        rows: Rows = []
        for row in _find(_part(package, f"xl/worksheets/sheet{number}.xml"), "row"):
            cells: list[str] = []
            for cell in _find(row, "c"):
                column = _column(str(cell.get("r")))
                cells += [""] * (column - len(cells)) + ["".join(cell.itertext())]
            rows.append(cells)
        sheets[name] = rows
    return sheets


def ods_sheets(package: bytes) -> dict[str, Rows]:
    """Every sheet by name; a number is the stored value, not its text."""
    sheets = {}
    for table in _find(_part(package, "content.xml"), "table"):
        sheets[_attribute(table, "name") or ""] = [
            [_attribute(c, "value") or "".join(c.itertext()) for c in _find(row, "table-cell")]
            for row in _find(table, "table-row")
        ]
    return sheets


def records(rows: Rows, first_column: str) -> list[dict[str, str]]:
    """The rows under the header that starts with ``first_column``, by column name."""
    start = next(k for k, row in enumerate(rows) if row and row[0] == first_column)
    header = rows[start]
    return [
        dict(zip(header, [*row, *[""] * (len(header) - len(row))], strict=True))
        for row in rows[start + 1 :]
    ]


def record(rows: Rows, first_column: str, **match: str) -> dict[str, str]:
    """The first row whose leading columns hold the values of ``match``."""
    wanted = {key.replace("_", " "): value for key, value in match.items()}
    return next(
        r
        for r in records(rows, first_column)
        if all(r.get(key, "") == value for key, value in wanted.items())
    )


def numbers(cell: str) -> list[float]:
    """Every number in a cell, also those inside a sentence or a formula."""
    return [float(text) for text in _NUMBER.findall(cell)]


def same_numbers(ours: Sequence[Rows], theirs: Sequence[Rows]) -> tuple[int, int]:
    """``(cells with equal numbers, cells with numbers)`` of two sets of tables.

    The tables must have the same shape: a missing table, row or cell counts
    every number it should have had as different.
    """
    equal = total = 0
    for t in range(max(len(ours), len(theirs))):
        a, b = (side[t] if t < len(side) else [] for side in (ours, theirs))
        for r in range(max(len(a), len(b))):
            x, y = (side[r] if r < len(side) else [] for side in (a, b))
            for c in range(max(len(x), len(y))):
                left, right = (numbers(side[c]) if c < len(side) else [] for side in (x, y))
                if left or right:
                    total += 1
                    equal += left == right
    return equal, total
