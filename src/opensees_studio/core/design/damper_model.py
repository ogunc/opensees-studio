"""What a project saves about a structure with a damping system (Design → Damped Structure).

ASCE 7-16 Section 18.7.2, equivalent lateral force procedure of a structure
with a damping system: the levels above the base, the seismic force-resisting
system's R, Cd, Ω0 and fundamental period, and the damping (inherent, viscous
in the fundamental and the residual mode). Forces and lengths are in the
project's units.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, NonNegativeInt, PositiveFloat

from opensees_studio.core._base import omit_when_default


class DampedLevel(BaseModel):
    """A level above the base: its seismic weight and its height above the base."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    serialize_without_defaults = omit_when_default(
        "shape", "damper_count", "damper_c", "damper_alpha", "damper_angle"
    )

    name: str = Field(..., min_length=1)
    weight: PositiveFloat
    height: PositiveFloat
    shape: float | None = Field(
        default=None, description="φi1 of the fundamental mode (None: hi / hn, Eq. 18.7-20)."
    )
    damper_count: NonNegativeInt = Field(
        default=0, description="Dampers in the storey below this level, in this direction."
    )
    damper_c: NonNegativeFloat = Field(
        default=0.0, description="C of one damper, F = C v^α (force, time / length)."
    )
    damper_alpha: float = Field(default=1.0, gt=0.0, le=2.0, description="Velocity exponent α.")
    damper_angle: float = Field(
        default=0.0, ge=0.0, lt=90.0, description="Angle of the dampers from horizontal (degrees)."
    )


class DampedStructure(BaseModel):
    """Inputs of Section 18.7.2 for one direction."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    serialize_without_defaults = omit_when_default(
        "s1",
        "tl",
        "importance",
        "beta_i",
        "beta_vr",
        "mu_d",
        "mu_m",
        "elf_period",
        "base_shear",
        "drift_limit",
    )

    levels: list[DampedLevel] = Field(default_factory=list, description="Levels 1 to n, bottom up.")
    sds: PositiveFloat
    sd1: PositiveFloat
    sms: PositiveFloat
    sm1: PositiveFloat
    s1: NonNegativeFloat = 0.0
    tl: PositiveFloat = 8.0
    r: PositiveFloat
    cd: PositiveFloat
    omega0: PositiveFloat
    importance: PositiveFloat = 1.0
    period: PositiveFloat = Field(..., description="T1, fundamental period (s).")
    beta_i: float = Field(default=0.03, ge=0.0, lt=1.0, description="Inherent damping βI.")
    beta_v1: NonNegativeFloat | None = Field(
        default=None,
        description="Viscous damping of the fundamental mode βV1 (None: from the dampers).",
    )
    beta_vr: NonNegativeFloat | None = Field(
        default=None,
        description="Viscous damping of the residual mode βVR (None: from the dampers, else βV1).",
    )
    mu_d: float = Field(
        default=1.0, ge=1.0, description="Effective ductility demand μD of the design (18.7.3.3)."
    )
    mu_m: PositiveFloat | None = Field(
        default=None, description="Effective ductility μM (None: iterate on Eq. 18.7-53)."
    )
    elf_period: PositiveFloat | None = Field(
        default=None, description="Period of Section 12.8 for Vmin, at most Cu Ta (None: T1)."
    )
    base_shear: NonNegativeFloat = Field(
        default=0.0, description="V of Section 12.8 for Vmin (0: Cs W with T1)."
    )
    drift_limit: PositiveFloat = Field(
        default=0.020, description="Allowable storey drift ratio of Table 12.12-1."
    )
