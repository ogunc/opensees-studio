"""How this installation re-enters the analysis CLI in a child process.

The GUI runs every analysis in a child process so that a hard exit inside
OpenSees cannot take the application down. From a source checkout that
child is ``python -u -m opensees_studio.run ...``. A frozen (PyInstaller)
bundle has no module search path and no ``python`` of its own: the only
interpreter is the bundle's own executable, so the child re-enters it
through :data:`CLI_FLAG` and ``__main__`` dispatches the flag back to
:func:`opensees_studio.run.main`.

Deliberately imports nothing but ``os`` and ``sys``: the frozen child must
reach the CLI without pulling Qt or OpenSeesPy into the module import.
"""

from __future__ import annotations

import os
import sys

IN_PROCESS_ENV = "OPENSEES_STUDIO_IN_PROCESS"
"""Set to ``1`` to run OpenSees work in the GUI process instead of a child."""

CLI_FLAG = "--run-analysis-cli"
"""First argument that turns the application executable into the analysis CLI."""

BATCH_FLAG = "--batch"
"""First argument that turns the application executable into the batch CLI
(``python -m opensees_studio.batch`` from a source tree)."""


ALLOW_CUSTOM_COMMANDS_FLAG = "--allow-custom-commands"
"""Analysis and batch CLI flag: run the project's enabled custom Python blocks.
Without it a project that has any is refused. The GUI passes it, because a
block is enabled there only once the user has trusted the file."""


def is_frozen() -> bool:
    """True when running from a PyInstaller bundle rather than a source tree."""
    return bool(getattr(sys, "frozen", False))


def in_process_mode() -> bool:
    """True when ``OPENSEES_STUDIO_IN_PROCESS`` asks for the in-process runner."""
    return os.environ.get(IN_PROCESS_ENV, "").strip().lower() in {"1", "true", "yes", "on"}


def analysis_cli_command() -> list[str]:
    """argv prefix, program included, that runs the analysis CLI here.

    Callers append the CLI arguments (``--project``, ``--cases``, ``--out``,
    optional ``--case-override``).
    """
    if is_frozen():
        return [sys.executable, CLI_FLAG]
    return [sys.executable, "-u", "-m", "opensees_studio.run"]


class LineSplitter:
    """The child's stdout cut into lines, one split per read.

    Every reader of a child process's output (the Run All runner, the batch
    runner, the stability check) feeds each read to :meth:`feed` and gets the
    whole lines it completed. The rest stays in the buffer until the next read.
    Splitting the buffer again after each line copies what is left once per
    line, which grows with the square of a read: 200 000 lines took 229 s that
    way on Windows and under a second split once per read. The buffer holds
    bytes, so a UTF-8 character cut between two reads is decoded whole.
    """

    def __init__(self) -> None:
        self._rest = b""

    def feed(self, data: bytes) -> list[str]:
        """The lines ``data`` completes, decoded, without their line ends."""
        *lines, self._rest = (self._rest + bytes(data)).split(b"\n")
        return [line.decode("utf-8", errors="replace").rstrip("\r") for line in lines]

    def flush(self) -> str:
        """What is left after the last line end (the child exited without one)."""
        rest, self._rest = self._rest, b""
        return rest.decode("utf-8", errors="replace").rstrip("\r")
