"""Translated help pages: data/help/<language>/<topic id>.md."""

from __future__ import annotations

from opensees_studio.core.help import TOPICS, TRANSLATIONS, localized


def test_every_translation_has_its_english_page() -> None:
    for language, pages in TRANSLATIONS.items():
        for topic_id in pages:
            assert topic_id in TOPICS, f"{language}/{topic_id}.md has no English page"


def test_the_simplified_check_reads_in_spanish() -> None:
    page = localized("masonry.simplified_check", "es")
    assert page.title == "Mampostería → Revisión simplificada"
    assert "Guardar memoria" in page.body
    assert localized("masonry.simplified_check", "en").title == "Masonry → Simplified Check"
    assert localized("file.open", "es") is TOPICS["file.open"]  # no translation: English
