"""Settings of Design → Live Load Reduction: the code, the live cases, the members typed by hand."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, PositiveFloat, PositiveInt

from opensees_studio.core._base import omit_when_default

LiveLoadCode = Literal["ASCE 7-22", "NSCM", "RNC-07", "EN 1991-1-1"]
LIVE_LOAD_CODES: dict[str, str] = {
    "ASCE 7-22": "ASCE 7-22 (4.7, 4.8)",
    "NSCM": "NSCM 2022 (7.1.6)",
    "RNC-07": "RNC-07 (Arts. 10 and 12)",
    "EN 1991-1-1": "EN 1991-1-1 (6.3.1.2)",
}

Occupancy = Literal[
    "general", "residential", "office", "shop", "storage", "assembly", "garage", "roof"
]
OCCUPANCIES: dict[str, str] = {
    "general": "General",
    "residential": "Residential",
    "office": "Offices",
    "shop": "Shops",
    "storage": "Storage",
    "assembly": "Assembly",
    "garage": "Garage",
    "roof": "Roof",
}


class ReducibleLiveCase(BaseModel):
    """A static case that is live load of one occupancy, reduced in the members' design."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default("occupancy")

    case_id: PositiveInt
    occupancy: Occupancy = "general"


class LiveReductionOverride(BaseModel):
    """What the user types for one element instead of what the model gives."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default("area", "k", "factor")

    element_id: PositiveInt
    area: PositiveFloat | None = Field(default=None, description="Tributary area, project units.")
    k: PositiveFloat | None = Field(default=None, description="Live load element factor KLL.")
    factor: float | None = Field(
        default=None, gt=0.0, le=1.0, description="The reduction factor itself; 1 = not reduced."
    )


class LiveLoadReduction(BaseModel):
    """Live load reduction of the frame members' design (Design → Live Load Reduction)."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default("dead_load", "overrides")

    code: LiveLoadCode = "ASCE 7-22"
    cases: list[ReducibleLiveCase] = Field(default_factory=list)
    dead_load: NonNegativeFloat = Field(
        default=0.0,
        description="Dead load per area (project units) in R = 23.1 (1 + D/L) of RNC-07 Art. 12.",
    )
    overrides: list[LiveReductionOverride] = Field(default_factory=list)

    def override(self, element_id: int) -> LiveReductionOverride | None:
        return next((o for o in self.overrides if o.element_id == element_id), None)


class PatternedLiveCase(BaseModel):
    """What Define → Pattern Live Load made from one live case."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    case_id: PositiveInt
    envelope_id: PositiveInt = Field(description="The combination that envelopes them.")
    arrangement_ids: list[PositiveInt] = Field(description="The case of each arrangement.")
    pattern_ids: list[PositiveInt] = Field(description="Their load patterns.")


class PatternLiveLoad(BaseModel):
    """Live load on some bays only (Define → Pattern Live Load, ``core.pattern_live_load``)."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default("adjacent", "checkerboard", "share", "lateral")

    case_ids: list[PositiveInt] = Field(description="The live cases to alternate.")
    adjacent: bool = Field(default=True, description="Also load every two adjacent bays.")
    checkerboard: bool = Field(default=True, description="Also the two checkerboards.")
    share: float = Field(
        default=1.0,
        gt=0.0,
        le=1.0,
        description="Part of the live load in the arrangements; 0.75 in ACI 318 6.4.3.3.",
    )
    lateral: bool = Field(
        default=False, description="Alternate in the combinations with wind or earthquake too."
    )
    made: list[PatternedLiveCase] = Field(default_factory=list)


__all__ = [
    "LIVE_LOAD_CODES",
    "OCCUPANCIES",
    "LiveLoadCode",
    "LiveLoadReduction",
    "LiveReductionOverride",
    "Occupancy",
    "PatternLiveLoad",
    "PatternedLiveCase",
    "ReducibleLiveCase",
]
