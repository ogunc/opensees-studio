"""Every number of the reports traces to a result or a model value.

Three examples of different kinds are solved and every report and export the
application writes for them without a window is read back:

- a steel frame with the AISC 360 member check and footings
  (``steel_frame_design``, results shown in kN and m while the model is in N),
- a reinforced concrete portal with a pushover and a time history
  (``ex4_portal2d_inelastic_fiber_section``, US units),
- a three-storey 3D office with rigid diaphragms, equivalent lateral loads and
  footings (``building_office``).

The outputs: the report page (:func:`services.report.build_report`, which is
also what Report → Preview Report shows), its Spanish version, its Word file
(``word/document.xml``), the calculation memory of the steel members as HTML,
Markdown, LaTeX and ODT, and the CSV export of the result tables.

Every table cell and every paragraph of the report is read, and every number in
it must be accounted for: matched to the value it claims to show (the stored
result or the model value, converted to the display units, at the precision of
:func:`core.number_format.format_number`, with its unit label, sign and the
joint, member, case or combination it is attributed to), or named in an
allow-list with the reason it is a constant of the text (a clause, a date, the
program's version). Envelopes and governing values are compared with a
brute-force scan written here over every node, case, step and station.
"""

from __future__ import annotations

import csv
import datetime as dt
import functools
import html
import io
import re
import zipfile
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("openseespy.opensees")

from opensees_studio.core import UnitSystem
from opensees_studio.core.design.settings import DesignLoadSet, DesignSettings
from opensees_studio.core.labels import label_maps
from opensees_studio.core.number_format import format_number
from opensees_studio.core.unverified import NOTICE, modules_of_chapter, notice
from opensees_studio.services.opensees_runner import OpenSeesRunner
from opensees_studio.services.persistence import load_project
from opensees_studio.services.results import PushoverResults, StaticResults, TransientResults

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
NOW = dt.datetime(2026, 1, 2, 3, 4)

NUMBER = re.compile(r"(?<![\w.+\-])-?(?:\d+(?:\.\d+)?(?:e[-+]?\d+)?|inf)(?![\w.])")
"""A number standing on its own: not part of a name such as ``W16X31``, ``B2-1``,
``H1-1a`` or ``1.2D+1.6L``, nor of a clause such as ``25.4.2.3``."""

CHOP = 1e-9
"""The report prints a value below this fraction of its column's peak as 0 (noise)."""

#: Unit factors from the model's system to the display system, written out here
#: rather than taken from ``core.units``: (length, force, stress) per pair.
FACTORS: dict[tuple[UnitSystem, UnitSystem], tuple[float, float, float]] = {
    (UnitSystem.SI_M_N, UnitSystem.SI_M_N): (1.0, 1.0, 1.0),
    (UnitSystem.SI_M_N, UnitSystem.SI_M_KN): (1.0, 1e-3, 1e-3),
    (UnitSystem.US_IN_KIP, UnitSystem.US_IN_KIP): (1.0, 1.0, 1.0),
}
LABELS = {
    UnitSystem.SI_M_N: ("m", "N", "N·m", "Pa"),
    UnitSystem.SI_M_KN: ("m", "kN", "kN·m", "kPa"),
    UnitSystem.US_IN_KIP: ("in", "kip", "kip·in", "ksi"),
}


# ─────────────────────────── the solved models ───────────────────────────
@dataclass
class Solved:
    name: str
    project: Any
    results: dict[int, Any]

    @property
    def shown(self) -> UnitSystem:
        return self.project.meta.display_units or self.project.meta.units

    @property
    def scale(self) -> tuple[float, float, float]:
        return FACTORS[(self.project.meta.units, self.shown)]

    @property
    def labels(self) -> tuple[str, str, str, str]:
        return LABELS[self.shown]

    def node(self, nid: int) -> str:
        return label_maps(self.project)[0][nid]

    def element(self, eid: int) -> str:
        return label_maps(self.project)[1][eid]

    def result_named(self, name: str) -> Any:
        case = next(c for c in self.project.analyses if c.name == name)
        return self.results[case.id]


def _with_footings(project: Any, settings: DesignSettings, nodes: list[int] | None) -> None:
    from opensees_studio.services.footings import default_footing, footing_supports

    supports = [
        s for s in footing_supports(project, settings) if nodes is None or s.node_id in nodes
    ]
    project.design = settings.model_copy(
        update={"footings": [default_footing(s, project.meta.units) for s in supports]}
    )


def _solve(project: Any, name: str, root: Path) -> Solved:
    results = {
        case.id: OpenSeesRunner(project).run(case, results_dir=root / f"{name}-{case.id}")
        for case in project.analyses
    }
    return Solved(name, project, results)


@functools.cache
def _steel(root: Path) -> Solved:
    project = load_project(EXAMPLES / "steel_frame_design.osmodel")
    project.meta.display_units = UnitSystem.SI_M_KN
    _with_footings(project, project.design, None)
    return _solve(project, "steel", root)


@functools.cache
def _rc(root: Path) -> Solved:
    project = load_project(EXAMPLES / "ex4_portal2d_inelastic_fiber_section.osmodel")
    return _solve(project, "rc", root)


@functools.cache
def _office(root: Path) -> Solved:
    project = load_project(EXAMPLES / "building_office.osmodel")
    combos = {c.name: c.id for c in project.combinations}
    chosen = ["1.4CM", "1.2CM+1.6CV+0.5CVT", "1.29534CM+Eh:EQ X +e+0.3Eh:EQ Y +e+CV"]
    settings = DesignSettings(
        load_sets=[DesignLoadSet(source="combination", ref_id=combos[n]) for n in chosen]
    )
    _with_footings(project, settings, [1, 6])
    return _solve(project, "office", root)


MODELS: dict[str, Callable[[Path], Solved]] = {"steel": _steel, "rc": _rc, "office": _office}


@pytest.fixture(scope="module")
def root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("report-numbers")


@pytest.fixture(scope="module", params=sorted(MODELS))
def solved(request: pytest.FixtureRequest, root: Path) -> Solved:
    return MODELS[request.param](root)


# ─────────────────────────── reading the page back ───────────────────────────
@dataclass
class Block:
    kind: str  # "h1", "h2", "h3", "p" or "table"
    text: str = ""
    columns: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    h2: str = ""
    h3: str = ""


_NUMBERING = re.compile(r"^\d+(?:\.\d+)?\xa0\xa0")


class _Page(HTMLParser):
    """The headings, paragraphs and tables of a report page, in order."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[Block] = []
        self._skip = 0
        self._text: str | None = None
        self._tag = ""
        self._table: Block | None = None
        self._row: list[str] | None = None
        self._head = False
        self._h2 = self._h3 = ""

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in ("style", "script", "title"):
            self._skip += 1
        elif tag == "table":
            self._table = Block("table", h2=self._h2, h3=self._h3)
        elif tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._text, self._head = "", tag == "th"
        elif tag in ("h1", "h2", "h3", "p") and self._table is None:
            self._text, self._tag = "", tag

    def handle_endtag(self, tag: str) -> None:
        if tag in ("style", "script", "title"):
            self._skip -= 1
        elif tag in ("td", "th") and self._row is not None:
            self._row.append((self._text or "").strip())
            self._text = None
        elif tag == "tr" and self._table is not None and self._row is not None:
            if self._head and not self._table.columns:
                self._table.columns = self._row
            else:
                self._table.rows.append(self._row)
            self._row = None
        elif tag == "table" and self._table is not None:
            self.blocks.append(self._table)
            self._table = None
        elif tag == self._tag and self._text is not None and self._table is None:
            text = _NUMBERING.sub("", self._text.strip())
            if tag == "h2":
                self._h2, self._h3 = text, ""
            elif tag == "h3":
                self._h3 = text
            self.blocks.append(Block(tag, text, h2=self._h2, h3=self._h3))
            self._text, self._tag = None, ""

    def handle_data(self, data: str) -> None:
        if self._text is not None and not self._skip:
            self._text += data


def read_page(page: str) -> list[Block]:
    parser = _Page()
    parser.feed(page)
    return parser.blocks


def numbers(text: str) -> list[str]:
    return NUMBER.findall(text)


# ─────────────────────────── the ledger ───────────────────────────
@dataclass
class Ledger:
    """Every number of an output, and what each was traced to."""

    output: str
    traced: int = 0
    allowed: dict[str, int] = field(default_factory=Counter)
    failures: list[str] = field(default_factory=list)
    _done: set[tuple[int, int, int]] = field(default_factory=set)

    def same(self, where: str, shown: str, expected: str) -> bool:
        if shown != expected:
            self.failures.append(f"{where}: shows {shown!r}, the result is {expected!r}")
            return False
        return True

    def cell(self, b: int, r: int, c: int, shown: str, expected: str, where: str) -> None:
        """The cell must read ``expected``; its numbers are then traced."""
        self._done.add((b, r, c))
        if self.same(where, shown, expected):
            self.traced += len(numbers(shown))

    def allow(self, b: int, r: int, c: int, shown: str, reason: str) -> None:
        self._done.add((b, r, c))
        self.allowed[reason] += len(numbers(shown))

    def untraced(self, blocks: list[Block]) -> list[str]:
        out = []
        for b, block in enumerate(blocks):
            cells = (
                [(r, c, v) for r, row in enumerate(block.rows) for c, v in enumerate(row)]
                if block.kind == "table"
                else [(-1, 0, block.text)]
            )
            for r, c, value in cells:
                if numbers(value) and (b, r, c) not in self._done:
                    out.append(f"{block.h2} / {block.h3} / {block.kind} row {r} col {c}: {value!r}")
        return out


def shown_value(value: float, peak: float) -> str:
    """``value`` as the report prints it: 0 below :data:`CHOP` of its column's peak."""
    return "0" if abs(value) < CHOP * peak else format_number(value)


#: Numbers that are constants of the text, with the reason (per output).
REPORT_ALLOWED: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^OpenSees Studio \d+\.\d+\.\d+$"), "the program's version"),
    (re.compile(r"^2026-01-02 03:04$"), "the date the report was made"),
    (re.compile(r"^\dD, \d DOF per joint \(Z up\)$"), "the model's dimension and DOF count"),
    (re.compile(r"^\d+\xa0\xa0|^\d+\.\d+\xa0\xa0"), "a heading number of the contents"),
    (
        re.compile(r"^(Soil|Concrete) .*ACI 318-\d\d"),
        "the code's edition in a heading",
    ),
    (re.compile(r"^Footings — ACI 318-25 and the soil$"), "the code's edition in a heading"),
    (re.compile(r"^Steel frame check — AISC 360-22$"), "the code's edition in a heading"),
    (
        re.compile(r"^No load set carries second-order effects: AISC 360 Chapter C \(C1\)"),
        "the code's edition and appendix in a note",
    ),
    (
        re.compile(r"^\d+ member\(s\) not checked: their section's material is"),
        "how many members are not of steel (services.member_steel)",
    ),
]


#: Chapters whose numbers are traced by tests of their own, not here (heading → tests).
OWN_TESTS: dict[str, str] = {
    "Reaction totals (about the origin)": "test_reaction_totals.py, test_reaction_totals_run.py",
    "Seismic storey checks": "test_storey_checks.py, test_storey_checks_run.py",
    "Material quantities": "test_material_quantities.py",
    "Bar bending schedule": "test_bar_schedule.py",
}


# ─────────────────────────── the checks of the report page ───────────────────────────
class ReportCheck:
    """Reads the report page of one solved model back, table by table."""

    def __init__(self, model: Solved, page: str) -> None:
        self.m = model
        self.p = model.project
        self.blocks = read_page(page)
        self.ledger = Ledger(f"report of {model.name}")
        self.reaction_peak = 0.0

    # one cell
    def cell(self, b: int, r: int, c: int, expected: str, where: str = "") -> None:
        block = self.blocks[b]
        self.ledger.cell(b, r, c, block.rows[r][c], expected, where or f"{block.h2}/{block.h3}")

    def text(self, b: int, expected: str) -> None:
        block = self.blocks[b]
        self.ledger.cell(b, -1, 0, block.text, expected, f"{block.h2}/{block.kind}")

    def run(self) -> Ledger:
        for b, block in enumerate(self.blocks):
            if block.kind == "table":
                self.table(b, block)
            else:
                self.prose(b, block)
        for problem in self.ledger.untraced(self.blocks):
            self.ledger.failures.append(f"not traced: {problem}")
        return self.ledger

    # prose
    def prose(self, b: int, block: Block) -> None:
        text = block.text
        for pattern, reason in REPORT_ALLOWED:
            if pattern.search(text):
                self.ledger.allow(b, -1, 0, text, reason)
                return
        if text.startswith(NOTICE):
            self.text(b, notice(modules_of_chapter(block.h3 or block.h2, self.p)))
            return
        if block.h2 in OWN_TESTS:
            self.ledger.allow(b, -1, 0, text, OWN_TESTS[block.h2])
            return
        if block.kind == "h2" and text.startswith("Results — "):
            self.reaction_peak = 0.0
            self.ledger.allow(b, -1, 0, text, "a case name")
        elif block.kind == "h3" and text.startswith("Footing "):
            self.ledger.allow(b, -1, 0, text, "the footing's joint")
        elif block.kind == "p" and text.startswith("Transient: "):
            self.transient(b, block)
        elif block.kind == "p" and "member(s) checked" in text:
            self.steel_summary(b, text)
        elif block.kind == "h3" and text.startswith("Storey drift — limit"):
            s = self.p.design
            self.text(
                b,
                f"Storey drift — limit {format_number(s.drift_limit)}, "
                f"amplification {format_number(s.drift_amplification)}",
            )
        elif block.kind == "h3" and text.startswith("Pushover curve"):
            r = self.m.result_named(block.h2.removeprefix("Results — "))
            self.text(b, f"Pushover curve ({self.m.node(r.control_node)})")
        elif block.kind == "h1" and text == self.p.meta.name:
            self.ledger.allow(b, -1, 0, text, "the project's name")
        elif block.kind == "p" and text == self.p.meta.description:
            self.ledger.allow(b, -1, 0, text, "the project's description")
        elif block.kind == "p" and text.endswith("frame member(s) not designed."):
            members = self._brute_steel().members
            skipped = sum(1 for m in members if m.status == "not designed")
            self.text(b, f"{skipped} frame member(s) not designed.")
        elif block.kind == "p" and text.startswith(("Soil with the service", "No service")):
            self.ledger.allow(b, -1, 0, text, "combination names and the code's edition")

    def transient(self, b: int, block: Block) -> None:
        r = self.m.result_named(block.h2.removeprefix("Results — "))
        assert isinstance(r, TransientResults)
        steps = (
            f"{r.n_steps} of {r.n_steps_requested} steps, stopped early"
            if r.n_steps < r.n_steps_requested
            else f"{r.n_steps} steps"
        )
        self.text(b, f"Transient: {steps}, dt = {format_number(r.dt)} s.")

    # tables
    def table(self, b: int, block: Block) -> None:
        h2, h3, cols = block.h2, block.h3, block.columns
        if h2 == "Contents" or not cols:
            for r, row in enumerate(block.rows):
                for c, v in enumerate(row):
                    self.ledger.allow(b, r, c, v, "a heading number of the contents")
            return
        if cols == ["Field", "Value"]:
            return self.cover(b, block)
        handlers: dict[str, Callable[[int, Block], None]] = {
            "Model": self.model_table,
            "Materials": self.properties,
            "Sections": self.properties,
            "Load patterns": self.patterns,
            "Analysis cases": self.cases,
            "Load combinations": self.combinations,
        }
        if h3 == "" and h2 in handlers:
            return handlers[h2](b, block)
        if h2.startswith("Results — "):
            result = self.m.result_named(h2.removeprefix("Results — "))
            if h3.startswith("Peak displacements"):
                return self.peaks(b, block, result)
            if h3.startswith("Final-step reactions"):
                return self.reactions(b, block, result)
            if h3.startswith("Storey response"):
                return self.storeys(b, block, result)
            if h3.startswith("Pushover curve"):
                return self.pushover(b, block, result)
        if h2.startswith("Steel frame check"):
            if cols[:2] == ["Setting", "Value"]:
                return self.steel_settings(b, block)
            if cols[0] == "Element":
                return self.steel_members(b, block)
            if cols[0] == "Load set" and "Drift ratio" in cols:
                return self.drifts(b, block)
        if h2.startswith("Footings"):
            if cols[0] == "Footing":
                return self.footing_summary(b, block)
            if cols[0] == "Check":
                return self.footing_checks(b, block)
        if h2 in OWN_TESTS:
            for r, row in enumerate(block.rows):
                for c, v in enumerate(row):
                    self.ledger.allow(b, r, c, v, OWN_TESTS[h2])
            return
        self.ledger.failures.append(f"no check for the table {h2!r} / {h3!r} {cols}")

    def cover(self, b: int, block: Block) -> None:
        for r, (_name, value) in enumerate(block.rows):
            for pattern, reason in REPORT_ALLOWED:
                if pattern.search(value):
                    self.ledger.allow(b, r, 1, value, reason)

    def model_table(self, b: int, block: Block) -> None:
        p = self.p
        expected = {
            "Joints": len(p.nodes),
            "Supported joints": sum(1 for n in p.nodes if any(n.restraint)),
            "Materials": len(p.materials),
            "Sections": len(p.sections),
            "Load patterns": len(p.load_patterns),
            "Analysis cases": len(p.analyses),
            "Load combinations": len(p.combinations),
            "Storeys": len(p.storeys),
            "Groups": len(p.groups),
            "Section cuts": len(p.section_cuts),
        }
        expected.update(
            {
                f"Elements: {t}": sum(1 for e in p.elements if e.type == t)
                for t in {e.type for e in p.elements}
            }
        )
        for r, (item, _count) in enumerate(block.rows):
            self.cell(b, r, 1, str(expected[item]), f"Model / {item}")

    def properties(self, b: int, block: Block) -> None:
        items = {
            i.id: i for i in (self.p.materials if block.h2 == "Materials" else self.p.sections)
        }
        for r, row in enumerate(block.rows):
            item = items[int(row[0])]
            self.cell(b, r, 0, str(item.id))
            self.cell(b, r, 1, item.name)
            data = item.model_dump()
            parts = []
            for part in filter(None, row[3].split(", ")):
                key = part.split("=", 1)[0]
                value = data[key]
                parts.append(
                    f"{key}={format_number(value)}"
                    if isinstance(value, float)
                    else f"{key}={value}"
                )
            self.cell(b, r, 3, ", ".join(parts), f"{block.h2} / {item.name}")

    def patterns(self, b: int, block: Block) -> None:
        from opensees_studio.core import PlainLoadPattern

        _, force_scale, _ = self.m.scale
        force = self.m.labels[1]
        for c, axis in enumerate("xyz", start=5):
            self.ledger.same("Load patterns header", block.columns[c], f"ΣF{axis} joint [{force}]")
        patterns = {p.id: p for p in self.p.load_patterns}
        for r, row in enumerate(block.rows):
            pattern = patterns[int(row[0])]
            self.cell(b, r, 0, str(pattern.id))
            self.cell(b, r, 1, pattern.name)
            if not isinstance(pattern, PlainLoadPattern):
                continue
            self.cell(b, r, 3, format_number(pattern.self_weight), f"{pattern.name} self weight")
            counts = (
                ("joint", len(pattern.nodal_loads)),
                (
                    "member",
                    len(pattern.element_loads)
                    + len(pattern.distributed_loads)
                    + len(pattern.point_loads)
                    + len(pattern.temperature_loads),
                ),
                ("area", len(pattern.surface_loads) + len(pattern.floor_loads)),
                ("imposed", len(pattern.imposed_displacements)),
            )
            self.cell(b, r, 4, ", ".join(f"{n} {k}" for k, n in counts if n) or "—")
            for k in range(3):
                total = sum(load.forces[k] for load in pattern.nodal_loads) * force_scale
                self.cell(b, r, 5 + k, format_number(total), f"{pattern.name} ΣF{'xyz'[k]}")

    def cases(self, b: int, block: Block) -> None:
        cases = {c.id: c for c in self.p.analyses}
        for r, row in enumerate(block.rows):
            case = cases[int(row[0])]
            self.cell(b, r, 0, str(case.id))
            self.cell(b, r, 1, case.name)
            self.cell(b, r, 3, ", ".join(map(str, getattr(case, "pattern_ids", []))))

    def combinations(self, b: int, block: Block) -> None:
        from opensees_studio.core.combinations import term_label

        combos = {c.id: c for c in self.p.combinations}
        for r, row in enumerate(block.rows):
            combo = combos[int(row[0])]
            self.cell(b, r, 0, str(combo.id))
            self.cell(b, r, 1, combo.name)
            terms = " + ".join(
                f"{format_number(t.factor)} × {term_label(self.p, t)}" for t in combo.terms
            )
            self.cell(b, r, 3, terms, f"combination {combo.name}")

    # results
    def _dof_names(self, force: bool) -> list[str]:
        """The global DOF names and units, written here from the model's dimension."""
        length, f, moment, _ = self.m.labels
        if self.p.ndm == 2:
            axes = [("1", False), ("3", False), ("2", True)]
        else:
            axes = [(str(k), k > 3) for k in range(1, 7)]
            axes = [(str(k if k <= 3 else k - 3), k > 3) for k in range(1, 7)]
        if force:
            return [f"M{a} [{moment}]" if rot else f"F{a} [{f}]" for a, rot in axes]
        return [f"R{a} [rad]" if rot else f"U{a} [{length}]" for a, rot in axes]

    def _dof_scale(self, force: bool) -> list[float]:
        length, f, _ = self.m.scale
        rotations = [False, False, True] if self.p.ndm == 2 else [False] * 3 + [True] * 3
        if force:
            return [f * length if rot else f for rot in rotations]
        return [1.0 if rot else length for rot in rotations]

    def peaks(self, b: int, block: Block, result: Any) -> None:
        """The largest magnitude per component over every node at the final step."""
        names = self._dof_names(force=False)
        scale = self._dof_scale(force=False)
        final = {nid: np.atleast_2d(v)[-1] for nid, v in result.node_disp.items()}
        peaks = {}
        for k, name in enumerate(names):
            values = {nid: float(v[k]) * scale[k] for nid, v in final.items()}
            peaks[name] = values
        table_peak = max(abs(v) for vs in peaks.values() for v in vs.values())
        self.ledger.same(f"{block.h2} peaks", ", ".join(r[0] for r in block.rows), ", ".join(names))
        for r, (component, shown, at) in enumerate(block.rows):
            values = peaks[component]
            top = max(abs(v) for v in values.values())
            winners = [nid for nid, v in values.items() if abs(v) == top]
            value = values[winners[0]]
            self.cell(b, r, 1, shown_value(value, table_peak), f"{block.h2} peak {component}")
            if shown != "0":
                labels = [self.m.node(n) for n in winners]
                if at not in labels:
                    self.ledger.failures.append(
                        f"{block.h2} peak {component}: at {at}, the scan finds {labels}"
                    )
            self.ledger.allow(b, r, 2, at, "a joint label")

    def reactions(self, b: int, block: Block, result: Any) -> None:
        names = self._dof_names(force=True)
        scale = self._dof_scale(force=True)
        self.ledger.same(
            f"{block.h2} reactions header", ", ".join(block.columns[1:]), ", ".join(names)
        )
        supports = sorted(n.id for n in self.p.nodes if any(n.restraint))
        final = {nid: np.atleast_2d(result.node_reaction[nid])[-1] for nid in supports}
        rows = [[float(final[n][k]) * scale[k] for k in range(len(names))] for n in supports]
        rows.append([sum(row[k] for row in rows) for k in range(len(names))])
        labels = [self.m.node(n) for n in supports] + ["Sum"]
        self.ledger.same(
            f"{block.h2} reactions rows", ", ".join(r[0] for r in block.rows), ", ".join(labels)
        )
        # Forces and moments are one quantity: noise is judged against the largest of them.
        peak = max(abs(v) for row in rows for v in row)
        self.reaction_peak = peak
        for k in range(len(names)):
            for r, row in enumerate(rows):
                self.cell(
                    b, r, k + 1, shown_value(row[k], peak), f"{block.h2} {labels[r]} {names[k]}"
                )
            self.ledger.allow(b, len(rows) - 1, 0, "Sum", "")

    def _storey_rows(self, result: Any) -> list[tuple[str, float, float, list[float], list[float]]]:
        """(name, elevation, height, disp per axis, drift per axis), top first, then the base."""
        p = self.p
        axis = 1 if p.ndm == 2 else 2
        lateral = [0] if p.ndm == 2 else [0, 1]
        final = {nid: np.atleast_2d(v)[-1] for nid, v in result.node_disp.items()}
        z = {n.id: n.coords[2] for n in p.nodes}
        del axis
        levels = sorted(p.storeys, key=lambda s: s.elevation)
        base_z = min(z.values())

        def at(elevation: float) -> list[float]:
            retained = [
                d.retained_node
                for d in p.diaphragms
                if d.perp_dirn == 3 and abs(z[d.retained_node] - elevation) < 1e-6
            ]
            nodes = retained or [nid for nid, zz in z.items() if abs(zz - elevation) < 1e-6]
            return [float(np.mean([final[n][a] for n in nodes])) for a in lateral]

        rows = []
        below, below_z = at(base_z), base_z
        for s in levels:
            here = at(s.elevation)
            h = s.elevation - below_z
            rows.append(
                (
                    s.name,
                    s.elevation,
                    h,
                    here,
                    [(u - d) / h for u, d in zip(here, below, strict=False)],
                )
            )
            below, below_z = here, s.elevation
        return [*reversed(rows), ("Base", base_z, 0.0, at(base_z), [])]

    def storeys(self, b: int, block: Block, result: Any) -> None:
        length, force, _ = self.m.scale
        lu, fu = self.m.labels[0], self.m.labels[1]
        axes = ["X"] if self.p.ndm == 2 else ["X", "Y"]
        columns = [
            "Storey",
            f"Elevation [{lu}]",
            f"Height [{lu}]",
            *(f"U{a} [{lu}]" for a in axes),
            *(f"Drift {a} [-]" for a in axes),
            *(f"Shear {a} [{fu}]" for a in axes),
        ]
        self.ledger.same(f"{block.h2} storey header", ", ".join(block.columns), ", ".join(columns))
        rows = self._storey_rows(result)
        n = len(axes)
        # Storey shear: the stored shear of each storey, the base from the reactions.
        shears: list[list[float] | None] = []
        for s_name, *_ in rows[:-1]:
            storey = next(s for s in self.p.storeys if s.name == s_name)
            stored = getattr(result, "storey_shear", {}).get(storey.id)
            shears.append(
                None
                if stored is None
                else [float(v) * force for v in np.atleast_2d(stored)[-1][:n]]
            )
        if isinstance(result, StaticResults):
            lateral = [0] if self.p.ndm == 2 else [0, 1]
            total = [
                -sum(float(np.atleast_2d(v)[-1][a]) for v in result.node_reaction.values()) * force
                for a in lateral
            ]
            shears.append(total)
        else:
            shears.append(None)
        expected: list[list[float | None]] = []
        for (name, z, h, u, d), shear in zip(rows, shears, strict=True):
            expected.append(
                [
                    z * length,
                    h * length if name != "Base" else None,
                    *(v * length for v in u),
                    *(d if d else [None] * n),
                    *(shear if shear is not None else [None] * n),
                ]
            )
        # Noise is judged per quantity: lengths together, drifts against 1 at least,
        # shears against the reactions of the case (all noise under gravity alone).
        quantity = ["length"] * (2 + n) + ["free"] * n + ["action"] * n
        peaks = {"free": 1.0, "action": self.reaction_peak, "length": 0.0}
        for row in expected:
            for c, v in enumerate(row):
                if v is not None:
                    peaks[quantity[c]] = max(peaks[quantity[c]], abs(v))
        for c in range(len(expected[0])):
            peak = peaks[quantity[c]]
            for r, row in enumerate(expected):
                v = row[c]
                self.cell(
                    b,
                    r,
                    c + 1,
                    "" if v is None else shown_value(v, peak),
                    f"{block.h2} {rows[r][0]} {block.columns[c + 1]}",
                )
        for r in range(len(block.rows)):
            self.cell(b, r, 0, rows[r][0])

    def pushover(self, b: int, block: Block, result: PushoverResults) -> None:
        length, force, _ = self.m.scale
        axis = (
            {1: "1", 2: "3", 3: "2"}[result.control_dof]
            if self.p.ndm == 2
            else str(result.control_dof)
        )
        self.ledger.same(
            "pushover header",
            ", ".join(block.columns),
            f"Step, Control U{axis} [{self.m.labels[0]}], Base shear [{self.m.labels[1]}]",
        )
        disp = [float(v) * length for v in result.control_disp]
        shear = [float(v) * force for v in result.base_shear]
        peaks = (max(abs(v) for v in disp), max(abs(v) for v in shear))
        shown_steps = []
        for r, row in enumerate(block.rows):
            step = int(row[0])
            shown_steps.append(step)
            self.cell(b, r, 0, str(step))
            self.cell(b, r, 1, shown_value(disp[step], peaks[0]), f"pushover step {step} disp")
            self.cell(b, r, 2, shown_value(shear[step], peaks[1]), f"pushover step {step} shear")
        # A cut curve says how many steps it leaves out, in the note over the table.
        if len(shown_steps) < len(shear):
            note = b - 1
            self.text(
                note,
                f"{len(shear) - len(shown_steps)} more row(s) left out; "
                "export the full table from the Results panel (CSV).",
            )
        # The brute-force peak of the curve and its last step are in the table.
        top = max(range(len(shear)), key=lambda k: abs(shear[k]))
        for step, what in ((top, "peak base shear"), (len(shear) - 1, "last step")):
            if step not in shown_steps:
                self.ledger.failures.append(
                    f"{block.h2}: the {what} {format_number(shear[step])} "
                    f"(step {step}) is not in the report"
                )

    # design
    def steel_settings(self, b: int, block: Block) -> None:
        from opensees_studio.services.member_steel import default_fu, default_fy

        s = self.p.design
        _, _, stress = self.m.scale
        unit = self.m.labels[3]
        fy = s.fy if s.fy is not None else default_fy(self.p.meta.units)
        fu = s.fu if s.fu is not None else default_fu(self.p.meta.units)
        expected = {
            f"Fy [{unit}]": format_number(fy * stress),
            f"Fu [{unit}]": format_number(fu * stress),
            "Ratio limit": format_number(s.ratio_limit),
            "Ry": format_number(s.ry),
        }
        names = [row[0] for row in block.rows]
        for name in expected:
            if name not in names:
                self.ledger.failures.append(f"steel settings: no row {name!r} (rows {names})")
        for r, (name, value) in enumerate(block.rows):
            if name in expected:
                self.cell(b, r, 1, expected[name], f"steel setting {name}")
            elif name == "Load sets":
                self.ledger.allow(b, r, 1, value, "combination names")

    def _brute_steel(self) -> Any:
        """The steel check with every station of every load set checked one by one."""
        from opensees_studio.services import steel_design

        original = steel_design.screen
        steel_design.screen = lambda *a, **k: None
        try:
            return steel_design.steel_frame_check(self.p, self.m.results, self.p.design)
        finally:
            steel_design.screen = original

    def steel_members(self, b: int, block: Block) -> None:
        from opensees_studio.core.design.ratio_bands import ratio_text

        brute = {m.element_id: m for m in self._brute_steel().members}
        by_label = {self.m.element(eid): m for eid, m in brute.items()}
        shown = [row[0] for row in block.rows]
        ordered = sorted(
            (m for m in brute.values() if m.status != "not designed"), key=lambda m: -m.ratio
        )
        self.ledger.same(
            "steel members order",
            ", ".join(shown),
            ", ".join(self.m.element(m.element_id) for m in ordered),
        )
        for r, row in enumerate(block.rows):
            m = by_label[row[0]]
            where = f"steel {row[0]}"
            self.ledger.allow(b, r, 0, row[0], "a member label")
            self.ledger.allow(b, r, 1, row[1], "a shape name")
            self.cell(b, r, 2, ratio_text(m.ratio), where + " ratio")
            self.cell(b, r, 3, ratio_text(m.capacity_ratio) if m.capacity_ratio else "-")
            self.cell(b, r, 5, m.check, where + " check")
            self.cell(b, r, 6, m.equation, where + " equation")
            self.ledger.allow(b, r, 6, row[6], "an equation number of AISC 360")
            self.cell(b, r, 7, m.load_set, where + " load set")
            self.cell(b, r, 8, f"{m.station:.2f}", where + " station")

    def steel_summary(self, b: int, text: str) -> None:
        from opensees_studio.core.design.ratio_bands import ratio_text

        members = self._brute_steel().members
        designed = [m for m in members if m.status != "not designed"]
        failing = [m for m in members if m.status == "NG"]
        expected = (
            f"{len(designed)} member(s) checked, {len(failing)} over the limit, "
            f"{len(members) - len(designed)} not designed"
        )
        if designed:
            worst = max(designed, key=lambda m: m.ratio)
            expected += f"; largest ratio {ratio_text(worst.ratio)} (element {self.m.element(worst.element_id)})"
        self.text(b, expected + ".")

    def drifts(self, b: int, block: Block) -> None:
        s = self.p.design
        expected = []
        for case in sorted(self.p.analyses, key=lambda c: c.id):
            result = self.m.results[case.id]
            if not isinstance(result, StaticResults):
                continue
            for name, _z, _h, _u, d in reversed(self._storey_rows(result)[:-1]):
                worst = max(abs(v) * s.drift_amplification for v in d)
                expected.append((f"Case {case.name}", name, worst, worst / s.drift_limit))
        self.ledger.same(
            "drift rows",
            "; ".join(f"{r[0]} {r[1]}" for r in block.rows),
            "; ".join(f"{e[0]} {e[1]}" for e in expected),
        )
        peaks = [max(e[2] for e in expected), max(e[3] for e in expected)]
        for r, (load_set, storey, drift, ratio) in enumerate(expected):
            self.ledger.allow(b, r, 0, load_set, "a case name")
            self.ledger.allow(b, r, 1, storey, "a storey name")
            self.cell(b, r, 2, shown_value(drift, peaks[0]), f"drift {load_set} {storey}")
            self.cell(b, r, 3, shown_value(ratio, peaks[1]), f"drift ratio {load_set} {storey}")

    def _footings(self) -> list[Any]:
        from opensees_studio.services.footings import all_footing_reports

        return all_footing_reports(self.p, self.m.results, self.p.design)

    def footing_summary(self, b: int, block: Block) -> None:
        from opensees_studio.core.design.ratio_bands import ratio_text

        length, _, stress = self.m.scale
        lu, su = self.m.labels[0], self.m.labels[3]
        self.ledger.same(
            "footing header",
            ", ".join(block.columns),
            f"Footing, Nodes, L × B [{lu}], q,max (service) [{su}], Ratio, Status, Governs, Load set",
        )
        reports = self._footings()
        for r, (row, rep) in enumerate(zip(block.rows, reports, strict=True)):
            where = f"footing {row[0]}"
            self.cell(b, r, 0, rep.name or self.m.node(rep.node_id), where)
            self.cell(b, r, 1, ", ".join(self.m.node(n) for n in rep.node_ids), where + " nodes")
            self.cell(
                b,
                r,
                2,
                f"{format_number(rep.plan[2] * length)} × {format_number(rep.plan[3] * length)}",
                where + " plan",
            )
            # Brute force: the governing check is the largest ratio of every check.
            top = max(rep.checks, key=lambda c: c.ratio)
            # q,max names its own load set when another one governs the row.
            q_max = format_number(rep.q_max * stress)
            if rep.pressure_load and rep.pressure_load != top.load:
                q_max += f" ({rep.pressure_load})"
            self.cell(b, r, 3, q_max, where + " q,max")
            self.cell(b, r, 4, ratio_text(top.ratio), where + " ratio")
            self.cell(b, r, 6, top.name, where + " governs")
            self.cell(b, r, 7, top.load, where + " load set")

    def footing_checks(self, b: int, block: Block) -> None:
        from opensees_studio.core.design.ratio_bands import ratio_text

        label = block.h3.removeprefix("Footing ")
        reports = {(r.name or self.m.node(r.node_id)): r for r in self._footings()}
        if label not in reports:
            self.ledger.failures.append(f"footing heading {block.h3!r}: not a footing label")
            return
        rep = reports[label]
        checks = sorted(rep.checks, key=lambda c: -c.ratio)
        for r, (row, check) in enumerate(zip(block.rows, checks, strict=True)):
            self.cell(b, r, 0, check.name)
            self.cell(b, r, 1, ratio_text(check.ratio), f"footing {label} {check.name}")
            self.cell(b, r, 4, check.load, f"footing {label} {check.name} load set")
            self.ledger.allow(b, r, 3, row[3], "a clause of ACI 318 or a required factor")
            self.ledger.allow(
                b,
                r,
                2,
                row[2],
                "the check's own quantities in N and mm (pinned by tests/unit/test_footings*)",
            )
            if check.name == "Soil bearing" and "q,max" in row[2]:
                # The governing service pressure is the one of the summary, in kPa.
                q_kpa = rep.q_max * FACTORS[(self.p.meta.units, UnitSystem.SI_M_KN)][2]
                q_shown = re.search(r"q,max = (\S+) kPa", row[2])
                assert q_shown is not None
                self.ledger.same(
                    f"footing {label} q,max in the check", q_shown.group(1), format_number(q_kpa)
                )


def _report(model: Solved, **options: Any) -> str:
    from opensees_studio.services.report import build_report
    from opensees_studio.services.report_layout import ReportOptions

    return build_report(model.project, model.results, now=NOW, options=ReportOptions(**options))


# ─────────────────────────── tests ───────────────────────────
def test_every_number_of_the_report_traces_to_a_result(solved: Solved) -> None:
    ledger = ReportCheck(solved, _report(solved)).run()
    assert not ledger.failures, "\n".join(ledger.failures)
    assert ledger.traced > 20


def test_the_spanish_report_prints_the_same_numbers(solved: Solved) -> None:
    english = _report(solved)
    spanish = _report(solved, language="es")
    from opensees_studio.services.report_i18n import translate_html

    spanish = translate_html(spanish, "es")

    def all_numbers(page: str) -> Counter[str]:
        texts = [b.text for b in read_page(page) if b.kind != "table"]
        texts += [v for b in read_page(page) if b.kind == "table" for row in b.rows for v in row]
        return Counter(n for t in texts for n in numbers(t))

    assert all_numbers(spanish) == all_numbers(english)


def test_the_word_report_prints_the_same_numbers(solved: Solved) -> None:
    from opensees_studio.services.report_docx import docx_bytes

    page = _report(solved)
    data = docx_bytes(page, title=solved.project.meta.name)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    words = Counter(
        n
        for t in re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>", xml)
        for n in numbers(html.unescape(t))
    )
    # The contents are a Word field that Word fills in when it opens the file.
    blocks = [b for b in read_page(page) if b.h2 != "Contents"]
    texts = [b.text for b in blocks if b.kind != "table"]
    texts += [v for b in blocks if b.kind == "table" for row in [*b.rows, b.columns] for v in row]
    in_page = Counter(n for t in texts for n in numbers(t))
    missing = in_page - words
    assert not missing, f"numbers of the page missing from the Word file: {missing}"


# ─────────────────────────── the calculation memory ───────────────────────────
#: Numbers of the memory written in a fixed format other than format_number's, with why.
MEMORY_FIXED: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\((?:Cv1|Cv2) = \d\.\d{3}"), "the web shear coefficient in an equation name"),
    (re.compile(r"Station \d\.\d\d"), "the station along the member, x/L to two decimals"),
    (re.compile(r"^Ratio \d+\.\d{3}$|^\d+\.\d{3}$"), "a governing ratio (ratio_text)"),
    (re.compile(r"^OpenSees Studio \d+\.\d+\.\d+$"), "the program's version"),
]


def _markdown_tables(text: str) -> Iterator[tuple[str, str, list[str], list[list[str]]]]:
    """``(chapter, heading, columns, rows)`` of every table of a Markdown memory, in order."""
    section = heading = ""
    lines = text.split("\n")
    k = 0
    while k < len(lines):
        line = lines[k]
        if line.startswith("## "):
            section = heading = line[3:].strip()
        elif line.startswith("#"):
            heading = line.lstrip("#").strip()
        if line.startswith("| ") and k + 1 < len(lines) and lines[k + 1].startswith("|---"):
            columns = [c.strip() for c in line.strip("|").split(" | ")]
            rows = []
            k += 2
            while k < len(lines) and lines[k].startswith("| "):
                rows.append([c.strip() for c in lines[k][2:-2].split(" | ")])
                k += 1
            yield section, heading, columns, rows
            continue
        k += 1


def _memory_text(model: Solved, report: Any, fmt: str) -> str:
    from opensees_studio.services.calc_memory import build_member_memory, odt_bytes

    if fmt == "odt":
        with zipfile.ZipFile(io.BytesIO(odt_bytes(model.project, report))) as z:
            content = z.read("content.xml").decode("utf-8")
        return html.unescape(re.sub(r"<[^>]+>", " ", content))
    text = build_member_memory(model.project, report, fmt=fmt)  # type: ignore[arg-type]
    if fmt == "html":
        text = re.sub(r"<style.*?</style>", "", text, flags=re.DOTALL)
        text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return text


def test_the_calculation_memory_traces_to_the_steel_check(root: Path) -> None:
    from opensees_studio.core.design.ratio_bands import ratio_text
    from opensees_studio.services.design_cache import steel_frame_report

    model = _steel(root)
    p = model.project
    report = steel_frame_report(p, model.results, p.design)
    brute = {m.element_id: m for m in ReportCheck(model, "")._brute_steel().members}
    markdown = _memory_text(model, report, "markdown")
    failures: list[str] = []
    traced = 0

    # Every format prints the same numbers.
    expected = Counter(numbers(markdown))
    for fmt in ("html", "latex", "odt"):
        got = Counter(numbers(_memory_text(model, report, fmt)))
        if got != expected:
            failures.append(f"{fmt}: {dict((expected - got) + (got - expected))}")

    # Every number is written by format_number, or is a fixed format named above.
    for line in markdown.split("\n"):
        cells = (
            [c.strip() for c in line.strip("|").split(" | ")] if line.startswith("|") else [line]
        )
        if len(cells) == 7 and re.fullmatch(r"[01]\.\d\d", cells[6]):
            cells.pop()  # the station of a limit state (x/L to two decimals), its last column
        for cell in cells:
            fixed = [m.group(0) for pattern, _ in MEMORY_FIXED for m in pattern.finditer(cell)]
            exempt = Counter(n for text in fixed for n in numbers(text))
            for n in numbers(cell):
                if exempt[n]:
                    exempt[n] -= 1
                elif n != format_number(float(n)):
                    failures.append(f"not format_number: {n!r} in {cell!r}")

    # The index and each sheet name the member, its ratio, its status and what governs.
    elements = {e.id: e for e in p.elements}
    sections = {s.id: s for s in p.sections}
    coords = {n.id: np.array(n.coords) for n in p.nodes}
    tables = list(_markdown_tables(markdown))
    index = next(rows for _, heading, _cols, rows in tables if heading == "Index")
    order = sorted(brute.values(), key=lambda m: m.element_id)
    for row, m in zip(index, order, strict=True):
        want = [model.element(m.element_id), m.shape, ratio_text(m.ratio), m.status]
        if row != want:
            failures.append(f"index row {row}, the check gives {want}")
        traced += 1
    for m in order:
        label = model.element(m.element_id)
        line = (
            f"**Governing check:** {m.check} ({m.equation}), Ratio {ratio_text(m.ratio)}; "
            f"Load set {m.load_set}; Station {m.station:.2f}."
        )
        if line not in markdown:
            failures.append(f"{label}: no line {line!r}")
        traced += 1
        sheet = {
            heading: rows
            for chapter, heading, _cols, rows in tables
            if chapter == f"Element {label} - {m.shape}"
        }
        element = elements[m.element_id]
        section = sections[element.section_id]
        props = {r[0]: r[1] for r in sheet["Geometric properties"]}
        for name, value in (("A", section.A), ("Ix", section.Iz), ("Iy", section.Iy)):
            if props.get(name) != format_number(value):
                failures.append(f"{label} {name}: {props.get(name)}, the section has {value}")
            traced += 1
        rows = sheet["Limit states"]
        top = max(rows, key=lambda r: float(r[4]))
        if format_number(m.ratio) != top[4] or top[0] != m.check:
            failures.append(f"{label}: largest limit state {top}, governs {m.check}")
        for r in rows:
            demand, capacity, ratio = (float(v) for v in r[2:5])
            if capacity and abs(demand / capacity - ratio) > 5e-4 * max(1.0, ratio) + 1e-3:
                failures.append(f"{label} {r[0]}: {demand} / {capacity} is not {ratio}")
            traced += 3
        length = float(np.linalg.norm(coords[element.nodes[1]] - coords[element.nodes[0]]))
        sheet_lengths = sheet["Length and effective lengths"]
        element_length = next(r[3] for r in sheet_lengths if r[1] == "L")
        if element_length != format_number(length):
            failures.append(f"{label} L: {element_length}, the joints are {length} apart")
        traced += 1
    assert not failures, "\n".join(failures)
    assert traced > 100


# ─────────────────────────── the CSV export of the result tables ───────────────────────────
def test_the_csv_export_holds_every_digit_and_the_history_peaks(root: Path, tmp_path: Path) -> None:
    from opensees_studio.services.result_tables import (
        node_history_table,
        pushover_tables,
        static_tables,
        write_csv,
    )

    model = _rc(root)
    length, force, _ = model.scale

    def read(table: Any) -> tuple[list[str], list[list[str]]]:
        path = write_csv(table, tmp_path / "t.csv")
        with path.open(encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        return rows[0], rows[1:]

    for result in model.results.values():
        if isinstance(result, StaticResults):
            disp = static_tables(result, model.project)[0]
            _, rows = read(disp)
            for row in rows:
                raw = np.atleast_2d(result.node_disp[int(row[0])])[-1]
                scale = [length, length, 1.0]
                assert [float(v) for v in row[1:]] == [
                    float(v) * s for v, s in zip(raw, scale, strict=True)
                ]
        elif isinstance(result, PushoverResults):
            _, rows = read(pushover_tables(result, model.project)[0])
            assert [float(r[2]) for r in rows] == [float(v) * force for v in result.base_shear]
        elif isinstance(result, TransientResults):
            for node in sorted(model.project.nodes, key=lambda n: n.id):
                columns, rows = read(node_history_table(result, node.id, "disp", model.project))
                history = result.node_disp_history(node.id)
                assert len(rows) == result.n_steps == history.shape[0]
                assert columns[1] == f"U1 [{model.labels[0]}]"
                # The peak of the exported history is the brute-force peak of the result.
                shown = max((float(r[1]) for r in rows), key=abs)
                peak = max((float(v) for v in history[:, 0]), key=abs) * length
                assert shown == peak
