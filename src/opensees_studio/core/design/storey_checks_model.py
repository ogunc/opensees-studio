"""Settings of the per-storey seismic checks (Design → Storey Seismic Checks).

What the checks of :mod:`core.storey_checks` cannot read off the model or the
results: the code, the deflection amplification Cd (ASCE 7, NSCM) or Q
(RNC-07), the seismic design category, β of θmax, the accidental eccentricity
the ±e cases were built with, and which cases are the equivalent lateral force
ones, the modal spectral ones and the gravity loads above each storey. An empty
case name means "find it": the ELF cases by the names Define → Seismic Loads
writes (``EQ X``, ``EQ X +e``, ``EQ X -e``), the spectral cases by their
direction, the gravity cases by their names (``DEAD``, ``LIVE``…).

No Qt, no OpenSees.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat

from opensees_studio.core._base import omit_when_default

StoreyCheckCode = Literal["asce7_16", "nscm2021", "rnc07"]
SeismicCategory = Literal["A", "B", "C", "D", "E", "F"]
RedundancyChoice = Literal["auto", "1.0", "1.3"]

#: The codes the checks follow, key to label.
STOREY_CHECK_CODES: dict[str, str] = {
    "asce7_16": "ASCE/SEI 7-16",
    "nscm2021": "NSCM Managua",
    "rnc07": "RNC-07 Nicaragua",
}


class GravityTerm(BaseModel):
    """A static case and its factor in the vertical load above a storey (P of θ)."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    case: str = Field(..., description="Name of a static analysis case.")
    factor: float = Field(default=1.0, ge=0.0, description="Load factor of the case.")


class StoreyCheckSettings(BaseModel):
    """What the storey checks need besides the model and the results."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default(
        "cd",
        "q",
        "category",
        "beta",
        "eccentricity_ratio",
        "elf_x",
        "elf_y",
        "spectrum_x",
        "spectrum_y",
        "gravity",
        "redundancy",
    )

    code: StoreyCheckCode = "asce7_16"
    cd: PositiveFloat = Field(
        default=5.5, description="Deflection amplification Cd (ASCE 7 Table 12.2-1, NSCM 5.5.1)."
    )
    q: PositiveFloat = Field(
        default=2.0,
        description="RNC-07 ductility factor Q: second-order displacements are Q Ω times the elastic ones.",
    )
    category: SeismicCategory = Field(
        default="D", description="Seismic design category (ASCE 7 11.6, NSCM Tabla 5.3.1)."
    )
    beta: PositiveFloat = Field(
        default=1.0,
        le=1.0,
        description="β of θmax = 0.5 / (β Cd): storey shear demand over capacity; 1 is conservative.",
    )
    eccentricity_ratio: PositiveFloat | None = Field(
        default=None,
        lt=1.0,
        description=(
            "Accidental eccentricity of the ±e cases as a fraction of the floor; None = the "
            "code's (0.05, RNC-07 0.10). Only the RNC-07 static eccentricity es uses it."
        ),
    )
    elf_x: str = Field(default="", description="ELF case along X (its ±e twins too); '' = find.")
    elf_y: str = Field(default="", description="ELF case along Y; '' = find.")
    spectrum_x: str = Field(default="", description="Response spectrum case along X; '' = find.")
    spectrum_y: str = Field(default="", description="Response spectrum case along Y; '' = find.")
    gravity: list[GravityTerm] = Field(
        default_factory=list,
        description="Vertical load above each storey; empty = the DEAD and LIVE cases at 1.0.",
    )
    redundancy: RedundancyChoice = Field(
        default="auto",
        description=(
            "ASCE 7 ρ: 'auto' applies 12.3.4 with what the model shows; '1.0' when Table 12.3-3 "
            "was shown to hold; '1.3' to skip the check."
        ),
    )

    @property
    def ratio(self) -> float:
        """The accidental eccentricity the ±e cases used."""
        if self.eccentricity_ratio is not None:
            return self.eccentricity_ratio
        return 0.10 if self.code == "rnc07" else 0.05


__all__ = [
    "STOREY_CHECK_CODES",
    "GravityTerm",
    "RedundancyChoice",
    "SeismicCategory",
    "StoreyCheckCode",
    "StoreyCheckSettings",
]
