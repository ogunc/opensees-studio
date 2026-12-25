"""Write ``tests/shard_weights.json`` from the JUnit files of a CI run.

    gh run download <run id> --pattern "junit-ubuntu-latest-3.12-*" --dir junit
    python tools/shard_weights.py junit

Every ``suite`` and ``gui`` job of CI keeps its JUnit file as an artifact. The
weights only balance the shards (``tests/sharding.py``): refresh them when one
shard takes much longer than the others.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
WEIGHTS_FILE = ROOT / "tests" / "shard_weights.json"


def file_of(classname: str) -> str:
    """``tests.unit.test_a.TestB`` as ``tests/unit/test_a.py``."""
    parts = classname.split(".")
    last = next((i for i, part in enumerate(parts) if part.startswith("test_")), len(parts) - 1)
    return "/".join(parts[: last + 1]) + ".py"


def weights_of(folder: Path) -> dict[str, float]:
    """Seconds per test file over every JUnit file under ``folder``."""
    seconds: Counter[str] = Counter()
    for path in sorted(folder.rglob("*.xml")):
        for case in ElementTree.parse(path).iter("testcase"):
            seconds[file_of(case.get("classname", ""))] += float(case.get("time", 0.0))
    return {name: round(value, 1) for name, value in sorted(seconds.items())}


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    weights = weights_of(Path(argv[0]))
    if not weights:
        print(f"No test case in a JUnit file under {argv[0]}.")
        return 1
    WEIGHTS_FILE.write_text(json.dumps(weights, indent=0) + "\n", encoding="utf-8")
    print(f"{len(weights)} files, {sum(weights.values()) / 60:.1f} minutes: {WEIGHTS_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
