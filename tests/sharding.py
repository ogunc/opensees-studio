"""Split the suite over CI jobs: ``PYTEST_SHARD=2/5`` runs the second fifth.

Whole files go to a shard, so a module's fixtures are built once. The files are
shared out by the seconds they took on Linux (``shard_weights.json``, written by
``tools/shard_weights.py`` from the JUnit files CI keeps); a file that is not
there yet counts as an average one. Every file runs in exactly one shard, which
``tests/unit/test_sharding.py`` checks, so a stale weight costs time and never a
test.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

WEIGHTS_FILE = Path(__file__).with_name("shard_weights.json")


def parse_shard(text: str) -> tuple[int, int]:
    """``"2/5"`` as ``(2, 5)``. Raises ``ValueError`` for anything else."""
    number, _, total = text.partition("/")
    shard = int(number), int(total)
    if not 1 <= shard[0] <= shard[1]:
        raise ValueError(f"PYTEST_SHARD must be n/total with n from 1 to total, not {text!r}.")
    return shard


def load_weights() -> dict[str, float]:
    """Seconds per test file, by its path from the repository root."""
    weights: dict[str, float] = json.loads(WEIGHTS_FILE.read_text(encoding="utf-8"))
    return weights


def assign(files: Iterable[str], total: int, weights: dict[str, float]) -> dict[str, int]:
    """Each file's shard, 1 to ``total``: the slowest first, always to the emptiest shard."""
    names = sorted(set(files))
    known = [weights[f] for f in names if f in weights]
    average = sum(known) / len(known) if known else 1.0
    load = [0.0] * total
    shards: dict[str, int] = {}
    for name in sorted(names, key=lambda f: (-weights.get(f, average), f)):
        lightest = load.index(min(load))
        load[lightest] += weights.get(name, average)
        shards[name] = lightest + 1
    return shards
