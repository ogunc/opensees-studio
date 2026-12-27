"""The reinforcement a project saves for each concrete member (Design → Concrete Reinforcement).

Kept apart from :mod:`core.design.rc_design`, which computes it with the ACI 318
functions: ``core.design.settings`` imports these models and ``Project`` imports
the settings, so they must not pull the design (and through it ``core``) back
in. Same split as ``shear_tab_model``.

Lengths are in the project's units; bars are named as the Concrete Section
Wizard names them (``φ20``, ``#6``). A beam's faces are its **top** and
**bottom** as built (the design finds which local face is up), in three zones:
the end at node i, the middle and the end at node j.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, PositiveFloat, PositiveInt

from opensees_studio.core._base import omit_when_default


class BarGroup(BaseModel):
    """``n`` bars of one size in one layer of one face."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    n: NonNegativeInt
    bar: str

    def label(self) -> str:
        return f"{self.n} {self.bar}" if self.n else "—"


class RcBeamDetail(BaseModel):
    """Longitudinal bars per face and zone, and the stirrups, of one beam."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    kind: Literal["beam"] = "beam"
    element_id: PositiveInt
    top: tuple[BarGroup, BarGroup, BarGroup]
    """At end i, in the middle, at end j."""
    bottom: tuple[BarGroup, BarGroup, BarGroup]
    top_is_positive_y: bool = True
    """Whether the top face is the local +y face of the section (the wizard's depth axis)."""
    cover: PositiveFloat
    """From the concrete face to the outside of the longitudinal bars (clear cover + stirrup)."""
    stirrup: str = "φ10"
    legs: PositiveInt = 2
    spacing_end: PositiveFloat
    spacing_middle: PositiveFloat
    end_length: PositiveFloat
    """Length of each end zone, from the support (2 h)."""
    side: BarGroup | None = None
    """Torsion bars on **each** side face, evenly between the top and the bottom ones."""

    serialize_without_defaults = omit_when_default("side")


class RcColumnDetail(BaseModel):
    """Bars of one column, laid out as the Concrete Section Wizard lays them, and its ties."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    kind: Literal["column"] = "column"
    element_id: PositiveInt
    bar: str
    n_top: PositiveInt = Field(ge=2)
    """Bars on each local ±y face (spread along z), corners included."""
    n_side: NonNegativeInt
    """Intermediate bars on each local ±z face."""
    cover: PositiveFloat
    tie: str = "φ10"
    legs: PositiveInt = 2
    """Legs crossing the shear along y (outside the end zones of a special frame too)."""
    spacing: PositiveFloat
    """Tie spacing (outside the end zones when ``spacing_end`` is set)."""
    legs_z: PositiveInt | None = None
    """Legs crossing the shear along z, when they differ from ``legs`` (crossties)."""
    spacing_end: PositiveFloat | None = None
    """Hoop spacing over ``end_length`` from each end (special frame, 18.7.5)."""
    end_length: PositiveFloat | None = None
    n_round: PositiveInt | None = None
    """Bars of a circular column, evenly around it (``n_top`` and ``n_side`` do not apply)."""
    spiral: bool = False
    """The tie of a circular column is a spiral and ``spacing`` its pitch."""

    serialize_without_defaults = omit_when_default("n_round", "spiral")

    @property
    def bar_count(self) -> int:
        if self.n_round is not None:
            return self.n_round
        return 2 * self.n_top + 2 * self.n_side


RcMemberDetail = Annotated[RcBeamDetail | RcColumnDetail, Field(discriminator="kind")]
