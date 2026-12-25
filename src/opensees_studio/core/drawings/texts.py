"""The words of the drawing sheets, in the language of the export.

The texts are data: ``data/i18n/en_drawings.json`` and ``es_drawings.json`` hold the
same keys. The sheets are English unless :func:`drawing_language` says otherwise.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from opensees_studio.core.i18n import resource

DRAWING_LANGUAGES = ("en", "es")

_language: ContextVar[str] = ContextVar("drawing_language", default="en")


def current_drawing_language() -> str:
    return _language.get()


@contextmanager
def drawing_language(language: str) -> Iterator[None]:
    """The sheets made inside the block are in ``language`` (one of :data:`DRAWING_LANGUAGES`)."""
    if language not in DRAWING_LANGUAGES:
        raise ValueError(f"No drawing texts in {language!r}: use {' or '.join(DRAWING_LANGUAGES)}.")
    token = _language.set(language)
    try:
        yield
    finally:
        _language.reset(token)


class _Texts:
    """``TEXT[key]``: the text in the current language, read when it is used."""

    def __getitem__(self, key: str) -> Any:
        return resource(f"{_language.get()}_drawings")[key]


TEXT = _Texts()

__all__ = ["DRAWING_LANGUAGES", "TEXT", "current_drawing_language", "drawing_language"]
