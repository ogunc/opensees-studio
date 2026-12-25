"""The CI shards run every test file exactly once, balanced by time."""

from __future__ import annotations

from pathlib import Path

import pytest
from tools.shard_weights import file_of, weights_of

from tests.conftest import shares_a_fixture
from tests.sharding import assign, load_weights, parse_shard, unit_of, unit_weights

ROOT = Path(__file__).resolve().parents[2]


def _files() -> list[str]:
    return [p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").rglob("test_*.py")]


@pytest.mark.parametrize("total", [1, 3, 5])
def test_every_file_is_in_exactly_one_shard(total: int) -> None:
    files = _files()
    shards = assign(files, total, load_weights())
    assert sorted(shards) == sorted(files)
    assert set(shards.values()) == set(range(1, total + 1))
    assert shards == assign(reversed(files), total, load_weights())  # the same in every job


def test_the_slow_files_are_spread() -> None:
    weights = {"a": 10.0, "b": 9.0, "c": 5.0, "d": 4.0}
    assert assign(weights, 2, weights) == {"a": 1, "b": 2, "c": 2, "d": 1}
    assert assign(["a", "b", "new"], 2, {"a": 10.0, "b": 2.0})["new"] == 2


def test_a_slow_test_goes_to_a_shard_on_its_own() -> None:
    weights = {"t/test_a.py": 3.0, "t/test_a.py::test_slow[x]": 60.0}
    assert unit_of("t/test_a.py::test_slow[x]", weights) == "t/test_a.py::test_slow[x]"
    assert unit_of("t/test_a.py::test_quick", weights) == "t/test_a.py"
    # A fixture of its file is built once: the test stays with it, however slow.
    assert unit_of("t/test_a.py::test_slow[x]", weights, shares_a_fixture=True) == "t/test_a.py"
    stays = unit_weights({"t/test_a.py::test_slow[x]": "t/test_a.py"}, weights)
    assert stays["t/test_a.py"] == 63.0


@pytest.mark.parametrize("text", ["0/3", "4/3", "2", "x/3"])
def test_a_shard_that_does_not_exist_is_refused(text: str) -> None:
    with pytest.raises(ValueError):
        parse_shard(text)


def test_the_weights_come_from_junit_files(tmp_path: Path) -> None:
    (tmp_path / "a.xml").write_text(
        '<testsuites><testsuite><testcase classname="tests.unit.test_a.TestB" time="1.25"/>'
        '<testcase classname="tests.unit.test_a" time="2.0"/></testsuite></testsuites>',
        encoding="utf-8",
    )
    assert file_of("tests.gui.test_x") == "tests/gui/test_x.py"
    assert weights_of(tmp_path) == {"tests/unit/test_a.py": 3.2}
    (tmp_path / "b.xml").write_text(
        '<testsuite><testcase classname="tests.gui.test_b.TestB" name="test_x[1-ok]" time="20"/>'
        '<testcase classname="tests.gui.test_b" name="test_y" time="1"/></testsuite>',
        encoding="utf-8",
    )
    assert weights_of(tmp_path) == {
        "tests/gui/test_b.py": 1.0,
        "tests/gui/test_b.py::TestB::test_x[1-ok]": 20.0,
        "tests/unit/test_a.py": 3.2,
    }


@pytest.fixture(scope="module")
def _built_once() -> int:
    return 1


def test_a_test_with_a_module_fixture_stays_with_its_file(
    request: pytest.FixtureRequest, _built_once: int
) -> None:
    assert shares_a_fixture(request.node)


def test_any_other_test_may_run_in_any_process(request: pytest.FixtureRequest) -> None:
    assert not shares_a_fixture(request.node)
