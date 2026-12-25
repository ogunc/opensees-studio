"""What a project saves about its isolation system (Design → Isolation System).

ASCE 7-16 Chapter 17 equivalent lateral force procedure. The isolation system is
described by its isolator types: how many of each, the characteristic strength
Qd, the post-yield stiffness K2 and the yield displacement Dy of the bilinear
loop (a friction pendulum is Qd = μW, K2 = W/R, Dy ≈ 0), with the property
modification factors λ of Section 17.2.8.4 that give the upper and lower bound
loops. Forces and lengths are in the project's units.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, PositiveFloat, PositiveInt

from opensees_studio.core._base import omit_when_default


class IsolatorType(BaseModel):
    """One kind of isolator unit with its nominal bilinear loop and λ factors."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    serialize_without_defaults = omit_when_default(
        "dy", "lambda_qd_max", "lambda_qd_min", "lambda_k2_max", "lambda_k2_min"
    )

    name: str = Field(..., min_length=1)
    count: PositiveInt = Field(..., description="Number of isolator units of this type.")
    qd: NonNegativeFloat = Field(..., description="Characteristic strength Qd (force).")
    k2: NonNegativeFloat = Field(..., description="Post-yield stiffness K2 (force / length).")
    dy: NonNegativeFloat = Field(default=0.0, description="Yield displacement Dy (length).")
    lambda_qd_max: float = Field(default=1.0, ge=1.0, description="λmax on Qd (17.2-1).")
    lambda_qd_min: float = Field(default=1.0, gt=0.0, le=1.0, description="λmin on Qd (17.2-2).")
    lambda_k2_max: float = Field(default=1.0, ge=1.0, description="λmax on K2 (17.2-1).")
    lambda_k2_min: float = Field(default=1.0, gt=0.0, le=1.0, description="λmin on K2 (17.2-2).")


class IsolationStorey(BaseModel):
    """A level above the base level: its share of Ws and its height above the isolators."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    name: str = Field(..., min_length=1)
    weight: PositiveFloat
    height: PositiveFloat = Field(..., description="Height above the isolation interface.")


class IsolationDesign(BaseModel):
    """The isolation system and the structure above it, for Section 17.5."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    serialize_without_defaults = omit_when_default(
        "weight_above",
        "storeys",
        "site_class",
        "importance",
        "tl",
        "s1",
        "wind_shear",
        "abrupt",
        "pt",
        "eccentricity",
        "distance",
        "procedure",
        "irregular",
        "dynamic_vb",
        "dynamic_vs",
        "dynamic_dtm",
    )

    isolators: list[IsolatorType] = Field(default_factory=list)
    weight: PositiveFloat = Field(
        ..., description="W: effective seismic weight above the isolators."
    )
    weight_above: PositiveFloat | None = Field(
        default=None, description="Ws: W without the base level (None: Ws = W)."
    )
    storeys: list[IsolationStorey] = Field(
        default_factory=list, description="Levels 2 to n for the vertical distribution (17.5.5)."
    )
    sms: PositiveFloat = Field(..., description="SMS (g).")
    sm1: PositiveFloat = Field(..., description="SM1 (g).")
    s1: NonNegativeFloat = Field(default=0.0, description="S1 (g), for the minimum Cs of 12.8.")
    tl: PositiveFloat = Field(default=8.0, description="Long-period transition TL (s).")
    site_class: Literal["A", "B", "C", "D", "E", "F"] = "D"
    r: PositiveFloat = Field(..., description="R of Table 12.2-1 of the structure above.")
    importance: PositiveFloat = Field(default=1.0, description="Ie, for the limit of 12.8.")
    period_fixed: PositiveFloat = Field(..., description="Tfb: fixed-base period above (s).")
    plan_short: PositiveFloat = Field(..., description="b: shortest plan dimension.")
    plan_long: PositiveFloat = Field(..., description="d: longest plan dimension.")
    eccentricity: NonNegativeFloat | None = Field(
        default=None, description="e: actual plus accidental (None: 5 % of d)."
    )
    distance: NonNegativeFloat | None = Field(
        default=None, description="y: to the isolator of interest (None: d / 2)."
    )
    pt: PositiveFloat = Field(default=1.0, description="PT of Eq. 17.5-4 (taken ≥ 1.0).")
    wind_shear: NonNegativeFloat = Field(default=0.0, description="Factored wind base shear.")
    abrupt: bool = Field(
        default=False, description="Abrupt yield or slip: exponent 1 - 3.5 βM in Eq. 17.5-7."
    )
    procedure: Literal["ELF", "RS", "RHA"] = Field(
        default="ELF",
        description="Analysis procedure (17.4): the minimums of 17.6.4 apply to RS and RHA.",
    )
    irregular: bool = Field(
        default=False, description="Structure above irregular (17.6.4.2: Vb at 100 % for RHA)."
    )
    dynamic_vb: NonNegativeFloat = Field(
        default=0.0,
        description="Base shear below the isolators from the dynamic analysis (0: none).",
    )
    dynamic_vs: NonNegativeFloat = Field(
        default=0.0,
        description="Base shear above the isolators from the dynamic analysis, before RI.",
    )
    dynamic_dtm: NonNegativeFloat = Field(
        default=0.0, description="Total maximum isolator displacement from the dynamic analysis."
    )
