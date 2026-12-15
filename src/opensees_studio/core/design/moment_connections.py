"""The project's AISC 358-22 end-plate (Ch. 6) and WUF-W (Ch. 8) moment connections.

``Project.moment_connections`` holds them, each tied to one beam element and
the column it frames into; ``type`` tells them apart. Stresses left at None
take the defaults of the check (end plate A572 Gr. 50: 50 / 65 ksi; the
stiffener and the shear plate as the end plate or the beam). No Qt.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

from opensees_studio.core._base import omit_when_default

#: AISC 360-16 Table J3.2, ksi: (Fnt, Fnv threads included, Fnv threads excluded).
BOLT_STRESSES: dict[str, tuple[float, float, float]] = {
    "A325": (90.0, 54.0, 68.0),
    "A490": (113.0, 68.0, 84.0),
}


class EndPlateConnection(BaseModel):
    """An extended end plate (4E, 4ES or 8ES) of AISC 358-22 Chapter 6."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default(
        "name",
        "pb",
        "bolt_group",
        "threads_excluded",
        "fyp",
        "fup",
        "ts",
        "fys",
        "tcp",
        "weld_leg",
    )

    type: Literal["end_plate"] = "end_plate"
    id: PositiveInt
    name: str = ""
    beam_element_id: PositiveInt
    column_element_id: PositiveInt
    kind: Literal["4E", "4ES", "8ES"] = "4E"
    bp: PositiveFloat = Field(description="End plate width.")
    tp: PositiveFloat = Field(description="End plate thickness.")
    g: PositiveFloat = Field(description="Gage between the bolt columns.")
    pfi: PositiveFloat = Field(
        description="Inside face of the beam flange to the nearest bolt row."
    )
    pfo: PositiveFloat = Field(
        description="Outside face of the beam flange to the nearest bolt row."
    )
    de: PositiveFloat = Field(description="Outer bolt row to the edge of the plate.")
    pb: PositiveFloat | None = Field(default=None, description="Bolt row spacing (8ES).")
    db: PositiveFloat = Field(description="Bolt diameter.")
    bolt_group: Literal["A325", "A490"] = "A490"
    threads_excluded: bool = False
    fyp: PositiveFloat | None = Field(default=None, description="End plate Fy; None = 50 ksi.")
    fup: PositiveFloat | None = Field(default=None, description="End plate Fu; None = 65 ksi.")
    ts: PositiveFloat | None = Field(default=None, description="Stiffener thickness (4ES, 8ES).")
    fys: PositiveFloat | None = Field(default=None, description="Stiffener Fy; None = the plate's.")
    tcp: PositiveFloat | None = Field(
        default=None, description="Column continuity plate thickness; None = unstiffened."
    )
    weld_leg: PositiveFloat | None = Field(
        default=None, description="Fillet leg of the flange-to-plate joint (w of lb)."
    )


class WufWConnection(BaseModel):
    """A welded unreinforced flange-welded web connection of AISC 358-22 Chapter 8."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default(
        "name", "plate_thickness", "plate_height", "plate_fy", "weld_leg", "fexx"
    )

    type: Literal["wuf_w"] = "wuf_w"
    id: PositiveInt
    name: str = ""
    beam_element_id: PositiveInt
    column_element_id: PositiveInt
    plate_thickness: PositiveFloat | None = Field(
        default=None, description="Single shear plate thickness; None = the beam web."
    )
    plate_height: PositiveFloat | None = Field(
        default=None, description="Single plate height hp; None leaves its weld unchecked."
    )
    plate_fy: PositiveFloat | None = Field(default=None, description="Plate Fy; None = 50 ksi.")
    weld_leg: PositiveFloat | None = Field(
        default=None, description="Fillet leg of the plate-to-column weld; None = CJP."
    )
    fexx: PositiveFloat | None = Field(default=None, description="Electrode Fexx; None = 70 ksi.")


MomentConnection = Annotated[EndPlateConnection | WufWConnection, Field(discriminator="type")]
"""One entry of ``Project.moment_connections``."""

__all__ = ["BOLT_STRESSES", "EndPlateConnection", "MomentConnection", "WufWConnection"]
