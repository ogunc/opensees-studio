"""Regression tests for the low-severity findings of the 2026-12-05 audit (phase F4)."""

from __future__ import annotations

import hashlib
import io
import math
import os
from pathlib import Path

import pytest

from opensees_studio.core.design.aisc360 import _share, interaction
from opensees_studio.core.equivalent_lateral import ElfError, ElfParameters, asce7_cs
from opensees_studio.core.number_format import format_number
from opensees_studio.services import engine_install as ei
from opensees_studio.services import persistence
from opensees_studio.services.stderr_tail import StderrTail


# ─────────────────────────── stderr kept bounded ───────────────────────────
def test_stderr_tail_keeps_only_the_last_lines() -> None:
    tail = StderrTail(max_lines=3)
    tail.feed(b"".join(f"line {i}\n".encode() for i in range(100)))
    assert tail.text() == "line 97\nline 98\nline 99"
    assert tail.tail(2) == "line 98\nline 99"


def test_stderr_tail_decodes_a_character_split_between_chunks() -> None:
    tail = StderrTail()
    data = "año\nnot ended".encode()
    tail.feed(data[:2])  # splits the two bytes of "ñ"
    tail.feed(data[2:])
    assert tail.text() == "año\nnot ended"
    assert tail.tail(0) == ""


# ─────────────────────────── AISC 360 ratios ───────────────────────────
def test_no_demand_on_a_zero_capacity_is_not_infinite() -> None:
    assert _share(0.0, 0.0) == 0.0
    assert _share(-5.0, 10.0) == pytest.approx(0.5)
    assert _share(1.0, 0.0) == math.inf
    # A member with no axial force and no axial capacity is checked on flexure alone.
    ratio, equation = interaction(0.0, 0.0, 5.0, 10.0, 0.0, 0.0)
    assert ratio == pytest.approx(0.5) and equation == "H1-1b"


# ─────────────────────────── ASCE 7-16 ───────────────────────────
@pytest.mark.parametrize(("r", "ie"), [(0.0, 1.0), (8.0, 0.0)])
def test_asce_cs_refuses_a_zero_r_or_ie_with_its_own_error(r: float, ie: float) -> None:
    params = ElfParameters(
        code="asce7_16", period=0.4, sds=1.0, sd1=0.6, r=r, importance=ie, tl=8.0
    )
    with pytest.raises(ElfError, match="R and Ie"):
        asce7_cs(params)


# ─────────────────────────── number format ───────────────────────────
def test_a_value_that_rounds_to_a_million_is_shown_in_scientific_notation() -> None:
    assert format_number(999_999.9996) == format_number(1_000_000.0)
    assert format_number(999_999.5) == "999999.5"


# ─────────────────────────── engine install ───────────────────────────
def _pin(monkeypatch: pytest.MonkeyPatch, payload: bytes) -> ei.Wheel:
    wheel = ei.Wheel(
        "w.whl", "https://example/w.whl", len(payload), hashlib.sha256(payload).hexdigest()
    )
    monkeypatch.setitem(ei.WHEELS, "test-arch", (wheel,))
    return wheel


def test_a_download_longer_than_the_published_file_stops_at_its_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wheel = _pin(monkeypatch, b"x" * 10)
    target = tmp_path / "w.whl"
    endless = io.BytesIO(b"x" * 10_000_000)
    with pytest.raises(ei.InstallError, match="not the published file"):
        ei._download(wheel, target, lambda url: endless, lambda n: None, lambda: False)  # type: ignore[arg-type,return-value]
    assert target.stat().st_size <= 10


def test_a_failed_swap_keeps_the_previous_installation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("openseespy/__init__.py", "new")
    payload = buffer.getvalue()
    _pin(monkeypatch, payload)
    final = ei.install_dir(tmp_path)
    (final / "openseespy").mkdir(parents=True)
    (final / "openseespy" / "__init__.py").write_text("old")

    real_rename = Path.rename

    def refuse_partial(self: Path, target: Path) -> Path:  # type: ignore[override]
        if self.name.endswith(".partial"):
            raise PermissionError("held by an antivirus")
        return real_rename(self, target)

    monkeypatch.setattr(Path, "rename", refuse_partial)
    with pytest.raises(PermissionError):
        ei.install_opensees(tmp_path, opener=lambda url: io.BytesIO(payload), key="test-arch")  # type: ignore[arg-type,return-value]
    assert (final / "openseespy" / "__init__.py").read_text() == "old"
    assert sorted(p.name for p in tmp_path.iterdir()) == [final.name]


# ─────────────────────────── atomic save ───────────────────────────
def test_the_atomic_write_syncs_before_it_renames(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    order: list[str] = []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda fd: (order.append("fsync"), real_fsync(fd))[1])
    monkeypatch.setattr(
        os, "replace", lambda a, b: (order.append("replace"), real_replace(a, b))[1]
    )
    target = tmp_path / "model.osmodel"
    persistence._write_text_atomic(target, "{}")
    assert order == ["fsync", "replace"]
    assert target.read_text(encoding="utf-8") == "{}"
