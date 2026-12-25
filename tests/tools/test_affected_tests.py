"""The inner-loop selection finds the tests around a changed module."""

from __future__ import annotations

from tools.affected_tests import near, select


def test_the_chain_of_imports_is_followed_to_the_depth_asked() -> None:
    imports = {"b": {"a"}, "test_b": {"b"}, "test_a": {"a"}, "test_c": {"c"}, "c": {"b"}}
    assert near({"a"}, imports, 1) == {"a", "b", "test_a"}
    assert near({"a"}, imports, 2) == {"a", "b", "c", "test_a", "test_b"}


def test_a_core_change_reaches_the_gui_tests_that_show_it() -> None:
    chosen = select(["src/opensees_studio/core/reactions.py"], 2)
    assert "tests/unit/test_reactions.py" in chosen
    assert "tests/gui/test_canvas_results_audit.py" in chosen
    assert "tests/gui/test_results_session.py" in chosen
    assert "tests/unit/test_sharding.py" not in chosen


def test_a_changed_test_and_a_changed_data_file_run() -> None:
    assert select(["tests/unit/test_sharding.py"], 2) == ["tests/unit/test_sharding.py"]
    assert "tests/unit/test_english_source.py" in select(
        ["src/opensees_studio/data/i18n/es.json"], 1
    )
