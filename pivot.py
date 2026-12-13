"""Global cover for a shared pivot or a fivefold cancellation."""

import argparse
import multiprocessing as mp
import os
from functools import partial
from itertools import combinations
from pathlib import Path

from pysat.solvers import Solver

from behavior import cached_traces, flip, load, validator
from optimize import orient, write_json
from rotation import PIVOTS, sweep
from search import partition
from synthesis import comparisons, equal, less, profile, threshold


def both(x, y):
    return equal(41, 41) + 1 + 42 * min(x, y) + max(x, y)


def base(pivot):
    yield from comparisons()
    for x, y in combinations(range(42), 2):
        eq = equal(x, y)
        yield [less(x, y), less(y, x), eq]
        if pivot == "five":
            continue
        pair = both(x, y)
        yield [-pair, eq]
        yield [-pair, threshold(x, pivot)]
        yield [-pair, -threshold(x, pivot + 1)]
        yield [pair, -eq, -threshold(x, pivot), threshold(x, pivot + 1)]


def solver(pivot):
    return Solver(name="cadical195", bootstrap_with=base(pivot))


def refine(pivot, rows, seen, won, sat, model, gate):
    """Replay all rows simultaneously, one bit per decision."""
    digits = [
        sum(model[threshold(x, k) - 1] > 0 for k in range(1, 10)) for x in range(42)
    ]
    present = [0] * 10
    duplicate = [0] * 10
    expected = [0] * 10
    for x, d in enumerate(digits):
        duplicate[d] |= present[d] & seen[x]
        present[d] |= seen[x]
        expected[d] |= won[x]
    # Scan the upper interval first on rotated rows, then the ordinary order.
    pending = (1 << len(rows)) - 1
    bad = 0
    for start, mask in ((pivot + 1, duplicate[pivot]), (0, pending)):
        for d in range(start, 10):
            selected = pending & mask & present[d] & ~duplicate[d]
            bad |= selected & ~expected[d]
            pending ^= selected
    # The base constraints guarantee a unique digit at every chosen cell.
    assert not pending
    if not bad:
        return False
    for _ in range(4):
        bit = bad & -bad
        w, *others = rows[bit.bit_length() - 1]
        rotated = bool(bit & duplicate[pivot])
        for x in others:
            if duplicate[digits[x]] & bit:
                continue
            if rotated:
                if not (digits[w] < pivot < digits[x]):
                    continue
                # A suppressed low digit cannot beat an uncancelled high one.
                y, z = [j for j in others if digits[j] == pivot][:2]
                condition = [-both(y, z), threshold(w, pivot), -threshold(x, pivot + 1)]
            else:
                if digits[w] < digits[x]:
                    continue
                # To invert this comparison some other two cells must be pivots.
                condition = [less(w, x)] + [
                    both(y, z) for y, z in combinations(others, 2) if x not in (y, z)
                ]
            ties = [equal(x, y) for y in others if x != y]
            sat.add_clause(([-gate] if gate else []) + ties + condition)
        bad ^= bit
        if not bad:
            break
    return True


def pivot_profile(pivot, rows):
    forward, reverse, clauses = profile([r for r in rows if len(r) < 4])
    # For a singleton x, w must either beat x normally or straddle the cut.
    for clause in profile(rows)[2]:
        w, x = divmod(clause[0] - less(0, 0), 42)
        if len(clause) == 1:
            clauses.append([less(w, x), less(x, w)])
        if len(clause) == 2 and clause[1] == less(x, w):
            clauses.append(clause)
        else:
            clauses.append([*clause, threshold(w, pivot + 1)])
            clauses.append([*clause, -threshold(x, pivot)])
    seen = [0] * 42
    won = [0] * 42
    for i, row in enumerate(rows):
        won[row[0]] |= 1 << i
        for x in row:
            seen[x] |= 1 << i
    return forward, reverse, clauses, partial(refine, pivot, rows, seen, won)


def five_profile(rows):
    """A rotation matters only with five tied cells and two singletons."""
    different = {equal(r[0], x) for r in rows for x in r[1:]}
    ordinary = []
    extra = []
    for row in rows:
        w, *others = row
        if len(row) != 7:
            ordinary.append(row)
            continue
        cuts = {}
        for x in others:
            rest = [y for y in others if y != x]
            if not any(equal(a, b) in different for a, b in combinations(rest, 2)):
                cuts[x] = rest
        if not cuts:
            ordinary.append(row)
            continue
        for x in others:
            extra.append([-equal(w, x)])
            ties = [equal(x, y) for y in others if y != x]
            if x not in cuts:
                extra.append([less(w, x), *ties])
                continue
            anchor, *rest = cuts[x]
            # If w loses the ordinary comparison, the other five must tie
            # strictly between x and w. Conversely that tie may not demote w.
            same = [equal(anchor, y) for y in rest]
            for lit in [*same, less(x, anchor), less(anchor, w)]:
                extra.append([less(w, x), *ties, lit])
            extra.append([*[-lit for lit in same], -less(w, anchor), -less(anchor, x)])
    forward, reverse, clauses = profile(ordinary)
    return forward, reverse, clauses + extra


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pivot", choices=(*PIVOTS, "five"))
    here = Path(__file__).resolve().parent
    parser.add_argument("--solution", type=Path, default=here.parent / "solution")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 1, 16))
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    key, branches, diagrams = load(args.solution)
    run = here / "runs" / key
    path = run / ("pivot" + args.pivot)
    path.mkdir(parents=True, exist_ok=True)
    traces = cached_traces(args.solution, run, branches, diagrams, args.jobs)
    v = validator(args.solution)
    positions = list(traces)
    symmetric = {
        i
        for i, p in enumerate(positions)
        if v.board_key(p) == v.mirror_key(v.board_key(p))
    }
    pivot = "five" if args.pivot == "five" else int(args.pivot)
    cover = partition(
        traces,
        symmetric,
        path,
        len(positions),
        args.jobs,
        partial(solver, pivot),
        five_profile if pivot == "five" else partial(pivot_profile, pivot),
    )
    groups = [orient(g, symmetric) for g in cover["groups"]]
    tasks = [
        (
            [args.pivot],
            [
                row
                for i, f in g
                for row in (flip(traces[positions[i]]) if f else traces[positions[i]])
            ],
        )
        for g in groups
    ]
    # Reconstruct with the independent general-purpose rotation encoding.
    with mp.Pool(args.jobs) as pool:
        results = pool.starmap(sweep, tasks, chunksize=1)
    output = [
        {
            "positions": {positions[i]: bool(f) for i, f in group},
            "grid": out[args.pivot],
        }
        for group, out in zip(groups, results, strict=True)
    ]
    write_json(path / "diagrams.json", output)
    print(
        f"{len(output)} diagrams, {cover['pairs']} compatible pairs, verified: {path}"
    )


if __name__ == "__main__":
    main()
