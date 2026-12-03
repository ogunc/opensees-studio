"""The screenshot tool copies what a model needs to solve.

``tools/main_window_screenshot.py --model`` used to copy the ``.osmodel`` alone. A
model whose ground motion is a record file (``steel_mrf_2storey``) then had its
time history refused, and the tool waited for a finish that never came: the
"Run All takes more than ten minutes" of slice 10 was this wait, ended by the
tool's 600 s timeout. The copy now takes the record files with it.
"""

from __future__ import annotations

import json
from pathlib import Path

from tools import main_window_screenshot as shot

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def test_the_copy_takes_the_record_files_of_the_model(tmp_path: Path) -> None:
    model = EXAMPLES / "steel_mrf_2storey.osmodel"
    copied = shot._copy_model(tmp_path / "model", model)
    sources = [gm["source_path"] for gm in json.loads(model.read_text())["ground_motions"]]
    assert sources == ["data/namadchi/fgu_acc_1.txt"]
    for source in sources:
        assert (copied.parent / source).read_bytes() == (EXAMPLES / source).read_bytes()


def test_a_model_without_records_copies_alone(tmp_path: Path) -> None:
    copied = shot._copy_model(tmp_path / "model", EXAMPLES / "cantilever.osmodel")
    assert sorted(p.name for p in copied.parent.iterdir()) == ["cantilever.osmodel"]
