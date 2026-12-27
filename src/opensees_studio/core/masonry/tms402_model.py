"""What Masonry → Reinforced Walls keeps: the TMS 402 data and each wall's bars.

``SimplifiedCheckSettings.tms402`` holds a :class:`Tms402Settings` (left out of
the file while unset). The values are in SI (MPa, mm, mm²) whatever the
project's units, like the rest of the masonry check. A reinforced wall with no
:class:`WallReinforcement` of its own takes :attr:`Tms402Settings.default`.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, PositiveFloat, PositiveInt

from opensees_studio.core._base import omit_when_default
from opensees_studio.core.masonry.tms402 import UnitKind, WallClass


class WallReinforcement(BaseModel):
    """The bars of one wall: vertical in the cells, horizontal in bond beams."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    wall_id: PositiveInt | None = None
    """The wall; None for the default of the walls without their own."""
    vertical_area_mm2: PositiveFloat = 199.0
    """Area of one vertical bar (No. 5: 199 mm²)."""
    vertical_spacing_mm: PositiveFloat = 1200.0
    end_area_mm2: NonNegativeFloat = 0.0
    """Area at each end of the wall, when it differs from the others (0: the same)."""
    horizontal_area_mm2: PositiveFloat = 199.0
    horizontal_spacing_mm: PositiveFloat = 1200.0
    cover_mm: PositiveFloat = 100.0
    """From the end of the wall to the centre of its end bar."""

    serialize_without_defaults = omit_when_default(
        "wall_id",
        "vertical_area_mm2",
        "vertical_spacing_mm",
        "end_area_mm2",
        "horizontal_area_mm2",
        "horizontal_spacing_mm",
        "cover_mm",
    )


class Tms402Settings(BaseModel):
    """The TMS 402 strength design of the reinforced walls, in SI."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    unit: UnitKind = "concrete"
    fm_mpa: PositiveFloat = 13.8
    """f'm, MPa (2000 psi)."""
    fy_mpa: PositiveFloat = 414.0
    """fy of the bars, MPa (Grade 60)."""
    wall_class: WallClass = "special"
    grouting: str = "full"
    """``"full"`` (grouted solid, γg 1.0) or ``"partial"`` (γg 0.75)."""
    compression_steel: bool = True
    """Count the bars in compression in the flexural strength."""
    live_factor: PositiveFloat = 0.5
    """Factor on L with the earthquake (ASCE 7 2.3.6: 0.5 where L ≤ 4.79 kPa)."""
    default: WallReinforcement = Field(default_factory=WallReinforcement)
    walls: list[WallReinforcement] = Field(default_factory=list)

    serialize_without_defaults = omit_when_default(
        "unit",
        "fm_mpa",
        "fy_mpa",
        "wall_class",
        "grouting",
        "compression_steel",
        "live_factor",
        "default",
        "walls",
    )

    def reinforcement(self, wall_id: int) -> WallReinforcement:
        """The bars of the wall ``wall_id``: its own, or the default."""
        for spec in self.walls:
            if spec.wall_id == wall_id:
                return spec
        return self.default


__all__ = ["Tms402Settings", "WallReinforcement"]
