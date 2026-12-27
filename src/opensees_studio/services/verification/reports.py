"""Reports: what the report, the calculation memory and the workbook print.

Every number is read back from the finished file (:mod:`.printed`), as a person
reads it, and compared with a reference that does not come from the report: a
closed form, or the stored results converted here.
"""

from __future__ import annotations

import datetime as _dt
import math
from typing import Any

from opensees_studio.services.verification import printed
from opensees_studio.services.verification.base import (
    Case,
    Check,
    frame_2d,
    run_case,
    static,
)
from opensees_studio.services.verification.design_concrete import (
    ACI_AS,
    ACI_B,
    ACI_COVER,
    ACI_FC,
    ACI_FY,
    ACI_H,
    ACI_SPAN,
    ACI_W,
    aci_beam_project,
)
from opensees_studio.services.verification.design_steel import aisc_beam_parts
from opensees_studio.services.verification.dynamic_linear import shear_chain
from opensees_studio.services.verification.sources import AISC_360_16, READ, Citation

_PRINTED = 5e-4
"""Half a unit of the third decimal of a printed mantissa."""

#: Exact, and written here so that the program's own factors are what is tested.
_INCH, _FOOT, _KIP = 0.0254, 0.3048, 4448.2216152605
_TO_SI = {
    "m": 1.0,
    "cm": 1e-2,
    "mm": 1e-3,
    "in": _INCH,
    "ft": _FOOT,
    "N": 1.0,
    "kN": 1e3,
    "MN": 1e6,
    "kgf": 9.80665,
    "tonf": 9806.65,
    "tf": 9806.65,
    "lb": _KIP / 1e3,
    "lbf": _KIP / 1e3,
    "kip": _KIP,
}
_NOW = _dt.datetime(2026, 1, 1, 12, 0)

SPAN, SPRING, DEAD, LIVE = 6.0, 5e6, 20e3, 10e3  # m, N/m, N/m


# ─────────────────────────── the models ───────────────────────────
def _spring_beam() -> tuple[Any, dict[int, Any]]:
    """A 6 m beam, pinned at the left and on a vertical spring at the right, solved for D and L."""
    from opensees_studio.core import (
        LinearTimeSeries,
        PlainLoadPattern,
        StaticCase,
        UniformElementLoad,
    )
    from opensees_studio.core.combinations import CombinationTerm, LoadCombination
    from opensees_studio.core.units import UnitSystem

    project = frame_2d(
        [(0.0, 0.0), (SPAN / 2, 0.0), (SPAN, 0.0)],
        restraints={1: (True, True, False), 3: (True, False, False)},
        area=1e-2,
        inertia=1e-4,
    )
    right = project.nodes[2]
    project.nodes[2] = right.model_copy(update={"spring": (0.0, 0.0, SPRING, 0.0, 0.0, 0.0)})
    project.meta.name = "Beam on a spring"
    project.meta.display_units = UnitSystem.SI_MM_KN
    project.time_series.append(LinearTimeSeries(id=1, name="Ramp"))
    for number, (name, w) in enumerate((("D", DEAD), ("L", LIVE)), start=1):
        project.load_patterns.append(
            PlainLoadPattern(
                id=number,
                name=name,
                time_series_id=1,
                element_loads=[UniformElementLoad(element_id=e, wy=-w) for e in (1, 2)],
            )
        )
        project.analyses.append(StaticCase(id=number, name=name, pattern_ids=[number]))
    terms = [CombinationTerm(ref_id=1, factor=1.2), CombinationTerm(ref_id=2, factor=1.6)]
    project.combinations.append(LoadCombination(id=1, name="1.2D+1.6L", terms=terms))
    project.combinations.append(
        LoadCombination(
            id=2,
            name="Envelope",
            combination_type="Envelope",
            terms=[CombinationTerm(ref_id=1), CombinationTerm(ref_id=2, factor=-1.0)],
        )
    )
    return project, {case.id: run_case(project, case) for case in project.analyses}


def _midspan(w: float) -> float:
    """5 w L⁴ / 384 EI plus half the settlement of the spring, metres."""
    return 5 * w * SPAN**4 / (384 * 200e9 * 1e-4) + w * SPAN / 2 / SPRING / 2


def _report(project: Any, results: Any, **options: Any) -> str:
    from opensees_studio.services.report import build_report
    from opensees_studio.services.report_layout import ReportOptions

    chosen = ReportOptions(cover=False, contents=False, **options)
    return build_report(project, results, now=_NOW, options=chosen)


def _number(row: dict[str, str], column: str) -> float:
    """The value of the column that starts with ``column``, whatever its unit."""
    return float(next(v for k, v in row.items() if k.split(" [")[0] == column))


def _si(text: str, header: str) -> float:
    """A printed value in SI, by the unit its own header names (``M2 [kN·mm]``)."""
    value = float(text)
    for unit in header[header.index("[") + 1 : header.index("]")].split("·"):
        value *= _TO_SI[unit]
    return value


# ─────────────────────────── the report ───────────────────────────
def _static_report() -> list[Check]:
    project, results = _spring_beam()
    page = _report(project, results)
    peaks = printed.html_table(page, "Peak displacements")
    reactions = printed.html_table(page, "Final-step reactions")
    totals = printed.html_table(page, "Per case and combination")
    end = DEAD * SPAN / 2 / 1e3  # kN
    down = printed.record(peaks, "Component", Component="U3 [mm]")
    dead, both = (
        printed.record(totals, "Case or combination", Case_or_combination=name)
        for name in ("D", "1.2D+1.6L")
    )
    high, low = (
        printed.record(totals, "Case or combination", Case_or_combination="Envelope", Bound=bound)
        for bound in ("Max", "Min")
    )
    factored = (1.2 * DEAD + 1.6 * LIVE) * SPAN / 1e3

    def vertical(node: str) -> float:
        return _number(printed.record(reactions, "Node", Node=node), "F3")

    return [
        Check("Peak displacement, D", "mm", float(down["Peak"]), -1e3 * _midspan(DEAD), _PRINTED),
        Check("Reaction at the pin, D", "kN", vertical("N1"), end, _PRINTED),
        Check("Reaction at the spring, D", "kN", vertical("N3"), end, _PRINTED),
        Check("Sum of the reactions, D", "kN", vertical("Sum"), 2 * end, _PRINTED),
        Check("Total Fz, D", "kN", _number(dead, "Fz"), 2 * end, _PRINTED),
        Check(
            "Total My about the origin, D",
            "kN·mm",
            _number(dead, "My"),
            -end * SPAN * 1e3,
            _PRINTED,
        ),
        Check("Total Fz, 1.2D+1.6L", "kN", _number(both, "Fz"), factored, _PRINTED),
        Check("Total Fz, envelope of D and -L, Max", "kN", _number(high, "Fz"), 2 * end, _PRINTED),
        Check(
            "Total Fz, envelope of D and -L, Min",
            "kN",
            _number(low, "Fz"),
            -LIVE * SPAN / 1e3,
            _PRINTED,
        ),
    ]


def _unit_systems() -> list[Check]:
    from opensees_studio.core.units import UnitSystem, labels_for

    project, results = _spring_beam()
    checks = []
    for system in UnitSystem:
        page = _report(project, results, units=system.value)
        peaks = printed.html_table(page, "Peak displacements")
        down = next(row for row in peaks if row[0].startswith("U3"))
        totals = printed.html_table(page, "Per case and combination")
        dead = printed.record(totals, "Case or combination", Case_or_combination="D")
        force, moment = (next(k for k in dead if k.startswith(c)) for c in ("Fz", "My"))
        labels = labels_for(system)
        name = f"{labels.length}, {labels.force}"
        load = DEAD * SPAN
        checks += [
            Check(f"Displacement ({name})", "m", _si(down[1], down[0]), -_midspan(DEAD), _PRINTED),
            Check(f"Total Fz ({name})", "N", _si(dead[force], force), load, _PRINTED),
            Check(
                f"Total My ({name})", "N·m", _si(dead[moment], moment), -load * SPAN / 2, _PRINTED
            ),
        ]
    return checks


def _dynamic_report() -> list[Check]:
    from opensees_studio.core import ModalCase, ResponseSpectrum, ResponseSpectrumCase

    sa = 3.0
    project, m, k = shear_chain()
    project.spectra.append(
        ResponseSpectrum(id=1, name="Flat", periods=[0.01, 10.0], accelerations=[sa, sa])
    )
    modal = ModalCase(id=1, name="Modal", n_modes=2)
    spectrum = ResponseSpectrumCase(
        id=2, name="SRSS", modal_case_id=1, spectrum_id=1, direction=1, combination="SRSS"
    )
    project.analyses += [modal, spectrum]
    page = _report(project, {case.id: run_case(project, case) for case in project.analyses})
    modes = printed.html_table(page, "Modal results")
    parts = printed.html_table(page, "Modal contributions")
    totals = printed.html_table(page, "Per case and combination")
    checks = []
    shears = []
    root = math.sqrt(5.0)
    for mode, sign in ((1, -1.0), (2, 1.0)):
        omega = math.sqrt(k / m * (3 + sign * root) / 2)
        shape = (1 - sign * root) / 2  # (1, φ), so the modal mass is m (1 + φ)² / (1 + φ²)
        mass = m * (1 + shape) ** 2 / (1 + shape**2)
        shears.append(mass * sa)
        row = printed.record(modes, "Mode", Mode=str(mode))
        part = printed.record(parts, "Mode", Mode=str(mode))
        checks += [
            Check(f"Period T{mode}", "s", _number(row, "T"), 2 * math.pi / omega, _PRINTED * 2),
            Check(f"Frequency f{mode}", "Hz", _number(row, "f"), omega / 2 / math.pi, _PRINTED),
            # Three decimals of a ratio of 0.053.
            Check(f"Mass ratio, mode {mode}", "-", _number(part, "Mass ratio"), mass / 2 / m, 1e-3),
        ]
    peak = printed.record(totals, "Case or combination", Case_or_combination="SRSS", Bound="Max")
    checks.append(
        Check("Base shear, SRSS", "N", _number(peak, "Fx"), math.hypot(*shears), _PRINTED)
    )
    return checks


def _storey_report() -> list[Check]:
    from opensees_studio.core import NodalLoad, PlainLoadPattern, Storey

    low, high, stiffness = 10e3, 20e3, 200e9 * 1e-4
    project = frame_2d(
        [(0.0, 0.0), (0.0, 3.0), (0.0, 6.0)],
        restraints={1: (True, True, True)},
        area=1e-2,
        inertia=1e-4,
    )
    project.storeys += [
        Storey(id=number, name=f"Level {number}", elevation=3.0 * number) for number in (1, 2)
    ]
    # The base level is a storey in its own right.
    project.storeys.insert(0, Storey(id=3, name="Base level", elevation=0.0))
    pattern = PlainLoadPattern(
        id=1,
        name="H",
        time_series_id=1,
        nodal_loads=[
            NodalLoad(node_id=node, forces=(force, 0.0, 0.0, 0.0, 0.0, 0.0))
            for node, force in ((2, low), (3, high))
        ],
    )
    results = static(project, pattern)
    table = printed.html_table(_report(project, {1: results}), "Storey response")
    u1 = (high * 3.0**2 * (3 * 6.0 - 3.0) / 6 + low * 3.0**3 / 3) / stiffness
    u2 = (high * 6.0**3 / 3 + low * 3.0**2 * (3 * 6.0 - 3.0) / 6) / stiffness
    checks = []
    for name, disp, drift, shear in (
        ("Level 2", u2, (u2 - u1) / 3.0, high),
        ("Level 1", u1, u1 / 3.0, high + low),
    ):
        row = next(r for r in printed.records(table, "Storey") if r["Storey"] == name)
        checks += [
            Check(f"{name}: displacement", "m", _number(row, "UX"), disp, _PRINTED),
            Check(f"{name}: drift ratio", "-", _number(row, "Drift X"), drift, _PRINTED),
            Check(f"{name}: shear", "N", abs(_number(row, "Shear X")), shear, _PRINTED),
        ]
    return checks


def _wide_flange_flexure(span: float) -> float:
    """φMn of the W18x50 of D-05 with Lb = ``span``, by F2-3 and F2-4 with Cb = 1.136 (kip·in)."""
    sx, rts, j, ho = 88.9, 1.98, 1.24, 17.4  # the Manual's values
    slenderness = (span / rts) ** 2
    critical = (
        1.136
        * math.pi**2
        * 29000.0
        / slenderness
        * math.sqrt(1 + 0.078 * j / (sx * ho) * slenderness)
    )
    return 0.9 * critical * sx


def _design_report() -> list[Check]:
    from opensees_studio.core.design.settings import (
        ConcreteDesign,
        DesignSettings,
        SteelMemberDesign,
    )

    project, _, _member, span, w = aisc_beam_parts()
    project.design = DesignSettings(members=[SteelMemberDesign(element_id=1)])
    page = _report(project, {1: run_case(project, project.analyses[0])})
    steel = next(r for r in printed.html_tables(page) if r and r[0][:2] == ["Element", "Shape"])
    beam = printed.record(steel, "Element", Element="B1")
    moment = w * span**2 / 8

    concrete = aci_beam_project()
    concrete.design = DesignSettings(concrete=ConcreteDesign(code="ACI 318-19"))
    case = concrete.analyses[0]
    page = _report(concrete, {case.id: run_case(concrete, case)})
    member = printed.record(printed.html_table(page, "Design checks"), "Element", Element="B1")
    depth = ACI_H - ACI_COVER
    block = ACI_AS * ACI_FY / (0.85 * ACI_FC * ACI_B)
    capacity = 0.9 * ACI_AS * ACI_FY * (depth - block / 2)
    return [
        Check(
            "Steel beam: governing ratio",
            "-",
            float(beam["Ratio"]),
            moment / _wide_flange_flexure(span),
            5e-3,
        ),
        Check(
            "Concrete beam: governing ratio",
            "-",
            float(member["Ratio"]),
            abs(ACI_W) * ACI_SPAN**2 / 8 / capacity,
            1e-2,
        ),
    ]


def _report_formats() -> list[Check]:
    from opensees_studio.services.report_docx import docx_bytes

    project, results = _spring_beam()
    english = printed.html_tables(_report(project, results))
    checks = []
    for language, name in (("en", "English"), ("es", "Spanish")):
        page = _report(project, results, language=language)
        word = printed.docx_tables(docx_bytes(page, language=language))
        for kind, tables in (("HTML", printed.html_tables(page)), ("Word", word)):
            equal, total = printed.same_numbers(english, tables)
            checks.append(Check(f"{name}, {kind}: cells that agree", "-", equal, total, 0.0))
    return checks


# ─────────────────────────── the calculation memory ───────────────────────────
def _aisc_memory_check() -> list[Check]:
    """The calculation memory of the D-05 beam keeps every limit state."""
    from opensees_studio.services.calc_memory import build_member_memory

    project, report, member, _span, _w = aisc_beam_parts()
    page = build_member_memory(project, report, language="en", fmt="html")
    limit_states = sum(1 for check in member.checks if f">{check.name}</td>" in page)
    steps = sum(
        1 for check in member.checks for step in check.steps if f">{step.label}</td>" in page
    )
    return [
        Check(
            "Limit states printed in the member sheet",
            "-",
            limit_states,
            len(member.checks),
            0.0,
        ),
        Check(
            "Calculation steps printed",
            "-",
            steps,
            sum(len(check.steps) for check in member.checks),
            0.0,
        ),
        Check(
            "Governing ratio printed",
            "-",
            1.0 if f"{member.ratio:.4g}" in page else 0.0,
            1.0,
            0.0,
        ),
    ]


def _memory_by_hand() -> list[Check]:
    from opensees_studio.services.calc_memory import build_member_memory

    project, report, _member, span, w = aisc_beam_parts()
    page = build_member_memory(project, report)
    lengths = printed.html_table(page, "Length")
    limits = printed.html_table(page, "Limit states")
    flexure = next(r for r in limits if r[0] == "Major flexure")
    shear = next(r for r in limits if r[0] == "Major shear")
    slenderness = next(r for r in lengths if r[1] == "Ky Ly / ry")
    moment, capacity = w * span**2 / 8, _wide_flange_flexure(span)
    return [
        Check("Slenderness Ky Ly / ry", "-", float(slenderness[3]), span / 1.65, _PRINTED),
        Check("Moment demand", "kip·in", float(flexure[2]), moment, _PRINTED),
        # Cb from the diagram, and the shape's own ho and rts.
        Check("φMn", "kip·in", float(flexure[3]), capacity, 5e-3),
        Check("Flexure ratio", "-", float(flexure[4]), moment / capacity, 5e-3),
        # The shear at the support, not the zero of midspan where the member governs.
        Check("Shear demand", "kip", float(shear[2]), w * span / 2, _PRINTED),
        Check("φVn", "kip", float(shear[3]), 0.6 * 50.0 * 18.0 * 0.355, _PRINTED),
        Check(
            "Shear ratio",
            "-",
            float(shear[4]),
            w * span / 2 / (0.6 * 50.0 * 18.0 * 0.355),
            _PRINTED * 10,
        ),
    ]


def _memory_formats() -> list[Check]:
    from opensees_studio.services.calc_memory import build_member_memory, odt_bytes

    project, report, member, _span, _w = aisc_beam_parts()
    page = build_member_memory(project, report)
    reference = printed.html_tables(page)
    # What each limit state and step holds, in the order of the memory.
    limits = printed.html_table(page, "Limit states")[1:]
    held: list[tuple[list[str], tuple[float, ...]]] = [
        (row[2:5], (c.demand, c.capacity, c.ratio))
        for row, c in zip(limits, member.checks, strict=True)
    ]
    tables = reference[-sum(1 for c in member.checks if c.steps) :]
    for table, check in zip(tables, [c for c in member.checks if c.steps], strict=True):
        held += [
            ([row[3]], (step.value,))
            for row, step in zip(table[1:], check.steps, strict=True)
            if step.value is not None
        ]
    cells = [(float(t), v) for texts, values in held for t, v in zip(texts, values, strict=True)]
    # Three decimals of a ratio of 0.1 are 5e-3 of it.
    right = sum(
        math.isclose(text, value, rel_tol=_PRINTED * 10, abs_tol=0.0) for text, value in cells
    )
    checks = [Check("Values printed as computed", "-", right, len(cells), 0.0)]
    # Only the HTML and OpenDocument covers differ in being a table or a list.
    body = reference[1:]
    for language, name in (("en", "English"), ("es", "Spanish")):

        def text(fmt: Any, language: Any = language) -> str:
            return build_member_memory(project, report, language=language, fmt=fmt)

        for kind, found in (
            ("HTML", printed.html_tables(text("html"))[1:]),
            ("Markdown", printed.markdown_tables(text("markdown"))),
            ("LaTeX", printed.latex_tables(text("latex"))),
            ("OpenDocument", printed.odt_tables(odt_bytes(project, report, language=language))),  # type: ignore[arg-type]
        ):
            equal, total = printed.same_numbers(body, found)
            checks.append(Check(f"{name}, {kind}: cells that agree", "-", equal, total, 0.0))
    return checks


# ─────────────────────────── the results workbook ───────────────────────────
def _workbook() -> tuple[Any, dict[int, Any], dict[str, dict[str, printed.Rows]]]:
    from opensees_studio.services.results_workbook import evaluate_combinations, workbook_sheets
    from opensees_studio.services.workbook import ods_bytes, xlsx_bytes

    project, results = _spring_beam()
    combinations, left_out = evaluate_combinations(project, results)
    sheets = workbook_sheets(project, results, combinations, left_out=left_out, now=_NOW)
    files = {
        "xlsx": printed.xlsx_sheets(xlsx_bytes(sheets)),
        "ods": printed.ods_sheets(ods_bytes(sheets)),
    }
    return project, results, files


def _workbook_by_hand() -> list[Check]:
    _project, _results, files = _workbook()
    book, first = files["xlsx"], "Case or combination"
    factored = 1.2 * DEAD + 1.6 * LIVE
    name = {"Case_or_combination": "1.2D+1.6L"}
    middle = printed.record(book["Displacements"], first, **name, Node="2")
    spring = printed.record(book["Reactions"], first, **name, Node="3")
    total = printed.record(book["Reaction totals"], first, **name)
    moment = printed.record(book["Element forces"], first, **name, Element="1", Component="M j")
    weight = printed.records(book["Quantities"], "Material kind")[0]
    return [
        Check("Midspan displacement", "mm", _number(middle, "U3"), -1e3 * _midspan(factored), 1e-9),
        Check("Reaction at the spring", "kN", _number(spring, "F3"), factored * SPAN / 2e3, 1e-9),
        Check("Total Fz", "kN", _number(total, "Fz"), factored * SPAN / 1e3, 1e-9),
        Check("Total My", "kN·mm", _number(total, "My"), -factored * SPAN**2 / 2, 1e-9),
        Check("Midspan moment", "kN·mm", float(moment["Value"]), factored * SPAN**2 / 8, 1e-9),
        Check("Steel mass", "kg", float(weight["Mass [kg]"]), 1e-2 * SPAN * 7850.0, 1e-9),
    ]


def _workbook_complete() -> list[Check]:
    _project, results, files = _workbook()
    first = "Case or combination"
    checks = []
    for kind, book in files.items():
        right = total = 0

        def compare(row: dict[str, str], columns: list[str], values: Any) -> None:
            nonlocal right, total
            for column, value in zip(columns, values, strict=True):
                total += 1
                # mm and kN by definition; a rotation has no unit to convert.
                scale = {"U": 1e3, "R": 1.0, "F": 1e-3, "M": 1.0}[column[0]]
                right += math.isclose(
                    _number(row, column), float(value) * scale, rel_tol=1e-12, abs_tol=1e-300
                )

        for case_id, case in ((1, "D"), (2, "L")):
            result = results[case_id]
            for node, history in result.node_disp.items():
                row = printed.record(
                    book["Displacements"], first, Case_or_combination=case, Node=str(node)
                )
                compare(row, ["U1", "U3", "R2"], history[-1])
            for node in (1, 3):
                row = printed.record(
                    book["Reactions"], first, Case_or_combination=case, Node=str(node)
                )
                compare(row, ["F1", "F3", "M2"], result.node_reaction[node][-1])
            for element, history in result.element_forces.items():
                for k, component in enumerate(("N i", "V i", "M i", "N j", "V j", "M j")):
                    row = printed.record(
                        book["Element forces"],
                        first,
                        Case_or_combination=case,
                        Element=str(element),
                        Component=component,
                    )
                    scale = 1.0 if component[0] == "M" else 1e-3
                    total += 1
                    right += math.isclose(
                        float(row["Value"]),
                        float(history[-1][k]) * scale,
                        rel_tol=1e-12,
                        abs_tol=1e-300,
                    )
        checks.append(Check(f"{kind}: values equal to the results", "-", right, total, 0.0))
    equal, cells = printed.same_numbers(list(files["xlsx"].values()), list(files["ods"].values()))
    checks.append(Check("Cells that agree, .xlsx and .ods", "-", equal, cells, 0.0))
    return checks


_BEAM = (
    "Beam of 6 m, EI = 20 MN·m², pinned at one end and on a vertical spring of 5 MN/m at the "
    "other, with D = 20 and L = 10 kN/m."
)

REPORT: list[Case] = [
    Case(
        "R-01",
        "Static results in the report",
        "Reports, HTML",
        "5wL⁴/384EI plus half the settlement of the spring, wL/2 at each end, and the statics "
        "of the whole beam.",
        f"{_BEAM} The model is in N and m and the report in kN and mm.",
        _static_report,
        source=(),
    ),
    Case(
        "R-02",
        "The same report in every unit system",
        "Reports, units",
        "Each number, converted to SI with the unit printed in its own header, is the value "
        "of R-01. 1 in = 0.0254 m and 1 kip = 4448.2216152605 N.",
        _BEAM,
        _unit_systems,
        source=(),
    ),
    Case(
        "R-03",
        "Modal and response spectrum results in the report",
        "Reports, HTML",
        "The closed form of V-32: ω² = (3 ∓ √5)/2 k/m, modal masses and the SRSS base shear.",
        "Two masses of 20 t on two springs of 8 MN/m, flat spectrum Sa = 3 m/s².",
        _dynamic_report,
        source=(),
    ),
    Case(
        "R-04",
        "Storey response in the report",
        "Reports, HTML",
        "Cantilever with two loads: displacements P a²(3x - a)/6EI, drift between levels and "
        "the loads above each storey.",
        "Column of two storeys of 3 m, EI = 20 MN·m², 10 kN at the first level and 20 kN at "
        "the second.",
        _storey_report,
        source=(),
    ),
    Case(
        "R-05",
        "Design ratios in the report",
        "Reports, design",
        "wL²/8 over φMn: F2-3 and F2-4 with Cb = 1.136 for the steel beam, the rectangular "
        "stress block for the concrete one.",
        "The beams of D-05 (W18X50) and D-15 (300 x 500 mm), each in its own report.",
        _design_report,
        source=(
            Citation(AISC_360_16, item="Equations F2-3 and F2-4", page="16.1-47", checked=READ),
        ),
    ),
    Case(
        "R-06",
        "The report in Word and in Spanish",
        "Reports, formats",
        "Every table cell with a number holds the same numbers as the English HTML page.",
        "The report of R-01.",
        _report_formats,
        source=(),
    ),
]

MEMORY: list[Case] = [
    Case(
        "D-06",
        "Calculation memory of the D-05 beam",
        "Design, AISC 360-22",
        "Every limit state and calculation step of the member check appears in the memory.",
        "The D-05 beam, rendered as the English HTML calculation memory.",
        _aisc_memory_check,
        source=(),
    ),
    Case(
        "R-07",
        "Numbers of the calculation memory, by hand",
        "Reports, calculation memory",
        "KL/r, wL²/8 and φMn by F2-3 and F2-4 with Cb = 1.136 at midspan; wL/2 and "
        "φVn = 0.6 Fy d tw at the support.",
        "The D-05 beam.",
        _memory_by_hand,
        source=(
            Citation(AISC_360_16, item="Equations F2-3 and F2-4", page="16.1-47", checked=READ),
        ),
    ),
    Case(
        "R-08",
        "Calculation memory in four formats and two languages",
        "Reports, calculation memory",
        "Demand, capacity, ratio and every step are the values of the check, and each cell "
        "with a number is the same in every format and language.",
        "The D-05 beam as HTML, Markdown, LaTeX and OpenDocument, in English and Spanish.",
        _memory_formats,
        source=(),
    ),
]

WORKBOOK: list[Case] = [
    Case(
        "R-09",
        "Results workbook of a combination, by hand",
        "Reports, workbook",
        "The closed forms of R-01 for 1.2D + 1.6L, wL²/8 and the mass A L 7850 kg/m³. The "
        "workbook keeps every digit, so nothing is allowed for rounding.",
        f"{_BEAM} Read from the .xlsx file.",
        _workbook_by_hand,
        source=(),
    ),
    Case(
        "R-10",
        "Results workbook against the stored results",
        "Reports, workbook",
        "Every displacement, reaction and element force of the cases, converted here.",
        "The workbook of R-09, read from the .xlsx and from the .ods file.",
        _workbook_complete,
        source=(),
    ),
]

CASES: list[Case] = [*REPORT, *MEMORY, *WORKBOOK]
