"""Every kind of time series comes back from save and load as it was defined.

An inline Path series that named its source file in ``file_path`` used to turn into
a ground-motion catalog record on load (the migration of schema 1 files ran on every
file), and the next save dropped its values for a reference to the file. Inline stays
inline, a catalog series stays a catalog series, with the same values, time step and
factor.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from opensees_studio.core import (
    ConstantTimeSeries,
    LinearTimeSeries,
    PathTimeSeries,
    Project,
    PulseTimeSeries,
    RectangularTimeSeries,
    TriangleTimeSeries,
    TrigTimeSeries,
    import_record,
)
from opensees_studio.services import load_project, save_project

VALUES = [0.0, 0.25, -0.5, 0.125, 0.0]


def _record(folder: Path) -> Path:
    path = folder / "data" / "motion.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(repr(v) for v in VALUES) + "\n", encoding="utf-8")
    return path


def _series(folder: Path) -> tuple[list[Any], list[Any]]:
    record, values = import_record(
        _record(folder), base_dir=folder, record_id=1, format="single_column", dt=0.02
    )
    series = [
        LinearTimeSeries(id=1, factor=2.5),
        ConstantTimeSeries(id=2, factor=0.5),
        PathTimeSeries(id=3, name="dt", dt=0.01, factor=9.81, values=VALUES),
        PathTimeSeries(id=4, name="times", times=[0.0, 1.0, 2.0, 3.0, 4.0], values=VALUES),
        # Inline values that only name the file they came from.
        PathTimeSeries(
            id=5, name="inline", dt=0.02, factor=3.0, values=VALUES, file_path="motion.txt"
        ),
        PathTimeSeries(id=6, name="catalog", dt=0.02, factor=1.5, values=values, record_id=1),
        TrigTimeSeries(id=7, t_start=0.0, t_end=2.0, period=0.5, factor=1.2),
        TriangleTimeSeries(id=8, t_start=0.0, t_end=2.0, period=0.5),
        RectangularTimeSeries(id=9, t_start=0.5, t_end=1.5),
        PulseTimeSeries(id=10, t_start=0.0, t_end=2.0, period=0.5),
    ]
    return series, [record]


def test_every_kind_of_series_round_trips(tmp_path: Path) -> None:
    series, records = _series(tmp_path)
    project = Project(ndm=2, ndf=3, time_series=series, ground_motions=records)
    path = save_project(project, tmp_path / "model.osmodel")
    loaded = load_project(path)
    assert [g.model_dump() for g in loaded.ground_motions] == [g.model_dump() for g in records]
    for before, after in zip(series, loaded.time_series, strict=True):
        assert after.model_dump() == before.model_dump(), before.id
    # And again: a second save and load changes nothing.
    again = load_project(save_project(loaded, tmp_path / "again.osmodel"))
    assert [s.model_dump() for s in again.time_series] == [s.model_dump() for s in series]


def test_an_inline_series_keeps_its_values_in_the_file(tmp_path: Path) -> None:
    series, _records = _series(tmp_path)
    project = Project(ndm=2, ndf=3, time_series=series[4:5])
    loaded = load_project(save_project(project, tmp_path / "model.osmodel"))
    inline = loaded.time_series[0]
    assert isinstance(inline, PathTimeSeries)
    assert inline.record_id is None and not loaded.ground_motions
    assert (inline.values, inline.dt, inline.factor) == (VALUES, 0.02, 3.0)


@pytest.mark.parametrize("schema", [1])
def test_a_schema_1_file_still_migrates_its_named_series(tmp_path: Path, schema: int) -> None:
    """The migration is for the files written before the catalog, and only for them."""
    import json

    _record(tmp_path)
    project = Project(
        ndm=2,
        ndf=3,
        time_series=[
            PathTimeSeries(id=1, name="m", dt=0.02, values=VALUES, file_path="motion.txt")
        ],
    )
    payload = project.model_dump(mode="json", by_alias=True)
    payload["schema_version"] = schema
    payload.pop("ground_motions", None)
    payload["time_series"][0].pop("record_id", None)
    path = tmp_path / "legacy.osmodel"
    path.write_text(json.dumps(payload), encoding="utf-8")
    loaded = load_project(path)
    assert loaded.time_series[0].record_id == 1  # type: ignore[union-attr]
    assert loaded.ground_motions[0].source_path == "data/motion.txt"
