"""One instance of every class a project can store, built from the field types.

Each required field gets a value that satisfies its declared bounds; a list or
tuple of objects gets as many as its minimum length (at least one, so the
classes inside are reached), each tuple of ids distinct values. The few classes
whose validators need consistent numbers get theirs in ``EXPLICIT``.
"""

from __future__ import annotations

import contextlib
import enum
import itertools
import types
import typing
from typing import Any, Literal

from pydantic import BaseModel

_counter = itertools.count(1)

#: The classes :func:`instance` has made: a union or an optional field prefers one not made yet.
PRODUCED: set[str] = set()


def _models_in(t: Any) -> list[type[BaseModel]]:
    if isinstance(t, type) and issubclass(t, BaseModel):
        return [t]
    return [m for a in typing.get_args(t) for m in _models_in(a)]


def storable_classes(root: type[BaseModel]) -> dict[str, type[BaseModel]]:
    seen: dict[str, type[BaseModel]] = {}

    def walk(t: Any) -> None:
        if typing.get_origin(t) is not None:
            for a in typing.get_args(t):
                walk(a)
        elif isinstance(t, type) and issubclass(t, BaseModel) and t.__name__ not in seen:
            seen[t.__name__] = t
            for f in t.model_fields.values():
                walk(f.annotation)

    walk(root)
    return seen


def _bounds(meta: tuple[Any, ...]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for m in meta:
        for name in ("gt", "ge", "lt", "le", "min_length", "max_length"):
            if getattr(m, name, None) is not None:
                out[name] = getattr(m, name)
    return out


def _number(meta: tuple[Any, ...], integer: bool) -> Any:
    b = _bounds(meta)
    lo = b.get("gt", b.get("ge"))
    hi = b.get("lt", b.get("le"))
    if lo is not None and hi is not None:
        v = (lo + hi) / 2
    elif hi is not None:
        v = min(1.0, hi - 1.0) if hi <= 1 else 1.0
    elif lo is not None:
        v = lo + 1
    else:
        v = 1.0
    return round(v) if integer else float(v)


def value(t: Any, meta: tuple[Any, ...] = ()) -> Any:
    o, args = typing.get_origin(t), typing.get_args(t)
    if o is typing.Annotated:
        return value(args[0], meta + tuple(args[1:]))
    if o is Literal:
        return args[0]
    if o in (typing.Union, types.UnionType):
        last: Exception | None = None
        fresh = [a for a in args if any(m.__name__ not in PRODUCED for m in _models_in(a))]
        for a in [*fresh, *args]:
            if a is type(None):
                continue
            try:
                return value(a, meta)
            except Exception as e:  # try the next member
                last = e
        if type(None) in args:
            return None
        raise last or TypeError(t)
    if o in (list, set, frozenset):
        n = max(1, _bounds(meta).get("min_length", 1))
        item = args[0] if args else int
        items = [value(item) for _ in range(n)]
        for model in _models_in(item):  # one of each kind the list can hold
            if model.__name__ not in PRODUCED:
                with contextlib.suppress(Exception):  # a kind this list cannot take here
                    items.append(instance(model))
        return items
    if o is tuple:
        if len(args) == 2 and args[1] is Ellipsis:
            n = max(1, _bounds(meta).get("min_length", 1))
            return tuple(value(args[0]) for _ in range(n))
        return tuple(value(a) for a in args)
    if o is dict:
        return {}
    if t is bool:
        return False
    if t is int:
        b = _bounds(meta)
        if not b or (set(b) <= {"gt", "ge"} and b.get("gt", b.get("ge")) in (0, 1)):
            return next(_counter)  # an id or a count: distinct, so tuples of ids are too
        return _number(meta, True)
    if t is float:
        return _number(meta, False)
    if t is str:
        return "A"
    if isinstance(t, type) and issubclass(t, enum.Enum):
        return next(iter(t))
    if isinstance(t, type) and issubclass(t, BaseModel):
        return instance(t)
    raise TypeError(t)


EXPLICIT: dict[str, dict[str, Any]] = {
    "BuiltUpShape": {"d": 0.5, "bf": 0.2, "tf": 0.02, "tw": 0.01},
    "CatalogMaterial": {"gid_name": "Steel01"},
    "ElasticMultiLinear": {"points": [(-0.01, -2.0), (0.0, 0.0), (0.01, 2.0)]},
    "CouplingBeam": {"spandrel_label": "S1"},
    "FlangePlateJoint": {"gage": 0.1, "bolt_diameter": 0.02, "first_bolt": 2.0},
    "GussetJoint": {"support": "single"},
    "ColdFormedShape": {"profile": "CU", "d": 0.2, "bf": 0.07, "t": 0.002},
    "MasonryWall": {"start": (0.0, 0.0), "end": (4.0, 0.0)},
    "MVLEMElement": {"steel_ratios": (0.01,)},
    "PathTimeSeries": {"dt": 0.01, "values": [0.0, 1.0, 0.0]},
    "QuadPatch": {
        "y_i": -1.0,
        "z_i": -1.0,
        "y_j": 1.0,
        "z_j": -1.0,
        "y_k": 1.0,
        "z_k": 1.0,
        "y_l": -1.0,
        "z_l": 1.0,
    },
    "ResponseSpectrum": {"periods": [0.1, 1.0], "accelerations": [2.0, 1.0]},
    "RigidDiaphragm": {"constrained_nodes": (2, 3)},
    "RigidLink": {"retained_node": 1, "constrained_node": 2},
    "ShearTabDesign": {"end": "i"},
    "SpectrumDirection": {"direction": 2},
    "TargetSpectrum": {"sds": 1.0, "sd1": 0.4},
    "TwoNodeLinkElement": {"dirs": (1,)},
    "WallPier": {"pier_label": "P1"},
    "WallSection": {
        "length": 4.0,
        "thickness": 0.3,
        "cover": 0.05,
        "boundary_lines": [{"distance": 0.1}],
        "web_spacing": 0.2,
        "horizontal_spacing": 0.2,
    },
}


def instance(cls: type[BaseModel]) -> BaseModel:
    kwargs: dict[str, Any] = {}
    for name, field in cls.model_fields.items():
        if name in EXPLICIT.get(cls.__name__, {}):
            kwargs[name] = EXPLICIT[cls.__name__][name]
        elif field.is_required() or _bounds(tuple(field.metadata)).get("min_length"):
            kwargs[name] = value(field.annotation, tuple(field.metadata))
    PRODUCED.add(cls.__name__)
    made = cls(**kwargs)
    for name, field in cls.model_fields.items():  # optional fields that reach new classes
        if name in kwargs or not any(
            m.__name__ not in PRODUCED for m in _models_in(field.annotation)
        ):
            continue
        try:
            made = cls(**{**kwargs, name: value(field.annotation, tuple(field.metadata))})
            kwargs[name] = getattr(made, name)
        except Exception:  # its validators want a value of its own
            made = cls(**kwargs)
    return made
