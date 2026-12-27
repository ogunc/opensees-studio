"""The end of a child process's stderr, kept in bounded memory.

The analysis child sends OpenSees' own output to stderr, which a long nonlinear
run fills with hundreds of megabytes; the GUI only ever shows the last lines.
:class:`StderrTail` keeps the last ``max_lines`` lines and decodes UTF-8 across
the chunks Qt hands over, so a character split between two reads is not
replaced. Pure Python: no Qt.
"""

from __future__ import annotations

import codecs
from collections import deque

#: Lines kept: far more than any report shows, far less than a long run prints.
DEFAULT_MAX_LINES = 2000


class StderrTail:
    """The last lines written to a stream, fed in byte chunks."""

    def __init__(self, max_lines: int = DEFAULT_MAX_LINES) -> None:
        self._lines: deque[str] = deque(maxlen=max(1, max_lines))
        self._partial = ""
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")

    def feed(self, data: bytes) -> None:
        """Add a chunk of the stream."""
        text = self._partial + self._decoder.decode(data)
        *complete, self._partial = text.split("\n")
        self._lines.extend(complete)

    def text(self) -> str:
        """What is kept, the line not yet ended included."""
        lines = list(self._lines)
        if self._partial:
            lines.append(self._partial)
        return "\n".join(lines)

    def tail(self, n: int) -> str:
        """The last ``n`` lines."""
        return "\n".join(self.text().splitlines()[-n:]) if n > 0 else ""
