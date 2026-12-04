"""``child_cli.LineSplitter``: the child's output in lines, whatever the reads cut."""

from __future__ import annotations

from opensees_studio.child_cli import LineSplitter


def test_lines_come_out_whole_however_the_reads_cut_them() -> None:
    splitter = LineSplitter()
    assert splitter.feed(b"one\ntw") == ["one"]
    assert splitter.feed(b"o\r\nthree\n") == ["two", "three"]
    assert splitter.feed(b"") == []
    assert splitter.flush() == ""


def test_a_character_cut_between_reads_is_decoded_whole() -> None:
    splitter = LineSplitter()
    data = "β = 0.5\n".encode()
    assert splitter.feed(data[:1]) == []
    assert splitter.feed(data[1:]) == ["β = 0.5"]


def test_flush_returns_a_last_line_without_a_line_end_once() -> None:
    splitter = LineSplitter()
    assert splitter.feed(b'{"type": "log"}\n{"type": "err') == ['{"type": "log"}']
    assert splitter.flush() == '{"type": "err'
    assert splitter.flush() == ""
