"""Console streams that cannot fail on the console's encoding.

A process that writes to a pipe, a file or a console started with
``PYTHONIOENCODING`` gets the locale's encoding for ``sys.stdout`` and
``sys.stderr``: cp1254 on a Turkish Windows, cp1252 on a western one, ASCII
under some CI shells. The application's own text is not ASCII (a Greek
``beta`` in a seismic summary, an arrow in ``Define -> ...``), so a plain
``print`` raised ``UnicodeEncodeError`` there and stopped the script.

:func:`use_utf8_streams` is called first by every entry point that prints:
the analysis child (``python -m opensees_studio.run``), the batch CLI, the
frozen bundle's ``__main__``, the example scripts and the command line tools
of ``tools/``. The parents that read a child's output already decode it as
UTF-8 (``AnalysisRunner``, ``StabilityChecker``, the batch runner), so the
child's stderr now matches what they expect.

The module imports only the standard library: the example scripts and the
tools call it before anything else.
"""

from __future__ import annotations

import sys

#: What an unencodable character becomes. UTF-8 encodes every character but a
#: lone surrogate; ``backslashreplace`` keeps even that readable as ``\\udcxx``.
ERRORS = "backslashreplace"


def use_utf8_streams() -> None:
    """Write ``sys.stdout`` and ``sys.stderr`` as UTF-8, never raising on a character.

    A stream that cannot be reconfigured (replaced by a caller with an object
    that has no ``reconfigure``, or ``None`` in a windowed bundle) is left as
    it is.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors=ERRORS)
        except (OSError, ValueError):
            # A detached or closed stream: nothing will be written to it.
            continue
