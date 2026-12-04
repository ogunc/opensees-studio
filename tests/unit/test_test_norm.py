"""The norm of the convergence test: model, validation, file and the ``test`` arguments."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from opensees_studio.core import (
    LinearTimeSeries,
    NodalLoad,
    Node,
    PlainLoadPattern,
    Project,
    PushoverCase,
    StaticCase,
    TransientCase,
)
from opensees_studio.core.analysis import NORM_TESTS, TEST_NORMS
from opensees_studio.core.analysis import test_args as ops_test_args
from opensees_studio.services import load_project, save_project


def _project(*cases: object) -> Project:
    return Project(
        ndm=2,
        ndf=3,
        nodes=[
            Node(id=1, coords=(0.0, 0.0, 0.0), restraint=(True,) * 6),
            Node(id=2, coords=(0.0, 0.0, 3.0)),
        ],
        time_series=[LinearTimeSeries(id=1)],
        load_patterns=[
            PlainLoadPattern(
                id=1,
                time_series_id=1,
                nodal_loads=[NodalLoad(node_id=2, forces=(1.0, 0.0, 0.0, 0.0, 0.0, 0.0))],
            )
        ],
        analyses=list(cases),  # type: ignore[arg-type]
    )


def test_the_offered_norms_start_with_the_default() -> None:
    assert list(TEST_NORMS) == [2, 0, 1]
    assert {"NormDispIncr", "NormUnbalance"} <= NORM_TESTS
    assert "EnergyIncr" not in NORM_TESTS and "FixedNumIter" not in NORM_TESTS


@pytest.mark.parametrize(
    ("test", "norm", "args"),
    [
        ("NormDispIncr", 2, (1e-6, 25)),  # what earlier builds wrote
        ("NormDispIncr", 0, (1e-6, 25, 0, 0)),
        ("NormUnbalance", 1, (1e-6, 25, 0, 1)),
        ("RelativeTotalNormDispIncr", 0, (1e-6, 25, 0, 0)),
        ("EnergyIncr", 2, (1e-6, 25)),
        ("NormDispAndUnbalance", 2, (1e-6, 1e-6, 25, 0)),  # print flag: refused without it
        ("NormDispOrUnbalance", 2, (1e-6, 1e-6, 25, 0)),
        ("FixedNumIter", 2, (25,)),
    ],
)
def test_the_test_arguments_carry_the_norm(test: str, norm: int, args: tuple) -> None:  # type: ignore[type-arg]
    assert ops_test_args(test, 1e-6, 25, norm) == args


@pytest.mark.parametrize("cls", [StaticCase, TransientCase, PushoverCase])
def test_a_test_without_a_norm_refuses_one(cls: type) -> None:
    extra = {
        StaticCase: {"pattern_ids": [1]},
        TransientCase: {"dt": 0.01, "n_steps": 10},
        PushoverCase: {"control_node": 2, "control_dof": 1, "target_disp": 0.1},
    }[cls]
    with pytest.raises(ValidationError, match="takes no norm"):
        cls(id=1, test="EnergyIncr", test_norm=0, **extra)
    assert cls(id=1, test="EnergyIncr", **extra).test_norm == 2


def test_the_default_norm_is_left_out_of_the_file_and_others_round_trip(tmp_path: Path) -> None:
    cases = [
        StaticCase(id=1, pattern_ids=[1]),
        StaticCase(id=2, pattern_ids=[1], test="NormUnbalance", test_norm=0),
        TransientCase(id=3, pattern_ids=[1], dt=0.01, n_steps=10, test_norm=1),
        PushoverCase(
            id=4, pattern_ids=[1], control_node=2, control_dof=1, target_disp=0.1, test_norm=0
        ),
    ]
    path = save_project(_project(*cases), tmp_path / "m.osmodel")
    stored = {c["id"]: c for c in json.loads(path.read_text(encoding="utf-8"))["analyses"]}
    assert "test_norm" not in stored[1]
    assert (stored[2]["test_norm"], stored[3]["test_norm"], stored[4]["test_norm"]) == (0, 1, 0)
    loaded = load_project(path)
    assert [c.test_norm for c in loaded.analyses] == [2, 0, 1, 0]  # type: ignore[union-attr]


def test_a_file_from_before_the_norm_reads_as_the_2_norm(tmp_path: Path) -> None:
    path = save_project(_project(StaticCase(id=1, pattern_ids=[1])), tmp_path / "m.osmodel")
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert "test_norm" not in json.dumps(payload)
    assert load_project(path).analyses[0].test_norm == 2  # type: ignore[union-attr]
