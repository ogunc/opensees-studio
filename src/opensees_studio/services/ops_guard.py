"""A command OpenSees refuses stops the run, naming the command.

OpenSeesPy 3.8 does not raise for every command it cannot carry out. A
malformed ``test`` or ``algorithm`` prints a line on ``sys.stderr`` ("WARNING
NormDispAndUnbalance failed to get max iter and print flag", "ERROR -
NormDispOrUnbalance insufficient arguments", "WARNING unknown algorithm type")
and returns as if it had worked; the analysis then runs with whatever object
was there before, and nothing in the results says so. Other commands raise
``OpenSeesError("See stderr output")``, which names neither the command nor the
reason.

:class:`GuardedOps` stands in for ``openseespy.opensees``. Each command that
defines the model or the analysis (:data:`GUARDED`) runs with ``sys.stdout``
and ``sys.stderr`` captured. The text is passed on to the real ``sys.stderr``
unchanged (the run log keeps it), and when a line of it reads as an error
(:data:`ERROR_TEXT`, less the :data:`NOTICES`), or the command raised, :class:`OpenSeesCommandError` is
raised with the command, its arguments and what OpenSees printed. Commands
that run the analysis or read results (``analyze``, ``eigen``, ``nodeDisp``…)
are passed through untouched: a step that does not converge prints a WARNING
and is a result, not an error.

OpenSeesPy writes through Python's ``sys.stderr`` (not file descriptor 2), so
swapping the stream sees all of it. No Qt.
"""

from __future__ import annotations

import io
import re
import sys
from collections.abc import Callable
from typing import Any

__all__ = [
    "ERROR_TEXT",
    "GUARDED",
    "NOTICES",
    "GuardedOps",
    "OpenSeesCommandError",
    "command_text",
    "refusal",
]

#: The commands whose output is read: they build the model or define the analysis.
GUARDED: frozenset[str] = frozenset(
    {
        "model",
        "node",
        "fix",
        "fixX",
        "fixY",
        "fixZ",
        "mass",
        "equalDOF",
        "rigidDiaphragm",
        "rigidLink",
        "uniaxialMaterial",
        "nDMaterial",
        "frictionModel",
        "section",
        "fiber",
        "patch",
        "layer",
        "geomTransf",
        "beamIntegration",
        "element",
        "timeSeries",
        "pattern",
        "load",
        "eleLoad",
        "sp",
        "imposedMotion",
        "groundMotion",
        "region",
        "rayleigh",
        "modalDamping",
        "recorder",
        "system",
        "numberer",
        "constraints",
        "test",
        "algorithm",
        "integrator",
        "analysis",
    }
)

#: Text OpenSees prints when it did not do what it was asked.
ERROR_TEXT = re.compile(
    r"WARNING|ERROR|[Ff]ail|insufficient|[Uu]nknown|[Ii]nvalid|want:|could not|cannot|can't",
)


#: Lines that read like an error but come with an object that was created and works.
NOTICES = re.compile(
    # Bilin, ModIMKPeakOriented and ModIMKPinching still build and respond in 3.8
    # (steel_mrf_2storey matches its script with Bilin); OpenSees only advises their
    # replacements for new models.
    r'DO NOT USE THE "\w+" MATERIAL, IT HAS BEEN REPLACED'
    # Bond_SP01 always reminds that its model is in ksi and inches; the catalog only
    # offers it in kip-inch projects (``core.catalog`` conversion).
    r"|For the Strain-Penetration Model: input values in ksi and in",
)


def refusal(printed: str) -> str:
    """The lines of ``printed`` that say a command was not carried out ("" when none)."""
    return "\n".join(
        line
        for line in printed.splitlines()
        if ERROR_TEXT.search(line) and not NOTICES.search(line)
    )


def command_text(name: str, args: tuple[Any, ...]) -> str:
    """``test NormDispAndUnbalance 1e-08 1e-08 5``: the command as a script line."""
    return " ".join([name, *(str(a) for a in args)])


class OpenSeesCommandError(RuntimeError):
    """OpenSees did not create what a command asked for; says which command and why."""

    def __init__(self, name: str, args: tuple[Any, ...], printed: str) -> None:
        self.command = name
        self.arguments = args
        self.printed = printed.strip()
        reason = self.printed or "it raised without a message"
        super().__init__(f"OpenSees refused the command '{command_text(name, args)}': {reason}")


class _Tee(io.TextIOBase):
    """Writes to the real ``sys.stderr`` as it comes and keeps a copy.

    Passed on at once, not after the command: OpenSees can end the process
    inside a command (a zero-length bearing without ``-orient``), and what it
    printed first is the only account of why.
    """

    def __init__(self, err: Any) -> None:
        self._err = err
        self._kept = io.StringIO()

    def write(self, text: str) -> int:
        self._err.write(text)
        self._err.flush()
        return self._kept.write(text)

    def flush(self) -> None:
        self._err.flush()

    def text(self) -> str:
        return self._kept.getvalue()


class GuardedOps:
    """``openseespy.opensees`` with every model and analysis command checked.

    Attribute access is forwarded to the wrapped module, so the object is a
    drop-in for it; only the names in ``guarded`` are wrapped.
    """

    def __init__(self, ops: Any, guarded: frozenset[str] = GUARDED) -> None:
        self._ops = ops
        self._guarded = guarded
        self._wrapped: dict[str, Callable[..., Any]] = {}

    @property
    def module(self) -> Any:
        """The wrapped module."""
        return self._ops

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__"):
            raise AttributeError(name)
        target = getattr(self._ops, name)
        if name not in self._guarded or not callable(target):
            return target
        wrapped = self._wrapped.get(name)
        if wrapped is None:
            wrapped = self._wrapped[name] = self._guard(name, target)
        return wrapped

    @staticmethod
    def _guard(name: str, target: Callable[..., Any]) -> Callable[..., Any]:
        def checked(*args: Any) -> Any:
            out, err = sys.stdout, sys.stderr
            tee = _Tee(err)
            sys.stdout = sys.stderr = tee
            try:
                result = target(*args)
            except Exception as exc:
                printed = tee.text()
                raise OpenSeesCommandError(name, args, printed or str(exc)) from exc
            finally:
                sys.stdout, sys.stderr = out, err
            printed = tee.text()
            if refusal(printed):
                raise OpenSeesCommandError(name, args, printed)
            return result

        checked.__name__ = name
        return checked
