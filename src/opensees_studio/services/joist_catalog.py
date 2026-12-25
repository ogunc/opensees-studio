"""The user's SJI joist catalog: read from their own load table PDF, or a CSV.

The program ships no load table (they are SJI's). Design → Steel Joists
imports the K and LH tables of the user's copy of *SJI 100-2020 Load Tables*
(or a manufacturer's catalog laid out the same way) into the project:

* A K or LH page is a grid: the designations across the top (``16K5``,
  ``28LH09``), their depth (the line of ``Depth (in.)``) and approximate weight
  (the next numeric line), then two lines per span, in feet, the first with the
  span and the **total** load and the second the **red** load (span/360). The
  page's first word says ``LRFD`` or ``ASD``. Values sit under their
  designation (centre within a few points); empty cells are blank. The printed
  page number at the bottom is dropped.
* The words come with their boxes from PyMuPDF (imported only when a PDF is
  read); a page that does not look like that grid is skipped and named.
* CSV: ``designation,method,depth,weight,span,total,red``, one row per span
  (SJI units: in., lb/ft, ft, plf, plf; ``red`` may be blank).

DLH tables (one row per designation with span ranges) and joist girder weight
tables are not read; a joist girder is checked from its designation alone.
"""

from __future__ import annotations

import csv
import io
import itertools
import re
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from opensees_studio.core.design.joist_model import JoistCatalogEntry

_DESIGNATION = re.compile(r"^\d{1,2}(?:K|LH)\d{1,2}$", re.I)
_NUMBER = re.compile(r"^\d+(?:\.\d+)?$")
CSV_HEADER = ("designation", "method", "depth", "weight", "span", "total", "red")

Word = tuple[float, float, float, float, str]
"""``(x0, y0, x1, y1, text)`` of one word on a page, in points."""


@dataclass
class CatalogImport:
    """What a read found: the entries, and the pages it skipped with the reason."""

    entries: list[JoistCatalogEntry] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def _centre(word: Word) -> float:
    return 0.5 * (word[0] + word[2])


def _lines(words: Iterable[Word], tolerance: float = 2.0) -> list[list[Word]]:
    """Words grouped by their top edge, top to bottom, each line left to right."""
    lines: list[list[Word]] = []
    for word in sorted(words, key=lambda w: (w[1], w[0])):
        if lines and abs(lines[-1][0][1] - word[1]) <= tolerance:
            lines[-1].append(word)
        else:
            lines.append([word])
    return [sorted(line, key=lambda w: w[0]) for line in lines]


def parse_page(words: Sequence[Word]) -> list[JoistCatalogEntry]:
    """The entries of one K or LH grid page; [] when the page is not one.

    Raises:
        ValueError: a grid page whose values do not fall under a designation.
    """
    words = [w for w in words if w[4].strip()]
    if not words:
        return []
    method = next(
        (
            w[4].upper()
            for w in sorted(words, key=lambda w: w[1])
            if w[4].upper() in ("LRFD", "ASD")
        ),
        None,
    )
    columns = sorted((w for w in words if _DESIGNATION.match(w[4])), key=_centre)
    if method is None or len(columns) < 2:
        return []
    centres = [_centre(c) for c in columns]
    gap = min(b - a for a, b in itertools.pairwise(centres))
    reach = 0.45 * gap
    designation_y = max(c[3] for c in columns)
    span_label = next((w for w in words if w[4].lower().startswith("span")), None)
    depth_label = next((w for w in words if w[4].lower() == "depth"), None)
    if span_label is None or depth_label is None:
        return []

    def column_of(word: Word) -> int | None:
        x = _centre(word)
        best = min(range(len(centres)), key=lambda i: abs(centres[i] - x))
        return best if abs(centres[best] - x) <= reach else None

    numeric = [w for w in words if _NUMBER.match(w[4])]
    header = _lines(w for w in numeric if designation_y < w[1] < span_label[1] - 1.0)
    depth_line = next((ln for ln in header if abs(ln[0][1] - depth_label[1]) <= 3.0), None)
    if depth_line is None:
        return []
    after = [ln for ln in header if ln[0][1] > depth_line[0][1] + 1.0]
    weight_line = after[0] if after else []
    depths: dict[int, float] = {}
    weights: dict[int, float] = {}
    for line, out in ((depth_line, depths), (weight_line, weights)):
        for word in line:
            col = column_of(word)
            if col is not None:
                out[col] = float(word[4])

    data = _lines(w for w in numeric if w[1] > span_label[3] - 1.0)
    if len(data) >= 3:
        steps = [b[0][1] - a[0][1] for a, b in itertools.pairwise(data)]
        usual = sorted(steps)[len(steps) // 2]
        if steps[-1] > 2.5 * usual and len(data[-1]) == 1:
            data = data[:-1]  # the printed page number
    left_edge = centres[0] - reach
    spans: dict[int, list[float]] = {i: [] for i in range(len(columns))}
    totals: dict[int, list[float]] = {i: [] for i in range(len(columns))}
    reds: dict[int, list[float | None]] = {i: [] for i in range(len(columns))}
    span: float | None = None
    for line in data:
        first = line[0]
        if _centre(first) < left_edge:
            span = float(first[4])
            for word in line[1:]:
                col = column_of(word)
                if col is None:
                    raise ValueError(f"A value {word[4]} at span {span} is under no designation.")
                spans[col].append(span)
                totals[col].append(float(word[4]))
                reds[col].append(None)
        elif span is not None:
            for word in line:
                col = column_of(word)
                if col is None or not spans[col] or spans[col][-1] != span:
                    raise ValueError(f"A red value {word[4]} at span {span} has no total above it.")
                reds[col][-1] = float(word[4])
    entries: list[JoistCatalogEntry] = []
    for i, column in enumerate(columns):
        if not spans[i]:
            continue
        entries.append(
            JoistCatalogEntry(
                designation=column[4].upper(),
                method=method,  # type: ignore[arg-type]
                depth=depths.get(i, 0.0),
                weight=weights.get(i, 0.0),
                spans=spans[i],
                total=totals[i],
                red=reds[i],
            )
        )
    return entries


def read_pdf(path: str | Path, pages: Iterable[int] | None = None) -> CatalogImport:
    """Every K and LH grid page of the PDF at ``path`` (``pages`` 1-based; None: all)."""
    import pymupdf

    out = CatalogImport()
    with pymupdf.open(str(path)) as doc:  # type: ignore[no-untyped-call]
        wanted = list(pages) if pages is not None else list(range(1, doc.page_count + 1))
        for number in wanted:
            if not 1 <= number <= doc.page_count:
                out.skipped.append(f"page {number}: not in the file")
                continue
            words = [
                (float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4]))
                for w in doc[number - 1].get_text("words")
            ]
            try:
                found = parse_page(words)
            except ValueError as exc:
                out.skipped.append(f"page {number}: {exc}")
                continue
            if found:
                out.entries.extend(found)
            elif pages is not None:
                out.skipped.append(f"page {number}: not a K or LH load table grid")
    return out


def parse_pages(text: str) -> list[int]:
    """``"2-5, 11"`` → ``[2, 3, 4, 5, 11]``.

    Raises:
        ValueError: not a page list.
    """
    out: list[int] = []
    for part in text.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        match = re.fullmatch(r"(\d+)\s*-\s*(\d+)|(\d+)", part)
        if match is None:
            raise ValueError(f"{part!r} is not a page or a range such as 2-5.")
        if match.group(3):
            out.append(int(match.group(3)))
        else:
            a, b = int(match.group(1)), int(match.group(2))
            out.extend(range(min(a, b), max(a, b) + 1))
    return out


def merge(
    old: Sequence[JoistCatalogEntry], new: Iterable[JoistCatalogEntry]
) -> list[JoistCatalogEntry]:
    """``old`` with ``new`` added, an entry of the same designation and method replaced."""
    found = {(e.designation.upper(), e.method): e for e in old}
    for entry in new:
        found[(entry.designation.upper(), entry.method)] = entry
    return sorted(found.values(), key=_sort_key)


def _sort_key(entry: JoistCatalogEntry) -> tuple[str, float, str, int]:
    match = re.match(r"^(\d+)(KCS|DLH|LH|K)(\d+)", entry.designation.upper())
    if match is None:
        return (entry.method, 0.0, entry.designation, 0)
    return (entry.method, float(match.group(1)), match.group(2), int(match.group(3)))


def to_csv(entries: Iterable[JoistCatalogEntry]) -> str:
    """The catalog as CSV, one row per span."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_HEADER)
    for e in entries:
        for span, total, red in zip(e.spans, e.total, e.red, strict=True):
            writer.writerow(
                [
                    e.designation,
                    e.method,
                    repr(e.depth),
                    repr(e.weight),
                    repr(span),
                    repr(total),
                    "" if red is None else repr(red),
                ]
            )
    return buffer.getvalue()


def from_csv(text: str) -> list[JoistCatalogEntry]:
    """Entries from :func:`to_csv`'s format (rows of one designation may come in any order).

    Raises:
        ValueError: a missing column or a value that is not a number.
    """
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in CSV_HEADER if c not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"The CSV lacks the column(s) {', '.join(missing)}.")
    rows: dict[tuple[str, str], dict[str, object]] = {}
    for line in reader:
        key = (line["designation"].strip().upper(), line["method"].strip().upper())
        entry = rows.setdefault(
            key,
            {"depth": float(line["depth"] or 0), "weight": float(line["weight"] or 0), "rows": []},
        )
        red = line["red"].strip()
        entry["rows"].append(  # type: ignore[attr-defined]
            (float(line["span"]), float(line["total"]), float(red) if red else None)
        )
    out = []
    for (designation, method), entry in rows.items():
        spans = sorted(entry["rows"])  # type: ignore[call-overload]
        out.append(
            JoistCatalogEntry(
                designation=designation,
                method=method,  # type: ignore[arg-type]
                depth=entry["depth"],  # type: ignore[arg-type]
                weight=entry["weight"],  # type: ignore[arg-type]
                spans=[s for s, _t, _r in spans],
                total=[t for _s, t, _r in spans],
                red=[r for _s, _t, r in spans],
            )
        )
    return sorted(out, key=_sort_key)


def main(argv: Sequence[str] | None = None) -> int:
    """``python -m opensees_studio.services.joist_catalog TABLES.pdf --pages 2-5,11-14 -o out.csv``."""
    import argparse

    parser = argparse.ArgumentParser(description="SJI K/LH load table PDF to a joist catalog CSV.")
    parser.add_argument("pdf")
    parser.add_argument("--pages", default="", help="1-based pages, e.g. 2-5,11-14 (default: all)")
    parser.add_argument("-o", "--output", default="-")
    args = parser.parse_args(argv)
    result = read_pdf(args.pdf, parse_pages(args.pages) if args.pages else None)
    text = to_csv(result.entries)
    if args.output == "-":
        print(text, end="")
    else:
        Path(args.output).write_text(text, encoding="utf-8")
    for line in result.skipped:
        print(line, file=sys.stderr)
    print(
        f"{len(result.entries)} designation(s), {sum(len(e.spans) for e in result.entries)} span(s).",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
