"""What a project saves about its SJI joists and joist girders (Design → Steel Joists).

``DesignSettings.joists`` is ``None`` until the dialog is used, so a project
that never used it saves byte-identical. The **catalog** is the user's own copy
of the SJI load tables, imported from their PDF or a CSV
(``services.joist_catalog``); the program ships none. Catalog values are in
SJI's units (span ft, loads plf, depth in., weight lb/ft) whatever the
project's units; the check converts.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

from opensees_studio.core._base import omit_when_default
from opensees_studio.core.design.settings_base import DesignLoadSet


class JoistCatalogEntry(BaseModel):
    """One designation of a load table: its spans with the total and the L/360 load."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    designation: str = Field(..., min_length=1)
    method: Literal["LRFD", "ASD"]
    depth: float = Field(default=0.0, ge=0.0, description="Nominal depth, in.")
    weight: float = Field(default=0.0, ge=0.0, description="Approximate weight, lb/ft.")
    spans: list[PositiveFloat] = Field(default_factory=list, description="Spans, ft.")
    total: list[float] = Field(default_factory=list, description="Total load per span, plf.")
    red: list[float | None] = Field(
        default_factory=list, description="Unfactored live load for span/360 per span, plf."
    )


class JoistMember(BaseModel):
    """A member of the model that is a joist (a catalog designation) or a joist girder."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    element_id: PositiveInt
    designation: str = Field(
        ..., min_length=1, description="A catalog designation (10K1) or a girder (44G8N15.5K)."
    )


class JoistSettings(BaseModel):
    """Catalog, members and the live load cases of the SJI joist check."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)
    serialize_without_defaults = omit_when_default("catalog", "members", "live_cases", "live_limit")

    catalog: list[JoistCatalogEntry] = Field(default_factory=list)
    members: list[JoistMember] = Field(default_factory=list)
    live_cases: list[DesignLoadSet] | None = Field(
        default=None, description="Unfactored live load cases; None = the live load cases."
    )
    live_limit: PositiveFloat = Field(
        default=360.0, description="Live load deflection span / n (SJI 100 5.10)."
    )

    def entry(self, designation: str, method: str) -> JoistCatalogEntry | None:
        wanted = designation.strip().upper()
        return next(
            (
                e
                for e in self.catalog
                if e.designation.strip().upper() == wanted and e.method == method
            ),
            None,
        )

    def member(self, element_id: int) -> JoistMember | None:
        return next((m for m in self.members if m.element_id == element_id), None)


__all__ = ["JoistCatalogEntry", "JoistMember", "JoistSettings"]
