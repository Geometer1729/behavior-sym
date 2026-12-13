"""Small exhaustive checks for the encoding and global search."""

import unittest
from itertools import combinations, product
from pathlib import Path
from tempfile import TemporaryDirectory

import alphabet
import cyclic
import holes
import pivot
import reversal
import rotation
import swap
import swap_cover
from search import feasible, partition
from synthesis import rules, solver, synthesize, threshold


class SwapTest(unittest.TestCase):
    def test_swap_when_four_labels_match(self):
        # Fix the contestants on either side of the only possible inversion.
        # Vary the crowd and an extra column (including ties and full).
        for n in (6, 7):
            for winner in (0, 1):
                row = (winner, 1 - winner, *range(2, n))
                candidate = swap_cover.swap_profile([row])
                with swap_cover.solver() as sat:
                    sat.append_formula(candidate[2])
                    for d, other in product(range(10), repeat=2):
                        digits = [3, 4, d, d, d, d, other][:n]
                        fixed = [
                            (lit, (0, 0, []))
                            for x, a in enumerate(digits)
                            for lit in swap.exact(x, a)
                        ]
                        expected = swap.choose(digits, 4) == digits[winner]
                        self.assertEqual(
                            feasible(sat, [(None, candidate), *fixed]), expected
                        )

    def test_change_of_winner_needs_a_crowd(self):
        # Same two squares, once alone and once with four copies of 2.
        rows = [(0, 1), (1, 0, 2, 3, 4, 5)]
        original = ["3422220"] + ["0000000"] * 5
        self.assertTrue(swap.matches(original, rows, 4))
        self.assertFalse(swap.matches(original, rows, 8))
        # Force cell 0 to stay unique in the larger observation, too.
        fixed = [(0, 1), (0, 2, 3, 4, 5)]
        self.assertIsNone(swap.synthesize(fixed + [(1, 0, 2, 3, 4)], 4))
        self.assertIsNotNone(swap.synthesize(fixed + [(1, 0, 2, 3, 4, 5)], 4))


class RotationTest(unittest.TestCase):
    def test_forced_miai(self):
        # Four reachable decisions from 436446755537. Cells 8 and 27 must
        # tie between 10 and 35, so cutting after their pair loses cell 10.
        rows = [(27, 35), (10, 27, 35), (35, 8, 27), (10, 8, 27, 35)]
        choices = rotation.sweep(rotation.RULES, rows)
        self.assertEqual(
            set(rotation.RULES) - choices.keys(), {"first", "last", "sum", "excess"}
        )

    def test_fivefold(self):
        # Exercise both directions of the cut and a broken five-way tie.
        for row in [(0, 1, 2, 3, 4, 5, 6), (1, 0, 2, 3, 4, 5, 6)]:
            with pivot.solver("five") as sat:
                sat.append_formula(pivot.five_profile([row])[2])
                for a, b in product(range(10), repeat=2):
                    digits = [1, 6, a, a, a, a, b]
                    fixed = [
                        threshold(x, n) if d >= n else -threshold(x, n)
                        for x, d in enumerate(digits)
                        for n in range(1, 10)
                    ]
                    expected = rotation.choose("five", digits) == digits[row[0]]
                    self.assertEqual(sat.solve(assumptions=fixed), expected)

    def test_global_rules_on_the_same_constraints(self):
        # Force ten ordered labels and a second copy of 2 and 5. On the
        # last row, 4 wins with a cut after 2; 7 wins with a cut after 5.
        rows = [(i, i + 1) for i in range(9)] + [(1, 10), (10, 3), (4, 11), (11, 6)]
        rows.append((4, 0, 2, 10, 5, 11, 7))
        choices = rotation.sweep(["first", "last", "2", "5", "sum", "excess"], rows)
        self.assertEqual(set(choices), {"first", "2"})

    def test_pivot_requires_a_repeated_digit(self):
        # Isolate the two possible winners on opposite sides of the cut.
        # Vary the two remaining labels, including ties with either winner.
        for row in [(0, 1, 2, 3), (1, 0, 2, 3)]:
            candidate = pivot.pivot_profile(2, [row])
            with pivot.solver(2) as sat:
                sat.append_formula(candidate[2])
                for a, b in product(range(10), repeat=2):
                    digits = [0, 6, a, b]
                    fixed = [
                        (threshold(x, n) if d >= n else -threshold(x, n), (0, 0, []))
                        for x, d in enumerate(digits)
                        for n in range(1, 10)
                    ]
                    expected = rotation.choose("2", digits) == digits[row[0]]
                    self.assertEqual(
                        feasible(sat, [(None, candidate), *fixed]), expected
                    )


class AlphabetTest(unittest.TestCase):
    def test_ring_boundaries(self):
        with alphabet.ring_solver() as sat:
            for a, b in product(range(26), repeat=2):
                fixed = []
                for x, digit in enumerate((a, b)):
                    if digit:
                        fixed.append(alphabet.level(x, digit))
                    if digit < 25:
                        fixed.append(-alphabet.level(x, digit + 1))
                move = alphabet.choose([a, b], True)
                if move is None:
                    relation = alphabet.equal(0, 1)
                else:
                    relation = alphabet.less(0, 1) if move == a else alphabet.less(1, 0)
                self.assertTrue(sat.solve(assumptions=fixed + [relation]), (a, b))
                self.assertFalse(sat.solve(assumptions=fixed + [-relation]), (a, b))

    def test_fallback_requires_a_real_cycle(self):
        # A transitive triple cannot cancel. Changing the third comparison
        # creates a cycle that lets Z win. A disabled profile must not leak
        # the cycle constraints learned when it was active.
        with alphabet.ring_solver() as sat:
            for x in range(3):
                sat.add_clause([alphabet.less(x, 3)])
            sat.add_clause([alphabet.less(0, 1)])
            sat.add_clause([alphabet.less(1, 2)])
            sat.add_clause([alphabet.level(3, 25)])
            candidate = alphabet.ring_profile([(3, 0, 1, 2)])
            gate = sat.nof_vars() + 1
            sat.append_formula([[-gate, *c] for c in candidate[2]])
            order = alphabet.less(0, 2)
            self.assertFalse(feasible(sat, [(gate, candidate), (order, (0, 0, []))]))
            self.assertTrue(sat.solve(assumptions=[-gate, order]))
            self.assertTrue(feasible(sat, [(gate, candidate)]))
            self.assertLess(sat.get_model()[order - 1], 0)


class HoleTest(unittest.TestCase):
    def test_two_open_columns_before_cancellation(self):
        # With one two-column decision we can leave any one of the 45
        # comparisons defined, but we cannot erase the last one.
        grid = ["0199999"] + ["9999999"] * 5
        sets = holes.maximal([[(0, 1)]], [grid])
        self.assertEqual(len(sets), 45)
        self.assertTrue(all(len(s) == 44 for s in sets))
        # The same two survivors after duplicate cancellation don't count.
        holes.verify(grid, [(0, 1, 2, 3)], {(0, 1)})
        with self.assertRaises(ValueError):
            holes.verify(grid, [(0, 1)], {(0, 1)})


class CyclicTest(unittest.TestCase):
    def test_cycle_with_fallback(self):
        # The fourth symbol loses to each of the others individually,
        # but wins when all three members of the cycle appear together.
        rows = [(0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3), (3, 0, 1, 2)]
        digits = cyclic.solve(rows)
        self.assertEqual(digits[3], 9)
        self.assertIsNone(cyclic.solve(rows, fallback=False))

    def test_transitive_limit(self):
        # A ring symbol beats only four ring symbols and the fallback.
        self.assertIsNotNone(cyclic.solve(combinations(range(6), 2)))
        self.assertIsNone(cyclic.solve(combinations(range(7), 2)))


class ReversalTest(unittest.TestCase):
    def test_cycle_survivors(self):
        edge = (1, 8)
        # A stronger survivor prevents cancellation. A repeated endpoint
        # breaks the cycle, while a repeated stronger symbol restores it.
        for values, expected in [
            ([1, 8, 9], 8),
            ([1, 4, 7, 8, 9], 9),
            ([0, 1, 4, 8, 9], 0),
            ([1, 4, 8, 8, 9], 1),
            ([0, 0, 1, 4, 8, 9], 9),
        ]:
            cell = reversal.choose(range(len(values)), values, edge)
            self.assertEqual(values[cell], expected)

    def test_reversal_requires_somewhere_to_fall_back(self):
        rows = [(0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3), (3, 0, 1, 2)]
        digits, needed = reversal.solve(rows, (1, 8))
        self.assertTrue(needed)
        self.assertEqual(digits[3], 9)
        self.assertIsNone(reversal.solve(rows, (1, 9))[0])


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
