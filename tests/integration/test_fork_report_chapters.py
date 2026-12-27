"""The report chapters of the fork's checks: units, languages and formats agree (slice I6).

``test_report_numbers.py`` traces the chapters of three models number by number. The design
chapters it has no model for are read here from a solved structure each, printed in SI and
in US units: a column that names a unit must hold the same quantities times the unit's
factor, any other column, heading and sentence the same numbers, or it lacks its unit. The
Spanish page and the Word file must print the numbers of the English page.
"""

from __future__ import annotations

import html
import io
import re
import zipfile
from collections import Counter
from collections.abc import Callable
from typing import Any

import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import Project, UnitSystem
from opensees_studio.core.units import UnitConverter, labels_for
from opensees_studio.services.report import build_report
from opensees_studio.services.report_docx import docx_bytes
from opensees_studio.services.report_i18n import translate_html
from opensees_studio.services.report_layout import ReportOptions
from tests.integration import test_fork_design_units as models
from tests.integration.test_report_numbers import NOW, Block, numbers, read_page

SI, US = UnitSystem.SI_M_N, UnitSystem.US_IN_KIP


def _joints() -> Project:
    from opensees_studio.core.design.settings import DesignSettings
    from opensees_studio.services.steel_joints_defaults import propose_gusset
    from tests.integration.test_steel_joints_run import _braced_corner

    project = _braced_corner()
    project.design = DesignSettings(steel_joints=[propose_gusset(project, 4, "j")])
    return project


#: Chapter (the start of its heading) -> a model that has it.
CHAPTERS: dict[str, Callable[[], Project]] = {
    "Structural walls": models.CASES["concrete walls"][0],
    "Slabs": models.CASES["slabs"][0],
    "Mat foundations": models.CASES["mats"][0],
    "Pile caps": models.CASES["pile caps"][0],
    "Moment connections": models.CASES["moment connections"][0],
    "Concrete frame members": models.CASES["concrete columns"][0],
    "Steel frame check": models.CASES["special moment frame"][0],
    "Flange plates, gussets and HSS joints": _joints,
}

#: The unit at the end of a column's name.
UNIT = re.compile(r"\[(?P<unit>[^\[\]]+)\]\s*$")


@pytest.fixture(scope="module", params=list(CHAPTERS))
def pages(request: pytest.FixtureRequest) -> tuple[str, dict[UnitSystem, str], Project, Any]:
    project = CHAPTERS[request.param]()
    results = models._static(project)
    out = {}
    for units in (SI, US):
        project.meta.display_units = units
        out[units] = build_report(project, results, now=NOW)
    return request.param, out, project, results


def _chapter(page: str, name: str) -> list[Block]:
    found = [block for block in read_page(page) if block.h2.startswith(name)]
    assert found, f"no chapter {name}"
    return found


def _factors() -> dict[str, float]:
    """The unit of an SI column -> what turns its numbers into the US ones."""
    labels, converter = labels_for(SI), UnitConverter(SI, US)
    kinds = ("length", "force", "moment", "stress")
    return {getattr(labels, kind): converter.factor(kind) for kind in kinds}


def _same(a: str, b: str, factor: float) -> bool:
    """``b`` is ``a`` times ``factor``, both as printed: three decimals or four digits."""
    x, y = float(a) * factor, float(b)
    return abs(x - y) <= 6e-4 * factor + 6e-4 + 1.2e-3 * max(abs(x), abs(y))


def test_a_column_changes_with_its_unit_and_only_then(pages) -> None:  # type: ignore[no-untyped-def]
    name, by_units, _project, _results = pages
    si, us = (_chapter(by_units[units], name) for units in (SI, US))
    factors = _factors()
    off = []
    checked = 0
    for a, b in zip(si, us, strict=True):
        if a.kind != "table":
            if labels_for(SI).length not in a.text.split() and numbers(a.text) != numbers(b.text):
                off.append(f"{a.h3}: {a.text!r} / {b.text!r}")
            continue
        for j, column in enumerate(a.columns):
            for p, q in zip(a.rows, b.rows, strict=True):
                # A table of properties names the unit in the row instead.
                unit = UNIT.search(column) or UNIT.search(p[0])
                factor = factors.get(unit["unit"]) if unit else 1.0
                left, right = numbers(p[j]), numbers(q[j])
                checked += len(left)
                if factor is None:  # a unit made of several: it must change
                    continue
                if len(left) != len(right) or not all(
                    x == y or _same(x, y, factor) for x, y in zip(left, right, strict=True)
                ):
                    off.append(f"{a.h3} / {column}: {p[j]!r} / {q[j]!r}")
    assert not off, "\n".join(off[:20])
    assert checked > 0


def test_the_other_language_and_format_print_the_same_numbers(pages) -> None:  # type: ignore[no-untyped-def]
    _name, by_units, project, results = pages
    english = by_units[US]  # the last display units the project was left in

    def printed(page: str, without: str = "") -> Counter[str]:
        blocks = [b for b in read_page(page) if not without or b.h2 != without]
        texts = [b.text for b in blocks if b.kind != "table"]
        texts += [
            v for b in blocks if b.kind == "table" for row in [*b.rows, b.columns] for v in row
        ]
        return Counter(n for text in texts for n in numbers(text))

    spanish = translate_html(
        build_report(project, results, now=NOW, options=ReportOptions(language="es")), "es"
    )
    assert printed(spanish) == printed(english)
    with zipfile.ZipFile(io.BytesIO(docx_bytes(english, title="Report"))) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    words = Counter(
        n
        for text in re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>", xml)
        for n in numbers(html.unescape(text))
    )
    # The contents are a Word field that Word fills in when it opens the file.
    assert not printed(english, without="Contents") - words
