"""Common base class for all domain entities.

Every entity carries a positive integer ``id`` (used as the OpenSees tag
when the model is built) and an optional human-readable ``name``.
Entities are mutable: a field can be set in place, and
``validate_assignment`` checks every assignment against the field's type and
constraints. The GUI changes the model only through undo commands
(``commands/``), which record the previous value, so undo/redo does not need
immutable entities. Unknown keys are refused (``extra="forbid"``).
"""

from __future__ import annotations

import math
import warnings
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_serializer


class Entity(BaseModel):
    """Base class for every persisted domain object."""

    model_config = ConfigDict(
        frozen=False,  # individual setters allowed; we lock at the Project boundary
        extra="forbid",  # unknown JSON keys are an error, not a silent ignore
        validate_assignment=True,
        populate_by_name=True,
        # A NaN or an infinity has no place in a model: the JSON of a save
        # writes it as null, which no longer loads (services.persistence).
        allow_inf_nan=False,
    )

    id: PositiveInt = Field(
        ..., description="Unique tag within its kind. Used as the OpenSees tag."
    )
    name: str = Field(default="", description="Optional human-readable label.")


def omit_when_default(*names: str) -> Any:
    """A ``model_serializer`` leaving ``names`` out of a dump while they hold their default.

    For options added to an existing model: a project that does not use the
    option saves byte-identical to before, and loading fills the default back
    in. Assign the result to a class attribute::

        serialize_without_defaults = omit_when_default("integration")
    """

    @model_serializer(mode="wrap")
    def _serialize(self: BaseModel, handler: Any) -> Any:
        data = handler(self)
        fields = type(self).model_fields
        for name in names:
            if getattr(self, name) == fields[name].get_default(call_default_factory=True):
                data.pop(fields[name].alias or name, None)
        return data

    return _serialize


def non_finite_paths(data: Any, path: str = "") -> list[str]:
    """Where ``data`` (a ``model_dump``: dicts, lists, tuples, numbers) holds NaN or an infinity.

    Each place reads like ``nodes[1].coords[0]``. A model refuses such a value
    when it is built or assigned (``allow_inf_nan=False``); this walk catches
    one that got in another way, as an in-place edit of a list, before a save
    writes it out as ``null``.
    """
    if isinstance(data, float):
        return [] if math.isfinite(data) else [path or "value"]
    found: list[str] = []
    if isinstance(data, dict):
        for key, value in data.items():
            found += non_finite_paths(value, f"{path}.{key}" if path else str(key))
    elif isinstance(data, list | tuple):
        for index, value in enumerate(data):
            found += non_finite_paths(value, f"{path}[{index}]")
    return found


#: The largest Poisson's ratio a model accepts. At exactly 0.5 the bulk modulus
#: ``E / (3 (1 - 2 nu))`` is infinite and a solid or plate stiffness is singular.
NU_MAX = 0.49999999


def nearly_incompressible(data: Any, owner: str) -> Any:
    """Replace a stored ``nu`` of exactly 0.5 by :data:`NU_MAX`, with a warning.

    Files written before ``nu < 0.5`` was enforced keep opening: a model
    validator (``mode="before"``) calls this, and ``load_project`` passes the
    warning on to the log.
    """
    if not isinstance(data, dict) or data.get("nu") != 0.5:
        return data
    name = data.get("name") or data.get("id")
    warnings.warn(
        f"{owner} {name}: Poisson's ratio 0.5 makes the bulk modulus infinite; "
        f"it was set to {NU_MAX}.",
        UserWarning,
        stacklevel=2,
    )
    return {**data, "nu": NU_MAX}
