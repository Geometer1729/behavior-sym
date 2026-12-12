"""Small exhaustive checks for the encoding and global search."""

import unittest
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from search import partition
from synthesis import rules, solver, synthesize, threshold


class SynthesisTest(unittest.TestCase):
    def test_cancellation_including_lowest_priority(self):
        # The first row forces 0 and 1 to differ; they are both competitors
        # in the second. Test pruning against the literal game rule.
        rows = [(0, 1), (2, 0, 1, 3), (2, 0, 1, 3, 4)]
        with solver() as sat:
            sat.append_formula(list(rules(rows)))
            for levels in product((0, 3, 9), repeat=5):
                expected = True
                for row in rows:
                    digits = [levels[i] for i in row]
                    singles = [n for n in digits if digits.count(n) == 1]
                    if not singles or min(singles) != digits[0]:
                        expected = False
                fixed = [
                    threshold(x, d) * (1 if level >= d else -1)
                    for x, level in enumerate(levels)
                    for d in range(1, 10)
                ]
                self.assertEqual(sat.solve(assumptions=fixed), expected, levels)

    def test_priority_limit(self):
        chain = [(i, i + 1) for i in range(10)]
        self.assertEqual("".join(synthesize(chain[:-1]))[:10], "0123456789")
        with self.assertRaises(ValueError):
            synthesize(chain)

    def test_pairwise_compatible_cycle_needs_two_slots(self):
        # Each trace has its own mirror, so reflection cannot break the cycle.
        traces = {
            i: [(x, y), (6 - x, 6 - y)]
            for i, (x, y) in enumerate([(0, 1), (1, 2), (2, 0)])
        }
        with TemporaryDirectory(dir=Path.cwd()) as run:
            result = partition(traces, set(), Path(run), 3, 1)
        self.assertEqual(result["pairs"], 3)
        self.assertEqual(len(result["groups"]), 2)

    def test_mirror_only_merge(self):
        traces = {0: [(0, 1)], 1: [(1, 0)]}
        with TemporaryDirectory(dir=Path.cwd()) as run:
            groups = partition(traces, set(), Path(run), 2, 1)["groups"]
        self.assertEqual(len(groups), 1)
        self.assertEqual({f for i, f in groups[0]}, {0, 1})


if __name__ == "__main__":
    unittest.main()
