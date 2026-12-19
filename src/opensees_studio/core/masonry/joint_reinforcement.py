"""Horizontal reinforcement in the mortar joints of a confined wall (NTC-M 2023).

The simplified check (:mod:`core.masonry.simplified`) proposes it for the walls
whose masonry alone does not resist their share of the storey shear. MP-001
gives a confined wall no strength from horizontal reinforcement (8.1, 8.5), so
this follows the NTC-Mampostería 2023, the same code as the check:

* **Strength** (12.4.3.3.2, Type II): ``VsR = 0.1 FR AT`` with solid pieces and
  ``VsR = 0.05 FR AT`` with hollow ones (MPa times the area). The commentary
  explains that these are 6.5.3.4.1.a with the low f'm of Tabla 12.2.3.1.2, for
  which the effective ratio is capped at ``0.1 f'm fan``: more steel than the
  minimum adds no strength, so the proposal is the minimum.
* **Bars** (6.5.3.1, 4.2.2.2): corrugated bars or wires continuous along the
  wall, no welded ladders ("escalerillas"), ``fyh ≤ 600 MPa``, diameter from
  3.5 mm to three quarters of the joint.
* **Spacing** (6.5.3.2): at most six courses and 450 mm.
* **Ratio** (6.5.3.3): ``ph fyh ≥ 0.3 MPa``, ``ph = Ash / (sh t)``; and at most
  5 % of the joint, ``Ash ≤ 0.05 hj t``.
* **Anchorage** (4.2.6.2): 90° hooks inside the confining columns.

:func:`joint_layout` picks the bars per joint and the courses between
reinforced joints with the least steel per metre of height that meets the
minimum (the widest spacing on a tie). No Qt.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from opensees_studio.core.number_format import fill, shown_number

#: 6.5.3.3.1: the minimum ph fyh, MPa.
MIN_PH_FYH_MPA = 0.3
#: 6.5.3.2.1: at most six courses and 450 mm between reinforced joints.
MAX_COURSES = 6
MAX_SPACING_MM = 450.0
#: 6.5.3.1.3: fyh at most 600 MPa.
MAX_FYH_MPA = 600.0
#: 4.2.2.2.1: diameter at least 3.5 mm, at most 3/4 of the joint.
MIN_DIAMETER_MM = 3.5
MAX_DIAMETER_OF_JOINT = 0.75
#: 6.5.3.3.2 (commentary): the steel of one joint at most 5 % of the joint.
MAX_JOINT_SHARE = 0.05
#: Bars in one joint the proposal tries.
MAX_BARS_PER_JOINT = 2
#: 12.4.3.3.2: VsR = k FR AT, k in MPa: solid pieces, hollow pieces.
VSR_STRESS_SOLID_MPA = 0.1
VSR_STRESS_HOLLOW_MPA = 0.05

#: The clauses behind the proposal, for the screen and the memory.
CLAUSES = "NTC-M 2023 12.4.3.3, 6.5.3, 4.2.2.2, 4.2.6.2"


#: Why no bars can be proposed; the interface and the memory translate the
#: template, then fill it.
TEMPLATES = {
    "fyh": "fyh = {fyh} MPa: the NTC-M takes at most 600 MPa (6.5.3.1.3).",
    "diameter": "Bar of {d} mm: the diameter must be 3.5 mm to {largest} mm, three "
    "quarters of a {joint} mm joint (4.2.2.2).",
    "minimum": "No bars of {d} mm in the joints of a {t} mm wall reach ph fyh = 0.3 MPa "
    "within 5 % of the joint and 450 mm (6.5.3.2, 6.5.3.3).",
}


class JointReinforcementError(ValueError):
    """The bars cannot meet the code (diameter too large, minimum out of reach).

    ``key`` names its template in :data:`TEMPLATES` and ``values`` fill it.
    """

    def __init__(self, key: str, **values: str) -> None:
        self.key = key
        self.values = values
        super().__init__(TEMPLATES[key].format(**values))


@dataclass(frozen=True)
class JointLayout:
    """Bars in the mortar joints of a wall ``thickness_mm`` thick."""

    thickness_mm: float
    bars: int
    """Bars in each reinforced joint."""
    diameter_mm: float
    courses: int
    """Courses from one reinforced joint to the next."""
    spacing_mm: float
    fyh_mpa: float

    @property
    def ash_mm2(self) -> float:
        """Steel in one reinforced joint."""
        return self.bars * math.pi * self.diameter_mm**2 / 4.0

    @property
    def ph(self) -> float:
        return self.ash_mm2 / (self.spacing_mm * self.thickness_mm)

    @property
    def ph_fyh_mpa(self) -> float:
        return self.ph * self.fyh_mpa

    def describe(self, every: str = "every", course: str = "course(s)") -> str:
        """``2 Ø6.35 mm every 2 course(s) (400 mm)``; the words can be translated."""
        return fill(
            "{} Ø{} mm {} {} {} ({} mm)",
            self.bars,
            shown_number(self.diameter_mm),
            every,
            self.courses,
            course,
            shown_number(self.spacing_mm),
        )


def vsr_stress_mpa(hollow: bool) -> float:
    """The stress of 12.4.3.3.2 that times ``FR AT`` gives VsR, MPa."""
    return VSR_STRESS_HOLLOW_MPA if hollow else VSR_STRESS_SOLID_MPA


def check_bar(diameter_mm: float, fyh_mpa: float, joint_mm: float) -> None:
    """Raise :class:`JointReinforcementError` when the bar breaks 4.2.2.2 or 6.5.3.1.3."""
    if fyh_mpa > MAX_FYH_MPA + 1e-9:
        raise JointReinforcementError("fyh", fyh=f"{fyh_mpa:g}")
    largest = MAX_DIAMETER_OF_JOINT * joint_mm
    if diameter_mm < MIN_DIAMETER_MM - 1e-9 or diameter_mm > largest + 1e-9:
        raise JointReinforcementError(
            "diameter", d=f"{diameter_mm:g}", largest=f"{largest:g}", joint=f"{joint_mm:g}"
        )


def joint_layout(
    thickness_mm: float,
    diameter_mm: float,
    fyh_mpa: float,
    course_mm: float,
    joint_mm: float,
) -> JointLayout:
    """The lightest bars in the joints of a wall that meet 6.5.3.2 and 6.5.3.3.

    ``course_mm`` is the height of one course (piece plus joint). Raises
    :class:`JointReinforcementError` when no layout meets the minimum.
    """
    check_bar(diameter_mm, fyh_mpa, joint_mm)
    best: JointLayout | None = None
    for bars in range(1, MAX_BARS_PER_JOINT + 1):
        for courses in range(1, MAX_COURSES + 1):
            spacing = courses * course_mm
            if spacing > MAX_SPACING_MM + 1e-9:
                break
            layout = JointLayout(thickness_mm, bars, diameter_mm, courses, spacing, fyh_mpa)
            if layout.ash_mm2 > MAX_JOINT_SHARE * joint_mm * thickness_mm + 1e-9:
                continue
            if layout.ph_fyh_mpa < MIN_PH_FYH_MPA - 1e-9:
                continue
            if best is None:
                best = layout
                continue
            steel, best_steel = layout.ash_mm2 / spacing, best.ash_mm2 / best.spacing_mm
            if steel < best_steel - 1e-12 or (
                abs(steel - best_steel) <= 1e-12 and spacing > best.spacing_mm
            ):
                best = layout
    if best is None:
        raise JointReinforcementError("minimum", d=f"{diameter_mm:g}", t=f"{thickness_mm:g}")
    return best


__all__ = [
    "CLAUSES",
    "MAX_COURSES",
    "MAX_FYH_MPA",
    "MAX_SPACING_MM",
    "MIN_PH_FYH_MPA",
    "TEMPLATES",
    "JointLayout",
    "JointReinforcementError",
    "check_bar",
    "joint_layout",
    "vsr_stress_mpa",
]
