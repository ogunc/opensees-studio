"""What a project saves about its buckling-restrained braces (Design → BRB Braces).

``DesignSettings.brbf`` is ``None`` until the user opens the dialog, so a project
that never used it saves byte-identical. Areas and stresses are in the
project's units.

A brace (``BrbBrace``) is one element of the model, a truss or a frame member,
that stands for a buckling-restrained brace from work point to work point.
What the analysis needs (its stiffness) is in the model: the usual model is a
truss whose area is ``Keff Asc``. What the design needs comes from the
manufacturer's qualification tests (AISC 341-22 F4.2b and K3): the core area
and its yield stress, the yielding length, and the adjustment factors ω and β
at the core strain of the tests.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

from opensees_studio.core._base import omit_when_default


class BrbBrace(BaseModel):
    """One buckling-restrained brace: an element of the model and its core."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default(
        "fysc_max", "keff", "yield_ratio", "tested_strain"
    )

    element_id: PositiveInt
    asc: PositiveFloat = Field(..., description="Area of the yielding segment of the core, Asc.")
    fysc: PositiveFloat = Field(
        ...,
        description=(
            "Specified minimum yield stress of the core Fysc (the lower bound of the "
            "range the manufacturer is held to): the available strength (F4-1)."
        ),
    )
    fysc_max: PositiveFloat | None = Field(
        default=None,
        description=(
            "Expected yield stress of the core, Ry Fysc (the upper bound of the range, or "
            "the coupon value): the adjusted strengths. None = Ry Fysc with the check's Ry."
        ),
    )
    keff: PositiveFloat = Field(
        default=1.0,
        description=(
            "Stiffness factor of the brace, K = Keff E Asc / Lwp (the analysis area over "
            "Asc). Only shown: the check reads the deformation from the analysis."
        ),
    )
    yield_ratio: float = Field(
        default=0.7,
        gt=0.0,
        le=1.0,
        description="Yielding length over the length between work points, Lysc / Lwp.",
    )
    omega: float = Field(..., ge=1.0, description="Strain-hardening adjustment factor ω (F4.2b).")
    beta: float = Field(
        ..., ge=1.0, description="Compression strength adjustment factor β (F4.2b), at least 1."
    )
    tested_strain: PositiveFloat | None = Field(
        default=None,
        description=(
            "Core strain at which ω and β were measured; the expected strain must not "
            "exceed it. None = not compared."
        ),
    )


class BrbfSettings(BaseModel):
    """The buckling-restrained braces of a project and how their deformation is found."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default("cd", "ie", "min_drift", "drift_cases")

    braces: list[BrbBrace] = Field(default_factory=list)
    cd: PositiveFloat = Field(
        default=5.0, description="Deflection amplification Cd of the BRBF (ASCE 7 Table 12.2-1)."
    )
    ie: PositiveFloat = Field(default=1.0, description="Importance factor Ie.")
    min_drift: PositiveFloat = Field(
        default=0.02,
        lt=1.0,
        description="Storey drift ratio the expected deformation is at least taken at (F4.2).",
    )
    drift_cases: list[str] = Field(
        default_factory=list,
        description=(
            "Names of the cases (design earthquake, ρ = 1) the brace deformation is read "
            "from; empty = every static or response spectrum case named as an earthquake."
        ),
    )

    def brace(self, element_id: int) -> BrbBrace | None:
        """The brace on ``element_id``, None when it is not one."""
        return next((b for b in self.braces if b.element_id == element_id), None)


__all__ = ["BrbBrace", "BrbfSettings"]
