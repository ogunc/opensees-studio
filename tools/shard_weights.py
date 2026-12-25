"""Write ``tests/shard_weights.json`` from the JUnit files of a CI run.

    gh run download <run id> --pattern "junit-ubuntu-latest-3.12-*" --dir junit
    python tools/shard_weights.py junit

Every ``suite`` and ``gui`` job of CI keeps its JUnit file as an artifact. The
weights only balance the shards (``tests/sharding.py``): refresh them when one
shard takes much longer than the others. A test of ``SLOW_TEST`` seconds or more gets
a line of its own and may run in another shard than the rest of its file, whose line
then holds what is left.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
WEIGHTS_FILE = ROOT / "tests" / "shard_weights.json"


#: Seconds from which a test is weighed, and may be placed, on its own.
SLOW_TEST = 8.0


def file_of(classname: str) -> str:
    """``tests.unit.test_a.TestB`` as ``tests/unit/test_a.py``."""
    parts = classname.split(".")
    last = next((i for i, part in enumerate(parts) if part.startswith("test_")), len(parts) - 1)
    return "/".join(parts[: last + 1]) + ".py"


def _test_id(file: str, case: ElementTree.Element) -> str:
    """The pytest node id of a JUnit test case."""
    module = file.removesuffix(".py").replace("/", ".")
    inside = case.get("classname", "").removeprefix(module).strip(".")
    return "::".join([file, *filter(None, inside.split(".")), case.get("name", "")])


def weights_of(folder: Path) -> dict[str, float]:
    """Seconds per test file, and per slow test, over every JUnit file under ``folder``."""
    seconds: Counter[str] = Counter()
    for path in sorted(folder.rglob("*.xml")):
        for case in ElementTree.parse(path).iter("testcase"):
            file = file_of(case.get("classname", ""))
            taken = float(case.get("time", 0.0))
            seconds[file] += 0.0
            seconds[_test_id(file, case) if taken >= SLOW_TEST else file] += taken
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
    print(
        f"{len(weights)} files and slow tests, {sum(weights.values()) / 60:.1f} minutes: {WEIGHTS_FILE}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
