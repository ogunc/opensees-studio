"""Design settings models that other design models share (no imports of their own)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, PositiveInt


class DesignLoadSet(BaseModel):
    """One analysis case or load combination the check envelopes."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True)

    source: Literal["case", "combination"]
    ref_id: PositiveInt


__all__ = ["DesignLoadSet"]
