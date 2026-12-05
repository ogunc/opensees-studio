"""The committed example projects are current and regenerate identically.

Each example script builds its project with a ``build_*`` function and saves
it next to itself. The committed ``.osmodel`` must be at the current schema
and must be exactly what the builder produces, on every platform: values the
scripts compute with sin, cos or exp are rounded in the script, because those
C library functions differ in the last digit between platforms.
"""

from __future__ import annotations

import ast
import importlib
import json
from pathlib import Path

import pytest

from opensees_studio.services import save_project
from opensees_studio.services.persistence import SCHEMA_VERSION

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "examples"
EXAMPLE_FILES = sorted(EXAMPLES_DIR.glob("*.osmodel"))


def _builder_name(script: Path) -> str:
    """The ``build_*`` function the script's ``main()`` calls."""
    tree = ast.parse(script.read_text(encoding="utf-8"))
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    (name,) = {
        n.func.id
        for n in ast.walk(main)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id.startswith("build")
    }
    return name


def _text(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


def _difference(ours: bytes, theirs: bytes) -> str:
    """The first lines that differ, or "" (a megabyte of diff says nothing)."""
    if ours == theirs:
        return ""
    a, b = ours.splitlines(), theirs.splitlines()
    at = next(
        (i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b))
    )
    differ = sum(x != y for x, y in zip(a, b, strict=False)) + abs(len(a) - len(b))

    def line(lines: list[bytes]) -> str:
        return lines[at].decode().strip() if at < len(lines) else "<end of file>"

    return (
        f"{differ} line(s) differ ({len(a)} against {len(b)} lines), "
        f"first at line {at + 1}: {line(a)!r} against {line(b)!r}"
    )


def test_every_example_has_a_committed_file() -> None:
    scripts = {p.stem for p in EXAMPLES_DIR.glob("*.py") if not p.stem.startswith("_")}
    assert {p.stem for p in EXAMPLE_FILES} == scripts


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=lambda p: p.stem)
def test_example_file_is_at_the_current_schema_version(path: Path) -> None:
    assert json.loads(path.read_text(encoding="utf-8"))["schema_version"] == SCHEMA_VERSION


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=lambda p: p.stem)
def test_regenerating_an_example_twice_gives_the_committed_bytes(
    path: Path, tmp_path: Path
) -> None:
    module = importlib.import_module(f"examples.{path.stem}")
    build = getattr(module, _builder_name(path.with_suffix(".py")))

    first = save_project(build(), tmp_path / "first" / path.name)
    second = save_project(build(), tmp_path / "second" / path.name)

    twice = _difference(_text(first), _text(second))
    assert not twice, f"two builds in a row differ: {twice}"
    committed = _difference(_text(first), _text(path))
    assert not committed, f"the builder against the committed file: {committed}"


def test_ex1a_names_no_convergence_test_its_source_does_not() -> None:
    """``Ex1a.Canti2D.EQ.modif.tcl`` solves both stages with ``algorithm Linear`` and no
    ``test`` command (Linear never evaluates one). The example wrote NormDispIncr 1e-12 / 10
    into both cases: a setting from no source, that never acted."""
    from opensees_studio.core.analysis import StaticCase, TransientCase
    from opensees_studio.services import load_project

    source = (EXAMPLES_DIR / "data" / "Ex1a.Canti2D.EQ.modif.tcl.txt").read_text(encoding="utf-8")
    assert not [line for line in source.splitlines() if line.lstrip().startswith("test ")]
    project = load_project(EXAMPLES_DIR / "ex1a_canti2d_eq.osmodel")
    for case in project.analyses:
        assert isinstance(case, (StaticCase, TransientCase))
        assert case.algorithm == "Linear"
        defaults = type(case).model_fields
        for name in ("test", "tolerance", "max_iter"):
            assert getattr(case, name) == defaults[name].default, (case.id, name)
