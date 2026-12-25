"""The non-seismic steel joints a project saves: flange plates, gussets and HSS joints.

``DesignSettings.steel_joints`` is a list of them, told apart by ``type``. The checks are in
:mod:`flange_plates`, :mod:`gusset_plate` and :mod:`hss_joints`; like ``shear_tab_model``
this module only holds what is saved, so ``core.design.settings`` can import it.

Every length and stress is in the project's units. No Qt, no OpenSees.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeFloat,
    PositiveFloat,
    PositiveInt,
    model_validator,
)

from opensees_studio.core.design.shear_tab_model import BOLT_GRADES

JOINT_PREFIX = {"flange_plate": "FP", "gusset": "GP", "hss": "HSS"}


class _JointModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: PositiveInt
    name: str = ""


def _known_bolt(grade: str) -> None:
    if grade not in BOLT_GRADES:
        raise ValueError(f"Unknown bolt grade {grade!r}.")


class FlangePlateJoint(_JointModel):
    """A flange-plated moment connection of a beam to a column flange (one end of the beam)."""

    type: Literal["flange_plate"] = "flange_plate"
    beam_element_id: PositiveInt
    column_element_id: PositiveInt
    attachment: Literal["bolted", "welded"] = "bolted"
    """How the plates join the beam flanges; the plates are welded to the column."""
    plate_grade: str = "A572-50"
    top_width: PositiveFloat
    top_thickness: PositiveFloat
    bottom_width: PositiveFloat
    bottom_thickness: PositiveFloat
    column_weld_leg: NonNegativeFloat = 0.0
    """Fillet leg on both faces of each flange plate; 0 = complete penetration."""
    setback: NonNegativeFloat
    """Gap between the column face and the end of the beam."""
    # Bolts of the flange plates (two lines) and of the web plate (one line).
    bolt_diameter: PositiveFloat
    bolt_grade: str = "A325-N"
    bolt_rows: PositiveInt = Field(default=4, ge=2, le=20)
    """Bolts along each of the two lines of a flange plate."""
    bolt_spacing: PositiveFloat
    gage: PositiveFloat
    edge: PositiveFloat
    """From the last bolt to the end of the flange plate."""
    first_bolt: PositiveFloat
    """From the column face to the first bolt of the flange plate."""
    # Fillets of the flange plates to the beam (welded).
    beam_weld_leg: NonNegativeFloat = 0.0
    top_weld_length: NonNegativeFloat = 0.0
    bottom_weld_length: NonNegativeFloat = 0.0
    """Effective length of each longitudinal weld, less the underrun and the weld ends."""
    # Web plate, bolted to the beam web and welded to the column.
    web_thickness: PositiveFloat
    web_bolts: PositiveInt = Field(default=3, ge=2, le=12)
    web_spacing: PositiveFloat
    web_edge_vertical: PositiveFloat
    web_edge_horizontal: PositiveFloat
    web_weld_leg: PositiveFloat
    fexx: PositiveFloat
    continuity_thickness: NonNegativeFloat = 0.0
    """Column stiffeners in line with the flange plates; 0 = none."""

    @model_validator(mode="after")
    def _consistent(self) -> FlangePlateJoint:
        _known_bolt(self.bolt_grade)
        if self.beam_element_id == self.column_element_id:
            raise ValueError("The beam and the column must be different elements.")
        if self.attachment == "bolted":
            if self.gage + self.bolt_diameter >= min(self.top_width, self.bottom_width):
                raise ValueError("The bolt gage does not fit in the flange plates.")
            if self.first_bolt <= self.setback:
                raise ValueError("The first bolt must be past the end of the beam.")
        elif min(self.beam_weld_leg, self.top_weld_length, self.bottom_weld_length) <= 0.0:
            raise ValueError("A welded flange plate needs a weld leg and both weld lengths.")
        return self


class GussetJoint(_JointModel):
    """A gusset plate at one end of a brace or of a truss diagonal, welded to its supports."""

    type: Literal["gusset"] = "gusset"
    brace_element_id: PositiveInt
    end: Literal["i", "j"]
    second_brace_element_id: PositiveInt | None = None
    """Another brace on the same gusset and joint (single support only: a chevron, a truss node)."""
    support: Literal["corner", "single"] = "corner"
    """``corner``: welded to a beam and a column; ``single``: to one member only."""
    beam_element_id: PositiveInt
    """The beam of a corner gusset; the member the gusset is welded to when single."""
    column_element_id: PositiveInt | None = None
    thickness: PositiveFloat
    plate_grade: str = "A572-50"
    attachment: Literal["bolted", "welded"] = "bolted"
    """How the brace joins the gusset."""
    bolt_diameter: PositiveFloat
    bolt_grade: str = "A325-N"
    bolt_lines: PositiveInt = Field(default=2, le=4)
    bolt_rows: PositiveInt = Field(default=4, ge=2, le=20)
    """Bolts along the force in each line."""
    bolt_spacing: PositiveFloat
    gage: PositiveFloat
    edge: PositiveFloat
    """End distance, in the brace and in the gusset."""
    side_edge: PositiveFloat
    """From the outer bolt line to the side edge of the brace."""
    brace_weld_leg: NonNegativeFloat = 0.0
    brace_weld_length: NonNegativeFloat = 0.0
    """Length of each longitudinal weld of the brace to the gusset."""
    buckling_length: PositiveFloat
    """Free length of the gusset past the end of the brace."""
    whitmore_limit: NonNegativeFloat = 0.0
    """Width of the gusset at the end of the brace; 0 = the Whitmore width fits in it."""
    beam_length: PositiveFloat
    """Weld length of the gusset along the beam (or the single support)."""
    beam_weld_leg: PositiveFloat
    column_length: NonNegativeFloat = 0.0
    column_weld_leg: NonNegativeFloat = 0.0
    clip: NonNegativeFloat = 0.0
    """Cut corner of the gusset: from the column (beam) face to the start of the weld."""
    fexx: PositiveFloat

    @model_validator(mode="after")
    def _consistent(self) -> GussetJoint:
        _known_bolt(self.bolt_grade)
        if self.support == "corner":
            if self.column_element_id is None:
                raise ValueError("A corner gusset needs a column.")
            if min(self.column_length, self.column_weld_leg) <= 0.0:
                raise ValueError("A corner gusset needs the length and the weld along the column.")
            if self.second_brace_element_id is not None:
                raise ValueError("A corner gusset takes one brace.")
        if self.attachment == "welded" and min(self.brace_weld_leg, self.brace_weld_length) <= 0.0:
            raise ValueError("A welded brace needs the leg and the length of its welds.")
        elements = [
            e
            for e in (
                self.brace_element_id,
                self.second_brace_element_id,
                self.beam_element_id,
                self.column_element_id if self.support == "corner" else None,
            )
            if e is not None
        ]
        if len(set(elements)) != len(elements):
            raise ValueError("The members of a gusset must be different elements.")
        return self


class HssJoint(_JointModel):
    """A joint of HSS branches welded to a continuous HSS chord; its branches are found."""

    type: Literal["hss"] = "hss"
    node_id: PositiveInt
    chord_element_id: PositiveInt
    eccentricity: float = 0.0
    """e: where the branch centrelines cross, from the chord's centreline; positive away from
    the branches. The model's joint has e = 0; this only sets the gap and the limits."""
    capped: bool = False
    """The chord's end, when it is near the joint, has a cap plate."""
    weld_leg: NonNegativeFloat = 0.0
    """Fillet leg around the branches; 0 = welds that develop the branch walls."""
    fexx: PositiveFloat


SteelJoint = Annotated[FlangePlateJoint | GussetJoint | HssJoint, Field(discriminator="type")]


def joint_label(joint: FlangePlateJoint | GussetJoint | HssJoint) -> str:
    """The joint's name, or its kind and number: ``FP1``, ``GP2``, ``HSS3``."""
    return joint.name or f"{JOINT_PREFIX[joint.type]}{joint.id}"
