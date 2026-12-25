"""The examples of an audit as test parameters, the slowest ones a case at a time.

An audit that solves every case of every example is one test per example. The four
long cases of ``rc_frame_3d`` take half a minute each, so that example alone would
decide how long CI takes: it is one test per case instead, which processes and CI
shards (``tests/sharding.py``) can share. A case solved on its own solves the cases it
starts from first, so its results are the same.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import pytest

from opensees_studio.services import load_project
from tests.integration._namadchi import EXAMPLES

ONE_CASE_AT_A_TIME = ("rc_frame_3d",)


def example_params(names: Iterable[str]) -> list[Any]:
    """``(example, None)`` for all its cases together, or ``(example, case id)`` for one."""
    params = []
    for name in sorted(names):
        if name in ONE_CASE_AT_A_TIME:
            cases = load_project(EXAMPLES / f"{name}.osmodel").analyses
            params += [pytest.param(name, c.id, id=f"{name}-case{c.id}") for c in cases]
        else:
            params.append(pytest.param(name, None, id=name))
    return params
