"""ETABS's preset P-Delta, as a static case that the modal cases start from.

ETABS's analysis options name the loads of its preset P-Delta (``PDELTA LOAD
"Dead" FACTOR 1.2``), and a load case with ``INITCOND "PRESET"`` takes the
stiffness of the structure under them. For a modal case that is the period of
the structure under its gravity load, which a slender steel frame feels. The
import writes those loads as one static case with P-Delta, and each such modal
case runs it first (``ModalCase.preload_case_ids``), so its modes are those of
the loaded structure. Each such linear static case runs it first too, with
``exclude_preload``: its results are its own loads on that stiffness, which add
up in a combination as ETABS's do. No Qt, no OpenSees.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from opensees_studio.core.analysis import ModalCase, StaticCase

if TYPE_CHECKING:
    from opensees_studio.core.project import Project

#: The name of the static case that holds ETABS's preset P-Delta loads.
PRESET_CASE = "P-Delta (ETABS preset)"


def preset_p_delta(project: Project, e2k: Any) -> list[str]:
    """Add the preset P-Delta case and make the modal cases on it start from it.

    Args:
        project: The imported project, changed in place.
        e2k: The parsed file (``services.etabs_text.E2kFile``): its ``PDELTA
            LOAD`` records and the load cases with ``INITCOND "PRESET"``.

    Returns:
        Notes for the import log.
    """
    loads = [
        (r.values["LOAD"], float(r.values.get("FACTOR", "1")))
        for r in e2k.records("ANALYSIS OPTIONS", "PDELTA")
        if "LOAD" in r.values
    ]
    preset = {
        r.names[0]
        for r in e2k.records("LOAD CASES", "LOADCASE")
        if r.names and r.values.get("INITCOND", "").upper() == "PRESET"
    }
    patterns = {p.name: p.id for p in project.load_patterns}
    used = [(patterns[name], factor) for name, factor in loads if name in patterns]
    modal = [
        k
        for k, case in enumerate(project.analyses)
        if isinstance(case, ModalCase) and case.name in preset
    ]
    static = [
        k
        for k, case in enumerate(project.analyses)
        if isinstance(case, StaticCase)
        and case.name in preset
        and case.algorithm == "Linear"
        and not case.preload_case_ids
    ]
    if not used or not (modal or static):
        return []
    case_id = max((case.id for case in project.analyses), default=0) + 1
    project.analyses.append(
        StaticCase(
            id=case_id,
            name=PRESET_CASE,
            pattern_ids=[pid for pid, _ in used],
            pattern_factors=[factor for _, factor in used],
            p_delta=True,
        )
    )
    for k in modal:
        project.analyses[k] = project.analyses[k].model_copy(update={"preload_case_ids": [case_id]})
    for k in static:
        project.analyses[k] = project.analyses[k].model_copy(
            update={"preload_case_ids": [case_id], "exclude_preload": True}
        )
    combination = " + ".join(f"{factor:g} {name}" for name, factor in loads if name in patterns)
    notes = [
        f"{len(modal)} modal and {len(static)} static case(s) start from the static case "
        f"{PRESET_CASE!r} ({combination}, with P-Delta), as ETABS's preset P-Delta does: "
        "they take the stiffness of the structure under that load, and the static "
        "cases report their own loads only."
    ]
    if missing := [name for name, _ in loads if name not in patterns]:
        notes.append(
            f"P-Delta load pattern(s) {', '.join(missing)} not imported: left out of "
            f"{PRESET_CASE!r}."
        )
    return notes
