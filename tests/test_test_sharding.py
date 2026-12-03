"""Tests for deterministic module-level unittest sharding."""

from __future__ import annotations

import unittest

from scripts.run_test_shard import partition_modules


class TestModulePartitioning(unittest.TestCase):
    def test_every_module_is_assigned_once(self):
        modules = {
            "tests.alpha": [1, 2, 3],
            "tests.beta": [4],
            "tests.gamma": [5, 6],
            "tests.delta": [7, 8, 9, 10],
            "tests.epsilon": [11, 12],
        }
        shards = partition_modules(modules, 2)
        flattened = [name for shard in shards for name in shard]
        self.assertEqual(set(flattened), set(modules))
        self.assertEqual(len(flattened), len(set(flattened)))

    def test_partition_is_deterministic_and_balances_case_counts(self):
        modules = {
            "tests.alpha": list(range(11)),
            "tests.beta": list(range(8)),
            "tests.gamma": list(range(6)),
            "tests.delta": list(range(5)),
            "tests.epsilon": list(range(4)),
            "tests.zeta": list(range(3)),
        }
        first = partition_modules(modules, 2)
        second = partition_modules(modules, 2)
        self.assertEqual(first, second)
        counts = [sum(len(modules[name]) for name in shard) for shard in first]
        self.assertLessEqual(abs(counts[0] - counts[1]), 5)

    def test_rejects_zero_shards(self):
        with self.assertRaises(ValueError):
            partition_modules({}, 0)


if __name__ == "__main__":
    unittest.main()
