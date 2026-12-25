"""Settings of Design → Target Displacement (ASCE 41-23 Nonlinear Static Procedure).

Every ``None`` means "take it from the model": the first period of the modal
results for ``ti``, Table 7-5 for ``c0``, Table 7-4 for ``cm``, the project's
storeys for ``stories`` and g times the translational mass along the push for
``weight``.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

from opensees_studio.core._base import omit_when_default

NspSystem = Literal[
    "concrete_moment_frame",
    "concrete_shear_wall",
    "concrete_pier_spandrel",
    "steel_moment_frame",
    "steel_cbf",
    "steel_ebf",
    "other",
]


class ConcreteHingeSettings(BaseModel):
    """What the ACI 369.1-22 hinge tables need that the model does not say."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    nominal_strengths: bool = Field(
        default=False,
        description="The concrete, bars and stirrups are nominal: take them times 1.50, 1.25 "
        "and 1.25 (Table 2.2.1.2). False: they are the expected strengths already.",
    )
    beams: Literal["flexure", "splice", "embedment"] = Field(
        default="flexure",
        description="What controls the beams (Table 4.2.2.2.2a): neither of the other two, "
        "inadequate development or splices along the span, or embedment into the joint.",
    )
    columns_spliced: bool = Field(
        default=False,
        description="Columns controlled by inadequate development or splices (Table 4.2.2.2.2b).",
    )
    ties_anchored: bool = Field(
        default=True, description="Ties anchored in the core (135° hooks): larger ρt limit."
    )
    serialize_without_defaults = omit_when_default(
        "nominal_strengths", "beams", "columns_spliced", "ties_anchored"
    )


class NspSettings(BaseModel):
    """What Eq. 7-29 needs beyond the pushover curve."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    pushover_case_id: PositiveInt | None = None
    target_spectrum_id: PositiveInt | None = Field(
        default=None, description="Target spectrum (in g) at the building's damping: Sa(Te)."
    )
    ti: PositiveFloat | None = Field(
        default=None, description="Elastic fundamental period Ti; None = the first modal period."
    )
    c0: PositiveFloat | None = Field(default=None, description="C0; None = Table 7-5.")
    c0_kind: Literal["shear_triangular", "shear_uniform", "other"] = "other"
    cm: PositiveFloat | None = Field(default=None, description="Cm; None = Table 7-4.")
    system: NspSystem = "other"
    stories: PositiveInt | None = None
    site_class: Literal["A", "B", "C", "D", "E", "F"] = "D"
    near_field: bool = Field(default=False, description="SX1 ≥ 0.6 g for BSE-2N (λ = 0.8).")
    alpha_pdelta: float = Field(default=0.0, le=0.0, description="αP-Δ of Eq. 7-34.")
    weight: PositiveFloat | None = Field(
        default=None, description="Effective seismic weight W; None = g × mass along the push."
    )
    concrete_hinges: ConcreteHingeSettings = Field(default_factory=ConcreteHingeSettings)
    serialize_without_defaults = omit_when_default(
        "ti",
        "c0",
        "c0_kind",
        "cm",
        "system",
        "stories",
        "site_class",
        "near_field",
        "alpha_pdelta",
        "weight",
        "concrete_hinges",
    )
