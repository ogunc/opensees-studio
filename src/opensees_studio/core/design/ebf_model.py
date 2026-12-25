"""What a project saves about the links of its eccentrically braced frames (Design → EBF Links).

``DesignSettings.ebf`` is ``None`` until the user opens the dialog, so a project
that never used it saves byte-identical. Lengths and stresses are in the
project's units.

A link (``EbfLink``) is one frame element of the model: the segment of the
beam between the brace connections (or between a brace and the column face),
with an I-shaped section, rolled or built up. The check finds the rest in the
model: the section, the forces of the strength load sets, and the storey drift
of the design earthquake cases.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

from opensees_studio.core._base import omit_when_default


class EbfLink(BaseModel):
    """One link of an EBF: an element of the model and what the model cannot tell."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default("length", "bay", "fy")

    element_id: PositiveInt
    length: PositiveFloat | None = Field(
        default=None,
        description=(
            "Link length e, the clear distance between the brace ends (or the brace end and "
            "the column face). None = the element's length."
        ),
    )
    bay: PositiveFloat | None = Field(
        default=None,
        description=(
            "Length L of the beam the link belongs to, column to column, for the link "
            "rotation γp = (L/e) θp. None = found by following the beam to the columns."
        ),
    )
    fy: PositiveFloat | None = Field(
        default=None,
        description="Specified minimum yield stress of the link. None = the project's.",
    )


class EbfSettings(BaseModel):
    """The links of a project and how their rotation is found."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default("cd", "ie", "drift_cases")

    links: list[EbfLink] = Field(default_factory=list)
    cd: PositiveFloat = Field(
        default=4.0, description="Deflection amplification Cd of the EBF (ASCE 7 Table 12.2-1)."
    )
    ie: PositiveFloat = Field(default=1.0, description="Importance factor Ie.")
    drift_cases: list[str] = Field(
        default_factory=list,
        description=(
            "Names of the static cases (design earthquake, ρ = 1) the storey drift is read "
            "from; empty = every static case named as an earthquake."
        ),
    )

    def link(self, element_id: int) -> EbfLink | None:
        """The link on ``element_id``, None when it is not one."""
        return next((k for k in self.links if k.element_id == element_id), None)


__all__ = ["EbfLink", "EbfSettings"]
