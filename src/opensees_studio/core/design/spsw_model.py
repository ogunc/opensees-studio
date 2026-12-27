"""What a project saves about the web plates of its special plate shear walls (Design → SPSW Panels).

``DesignSettings.spsw`` is ``None`` until the user opens the dialog, so a project
that never used it saves byte-identical. Lengths and stresses are in the
project's units.

A panel (``SpswPanel``) is one web plate modelled as tension strips (Design
Guide 20, 3.3.1): the truss elements of the strips. The check finds the rest
in the model: the boundary elements on the four sides of the strips' extent
(the VBE to the left and right, the HBE below and above), their sections, and
the forces of the strength load sets.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, PositiveFloat, PositiveInt

from opensees_studio.core._base import omit_when_default


class SpswPanel(BaseModel):
    """One web plate: its strips in the model and what the model cannot tell."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default(
        "name", "fy", "ry", "alpha", "hole_diameter", "hole_spacing"
    )

    strip_ids: list[PositiveInt] = Field(min_length=1)
    tw: PositiveFloat = Field(description="Thickness of the web plate.")
    name: str = ""
    fy: PositiveFloat | None = Field(
        default=None,
        description="Specified minimum yield stress of the plate. None = 36 ksi (A36).",
    )
    ry: PositiveFloat = Field(default=1.3, description="Ry of the plate (A36: 1.3).")
    alpha: PositiveFloat | None = Field(
        default=None,
        description=(
            "Angle of the tension field from the vertical, degrees. None = AISC 341-05 "
            "Eq. 17-2 (Design Guide 20) from the boundary elements; 45° with perforations."
        ),
    )
    hole_diameter: NonNegativeFloat = Field(
        default=0.0, description="Diameter D of the perforations (F5.7a); 0 = solid web."
    )
    hole_spacing: NonNegativeFloat = Field(
        default=0.0, description="Diagonal spacing Sdiag of the perforations (F5.7a)."
    )

    @property
    def perforated(self) -> bool:
        return self.hole_diameter > 0.0 and self.hole_spacing > 0.0


class SpswSettings(BaseModel):
    """The web plates of a project."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    panels: list[SpswPanel] = Field(default_factory=list)


__all__ = ["SpswPanel", "SpswSettings"]
