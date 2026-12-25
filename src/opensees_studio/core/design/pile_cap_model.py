"""What Design → Pile Caps stores: the cap under one support, in the project's units.

The service (:mod:`services.pile_caps`) converts it to N and mm for
:mod:`.pile_cap`. Pile positions are global X and Y from the cap's origin, the
centroid of the standard arrangements. Capacities are per pile and allowable
(service loads).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

from opensees_studio.core.design.pile_cap import PileCap


class PileCapDesign(BaseModel):
    """One pile cap under one support."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    node_id: PositiveInt
    piles: list[tuple[float, float]] = Field(..., min_length=2, max_length=60)
    spacing: PositiveFloat
    """Pile spacing the standard arrangements (and the sizing) use."""
    pile_size: PositiveFloat
    pile_shape: Literal["round", "square"] = "round"
    allowable_compression: PositiveFloat
    allowable_tension: float = Field(default=0.0, ge=0.0)
    allowable_lateral: float = Field(default=0.0, ge=0.0)
    """0 = the lateral force of the piles is not checked."""
    edge: PositiveFloat
    """Centre of the outer piles to the edge of the cap."""
    outline: Literal["rectangle", "hull"] = "rectangle"
    thickness: PositiveFloat
    embedment: float = Field(..., ge=0.0)
    offset_x: float = 0.0
    """Support centre minus the cap's origin."""
    offset_y: float = 0.0
    column_x: PositiveFloat
    column_y: PositiveFloat
    steel_x: PositiveFloat | None = None
    steel_y: PositiveFloat | None = None
    pedestal_height: float = Field(default=0.0, ge=0.0)
    soil_cover: float = Field(default=0.0, ge=0.0)
    fc: PositiveFloat
    fy: PositiveFloat
    lam: float = Field(default=1.0, gt=0.0, le=1.0)
    bar_clearance: float = Field(..., ge=0.0)
    """Pile head to the bottom bars."""
    side_cover: PositiveFloat
    bar_x_diameter: PositiveFloat
    bar_x_spacing: PositiveFloat
    bar_y_diameter: PositiveFloat
    bar_y_spacing: PositiveFloat
    top_bar_diameter: float = Field(default=0.0, ge=0.0)
    top_bar_spacing: PositiveFloat
    hooked: bool = True
    concrete_weight: PositiveFloat
    soil_weight: PositiveFloat
    method: Literal["auto", "sectional", "strut_and_tie"] = "auto"
    confinement: bool = True
    with_weight: bool = True
    support_at_base: bool = False

    def in_units(
        self,
        length: float,
        force: float,
        stress: float,
        *,
        code: str = "ACI 318-19",
        column_bar: float = 0.0,
        column_bar_tension: bool = False,
    ) -> PileCap:
        """The core :class:`PileCap`, each quantity times its scale (N and mm)."""
        flex_x = flex_y = None
        if self.pedestal_height <= 0.0 and self.steel_x and self.steel_y:
            # Halfway between the steel column and the edge of its plate, 13.2.7.1.
            flex_x = (self.column_x + self.steel_x) / 2.0 * length
            flex_y = (self.column_y + self.steel_y) / 2.0 * length
        weight = force / length**3
        return PileCap(
            piles=tuple((x * length, y * length) for x, y in self.piles),
            pile_size=self.pile_size * length,
            pile_shape=self.pile_shape,
            edge=self.edge * length,
            outline=self.outline,
            thickness=self.thickness * length,
            cx=self.column_x * length,
            cy=self.column_y * length,
            flex_cx=flex_x,
            flex_cy=flex_y,
            offset_x=self.offset_x * length,
            offset_y=self.offset_y * length,
            pedestal_height=self.pedestal_height * length,
            soil_cover=self.soil_cover * length,
            fc=self.fc * stress,
            fy=self.fy * stress,
            lam=self.lam,
            embedment=self.embedment * length,
            bar_clearance=self.bar_clearance * length,
            side_cover=self.side_cover * length,
            bar_x_diameter=self.bar_x_diameter * length,
            bar_x_spacing=self.bar_x_spacing * length,
            bar_y_diameter=self.bar_y_diameter * length,
            bar_y_spacing=self.bar_y_spacing * length,
            top_bar_diameter=self.top_bar_diameter * length,
            top_bar_spacing=self.top_bar_spacing * length,
            hooked=self.hooked,
            concrete_weight=self.concrete_weight * weight,
            soil_weight=self.soil_weight * weight,
            allowable_compression=self.allowable_compression * force,
            allowable_tension=self.allowable_tension * force,
            allowable_lateral=self.allowable_lateral * force,
            method=self.method,
            confinement=self.confinement,
            with_weight=self.with_weight,
            code=code,
            column_bar=column_bar * length,
            column_bar_tension=column_bar_tension,
            support_at_base=self.support_at_base,
        )

    def polygon(self) -> list[tuple[float, float]]:
        """The outline from the cap's origin, project units."""
        return self.in_units(1.0, 1.0, 1.0).polygon

    def plate_support_area(self) -> float:
        """A2 the cap gives a base plate on it: the pedestal top, else the plan."""
        if self.pedestal_height > 0.0:
            return self.column_x * self.column_y
        return self.in_units(1.0, 1.0, 1.0).area


__all__ = ["PileCapDesign"]
