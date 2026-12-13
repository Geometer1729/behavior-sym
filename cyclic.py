"""Can each existing WeakC4 diagram be re-expressed in the cyclic language?"""

import argparse
import json
import multiprocessing as mp
import os
from collections import Counter
from itertools import combinations
from pathlib import Path

from pysat.solvers import Solver

from behavior import cached_traces, load


def beats(a, b):
    return a != 9 and (b == 9 or 1 <= (a - b) % 9 <= 4)


def choose(row, digits, fallback=True):
    """Return the selected cell, or None when no symbol survives."""
    counts = Counter(digits[x] for x in row)
    live = [x for x in row if counts[digits[x]] == 1]
    for x in live:
        if all(beats(digits[x], digits[y]) for y in live if x != y):
            return x
    # Every subset of the four symbols beaten by one ring symbol is
    # transitive. A cycle with no winner therefore consumes the entire
    # surviving ring, leaving only a singleton 9, if present.
    if fallback:
        return next((x for x in live if digits[x] == 9), None)
    return None


def label(x, a):
    return 1 + 10 * x + a


def stronger(x, y):
    return 421 + 42 * x + y


def same(x, y):
    return 421 + 42**2 + 42 * min(x, y) + max(x, y)


def comparisons(sat, rows, dominates):
    """One-hot labels and three disjoint comparison outcomes per cell pair."""
    cells = sorted({x for row in rows for x in row})
    for x in cells:
        labels = [label(x, a) for a in range(10)]
        sat.add_clause(labels)
        for a, b in combinations(labels, 2):
            sat.add_clause([-a, -b])
    wins = [[b for b in range(10) if dominates(a, b)] for a in range(10)]
    losses = [[b for b in range(10) if dominates(b, a)] for a in range(10)]
    for x, y in combinations(cells, 2):
        if x % 7 == y % 7:
            continue
        eq, gt, lt = same(x, y), stronger(x, y), stronger(y, x)
        sat.add_clause([eq, gt, lt])
        for a in range(10):
            sat.add_clause([-label(x, a), -eq, label(y, a)])
            sat.add_clause([-label(x, a), -gt, *[label(y, b) for b in wins[a]]])
            sat.add_clause([-label(x, a), -lt, *[label(y, b) for b in losses[a]]])
    return cells


def encode(sat, rows, fallback):
    cells = comparisons(sat, rows, beats)
    if rows:
        # Rotate the ring to normalize one frequently selected symbol.
        pivot = Counter(row[0] for row in rows).most_common(1)[0][0]
        sat.add_clause([label(pivot, 0), label(pivot, 9)])

    for w, *others in rows:
        for x in others:
            sat.add_clause([-same(w, x)])
            ties = [same(x, y) for y in others if y != x]
            # With fewer than three opponents there cannot be a cycle.
            clause = [stronger(w, x), *ties]
            if fallback and len(others) >= 3:
                clause.append(label(w, 9))
            sat.add_clause(clause)
    return cells


def require_cycle(sat, row):
    """If 9 is to win, no surviving ring symbol may beat every other one."""
    w, *others = row
    for x in others:
        clause = [-label(w, 9)]
        for y in others:
            if y == x:
                continue
            # Either x cancels, or an uncancelled y defeats x.
            witness = sat.nof_vars() + 1
            sat.add_clause([-witness, stronger(y, x)])
            for z in others:
                if z != y:
                    sat.add_clause([-witness, -same(y, z)])
            clause.extend([same(x, y), witness])
        sat.add_clause(clause)


def decode(model, cells):
    digits = [9] * 42
    for x in cells:
        digits[x] = next(a for a in range(10) if model[label(x, a) - 1] > 0)
    return digits


def solve(rows, fallback=True):
    rows = sorted(set(rows))
    with Solver(name="cadical195") as sat:
        cells = encode(sat, rows, fallback)
        refined = set()
        while sat.solve():
            digits = decode(sat.get_model(), cells)
            # Add the larger fallback constraints only for false witnesses.
            bad = [r for r in rows if choose(r, digits, fallback) != r[0]]
            if not bad:
                return digits
            for row in bad:
                if not fallback or digits[row[0]] != 9 or row in refined:
                    raise RuntimeError(f"Encoding disagrees with replay on {row}")
                require_cycle(sat, row)
                refined.add(row)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    here = Path(__file__).resolve().parent
    parser.add_argument("--solution", type=Path, default=here.parent / "solution")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 1, 16))
    parser.add_argument("--no-fallback", action="store_true")
    parser.add_argument(
        "--per-position",
        action="store_true",
        help="allow each starting position its own replacement",
    )
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    key, branches, diagrams = load(args.solution)
    run = here / "runs" / key
    run.mkdir(parents=True, exist_ok=True)
    traces = cached_traces(args.solution, run, branches, diagrams, args.jobs)
    groups = list(traces.values()) if args.per_position else [[] for _ in diagrams]
    if not args.per_position:
        for p, rows in traces.items():
            groups[branches[p]].extend(rows)
    with mp.Pool(args.jobs) as pool:
        results = pool.starmap(
            solve, [(g, not args.no_fallback) for g in groups], chunksize=1
        )
    grids = [
        None
        if d is None
        else ["".join(map(str, d[i : i + 7])) for i in range(0, 42, 7)]
        for d in results
    ]
    name = "cyclic-strict" if args.no_fallback else "cyclic"
    if args.per_position:
        out = run / f"{name}-positions.json"
        data = dict(zip(traces, grids, strict=True))
        print(f"{sum(d is not None for d in grids)}/{len(grids)} positions")
    else:
        out = run / f"{name}.json"
        data = grids
        wins = [i for i, d in enumerate(grids) if d is not None]
        print(
            f"{len(wins)}/{len(grids)} diagrams, covering "
            f"{sum(branches[p] in wins for p in traces)}/{len(traces)} positions"
        )
        print("SAT indices:", wins)
    out.write_text(json.dumps(data, indent=2) + "\n")
    print(out)


if __name__ == "__main__":
    main()
