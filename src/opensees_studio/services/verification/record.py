"""The certificate of a verification run: what was compared, where and with what result.

Help → Verify Calculations solves the cases of the Verification Manual on the
user's computer (:func:`run_record`, in the analysis child process) and
:func:`certificate` prints the outcome as an HTML page for the PDF writer, with
the version of the program, the solver, the system and the date.
"""

from __future__ import annotations

import datetime as _dt
import html
import platform
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from opensees_studio import __version__
from opensees_studio.core.number_format import format_number
from opensees_studio.services.verification.base import Case, Check
from opensees_studio.services.verification.manual import SECTIONS
from opensees_studio.services.verification.spanish import named

MANUAL_URL = "https://github.com/marcel1983/opensees-studio/blob/main/docs/verification-manual.md"
#: Relative errors below this are floating-point noise.
_NOISE = 1e-6


@dataclass(frozen=True)
class CaseRecord:
    """The outcome of one case, as it travels from the child process."""

    key: str
    title: str
    checks: tuple[Check, ...] = ()
    error: str = ""
    """Why the case could not be solved, when it could not."""

    @property
    def passed(self) -> bool:
        return not self.error and all(check.passed for check in self.checks)

    @property
    def worst(self) -> Check | None:
        """The check nearest to its tolerance, or furthest over it."""
        return max(
            self.checks,
            key=lambda c: c.error / c.tolerance if c.tolerance else float(not c.passed),
            default=None,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "title": self.title,
            "error": self.error,
            "checks": [
                [c.quantity, c.unit, float(c.computed), float(c.reference), float(c.tolerance)]
                for c in self.checks
            ],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CaseRecord:
        return cls(
            key=str(data["key"]),
            title=str(data["title"]),
            checks=tuple(Check(*row) for row in data["checks"]),
            error=str(data["error"]),
        )


@dataclass
class VerificationRecord:
    """A whole run. ``total`` is what was asked for; a run that stopped has fewer cases."""

    total: int
    version: str = __version__
    solver: str = ""
    system: str = ""
    date: _dt.datetime = field(default_factory=lambda: _dt.datetime.now().astimezone())
    cases: list[CaseRecord] = field(default_factory=list)

    @property
    def passed(self) -> int:
        return sum(case.passed for case in self.cases)

    @property
    def complete(self) -> bool:
        return len(self.cases) == self.total

    @property
    def ok(self) -> bool:
        """Every case was solved and is within its tolerance."""
        return self.complete and self.passed == self.total


def system_name() -> str:
    """The operating system and the processor family (no name of the computer or the user)."""
    return f"{platform.system()} {platform.release()} ({platform.machine()})"


def all_cases() -> list[Case]:
    return [case for section in SECTIONS for case in section.cases]


def find_cases(keys: Iterable[str]) -> list[Case]:
    """The cases with these keys (``"V-01"``), all of them when there is none."""
    cases = all_cases()
    wanted = list(keys)
    known = {case.key: case for case in cases}
    if unknown := [key for key in wanted if key not in known]:
        raise ValueError(f"No verification case {', '.join(unknown)}.")
    return [known[key] for key in wanted] if wanted else cases


def run_case_record(case: Case) -> CaseRecord:
    """Solve one case. A case that cannot run is a failed case, not an error."""
    try:
        return CaseRecord(case.key, case.title, tuple(case.run()))
    except Exception as exc:
        return CaseRecord(case.key, case.title, error=f"{type(exc).__name__}: {exc}")


def run_record(
    cases: Iterable[Case], on_case: Callable[[CaseRecord], None] | None = None
) -> list[CaseRecord]:
    """Solve ``cases`` in order, handing each outcome over as it comes."""
    records = []
    for case in cases:
        records.append(run_case_record(case))
        if on_case is not None:
            on_case(records[-1])
    return records


# ─────────────────────────── as text ───────────────────────────
def error_text(check: Check) -> str:
    """The relative error in percent; the absolute one when the reference is zero."""
    return _share(check, check.error)


def tolerance_text(check: Check) -> str:
    return _share(check, check.tolerance)


def value_text(value: float, check: Check) -> str:
    """A computed value; noise beside a reference of zero shows as zero."""
    noise = check.reference == 0.0 and abs(value) < _NOISE
    return "0" if noise else format_number(value)


def _share(check: Check, value: float) -> str:
    if check.reference == 0.0:
        return format_number(value)
    percent = 100.0 * value
    if percent >= 1e-4:  # four decimals read better than 7.26e-2 %
        percent = round(percent, 4)
        return f"{format_number(percent, 4 if percent < 0.1 else 3)} %"
    return f"{format_number(percent, 1)} %"


_LABELS = {
    "title": ("Verification certificate", "Constancia de verificación"),
    "intro": (
        "OpenSees Studio solved the cases of its Verification Manual on this computer and "
        "compared the results with closed-form, published or independently computed "
        "solutions. A case passes when every quantity is within its tolerance.",
        "OpenSees Studio resolvió en esta computadora los casos de su Manual de Verificación "
        "y comparó los resultados con soluciones exactas, publicadas o calculadas de forma "
        "independiente. Un caso pasa cuando cada cantidad está dentro de su tolerancia.",
    ),
    "version": ("Program version", "Versión del programa"),
    "solver": ("Solver", "Motor de cálculo"),
    "system": ("System", "Sistema"),
    "date": ("Date and time", "Fecha y hora"),
    "result": ("Result", "Resultado"),
    "all": ("{passed} of {total} cases pass", "Pasan {passed} de {total} casos"),
    "stopped": (
        "The run stopped after {done} of {total} cases: this certificate is not complete.",
        "La corrida se detuvo después de {done} de {total} casos: esta constancia no está "
        "completa.",
    ),
    "summary": ("Summary", "Resumen"),
    "section": ("Section", "Sección"),
    "cases": ("Cases", "Casos"),
    "passing": ("Pass", "Pasan"),
    "detail": ("Cases and quantities", "Casos y cantidades"),
    "quantity": ("Quantity", "Cantidad"),
    "unit": ("Unit", "Unidad"),
    "computed": ("Computed", "Calculado"),
    "reference": ("Reference", "Referencia"),
    "error": ("Error", "Error"),
    "tolerance": ("Tolerance", "Tolerancia"),
    "source": ("Source", "Fuente"),
    "derived": (
        "closed form or independent calculation described in the manual",
        "solución exacta o cálculo independiente descrito en el manual",
    ),
    "pass": ("pass", "pasa"),
    "fail": ("FAIL", "NO PASA"),
    "not_solved": ("The case could not be solved", "El caso no se pudo resolver"),
    "note": (
        "The model, the reference and the sources of each case are in the Verification "
        "Manual: {url}. This page covers the cases listed in it. It does not replace the "
        "review of a design by the engineer of record.",
        "El modelo, la referencia y las fuentes de cada caso están en el Manual de "
        "Verificación: {url}. Esta página cubre los casos que enumera. No reemplaza la "
        "revisión de un diseño por el ingeniero responsable.",
    ),
}


def label(key: str, language: str) -> str:
    english, spanish = _LABELS[key]
    return spanish if language == "es" else english


_STYLE = (
    "<style>body{font-family:Arial,sans-serif;font-size:9pt}"
    "h1{font-size:16pt}h2{font-size:12pt}h3{font-size:10pt}"
    "th{background:#eee;text-align:left}td,th{padding:2px 5px}"
    ".fail{color:#b00020;font-weight:bold}.note{color:#555}</style>"
)


def _table(header: list[str], rows: list[list[str]], numeric_from: int = 1) -> str:
    """Cells are HTML already; the columns from ``numeric_from`` on are aligned right."""

    def cell(tag: str, column: int, text: str) -> str:
        align = " align='right'" if column >= numeric_from else ""
        return f"<{tag}{align}>{text}</{tag}>"

    head = "".join(cell("th", i, text) for i, text in enumerate(header))
    body = "".join(
        "<tr>" + "".join(cell("td", i, text) for i, text in enumerate(row)) + "</tr>"
        for row in rows
    )
    return (
        "<table border='1' cellspacing='0' width='100%'>"
        f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"
    )


def _case_html(record: CaseRecord, case: Case | None, language: str) -> list[str]:
    def say(key: str) -> str:
        return html.escape(label(key, language))

    verdict = say("pass") if record.passed else f"<span class='fail'>{say('fail')}</span>"
    out = [
        f"<h3>{html.escape(record.key)} · {html.escape(named(record.title, language))}: "
        f"{verdict}</h3>"
    ]
    if record.error:
        out.append(f"<p class='fail'>{say('not_solved')}: {html.escape(record.error)}</p>")
    else:
        rows = []
        for check in record.checks:
            unit = html.escape(check.unit)
            row = [
                html.escape(named(check.quantity, language)),
                "" if unit == "-" else unit,
                value_text(check.computed, check),
                format_number(check.reference),
                html.escape(error_text(check)),
                html.escape(tolerance_text(check)),
            ]
            if not check.passed:
                row = [f"<span class='fail'>{text}</span>" for text in row]
            rows.append(row)
        header = ["quantity", "unit", "computed", "reference", "error", "tolerance"]
        out.append(_table([say(key) for key in header], rows))
    sources = "; ".join(c.place.replace("*", "") for c in case.source) if case else ""
    out.append(f"<p class='note'>{say('source')}: {html.escape(sources) or say('derived')}.</p>")
    return out


def certificate(record: VerificationRecord, language: str = "en") -> str:
    """The run as an HTML page: the program, the summary by section and every quantity."""

    def say(key: str, **values: Any) -> str:
        return html.escape(label(key, language).format(**values))

    total = say("all", passed=record.passed, total=record.total)
    by_key = {case.key: case for case in record.cases}
    out = [
        f"<!doctype html><html><head><meta charset='utf-8'>{_STYLE}</head><body>",
        f"<h1>{say('title')}</h1><p>{say('intro')}</p>",
        _table(
            [say("result"), total if record.ok else f"<span class='fail'>{total}</span>"],
            [
                [say("version"), html.escape(f"OpenSees Studio {record.version}")],
                [say("solver"), html.escape(record.solver)],
                [say("system"), html.escape(record.system)],
                [say("date"), record.date.strftime("%Y-%m-%d %H:%M (UTC%z)")],
            ],
            numeric_from=2,
        ),
    ]
    if not record.complete:
        stopped = say("stopped", done=len(record.cases), total=record.total)
        out.append(f"<p class='fail'>{stopped}</p>")
    rows = []
    detail = []
    for section in SECTIONS:
        mine = [(case, by_key[case.key]) for case in section.cases if case.key in by_key]
        if not mine:
            continue
        name = f"{named(section.area, language)}: {named(section.title, language)}"
        passed = sum(found.passed for _case, found in mine)
        count = str(passed) if passed == len(mine) else f"<span class='fail'>{passed}</span>"
        rows.append([f"{section.number} · {html.escape(name)}", str(len(mine)), count])
        detail.append(f"<h2>{section.number} · {html.escape(name)}</h2>")
        for case, found in mine:
            detail += _case_html(found, case, language)
    out += [
        f"<h2>{say('summary')}</h2>",
        _table([say("section"), say("cases"), say("passing")], rows),
        f"<p class='note'>{say('note', url=MANUAL_URL)}</p>",
        *detail,
        "</body></html>",
    ]
    return "".join(out)
