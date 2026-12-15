"""Members the steel frame check leaves to a check of their own.

A composite beam (Design → Composite Beams) and an SJI joist or joist girder
(Design → Steel Joists) are not checked as bare AISC members: the steel frame
check writes the note of the check that owns them and, at the end, attaches
that check's report to its own (``DesignReport.composite``, ``.joists``).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from opensees_studio.core.design.settings import DesignSettings
from opensees_studio.services.composite_beams import COMPOSITE_NOTE, composite_element_ids
from opensees_studio.services.joist_check import JOIST_NOTE, joist_element_ids


def special_member_notes(project: Any, settings: DesignSettings) -> dict[int, str]:
    """Element id → the note of the check that owns it."""
    notes = dict.fromkeys(joist_element_ids(project, settings), JOIST_NOTE)
    notes.update(dict.fromkeys(composite_element_ids(project, settings), COMPOSITE_NOTE))
    return notes


def attach_special_reports(
    report: Any, project: Any, results: Mapping[int, Any], settings: DesignSettings
) -> None:
    """``report.composite`` and ``report.joists`` when the project has such members."""
    if composite_element_ids(project, settings):
        from opensees_studio.services.composite_beams import composite_beam_check

        report.composite = composite_beam_check(project, results, settings)
    if joist_element_ids(project, settings):
        from opensees_studio.services.joist_check import joist_check

        report.joists = joist_check(project, results, settings)


__all__ = ["attach_special_reports", "special_member_notes"]
