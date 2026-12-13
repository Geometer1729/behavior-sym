"""Global and whole-sheet searches for the four-copy swap rule."""

import argparse
import json
import multiprocessing as mp
from functools import partial
from itertools import combinations
from pathlib import Path

from pysat.card import ITotalizer
from pysat.solvers import Solver

from behavior import cached_traces, flip, load, validator
from optimize import orient, write_json
from rotation import initial
from search import feasible, partition
from swap import exact, matches, synthesize
from synthesis import decode, equal, less, profile, threshold


def successor(x, y):
    return equal(41, 41) + 1 + 42 * x + y


def base():
    yield from initial([])
    for x in range(42):
        for y in range(42):
            if x == y:
                continue
            # Positive occurrences only. y must be greater but at most x+1.
            s = successor(x, y)
            yield [-s, less(x, y)]
            for n in range(1, 9):
                yield [-s, -threshold(y, n + 1), threshold(x, n)]


def solver():
    return Solver(name="cadical195", bootstrap_with=base())


def refine(rows, seen, won, sat, model, gate):
    """Check the prospective winner against every surviving challenger in parallel."""
    digits = [
        sum(model[threshold(x, n) - 1] > 0 for n in range(1, 10)) for x in range(42)
    ]
    one, two, three, four, expected = [[0] * 10 for _ in range(5)]
    for x, d in enumerate(digits):
        mask = seen[x]
        four[d] |= three[d] & mask
        three[d] |= two[d] & mask
        two[d] |= one[d] & mask
        one[d] |= mask
        expected[d] |= won[x]
    # For a winner d, the only possible exceptions involve d-1 and d+1.
    live = [a & ~b for a, b in zip(one, two)]
    stronger = bad = 0
    for d in range(10):
        if d >= 2:
            stronger |= live[d - 2]
        beaten = stronger
        if d:
            beaten |= live[d - 1] & ~(four[d - 2] if d >= 2 else 0)
        if 1 <= d <= 8:
            beaten |= four[d - 1] & live[d + 1]
        bad |= beaten & expected[d]
    if not bad:
        return False
    for _ in range(4):
        bit = bad & -bad
        w, *others = rows[bit.bit_length() - 1]
        for x in others:
            if not live[digits[x]] & bit:
                continue
            rest = [j for j in others if j != x]
            guard = ([-gate] if gate else []) + [equal(x, y) for y in rest]
            if digits[x] < digits[w]:
                # For w to overtake x, at least four remaining cells must
                # carry x-1: every subset of size len(rest)-3 contains one.
                for subset in combinations(rest, len(rest) - 3):
                    sat.add_clause(
                        [*guard, less(w, x), *[successor(y, x) for y in subset]]
                    )
            elif digits[x] == digits[w] + 1 and digits[w] and four[digits[w] - 1] & bit:
                # A swap may also *demote* the desired winner.
                anchor, *same = [y for y in rest if digits[y] == digits[w] - 1][:4]
                fixed = (
                    exact(anchor, digits[w] - 1)
                    + exact(w, digits[w])
                    + exact(x, digits[x])
                )
                sat.add_clause(
                    [*guard, *[-equal(anchor, y) for y in same], *[-v for v in fixed]]
                )
        bad ^= bit
        if not bad:
            break
    return True


def swap_profile(rows):
    forward, reverse, clauses = profile([r for r in rows if len(r) < 6])
    # Relax ordinary order: the only possible inversion is by one level.
    for clause in profile(rows)[2]:
        w, x = divmod(clause[0] - less(0, 0), 42)
        if len(clause) == 1:
            clauses.append([-equal(w, x)])
        if len(clause) == 2 and clause[1] == less(x, w):
            clauses.append(clause)
        else:
            clauses.append([*clause, successor(x, w)])
    long = [r for r in rows if len(r) >= 6]
    seen = [0] * 42
    won = [0] * 42
    for i, row in enumerate(long):
        won[row[0]] |= 1 << i
        for x in row:
            seen[x] |= 1 << i
    return forward, reverse, clauses, partial(refine, long, seen, won)


def closest(rows, original):
    """Minimize the number of cells that change, counting unused cells too."""
    if matches(original, rows, 4):
        return original
    candidate = swap_profile(rows)
    with solver() as sat:
        sat.append_formula(candidate[2])
        first = sat.nof_vars() + 1
        changes = list(range(first, first + 42))
        for x, digit in enumerate("".join(original)):
            for lit in exact(x, int(digit)):
                sat.add_clause([changes[x], lit])
        with ITotalizer(lits=changes, ubound=42, top_id=sat.nof_vars()) as card:
            sat.append_formula(card.cnf.clauses)
            for bound in card.rhs:
                if feasible(sat, [(None, candidate), (-bound, (0, 0, []))]):
                    grid = decode(sat.get_model())
                    assert matches(grid, rows, 4)
                    return grid
    raise ValueError("No replacement preserving this group")


def whole_sheets(path, traces, branches, sheets, symmetric):
    """Each cross-sheet pair must permit the same relative orientation."""
    masks = {}
    with (path / "pairs.jsonl").open() as f:
        for line in f:
            i, neighbors = json.loads(line)
            for j, mask in neighbors:
                masks[i, j] = mask & 1 if {i, j} <= symmetric else mask
    members = [[] for _ in sheets]
    for i, p in enumerate(traces):
        members[branches[p]].append(i)
    possible = []
    merged = []
    for a, b in combinations(range(len(sheets)), 2):
        mask = 3
        for i in members[a]:
            for j in members[b]:
                mask &= masks.get((min(i, j), max(i, j)), 0)
        if mask:
            possible.append([a, b, mask])
        for f in range(2):
            if mask & (1 << f):
                grid = synthesize(sheets[a] + (flip(sheets[b]) if f else sheets[b]), 4)
                if grid:
                    merged.append([a, b, f, grid])
    print(
        "Whole sheet pairs passing pairwise checks:",
        len(possible),
        "merged:",
        len(merged),
    )
    write_json(path / "sheets.json", {"possible": possible, "merged": merged})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    here = Path(__file__).resolve().parent
    parser.add_argument("--solution", type=Path, default=here.parent / "solution")
    parser.add_argument("--jobs", type=int, default=12)
    parser.add_argument(
        "--fixed", action="store_true", help="only repair the existing sheets"
    )
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    key, branches, diagrams = load(args.solution)
    run = here / "runs" / key
    path = run / "swap4"
    path.mkdir(parents=True, exist_ok=True)
    traces = cached_traces(args.solution, run, branches, diagrams, args.jobs)
    sheets = [[] for _ in diagrams]
    for p, rows in traces.items():
        sheets[branches[p]].extend(rows)
    common = [
        closest(rows, original) for rows, original in zip(sheets, diagrams, strict=True)
    ]
    for i, (grid, original) in enumerate(zip(common, diagrams)):
        if grid != original:
            print("Rewritten:", i, grid)
    write_json(path / "fixed.json", common)
    if args.fixed:
        return
    v = validator(args.solution)
    positions = list(traces)
    symmetric = {
        i
        for i, p in enumerate(positions)
        if v.board_key(p) == v.mirror_key(v.board_key(p))
    }
    cover = partition(
        traces, symmetric, path, len(diagrams), args.jobs, solver, swap_profile
    )
    whole_sheets(path, traces, branches, sheets, symmetric)
    groups = [orient(g, symmetric) for g in cover["groups"]]
    tasks = [
        (
            [
                row
                for i, f in group
                for row in (flip(traces[positions[i]]) if f else traces[positions[i]])
            ],
            4,
        )
        for group in groups
    ]
    with mp.Pool(args.jobs) as pool:
        grids = pool.starmap(synthesize, tasks, chunksize=1)
    if not all(grids):
        raise ValueError("Independent reconstruction failed")
    output = [
        {"positions": {positions[i]: bool(f) for i, f in group}, "grid": grid}
        for group, grid in zip(groups, grids, strict=True)
    ]
    write_json(path / "diagrams.json", output)
    print(f"{len(groups)} grids, {cover['pairs']} compatible pairs, verified: {path}")


if __name__ == "__main__":
    main()
