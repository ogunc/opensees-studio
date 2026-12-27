"""What a project saves about its composite beams (Design → Composite Beams).

``DesignSettings.composite`` is ``None`` until the user opens the dialog, so a
project that never used it saves byte-identical. Lengths, stresses and unit
weights are in the project's units; a ``None`` takes the default the check
documents (¾ in. studs of 65 ksi, 25 psf of construction live load…).

A slab (``CompositeDeck``) is defined once and named by the beams that carry
it. Define → Steel Deck Slab adds one with the deck's geometry, so the beams
under that slab take the same profile.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

from opensees_studio.core._base import omit_when_default
from opensees_studio.core.design.settings_base import DesignLoadSet
from opensees_studio.core.design.vibration_model import FloorBay

DeckOrientation = Literal["perpendicular", "parallel", "solid"]


class CompositeDeck(BaseModel):
    """A concrete slab on formed steel deck (or solid, ``hr = 0``) over composite beams."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default("lightweight")

    name: str = Field(..., min_length=1)
    hr: float = Field(default=0.0, ge=0.0, description="Rib height; 0 for a solid slab.")
    wr: float = Field(default=0.0, ge=0.0, description="Average width of a concrete rib.")
    pitch: float = Field(default=0.0, ge=0.0, description="Rib spacing.")
    tc: PositiveFloat = Field(..., description="Concrete above the deck (the whole solid slab).")
    fc: PositiveFloat = Field(..., description="Specified compressive strength f'c.")
    wc: PositiveFloat = Field(..., description="Unit weight of the concrete (force per volume).")
    lightweight: bool = False


class CompositeBeam(BaseModel):
    """One composite beam: the physical member known by its first element."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default(
        "orientation",
        "stud_diameter",
        "stud_fu",
        "stud_height",
        "studs_per_rib",
        "strong_position",
        "studs",
        "shored",
        "spacing_left",
        "spacing_right",
        "edge_left",
        "edge_right",
        "construction_unbraced",
    )

    element_id: PositiveInt
    deck: str = Field(..., min_length=1, description="Name of the CompositeDeck it carries.")
    orientation: DeckOrientation = "perpendicular"
    stud_diameter: PositiveFloat | None = Field(default=None, description="None = 3/4 in.")
    stud_fu: PositiveFloat | None = Field(default=None, description="None = 65 ksi.")
    stud_height: PositiveFloat | None = Field(
        default=None,
        description="Installed height; None = 1 1/2 in. above the deck and at least "
        "4 diameters, rounded up to 1/8 in.",
    )
    studs_per_rib: int = Field(default=1, ge=1, le=3)
    strong_position: bool = Field(
        default=True, description="Perpendicular deck: e_mid-ht ≥ 2 in. (Rp = 0.75)."
    )
    studs: PositiveInt | None = Field(
        default=None, description="Studs between mid-span and each support; None = designed."
    )
    shored: bool = False
    spacing_left: PositiveFloat | None = Field(
        default=None, description="Distance to the next beam on the left; None = from the model."
    )
    spacing_right: PositiveFloat | None = Field(default=None)
    edge_left: float | None = Field(
        default=None, ge=0.0, description="Distance to the slab edge on the left; None = none."
    )
    edge_right: float | None = Field(default=None, ge=0.0)
    construction_unbraced: float | None = Field(
        default=None,
        ge=0.0,
        description="Unbraced length before the concrete hardens; None = 0 with a "
        "perpendicular deck (it braces the flange), the span otherwise.",
    )


class CompositeSettings(BaseModel):
    """Slabs, beams and the load sets of the composite beam check."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default(
        "decks",
        "beams",
        "construction_cases",
        "construction_live",
        "live_cases",
        "live_limit",
        "deflection_method",
        "floor_bays",
    )

    decks: list[CompositeDeck] = Field(default_factory=list)
    beams: list[CompositeBeam] = Field(default_factory=list)
    construction_cases: list[DesignLoadSet] | None = Field(
        default=None,
        description="Unfactored cases on the steel before the concrete hardens; None = "
        "the dead load cases.",
    )
    construction_live: float | None = Field(
        default=None,
        ge=0.0,
        description="Construction live load per area; None = 25 psf (ASCE/SEI 37, as in "
        "the Manual's Example I.1).",
    )
    live_cases: list[DesignLoadSet] | None = Field(
        default=None,
        description="Unfactored cases of the live load deflection; None = the live load cases.",
    )
    live_limit: PositiveFloat = Field(default=360.0, description="Live load deflection span / n.")
    deflection_method: Literal["lower_bound", "equivalent"] = "lower_bound"
    floor_bays: list[FloorBay] = Field(
        default_factory=list, description="Bays checked for walking (AISC DG11 Chapter 4)."
    )

    def deck(self, name: str) -> CompositeDeck | None:
        wanted = name.strip().upper()
        return next((d for d in self.decks if d.name.strip().upper() == wanted), None)

    def beam(self, element_id: int) -> CompositeBeam | None:
        return next((b for b in self.beams if b.element_id == element_id), None)


def deck_rib_width(rib_bottom: float, rib_top: float) -> float:
    """I3.2c(a) ``wr``: the average width of the concrete rib, at most its width at the top."""
    return min(0.5 * (rib_bottom + rib_top), rib_top)


def with_deck(settings: CompositeSettings | None, deck: CompositeDeck) -> CompositeSettings:
    """``settings`` with ``deck`` added, replacing a slab of the same name."""
    base = settings or CompositeSettings()
    wanted = deck.name.strip().upper()
    decks = [d for d in base.decks if d.name.strip().upper() != wanted]
    return base.model_copy(update={"decks": [*decks, deck]})


__all__ = [
    "CompositeBeam",
    "CompositeDeck",
    "CompositeSettings",
    "DeckOrientation",
    "deck_rib_width",
    "with_deck",
]
