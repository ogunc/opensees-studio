"""Shared pytest fixtures.

`pytest-qt` automatically provides a `qtbot` fixture and a QApplication
instance. We add convenience fixtures here as the suite grows.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

from tests.examples_guard import changes, snapshot
from tests.sharding import assign, load_weights, parse_shard, unit_of, unit_weights


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Keep this CI shard's tests (``PYTEST_SHARD``) and what must run in one process together."""
    wanted = os.environ.get("PYTEST_SHARD")
    if wanted:
        number, total = parse_shard(wanted)
        weights = load_weights()
        units = {i: unit_of(i.nodeid, weights, shares_a_fixture(i)) for i in items}
        weights = unit_weights({i.nodeid: unit for i, unit in units.items()}, weights)
        shards = assign(units.values(), total, weights)
        config.hook.pytest_deselected(items=[i for i in items if shards[units[i]] != number])
        items[:] = [i for i in items if shards[units[i]] == number]
        if config.getoption("numprocesses", None) or hasattr(config, "workerinput"):
            # The slowest first (CI passes --no-loadscope-reorder), so that no
            # process is still on a long test when the others have finished.
            items.sort(key=lambda i: -weights.get(units[i], 0.0))
    if config.pluginmanager.hasplugin("xdist"):
        for item in items:  # with --dist loadgroup, a module's shared fixture is built once
            if shares_a_fixture(item):
                item.add_marker(pytest.mark.xdist_group(item.nodeid.partition("::")[0]))


def shares_a_fixture(item: pytest.Item) -> bool:
    """The test uses a class or module fixture of its own file."""
    info = getattr(item, "_fixtureinfo", None)
    definitions = [d for defs in getattr(info, "name2fixturedefs", {}).values() for d in defs]
    file = item.nodeid.partition("::")[0]
    return any(
        d.scope in ("class", "module") and d.baseid.partition("::")[0] == file for d in definitions
    )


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
