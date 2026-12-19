"""Save, load and save again: nothing is lost, nothing migrates twice.

* Every example and a model holding one object of every class a project can
  store (``_every_class``): loading the committed bytes and saving gives them
  back, loading that gives an equal project, and saving it again the same bytes.
* Every older layout the loader accepts (``tests/data/schemas``: no version,
  schema 1 and 2, 2D and 3D, embedded and catalogued records, taken from the
  examples as they were committed then): it loads and migrates, the saved file
  is at the current schema, and loading that file migrates nothing more.
* A file that holds no project (empty, cut short, not JSON, not text, a JSON
  list) or one from a newer build is refused with a message that names it.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from opensees_studio.core import Project
from opensees_studio.services.persistence import SCHEMA_VERSION, load_project, save_project
from tests.unit._every_class import PRODUCED, instance, storable_classes

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples"
SCHEMAS = ROOT / "tests" / "data" / "schemas"


def _round_trip(path: Path) -> tuple[Project, Project, str, str]:
    """Load ``path``, save it in place, load it, save it again."""
    first = load_project(path)
    once = save_project(first, path, previous_path=path).read_text(encoding="utf-8")
    second = load_project(path)
    twice = save_project(second, path, previous_path=path).read_text(encoding="utf-8")
    return first, second, once, twice


@pytest.mark.parametrize("name", sorted(p.name for p in EXAMPLES.glob("*.osmodel")))
def test_every_example_saves_its_own_bytes(name: str, tmp_path: Path) -> None:
    shutil.copytree(EXAMPLES / "data", tmp_path / "data")
    path = tmp_path / name
    committed = (EXAMPLES / name).read_text(encoding="utf-8")
    path.write_text(committed, encoding="utf-8")
    first, second, once, twice = _round_trip(path)
    assert once == committed
    assert second == first
    assert twice == once


# ───────────────────────── one object of every class ─────────────────────────
#: The project fields that hold one object, not a list.
SINGLE = ("meta", "view", "mass_source", "masonry_check", "design")


def every_class_project() -> Project:
    """A project with at least one object of every class it can store."""
    PRODUCED.clear()
    project = Project(ndm=3, ndf=6)
    for name, field in Project.model_fields.items():
        if field.frozen or name in ("ndm", "ndf"):
            continue
        current = getattr(project, name)
        if isinstance(current, list):
            item = field.annotation.__args__[0]  # type: ignore[union-attr]
            members = getattr(item, "__args__", (item,))
            members = getattr(members[0], "__args__", members)  # Annotated[Union[...], ...]
            for cls in members:
                if isinstance(cls, type) and issubclass(cls, BaseModel):
                    current.append(instance(cls))
                    # A field that holds one of several kinds holds one per object: more
                    # objects of this class until every kind it can hold is in.
                    while _reaches_unmade(cls):
                        made = len(PRODUCED)
                        current.append(instance(cls))
                        if len(PRODUCED) == made:
                            break
        elif name in SINGLE:
            annotation = field.annotation
            cls = next(
                a for a in getattr(annotation, "__args__", (annotation,)) if a is not type(None)
            )
            setattr(project, name, instance(cls))
    return Project.model_validate(project.model_dump())


def _reaches_unmade(cls: type[BaseModel]) -> bool:
    return any(name not in PRODUCED for name in storable_classes(cls))


def _classes_in(obj: Any, found: set[str]) -> set[str]:
    if isinstance(obj, BaseModel):
        found.add(type(obj).__name__)
        for name in type(obj).model_fields:
            _classes_in(getattr(obj, name), found)
    elif isinstance(obj, list | tuple | set | frozenset):
        for item in obj:
            _classes_in(item, found)
    elif isinstance(obj, dict):
        for item in obj.values():
            _classes_in(item, found)
    return found


def test_the_every_class_model_holds_every_class() -> None:
    missing = set(storable_classes(Project)) - _classes_in(every_class_project(), set())
    assert not missing, sorted(missing)


def test_a_model_of_every_class_saves_loads_and_saves_the_same(tmp_path: Path) -> None:
    project = every_class_project()
    path = save_project(project, tmp_path / "every.osmodel")
    first, second, once, twice = _round_trip(path)
    assert first == project
    assert second == first
    assert twice == once


# ───────────────────────── the older layouts ─────────────────────────
@pytest.mark.parametrize("name", sorted(p.name for p in SCHEMAS.glob("*.osmodel")))
def test_an_older_file_migrates_once(name: str, tmp_path: Path) -> None:
    shutil.copytree(SCHEMAS, tmp_path, dirs_exist_ok=True)
    (tmp_path / "data").mkdir(exist_ok=True)
    shutil.copy(EXAMPLES / "data" / "BM68elc.acc", tmp_path / "data")  # schema 2's record
    path = tmp_path / name
    stored = json.loads(path.read_text(encoding="utf-8")).get("schema_version")
    assert stored is None or stored < SCHEMA_VERSION
    notices: list[str] = []
    first = load_project(path, on_notice=notices.append)
    assert first.schema_version == SCHEMA_VERSION
    once = save_project(first, path, previous_path=path).read_text(encoding="utf-8")
    assert json.loads(once)["schema_version"] == SCHEMA_VERSION
    again: list[str] = []
    second = load_project(path, on_notice=again.append)
    assert not again, f"migrated a second time: {again}"
    assert second == first
    assert save_project(second, path, previous_path=path).read_text(encoding="utf-8") == once


def test_the_older_files_cover_every_layout() -> None:
    layouts = set()
    for path in SCHEMAS.glob("*.osmodel"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        records = bool(payload.get("ground_motions")) or any(
            not str(t.get("file_path") or "generated:").startswith("generated:")
            for t in payload.get("time_series", [])
        )
        layouts.add((payload.get("schema_version"), payload["ndm"], records))
    assert {(None, 2, False), (1, 2, False), (1, 3, False), (1, 2, True)} <= layouts
    assert {(2, 2, True), (2, 3, False)} <= layouts


# ───────────────────────── files that hold no project ─────────────────────────
DAMAGED = {
    "empty": (b"", "the file is empty"),
    "cut short": (b'{\n  "schema_version": 3,\n  "ndm": 2,\n  "nod', "cut short"),
    "not JSON": (b"<project/>", "not valid JSON"),
    "not text": (b"\xff\xfe\x00\x01binary", "not a text file"),
    "a JSON list": (b"[1, 2, 3]", "JSON list"),
    "newer schema": (
        json.dumps({"schema_version": SCHEMA_VERSION + 1, "ndm": 2, "ndf": 3}).encode(),
        "newer version",
    ),
}


@pytest.mark.parametrize("kind", sorted(DAMAGED))
def test_a_file_that_holds_no_project_is_refused_with_a_clear_message(
    kind: str, tmp_path: Path
) -> None:
    content, says = DAMAGED[kind]
    path = tmp_path / "damaged.osmodel"
    path.write_bytes(content)
    with pytest.raises(ValueError) as caught:
        load_project(path)
    message = str(caught.value)
    assert "damaged.osmodel" in message and says in message
    assert "Expecting value" not in message and "char " not in message
