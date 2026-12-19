"""Turn a release tag into the notes that belong on its release page.

The publish job of the desktop workflow runs this: a release cut by CI carried
whatever body the release action defaulted to, which was nothing — 0.0.4
shipped with an empty page while its notes sat in `CHANGELOG.md`. Taking them
from the changelog keeps the two in step, and a tag whose section is missing
fails the step instead of publishing a blank release.

The release workflow also takes the one-line summary of the annotated tag's
message from here (``--summary``): the section's first paragraph, without its
Markdown, so the tag and the release page say the same thing.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANGELOG = ROOT / "CHANGELOG.md"


def release_notes(tag: str, *, changelog: Path = CHANGELOG) -> str:
    """Return the changelog section for ``tag`` (with or without its leading "v").

    Raises:
        LookupError: if the changelog has no section for that version, or the
            section is empty.
    """
    version = tag.removeprefix("v")
    text = changelog.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)",
        re.S | re.M,
    )
    match = pattern.search(text)
    if match is None or not match.group(1).strip():
        raise LookupError(f"CHANGELOG.md has no notes for {version}")
    return match.group(1).strip() + "\n"


SUMMARY_LIMIT = 200
"""Longest summary line, in characters; a longer first paragraph is cut at a word."""


def summary_line(tag: str, *, changelog: Path = CHANGELOG) -> str:
    """Return one plain-text line that sums up the release of ``tag``.

    It is the first paragraph of the version's section (a heading is skipped, a
    list item loses its bullet), with bold, code and link markup removed, on one
    line, at most :data:`SUMMARY_LIMIT` characters. A trailing colon, which
    introduces a list in the notes, becomes a full stop.

    Raises:
        LookupError: as :func:`release_notes`.
    """
    paragraph: list[str] = []
    bullet = re.compile(r"^[-*+]\s+")
    for line in release_notes(tag, changelog=changelog).splitlines():
        text = line.strip()
        if text.startswith("#"):
            continue
        if paragraph and (not text or bullet.match(text)):
            break
        if text:
            paragraph.append(bullet.sub("", text))
    plain = " ".join(paragraph)
    plain = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", plain)
    plain = re.sub(r"(\*\*|__|`)", "", plain)
    plain = re.sub(r"\s+", " ", plain).strip()
    if len(plain) > SUMMARY_LIMIT:
        plain = plain[: SUMMARY_LIMIT - 3].rsplit(" ", 1)[0].rstrip(",;:") + "..."
    elif plain.endswith(":"):
        plain = plain[:-1] + "."
    return plain


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    summary = args[:1] == ["--summary"]
    if summary:
        args = args[1:]
    if len(args) != 1:
        print("usage: release_notes.py [--summary] <tag>", file=sys.stderr)
        return 2
    try:
        sys.stdout.write(summary_line(args[0]) + "\n" if summary else release_notes(args[0]))
    except LookupError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    # The changelog is not ASCII and the notes are redirected to a file. The
    # publish job does not install the package, so this is
    # opensees_studio.console.use_utf8_streams written out.
    for _stream in (sys.stdout, sys.stderr):
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace")  # type: ignore[union-attr]
    raise SystemExit(main())
