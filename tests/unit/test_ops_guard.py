"""``services.ops_guard``: a command OpenSees refuses raises, naming the command.

A fake module stands in for OpenSeesPy (the unit suite runs without it): like
OpenSeesPy 3.8 it prints through ``sys.stderr`` and either returns or raises.
"""

from __future__ import annotations

import sys
from typing import Any

import pytest

from opensees_studio.services.ops_guard import GuardedOps, OpenSeesCommandError, refusal


class _FakeOps:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def test(self, *args: Any) -> None:
        self.calls.append(("test", args))
        if len(args) < 3:
            print("ERROR - NormDispOrUnbalance insufficient arguments", file=sys.stderr)

    def uniaxialMaterial(self, *args: Any) -> None:
        self.calls.append(("uniaxialMaterial", args))
        if args[0] == "Bilin":
            print('DO NOT USE THE "Bilin" MATERIAL, IT HAS BEEN REPLACED', file=sys.stderr)
        if args[0] == "Nope":
            print("WARNING could not create uniaxialMaterial Nope", file=sys.stderr)
            raise RuntimeError("See stderr output")

    def node(self, *args: Any) -> int:
        print("a remark that is not an error")
        return 7

    def analyze(self, *args: Any) -> int:
        print("WARNING: analyze failed to converge", file=sys.stderr)
        return -3

    def nodeDisp(self, *args: Any) -> list[float]:
        return [1.0]


def test_a_command_that_prints_an_error_and_returns_raises(capsys) -> None:  # type: ignore[no-untyped-def]
    ops = GuardedOps(_FakeOps())
    with pytest.raises(OpenSeesCommandError) as caught:
        ops.test("NormDispOrUnbalance", 1e-8)
    assert caught.value.command == "test"
    assert str(caught.value).startswith(
        "OpenSees refused the command 'test NormDispOrUnbalance 1e-08': "
    )
    assert "insufficient arguments" in str(caught.value)
    assert "insufficient arguments" in capsys.readouterr().err  # the log keeps it


def test_a_command_that_raises_is_named_with_what_it_printed() -> None:
    ops = GuardedOps(_FakeOps())
    with pytest.raises(OpenSeesCommandError, match=r"uniaxialMaterial Nope 1.*could not create"):
        ops.uniaxialMaterial("Nope", 1)


def test_a_command_that_works_passes_and_its_output_reaches_stderr(capsys) -> None:  # type: ignore[no-untyped-def]
    fake = _FakeOps()
    ops = GuardedOps(fake)
    ops.test("NormDispOrUnbalance", 1e-8, 1e-8, 10, 0)
    assert ops.node(1, 0.0, 0.0) == 7
    assert fake.calls[0] == ("test", ("NormDispOrUnbalance", 1e-8, 1e-8, 10, 0))
    captured = capsys.readouterr()
    assert captured.out == "" and "a remark" in captured.err


def test_a_deprecation_notice_is_not_a_refusal() -> None:
    GuardedOps(_FakeOps()).uniaxialMaterial("Bilin", 1)
    assert refusal('DO NOT USE THE "Bilin" MATERIAL, IT HAS BEEN REPLACED') == ""


def test_running_and_reading_commands_are_not_checked() -> None:
    fake = _FakeOps()
    ops = GuardedOps(fake)
    assert ops.analyze(1) == -3  # a step that does not converge is a result
    assert ops.nodeDisp(1) == [1.0]
    assert ops.module is fake
