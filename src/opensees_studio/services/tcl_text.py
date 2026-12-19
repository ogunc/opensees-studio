"""The Tcl text of a script: words, commands and lists (the safe subset the Tcl
reader, :mod:`services.tcl_import`, understands). Its ``expr`` is
:mod:`services.tcl_expr`. No Qt, no OpenSees."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


class TclImportError(ValueError):
    """The file cannot be read or its Tcl syntax is broken."""


# ─────────────────────────── script lexer ───────────────────────────


@dataclass(frozen=True)
class _Word:
    """One Tcl word. Braced words are taken literally; the rest are expanded."""

    text: str
    braced: bool = False


def _located(exc: TclImportError, source: Path, line: int, command: str) -> TclImportError:
    """``exc`` with the file, the line and the command it stopped at."""
    located = TclImportError(f"{Path(source).name}, line {line}, {command}: {exc}")
    located.located = True  # type: ignore[attr-defined]
    return located


class _Lexer:
    """Split a Tcl script into commands, following Tcl's brace/quote rules."""

    def __init__(self, text: str, source: str) -> None:
        self._text = text
        self._source = source
        self._pos = 0

    def commands(self) -> list[list[_Word]]:
        out: list[list[_Word]] = []
        #: The line (from 1) each command of ``out`` starts on, counted as the lexer
        #: moves (counting from the start each time is quadratic on a large file).
        self.lines: list[int] = []
        line, counted = 1, 0
        while True:
            self._skip_separators()
            if self._pos >= len(self._text):
                return out
            line += self._text.count("\n", counted, self._pos)
            counted = self._pos
            words: list[_Word] = []
            while True:
                self._skip_inline_space()
                if self._pos >= len(self._text) or self._text[self._pos] in "\n;":
                    break
                words.append(self._read_word())
            if words:
                out.append(words)
                self.lines.append(line)

    def _skip_separators(self) -> None:
        while self._pos < len(self._text):
            char = self._text[self._pos]
            if char in " \t\r\n;":
                self._pos += 1
            elif char == "#":
                end = self._text.find("\n", self._pos)
                self._pos = len(self._text) if end < 0 else end + 1
            else:
                return

    def _skip_inline_space(self) -> None:
        while self._pos < len(self._text) and self._text[self._pos] in " \t\r":
            self._pos += 1

    def _read_word(self) -> _Word:
        char = self._text[self._pos]
        if char == "{":
            return _Word(self._read_braced(), braced=True)
        if char == '"':
            return _Word(self._read_quoted())
        return _Word(self._read_bare())

    def _read_braced(self) -> str:
        start = self._pos
        self._pos += 1
        depth = 1
        while self._pos < len(self._text):
            char = self._text[self._pos]
            if char == "\\" and self._pos + 1 < len(self._text):
                self._pos += 2
                continue
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    self._pos += 1
                    return self._text[start + 1 : self._pos - 1]
            self._pos += 1
        raise TclImportError(f"{self._source}: missing '}}' for the brace at offset {start}.")

    def _read_quoted(self) -> str:
        start = self._pos
        self._pos += 1
        while self._pos < len(self._text):
            char = self._text[self._pos]
            if char == "\\" and self._pos + 1 < len(self._text):
                self._pos += 2
                continue
            if char == '"':
                self._pos += 1
                return self._text[start + 1 : self._pos - 1]
            self._pos += 1
        raise TclImportError(f"{self._source}: missing '\"' for the quote at offset {start}.")

    def _read_bare(self) -> str:
        start = self._pos
        while self._pos < len(self._text):
            char = self._text[self._pos]
            if char == "\\" and self._pos + 1 < len(self._text):
                self._pos += 2
                continue
            if char == "[":
                self._pos = _matching(self._text, self._pos, "[", "]") + 1
                continue
            if char in " \t\r\n;":
                break
            self._pos += 1
        return self._text[start : self._pos]


def _matching(text: str, start: int, opening: str, closing: str) -> int:
    """Index of the ``closing`` that balances ``opening`` at ``start``.

    Inside ``[...]`` a braced string may contain a ``]`` and a quoted string
    may contain brackets, so both are skipped whole. Inside braces quotes are
    literal, which is why they are only special for the bracket case.
    """
    depth = 0
    quote = False
    index = start
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if opening != "{":
            if quote:
                if char == '"':
                    quote = False
                index += 1
                continue
            if char == '"':
                quote = True
                index += 1
                continue
            if char == "{":
                index = _matching(text, index, "{", "}") + 1
                continue
        if char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if depth == 0:
                return index
        index += 1
    raise TclImportError(f"unbalanced '{opening}' at offset {start}.")


def _join_list(items: list[str]) -> str:
    """Items as one Tcl list: an item with a space (or empty) goes in braces."""
    return " ".join(
        "{" + item + "}" if (not item or any(c in item for c in ' \t\n{}"')) else item
        for item in items
    )


def _list_index(text: str, length: int) -> int:
    """A Tcl list index: an integer, ``end`` or ``end-k``."""
    text = text.strip()
    if text.startswith("end"):
        rest = text[3:]
        return length - 1 - (int(rest[1:]) if rest.startswith("-") else 0)
    return int(float(text))


def _split_list(text: str) -> list[str]:
    """A Tcl list as words, with braces and quotes removed."""
    words: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        while index < length and text[index] in " \t\r\n":
            index += 1
        if index >= length:
            break
        if text[index] == "{":
            end = _matching(text, index, "{", "}")
            words.append(text[index + 1 : end])
            index = end + 1
        elif text[index] == '"':
            start = index + 1
            index = start
            while index < length:
                if text[index] == "\\" and index + 1 < length:
                    index += 2
                    continue
                if text[index] == '"':
                    break
                index += 1
            words.append(text[start:index])
            index += 1
        else:
            start = index
            while index < length and text[index] not in " \t\r\n":
                if text[index] == "\\" and index + 1 < length:
                    index += 2
                    continue
                index += 1
            words.append(_unescape(text[start:index]))
    return words


def _unescape(text: str) -> str:
    escapes = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", "$": "$", "[": "[", "]": "]"}
    out: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text):
            index += 1
            out.append(escapes.get(text[index], text[index]))
        else:
            out.append(char)
        index += 1
    return "".join(out)
