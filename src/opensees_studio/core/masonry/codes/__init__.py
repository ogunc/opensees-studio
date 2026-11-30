"""The masonry codes, one module each.

``MASONRY_CODES`` is the registry the masonry workflow asks; nothing branches on
a code's key. Adding a code is a module here with a :class:`MasonryCode`, its
entry below, and a test against the code's text.
"""

from __future__ import annotations

from opensees_studio.core.masonry.codes.base import MasonryCode, MasonryCodeError
from opensees_studio.core.masonry.codes.mp001 import Mp001

#: Every code, in the order a list offers them.
MASONRY_CODES: dict[str, MasonryCode] = {code.key: code for code in (Mp001(),)}


def masonry_code(key: str) -> MasonryCode:
    """The code registered under ``key``.

    Raises:
        MasonryCodeError: when no code has that key.
    """
    try:
        return MASONRY_CODES[key]
    except KeyError:
        raise MasonryCodeError(f"Unknown masonry code {key!r}.") from None


__all__ = ["MASONRY_CODES", "MasonryCode", "MasonryCodeError", "Mp001", "masonry_code"]
