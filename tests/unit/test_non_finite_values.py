"""NaN and infinity never reach a saved project (audit 2026-12-05, A1).

JSON writes a non-finite float as ``null``, which no longer validates as a
number: a project holding one saved without a word and then refused to open.
The models refuse such a value, the Model Tables refuse the text, and a save
that still finds one writes nothing, so the user's file stays as it was.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from opensees_studio.core import NodalLoad, Node, PathTimeSeries, Project
from opensees_studio.core._base import non_finite_paths
from opensees_studio.core.model_tables import apply_tables, model_tables
from opensees_studio.services import load_project, save_project

BAD = (math.nan, math.inf, -math.inf)


@pytest.mark.parametrize("value", BAD)
def test_a_node_refuses_a_non_finite_coordinate(value: float) -> None:
    with pytest.raises(ValidationError):
        Node(id=1, coords=(value, 0.0, 0.0))
    node = Node(id=1, coords=(0.0, 0.0, 0.0))
    with pytest.raises(ValidationError):
        node.coords = (0.0, value, 0.0)


@pytest.mark.parametrize("value", BAD)
def test_loads_and_series_refuse_non_finite_values(value: float) -> None:
    with pytest.raises(ValidationError):
        NodalLoad(node_id=1, forces=(value, 0.0, 0.0, 0.0, 0.0, 0.0))
    with pytest.raises(ValidationError):
        PathTimeSeries(id=1, dt=0.01, values=[0.0, value])


@pytest.mark.parametrize("text", ["nan", "inf", "-inf", "1e400"])
def test_the_model_tables_refuse_a_non_finite_number(text: str) -> None:
    project = Project(nodes=[Node(id=1, coords=(0.0, 0.0, 0.0))])
    table = model_tables(project)[0]
    rows = [list(row) for row in table.rows]
    rows[0][table.columns.index("Y")] = text
    with pytest.raises(ValueError, match="not a finite number"):
        apply_tables(project, {table.name: rows})


def test_non_finite_paths_names_each_place() -> None:
    data = {"nodes": [{"coords": (0.0, 1.0)}, {"coords": (math.nan, math.inf)}], "x": 1}
    assert non_finite_paths(data) == ["nodes[1].coords[0]", "nodes[1].coords[1]"]
    assert non_finite_paths({"a": [1.0, 2, "text", None]}) == []


def test_a_save_that_finds_a_nan_writes_nothing(tmp_path: Path) -> None:
    target = tmp_path / "model.osmodel"
    project = Project(
        time_series=[PathTimeSeries(id=1, dt=0.01, values=[0.0, 1.0])],
        nodes=[Node(id=1, coords=(0.0, 0.0, 0.0))],
    )
    save_project(project, target)
    before = target.read_bytes()
    # An in-place edit of a list skips the model's validation.
    project.time_series[0].values.append(math.nan)
    with pytest.raises(ValueError, match=re.escape("time_series[0].values[2]")):
        save_project(project, target)
    assert target.read_bytes() == before
    assert list(tmp_path.iterdir()) == [target]
    assert load_project(target).time_series[0].values == [0.0, 1.0]
