"""The special structural walls a project saves (ACI 318-19 18.10).

Kept apart from :mod:`core.design.aci318_walls`, which checks them, for the
reason ``rc_detail_model`` is: ``core.design.settings`` imports these models and
``Project`` imports the settings.

A wall pier is a stack of frame members that model the wall as a wide column
(one or more per storey, its section the wall's gross section). What it is made
of is a :class:`WallSection`: the length ``lw`` and thickness ``tw`` of a
rectangular wall, the vertical bars of each end (lines of bars across the
thickness at given distances from the end) and of the web (one or two curtains),
the horizontal bars, and the ties of the boundary. Lengths are in the project's
units; bars are named as the Concrete Section Wizard names them (``φ16``, ``#5``).
"""

from __future__ import annotations

from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveFloat,
    PositiveInt,
    model_validator,
)

from opensees_studio.core._base import omit_when_default


class BarLine(BaseModel):
    """One line of end bars across the thickness, at ``distance`` from the wall's end."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    distance: PositiveFloat
    bars: PositiveInt = 2
    """Bars of the line, spread across the thickness between the covers."""


class WallSection(BaseModel):
    """The concrete and the bars of a rectangular wall section."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    length: PositiveFloat
    """``lw``, the horizontal length of the wall (in its plane)."""
    thickness: PositiveFloat
    """``tw``, the web thickness ``b``."""
    cover: PositiveFloat
    """From the concrete face to the centre of the vertical bars."""
    boundary_bar: str = "φ20"
    boundary_lines: list[BarLine] = Field(default_factory=list)
    """The lines of end bars, from each end of the wall (both ends alike). Empty:
    no end bars, only the web curtains."""
    web_bar: str = "φ12"
    web_spacing: PositiveFloat
    """Largest spacing of the vertical web bars of one curtain."""
    web_count: NonNegativeInt | None = None
    """Vertical bars of one curtain between the end bars; None: as many as
    ``web_spacing`` needs, evenly spaced."""
    curtains: Literal[1, 2] = 2
    horizontal_bar: str = "φ12"
    horizontal_spacing: PositiveFloat
    """Spacing of the horizontal bars (one per curtain at each level)."""
    tie: str | None = None
    """Hoops and crossties of the ends (special boundary elements, 18.10.6.5)."""
    tie_spacing: PositiveFloat | None = None
    tie_legs_long: PositiveInt = 2
    """Legs crossing the wall's length (perpendicular to it): ``Ash`` for ``bc``
    along the length of the boundary."""
    tie_legs_thick: PositiveInt = 2
    """Legs crossing the thickness: ``Ash`` for ``bc`` across the thickness."""
    serialize_without_defaults = omit_when_default(
        "web_count", "tie", "tie_spacing", "tie_legs_long", "tie_legs_thick"
    )

    @model_validator(mode="after")
    def _fits(self) -> WallSection:
        if 2.0 * self.cover >= self.thickness:
            raise ValueError("The cover does not fit in the wall thickness.")
        if any(line.distance >= self.length / 2.0 for line in self.boundary_lines):
            raise ValueError("Every line of end bars must be in its half of the wall.")
        return self


class WallPier(BaseModel):
    """One wall: its frame members and what it is made of."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    name: str
    element_ids: list[PositiveInt] = Field(min_length=1)
    """The frame members of the wall, in any order (sorted by elevation)."""
    section: WallSection
    sections: dict[int, WallSection] = Field(default_factory=dict)
    """A different section for some members (bars that change with height)."""
    in_plane: Literal["M3", "M2"] = "M3"
    """The member's moment in the wall's plane: M3 (about local z, shear V2) when
    the wall's length is along the section's local y, M2 otherwise."""
    fc: PositiveFloat
    """``f'c`` of the wall's concrete."""
    fy: PositiveFloat
    """``fy`` of the vertical bars."""
    fyt: PositiveFloat | None = None
    """``fyt`` of the horizontal bars and ties; None: ``fy``."""
    es: PositiveFloat | None = None
    """Modulus of the bars; None: 200 GPa."""
    delta_u: PositiveFloat | None = None
    """``δu``, the design displacement of the top of the wall (Cd δe / Ie);
    None: the largest in-plane displacement of the seismic cases times the
    design settings' drift amplification."""
    storeys: PositiveInt | None = None
    """``ns`` of 18.10.3.1.3; None: the members of the stack."""
    serialize_without_defaults = omit_when_default(
        "sections", "in_plane", "fyt", "es", "delta_u", "storeys"
    )

    def section_of(self, element_id: int) -> WallSection:
        return self.sections.get(element_id, self.section)


class CouplingBeam(BaseModel):
    """A coupling beam between two wall piers (ACI 318-19 18.10.7).

    Its frame members span the clear length between the piers (rigid offsets or
    links reach the piers' axes). Reinforced with two intersecting groups of
    diagonal bars (``diagonal_bar`` set) or as a beam of 18.6 (stirrups only).
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    name: str
    element_ids: list[PositiveInt] = Field(min_length=1)
    height: PositiveFloat
    """``h``, the overall depth of the beam."""
    width: PositiveFloat
    """``bw``, the web width (the wall thickness)."""
    clear_length: PositiveFloat | None = None
    """``ln``; None: the length of its members."""
    in_plane: Literal["M3", "M2"] = "M3"
    """The members' moment in the wall's plane (shear V2 for M3, V3 for M2)."""
    fc: PositiveFloat
    fy: PositiveFloat
    """``fy`` of the diagonal (or longitudinal) bars."""
    fyt: PositiveFloat | None = None
    """``fyt`` of the ties and stirrups; None: ``fy``."""
    cover: PositiveFloat
    """Clear cover to the outside of the ties."""
    diagonal_bar: str | None = None
    diagonal_bars: PositiveInt = 4
    """Bars in each diagonal group (18.10.7.4(b): at least four)."""
    alpha: PositiveFloat | None = None
    """Angle of the diagonals with the beam's axis, degrees; None: from
    ``diagonal_offset``."""
    diagonal_offset: PositiveFloat | None = None
    """From the top (and bottom) face to the centroid of a diagonal group at the
    pier's face: ``tan α = (h - 2 offset) / ln``."""
    confinement: Literal["section", "diagonals"] = "section"
    """18.10.7.4(d) (the whole section) or (c) (each diagonal group)."""
    group_width: PositiveFloat | None = None
    """(c): outside width of a diagonal group's cage, across ``bw``."""
    group_depth: PositiveFloat | None = None
    """(c): outside depth of a diagonal group's cage, in the beam's plane."""
    tie: str | None = None
    tie_spacing: PositiveFloat | None = None
    """Along the beam (the diagonals for (c))."""
    tie_legs_vertical: PositiveInt = 2
    """Legs crossing ``bw`` (vertical legs of hoops and crossties, (d)) or
    crossing a group's width ((c))."""
    tie_legs_horizontal: PositiveInt = 2
    """Legs crossing ``h`` ((d)) or a group's depth ((c))."""
    stirrup: str | None = None
    """Without diagonals: the stirrups of 18.6.5."""
    stirrup_spacing: PositiveFloat | None = None
    stirrup_legs: PositiveInt = 2
    serialize_without_defaults = omit_when_default(
        "clear_length",
        "in_plane",
        "fyt",
        "diagonal_bar",
        "diagonal_bars",
        "alpha",
        "diagonal_offset",
        "confinement",
        "group_width",
        "group_depth",
        "tie",
        "tie_spacing",
        "tie_legs_vertical",
        "tie_legs_horizontal",
        "stirrup",
        "stirrup_spacing",
        "stirrup_legs",
    )


class PileDesign(BaseModel):
    """A cast-in-place concrete pile (ACI 318-19 18.13.5.7): its members and reinforcement.

    Its frame members run down from the bottom of the cap (the highest joint);
    springs of the soil (Assign → Pile Soil Springs) give the forces along it.
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    name: str
    element_ids: list[PositiveInt] = Field(min_length=1)
    diameter: PositiveFloat
    cover: PositiveFloat
    """Clear cover to the spiral or ties."""
    bar: str
    """Longitudinal bars, evenly around the circle."""
    bars: PositiveInt = Field(ge=4)
    spiral: str
    """Spiral or hoop bar."""
    pitch: PositiveFloat
    """Spiral pitch or hoop spacing in the confinement zone at the top."""
    pitch_below: PositiveFloat | None = None
    """Spacing in the rest of the reinforced length; None: ``pitch``."""
    transverse: Literal["spiral", "hoops"] = "spiral"
    reinforced_length: PositiveFloat | None = None
    """Length of the longitudinal bars from the top; None: the whole pile."""
    fc: PositiveFloat
    fy: PositiveFloat
    fyt: PositiveFloat | None = None
    """None: ``fy``."""
    sdc: Literal["C", "D"] = "D"
    """``C``: SDC C; ``D``: SDC D, E or F."""
    soft_site: bool = False
    """Site Class E or F (SDC D-F): the third column of Table 18.13.5.7.1."""
    serialize_without_defaults = omit_when_default(
        "pitch_below", "transverse", "reinforced_length", "fyt", "sdc", "soft_site"
    )
