"""The catalogue of verification cases, how it is run and how it is written.

A new case goes in the module of its section; a new subject (a material, a kind
of analysis) is a :class:`Section` here. A section without cases stays in the
list on purpose: the manual says what is not verified in it yet.
"""

from __future__ import annotations

from dataclasses import dataclass

from opensees_studio.services.verification import (
    design_cold_formed,
    design_composite,
    design_concrete,
    design_concrete_hinges,
    design_foundations,
    design_masonry,
    design_steel,
    design_steel_joints,
    design_steel_seismic,
    design_walls,
    dynamic_linear,
    dynamic_nonlinear,
    reports,
    static_linear,
    static_nonlinear,
)
from opensees_studio.services.verification.base import Case, Check, Outcome
from opensees_studio.services.verification.models import file_names

#: Relative errors below this are printed as "< 1e-6" (and are noise).
_NOISE = 1e-6


@dataclass(frozen=True)
class Section:
    """One row of the coverage table: a kind of analysis, a design material or the reports."""

    number: str
    area: str
    """``Analysis``, ``Design`` or ``Reports``."""
    title: str
    covers: str
    cases: tuple[Case, ...] = ()

    @property
    def anchor(self) -> str:
        return f"section-{self.number.lower()}"


SECTIONS: tuple[Section, ...] = (
    Section(
        "A1",
        "Analysis",
        "Linear static",
        "Beams, trusses, shells, settlement, temperature, influence lines, staged construction, "
        "chained cases and load combinations",
        tuple(static_linear.CASES),
    ),
    Section(
        "A2",
        "Analysis",
        "Nonlinear static",
        "P-Δ, buckling, large rotation, snap-through, plastic collapse, tension-only braces, "
        "creep and shrinkage",
        tuple(static_nonlinear.CASES),
    ),
    Section(
        "A3",
        "Analysis",
        "Linear dynamic",
        "Modes, damping, harmonic and ground motion histories, response spectra",
        tuple(dynamic_linear.CASES),
    ),
    Section(
        "A4",
        "Analysis",
        "Nonlinear dynamic",
        "Yielding, friction and large displacements in time, energy balance",
        tuple(dynamic_nonlinear.CASES),
    ),
    Section(
        "D1",
        "Design",
        "Structural steel",
        "AISC 360 members and connections, AISC 341 braced frames, end plates and plate shear walls, "
        "flange plates, gussets and HSS joints",
        (*design_steel.CASES, *design_steel_seismic.CASES, *design_steel_joints.CASES),
    ),
    Section(
        "D2",
        "Design",
        "Reinforced concrete",
        "ACI 318 beam, column, torsion, slenderness, special and ordinary walls, coupling beams "
        "and flat plate",
        (*design_concrete.CASES, *design_concrete_hinges.CASES, *design_walls.CASES),
    ),
    Section(
        "D3",
        "Design",
        "Cold-formed steel",
        "AISI S100 section properties and Direct Strength Method, AISI S310 deck diaphragms",
        tuple(design_cold_formed.CASES),
    ),
    Section(
        "D4",
        "Design",
        "Masonry",
        "TMS 402 reinforced walls, simplified method of RNC-07",
        tuple(design_masonry.CASES),
    ),
    Section(
        "D5",
        "Design",
        "Composite steel and concrete",
        "AISC 360 Chapter I beams, AISC Design Guide 11 vibration, SJI joists",
        tuple(design_composite.CASES),
    ),
    Section(
        "D6",
        "Design",
        "Foundations and base plates",
        "AISC Design Guide 1 base plates, ACI 318 footing and pile",
        tuple(design_foundations.CASES),
    ),
    Section(
        "R1",
        "Reports",
        "Model and results report",
        "Static, modal, spectrum, storey and design results, units, Word and Spanish",
        tuple(reports.REPORT),
    ),
    Section(
        "R2",
        "Reports",
        "Calculation memory",
        "Limit states and steps, four formats, two languages",
        tuple(reports.MEMORY),
    ),
    Section(
        "R3",
        "Reports",
        "Results workbook",
        "Every displacement, reaction and force in .xlsx and .ods, combinations, quantities",
        tuple(reports.WORKBOOK),
    ),
)

CASES: list[Case] = [case for section in SECTIONS for case in section.cases]


def run_all(cases: list[Case] | None = None) -> list[Outcome]:
    outcomes = []
    for case in cases or CASES:
        try:
            outcomes.append(Outcome(case, case.run()))
        except Exception as exc:  # a case that cannot run is a failed case, not a crash
            outcomes.append(Outcome(case, error=f"{type(exc).__name__}: {exc}"))
    return outcomes


def _value(x: float, reference: float) -> str:
    # What should be zero is noise, and noise differs between processors.
    return "0" if reference == 0.0 and abs(x) < _NOISE else f"{x:.6g}"


def _error(check: Check) -> str:
    return f"< {_NOISE:.0e}" if check.error < _NOISE else f"{check.error:.1e}"


def _worst(outcomes: list[Outcome]) -> str:
    checks = [check for outcome in outcomes for check in outcome.checks]
    return _error(max(checks, key=lambda c: c.error)) if checks else "—"


def _verdict(outcomes: list[Outcome]) -> str:
    return "✅ pass" if all(o.passed for o in outcomes) else "❌ fail"


def _coverage(outcomes: list[Outcome]) -> list[str]:
    """The table of sections: how much of each subject has a case, and the worst error."""
    lines = [
        "## Coverage",
        "",
        "| Section | Area | Subject | Covers | Cases | Quantities | Max. error | Verdict |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for section in SECTIONS:
        mine = [o for o in outcomes if o.case in section.cases]
        if not mine:
            lines.append(
                f"| {section.number} | {section.area} | {section.title} | {section.covers} "
                "| 0 | 0 | — | ⏳ no case yet |"
            )
            continue
        quantities = sum(len(o.checks) for o in mine)
        lines.append(
            f"| [{section.number}](#{section.anchor}) | {section.area} | {section.title} "
            f"| {section.covers} | {len(mine)} | {quantities} | {_worst(mine)} "
            f"| {_verdict(mine)} |"
        )
    if all(section.cases for section in SECTIONS):
        return lines
    return [
        *lines,
        "",
        "*No case yet* means that the subject has no case in this manual, not that it is",
        "untested: the unit tests of the repository compare it with published examples, and",
        "the [SEAOC validation](validation/seaoc.md) rebuilds whole buildings.",
    ]


def _section_table(outcomes: list[Outcome]) -> list[str]:
    lines = [
        "| Case | Title | Group | Max. error | Verdict |",
        "|---|---|---|---|---|",
    ]
    for outcome in outcomes:
        case = outcome.case
        lines.append(
            f"| [{case.key}](#{case.key.lower()}) | {case.title} | {case.group} "
            f"| {_worst([outcome])} | {_verdict([outcome])} |"
        )
    return lines


def _source(case: Case) -> list[str]:
    if not case.source:
        return [
            "**Source.** Derived here from the principles named above; no publication is cited."
        ]
    if len(case.source) == 1:
        return [f"**Source.** {case.source[0].text}"]
    return ["**Source.**", "", *(f"- {citation.text}" for citation in case.source)]


def _open_it(case: Case) -> list[str]:
    """Links to the files of the case and where the application shows each quantity."""
    names = file_names(case)
    if not names:
        return []
    links = [
        f"[{name}](../examples/verification/{name})" + (f" ({label})" if label else "")
        for name, label in zip(names, case.models, strict=True)
    ]
    return ["", f"**Open it.** {', '.join(links)}.", "", f"**Where to read it.** {case.read}."]


def _case(outcome: Outcome) -> list[str]:
    case = outcome.case
    lines = [
        "",
        f'<a id="{case.key.lower()}"></a>',
        "",
        f"### {case.key} — {case.title}",
        "",
        f"**Model.** {case.model}",
        "",
        f"**Reference.** {case.reference}",
        "",
        *_source(case),
        *_open_it(case),
        "",
    ]
    if outcome.error:
        return [*lines, f"**Could not run:** `{outcome.error}`"]
    lines += [
        "| Quantity | Unit | OpenSees Studio | Reference | Rel. error | Tolerance | |",
        "|---|---|---|---|---|---|---|",
    ]
    for check in outcome.checks:
        mark = "✅" if check.passed else "❌"
        lines.append(
            f"| {check.quantity} | {check.unit} | {_value(check.computed, check.reference)} | "
            f"{_value(check.reference, check.reference)} | {_error(check)} | {check.tolerance:.0e} | {mark} |"
        )
    return lines


def _how_to_check(outcomes: list[Outcome]) -> list[str]:
    cases = [o.case for o in outcomes]
    cited = [case for case in cases if case.source]
    pending = [case for case in cited if not all(c.checked for c in case.source)]
    return [
        "## How to check a case yourself",
        "",
        "Every analysis case, and the design cases that start from an analysis, come with",
        "their models in [examples/verification](../examples/verification): open the file",
        "of the case (File → Open), press Run and compare what *Where to read it* names with",
        "the table of the case. A joint is `N` and its number, a member `B` and its number.",
        "",
        f"{len(cited)} of the {len(cases)} cases cite a publication; the others are closed forms,",
        "independent computations or statics that can be derived by hand. Each citation says how",
        "it was confirmed: read in the publication, or through another published verification",
        "that cites it. A citation that nobody has compared with the publication yet says",
        f"so (⚠️): {', '.join(case.key for case in pending) or 'none'}.",
        "",
    ]


def render(outcomes: list[Outcome]) -> str:
    """The manual as Markdown: the coverage table, then every section and its cases."""
    passed = sum(o.passed for o in outcomes)
    lines = [
        "# Verification Manual",
        "",
        "<!-- Generated by tools/verification_manual.py. Do not edit by hand:",
        "     run `python tools/verification_manual.py --write` instead. -->",
        "",
        "Each case below is a small model built with the public `core` API and solved",
        "by the same `OpenSeesRunner` the application uses. The computed values are",
        "compared with a closed-form or published reference, or with a solution computed",
        "independently; the relative error must stay within the tolerance shown. CI",
        "regenerates this file and fails when a tolerance is exceeded or the file is out",
        "of date (`tests/integration/test_verification_manual.py`).",
        "",
        "Units are SI (m, N, kg, s) for the V cases and D-15; the R cases name theirs. The other D (design) cases",
        "keep the units of their publication, mostly kips and inches. Errors below 1e-6 are floating-point noise",
        "and are printed as `< 1e-6`.",
        "",
        f"**{passed} of {len(outcomes)} cases pass.**",
        "",
        *_how_to_check(outcomes),
        *_coverage(outcomes),
    ]
    for section in SECTIONS:
        mine = [o for o in outcomes if o.case in section.cases]
        if not mine:
            continue
        lines += [
            "",
            f'<a id="{section.anchor}"></a>',
            "",
            f"## {section.number} — {section.area}: {section.title.lower()}",
            "",
            *_section_table(mine),
        ]
        for outcome in mine:
            lines += _case(outcome)
    return "\n".join(lines) + "\n"
