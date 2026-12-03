"""Run one deterministic, module-isolated shard of the unittest suite."""

from __future__ import annotations

import argparse
import hashlib
import sys
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def flatten(suite):
    """Yield individual test cases from nested unittest suites."""
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def partition_modules(module_tests: dict[str, list], shard_count: int) -> list[list[str]]:
    """Assign whole test modules to balanced, deterministic shards."""
    if shard_count < 1:
        raise ValueError("shard_count must be positive")
    bins = [[] for _ in range(shard_count)]
    counts = [0] * shard_count
    ordered = sorted(module_tests.items(), key=lambda item: (-len(item[1]), item[0]))
    for module, cases in ordered:
        target = min(range(shard_count), key=lambda index: (counts[index], index))
        bins[target].append(module)
        counts[target] += len(cases)
    return bins


def discover_shard(shard: int, shard_count: int):
    """Discover the normal suite, then keep complete modules assigned to this shard."""
    loader = unittest.TestLoader()
    discovered = loader.discover(str(ROOT / "tests"), pattern="test*.py")
    cases = list(flatten(discovered))
    module_tests = defaultdict(list)
    for case in cases:
        module_tests[case.__class__.__module__].append(case)
    modules = partition_modules(module_tests, shard_count)
    if not 0 <= shard < shard_count:
        raise ValueError("shard index is outside shard_count")
    selected = set(modules[shard])
    return unittest.TestSuite(
        case for case in cases if case.__class__.__module__ in selected
    ), len(cases), len(selected)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shard", type=int, required=True)
    parser.add_argument("--shards", type=int, required=True)
    parser.add_argument("--verbosity", type=int, default=1)
    args = parser.parse_args(argv)
    if args.shards < 1 or args.shards > 4:
        parser.error("--shards must be between 1 and 4")
    try:
        suite, total, module_count = discover_shard(args.shard, args.shards)
    except ValueError as error:
        parser.error(str(error))
    selected = suite.countTestCases()
    print(
        f"Shard {args.shard + 1}/{args.shards}: "
        f"{selected}/{total} tests across {module_count} modules",
        flush=True,
    )
    result = unittest.TextTestRunner(verbosity=args.verbosity).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
