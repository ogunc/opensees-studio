"""Design → Target Displacement: ASCE 41-23 7.4.3 on a pushover case of this session.

:func:`evaluate` gathers what :func:`core.nsp.target_displacement` needs from
the project and the results (the curve of the pushover case, Ti from the first
modal period, Sa from a target spectrum, W from the masses, C0 and Cm from
Tables 7-5 and 7-4) and :func:`nsp_table` lays the answer out for the dialog,
the report and the calculation memory.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

from opensees_studio.core import nsp
from opensees_studio.core.design.nsp_model import NspSettings
from opensees_studio.core.mass_source import total_translational_mass
from opensees_studio.core.number_format import format_number
from opensees_studio.core.units import gravity
from opensees_studio.services import concrete_hinges, steel_hinges
from opensees_studio.services.results import ModalResults, PushoverResults


class NspError(ValueError):
    """What is missing to compute the target displacement."""


def push_axis(project: Any, results: PushoverResults) -> int:
    """0 for a push along global X, 1 along Y (the control DOF of the case)."""
    dof = results.control_dof
    if dof == 1:
        return 0
    if dof == 2 and project.ndm == 3:
        return 1
    raise NspError("The pushover case must push a translation along X or Y.")


def first_period(results: Mapping[int, Any]) -> float | None:
    for found in results.values():
        if isinstance(found, ModalResults) and len(found.periods):
            return float(found.periods[0])
    return None


def evaluate(
    project: Any, results: Mapping[int, Any], settings: NspSettings
) -> nsp.TargetDisplacement:
    """The target displacement of ``settings`` over the results in memory."""
    curve = results.get(settings.pushover_case_id or -1)
    if not isinstance(curve, PushoverResults):
        raise NspError("Run the pushover case first.")
    ti = settings.ti if settings.ti is not None else first_period(results)
    if ti is None:
        raise NspError("Give Ti, or run a modal case so that its first period is used.")
    spectrum = next(
        (s for s in project.target_spectra if s.id == settings.target_spectrum_id), None
    )
    if spectrum is None:
        raise NspError("Pick the target spectrum (Ground Motions → Target spectrum) that gives Sa.")
    g = gravity(project.meta.units)
    weight = settings.weight
    if weight is None:
        weight = g * total_translational_mass(project)[push_axis(project, curve)]
        if weight <= 0.0:
            raise NspError("The model has no mass along the push: give W.")
    stories = settings.stories or max(1, len(project.storeys))
    c0 = settings.c0 if settings.c0 is not None else nsp.c0_from_table(stories, settings.c0_kind)
    cm = settings.cm if settings.cm is not None else nsp.cm_from_table(stories, settings.system, ti)
    return nsp.target_displacement(
        curve.control_disp,
        curve.base_shear,
        ti=ti,
        sa=lambda t: float(np.ravel(spectrum.sa_at([t]))[0]),
        weight=weight,
        g=g,
        c0=c0,
        cm=cm,
        site_class=settings.site_class,
        alpha_pdelta=settings.alpha_pdelta,
        near_field=settings.near_field,
    )


def nsp_table(result: nsp.TargetDisplacement) -> tuple[list[str], list[list[str]]]:
    """Quantity, value and clause of every term of Eq. 7-29, for a table."""
    c = result.curve
    rows = [
        ("Elastic period Ti", result.ti, "7.4.3.2.6"),
        ("Elastic stiffness Ki", result.ki, "7.4.3.2.6"),
        ("Effective stiffness Ke", c.ke, "7.4.3.2.5"),
        ("Effective yield strength Vy", c.vy, "7.4.3.2.5"),
        ("Yield displacement Δy", c.dy, "Fig. 7-3"),
        ("Post-yield slope α1", c.alpha1, "Fig. 7-3"),
        ("Effective period Te", result.te, "Eq. 7-28"),
        ("Sa(Te) [g]", result.sa, "2.3"),
        ("Effective seismic weight W", result.weight, "7.2.2"),
        ("Cm", result.cm, "Table 7-4"),
        ("μstrength", result.mu_strength, "Eq. 7-32"),
        ("C0", result.c0, "Table 7-5"),
        ("C1", result.c1, "Eq. 7-30"),
        ("C2", result.c2, "Eq. 7-31"),
        ("Target displacement δt", result.delta_t, "Eq. 7-29"),
    ]
    if c.alpha2 is not None:
        rows.insert(6, ("Negative slope α2", c.alpha2, "Fig. 7-3"))
    if result.mu_max is not None:
        rows.append(("μmax", result.mu_max, "Eq. 7-33"))
    return ["Quantity", "Value", "ASCE 41-23"], [
        [name, format_number(value), clause] for name, value, clause in rows
    ]


#: The report's Spanish (``report_i18n`` reads this table too).
SPANISH_NSP: dict[str, str] = {
    "Target displacement — ASCE 41-23 Nonlinear Static Procedure": (
        "Desplazamiento objetivo — procedimiento estático no lineal de ASCE 41-23"
    ),
    "Quantity": "Magnitud",
    "Value": "Valor",
    "Elastic period Ti": "Período elástico Ti",
    "Elastic stiffness Ki": "Rigidez elástica Ki",
    "Effective stiffness Ke": "Rigidez efectiva Ke",
    "Effective yield strength Vy": "Resistencia de fluencia efectiva Vy",
    "Yield displacement Δy": "Desplazamiento de fluencia Δy",
    "Post-yield slope α1": "Pendiente posfluencia α1",
    "Negative slope α2": "Pendiente negativa α2",
    "Effective period Te": "Período efectivo Te",
    "Effective seismic weight W": "Peso sísmico efectivo W",
    "Target displacement δt": "Desplazamiento objetivo δt",
    **steel_hinges.SPANISH_HINGES,
    **concrete_hinges.SPANISH_HINGES,
}


def nsp_section(project: Any, results: Mapping[int, Any], table: Any) -> str:
    """The report's chapter: Eq. 7-29 term by term, or nothing without settings or results."""
    settings = project.design.nsp if project.design is not None else None
    if settings is None:
        return ""
    try:
        result = evaluate(project, results, settings)
    except NspError:
        return ""
    headers, rows = nsp_table(result)
    out = [
        "<h2>Target displacement — ASCE 41-23 Nonlinear Static Procedure</h2>",
        table(headers, rows),
    ]
    out += [f"<p class='note'>{note}</p>" for note in result.notes]
    hinges = steel_hinges.at_target(project, results, settings.pushover_case_id, result.delta_t)
    if hinges:
        out += [
            "<h3>Hinges of steel beams and columns at δt — AISC 342-22</h3>",
            table(steel_hinges.HINGE_HEADERS, steel_hinges.hinge_rows(hinges)),
        ]
    concrete = concrete_hinges.at_target(project, results, settings, result.delta_t)
    if concrete:
        out += [
            "<h3>Hinges of concrete beams and columns at δt — ACI 369.1-22</h3>",
            table(concrete_hinges.HINGE_HEADERS, concrete_hinges.hinge_rows(concrete)),
        ]
    return "".join(out)
