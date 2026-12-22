"""Shared pytest fixtures.

`pytest-qt` automatically provides a `qtbot` fixture and a QApplication
instance. We add convenience fixtures here as the suite grows.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

from tests.examples_guard import changes, snapshot
from tests.sharding import assign, load_weights, parse_shard


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Keep the test files of this CI shard only (``PYTEST_SHARD``, see ``tests/sharding.py``)."""
    wanted = os.environ.get("PYTEST_SHARD")
    if not wanted:
        return
    number, total = parse_shard(wanted)
    files = {item: item.nodeid.partition("::")[0] for item in items}
    shards = assign(files.values(), total, load_weights())
    config.hook.pytest_deselected(items=[i for i in items if shards[files[i]] != number])
    items[:] = [i for i in items if shards[files[i]] == number]


@pytest.fixture(scope="session", autouse=True)
def _app_data_dir_in_tmp(tmp_path_factory: pytest.TempPathFactory) -> None:
    """Keep pre-run snapshots of never-saved projects out of the user's data directory."""
    os.environ["OPENSEES_STUDIO_DATA_DIR"] = str(tmp_path_factory.mktemp("app-data"))


@pytest.fixture(autouse=True)
def _examples_untouched() -> Iterator[None]:
    """Fail the test that adds, changes or removes a file in ``examples/``.

    Every test (unit, integration, tools, GUI) works on a copy under
    ``tmp_path``; an analysis run on a bundled example in place leaves a
    ``*_results.sqlite`` or a snapshot next to it.
    """
    before = snapshot()
    yield
    found = changes(before, snapshot())
    if found:
        pytest.fail(
            "the test wrote into examples/ (work on a copy under tmp_path): " + ", ".join(found),
            pytrace=False,
        )


@pytest.fixture(autouse=True)
def _isolate_opensees() -> None:
    """Reset OpenSees domain between tests if openseespy is importable.

    Imported lazily so that pure-core tests don't pull in the C++ runtime.
    """
    try:
        import openseespy.opensees as ops
    except ImportError:
        return
    ops.wipe()
