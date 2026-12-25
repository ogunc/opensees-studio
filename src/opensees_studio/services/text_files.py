"""Text files other programs wrote: the encoding from a byte order mark, else UTF-8.

A file saved by a Windows editor may carry a UTF-16 byte order mark; read as UTF-8 it
becomes every other character a NUL and nothing in it is recognised. No Qt.
"""

from __future__ import annotations

import codecs
import re

#: Byte order marks, longest first (a UTF-32 LE mark starts with the UTF-16 LE one).
_BOMS = (
    (codecs.BOM_UTF32_LE, "utf-32-le"),
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)


def decode_text(raw: bytes, fallback: str = "latin-1") -> str:
    """``raw`` as text: the encoding its byte order mark names, else UTF-8, else
    ``fallback`` (a single-byte code page reads any byte)."""
    for bom, encoding in _BOMS:
        if raw.startswith(bom):
            return raw[len(bom) :].decode(encoding, errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode(fallback, errors="replace")


_DECIMAL_COMMA = re.compile(r"^[-+]?\d+,\d+(?:[eE][-+]?\d+)?$")


def decimal_comma_problem(line: str) -> str | None:
    """What is wrong with a line of words holding a number such as ``0,25``, else None."""
    word = next((w for w in line.split() if _DECIMAL_COMMA.match(w)), None)
    if word is None:
        return None
    return (
        f"{word} is written with a decimal comma. Export the file again with the decimal "
        "point in the Windows region settings."
    )
