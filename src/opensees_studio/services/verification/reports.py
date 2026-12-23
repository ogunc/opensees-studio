"""Reports: what the calculation memory prints is what the check computed."""

from __future__ import annotations

from opensees_studio.services.verification.base import Case, Check
from opensees_studio.services.verification.design_steel import aisc_beam_parts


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


CASES: list[Case] = [
    Case(
        "D-06",
        "Calculation memory of the D-05 beam",
        "Design, AISC 360-16",
        "Every limit state and calculation step of the member check appears in the memory.",
        "The D-05 beam, rendered as the English HTML calculation memory.",
        _aisc_memory_check,
        source=(),
    ),
]
