"""The models of the verification cases as projects anybody can open and run.

``examples/verification/`` holds one ``.osmodel`` per model a case solves. The
file is the very project the case solved, with a title and a description, so
what the application shows after Run is what the manual compares.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from opensees_studio.services.verification.base import Case, recording
from opensees_studio.services.verification.sources import Citation

#: Two regenerations differ in the last digits of a square root, never more.
_TOLERANCE = 1e-9


def file_names(case: Case) -> list[str]:
    """The files of a case: ``V-01_cantilever-with-a-tip-load.osmodel``, or 'a', 'b'…"""
    if not case.read:
        return []
    names = []
    for k, label in enumerate(case.models):
        letter = chr(ord("a") + k) if len(case.models) > 1 else ""
        words = re.sub(r"[^a-z0-9]+", "-", f"{label or case.title}".lower()).strip("-")
        names.append(f"{case.key}{letter}_{words}.osmodel")
    return names


def _description(case: Case, label: str) -> str:
    sources = [_plain(c) for c in case.source] or ["closed form, derived in the reference"]
    lines = [
        f"Verification Manual, case {case.key}" + (f" ({label})" if label else "") + ".",
        f"Model: {case.model}",
        f"Reference: {case.reference}",
        f"Source: {'; '.join(sources)}.",
        f"Where to read it: {case.read}.",
    ]
    return "\n".join(line.replace("*", "").replace("`", "") for line in lines)


def _plain(citation: Citation) -> str:
    return ", ".join(
        part
        for part in (
            citation.work,
            citation.item,
            f"p. {citation.page}" if citation.page else "",
            "" if citation.checked else "not compared with the publication yet",
        )
        if part
    )


def build_models(case: Case) -> dict[str, Any]:
    """Run ``case`` and return its projects by file name."""
    names = file_names(case)
    if not names:
        return {}
    with recording() as projects:
        case.run()
    if len(projects) != len(names):
        raise ValueError(f"{case.key} solves {len(projects)} models and names {len(names)}")
    for project, label in zip(projects, case.models, strict=True):
        project.meta.name = f"{case.key} {case.title}" + (f": {label}" if label else "")
        project.meta.description = _description(case, label)
    return dict(zip(names, projects, strict=True))


def _same(ours: Any, theirs: Any) -> bool:
    if isinstance(ours, dict) and isinstance(theirs, dict):
        return ours.keys() == theirs.keys() and all(_same(v, theirs[k]) for k, v in ours.items())
    if isinstance(ours, list) and isinstance(theirs, list):
        return len(ours) == len(theirs) and all(map(_same, ours, theirs))
    if isinstance(ours, float) and isinstance(theirs, float | int):
        return math.isclose(ours, theirs, rel_tol=_TOLERANCE, abs_tol=1e-15)
    return bool(ours == theirs)


def write_models(projects: dict[str, Any], folder: Path) -> list[str]:
    """Write the projects whose file is missing or different; return those names.

    A file that differs only in the last digit of a number is left alone, so
    regenerating on another processor changes nothing.
    """
    from opensees_studio.services import save_project

    folder.mkdir(parents=True, exist_ok=True)
    stale = stale_models(projects, folder)
    for name in stale:
        save_project(projects[name], folder / name)
    return stale


def stale_models(projects: dict[str, Any], folder: Path) -> list[str]:
    """The names whose file is missing or is not the project the case solves."""
    from opensees_studio.services import load_project

    def current(name: str) -> bool:
        path = folder / name
        return path.exists() and _same(_content(projects[name]), _content(load_project(path)))

    return [name for name in projects if not current(name)]


def _content(project: Any) -> Any:
    return json.loads(project.model_dump_json())
