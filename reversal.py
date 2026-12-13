"""Sweep single-edge reversals of the ten WeakC4 priorities."""

import argparse
import json
import multiprocessing as mp
import os
from itertools import combinations
from pathlib import Path

from pysat.solvers import Solver

from behavior import cached_traces, load
from cyclic import comparisons, decode, label, same, stronger
from synthesis import decode as ordered_grid
from synthesis import rules, solver, threshold


def beats(a, b, edge):
    return (a < b) != ((min(a, b), max(a, b)) == edge)


def choose(row, digits, edge, cancel=True):
    lo, hi = edge
    values = [digits[x] for x in row]
    live = {a for a in values if values.count(a) == 1}
    if not live:
        return None
    winner = min(live)
    if winner == lo and hi in live:
        if not any(lo < a < hi for a in live):
            winner = hi
        elif cancel:
            # Both endpoints and all live interior symbols form the Smith set.
            winner = min((a for a in live if a > hi), default=None)
        else:
            return None
    return None if winner is None else row[values.index(winner)]


def require_cycle(sat, row, edge, cycle):
    """A cycle needs both endpoints and at least one interior singleton."""
    lo, hi = edge
    w, *others = row
    sat.add_clause([-cycle, *[label(w, a) for a in range(hi + 1, 10)]])
    for levels in ((lo,), (hi,), range(lo + 1, hi)):
        witnesses = []
        for x in others:
            witness = sat.nof_vars() + 1
            witnesses.append(witness)
            sat.add_clause([-witness, *[label(x, a) for a in levels]])
            for y in others:
                if y != x:
                    sat.add_clause([-witness, -same(x, y)])
        sat.add_clause([-cycle, *witnesses])
    for x in others:
        # Outside the cancelled interval, every survivor must lose to w.
        sat.add_clause(
            [-cycle, stronger(w, x)]
            + [same(x, y) for y in others if x != y]
            + [label(x, a) for a in range(lo, hi + 1)]
        )


def solve(rows, edge):
    """Return a replacement and whether cycle cancellation was necessary."""
    with Solver(name="cadical195") as sat:
        cells = comparisons(sat, rows, lambda a, b: beats(a, b, edge))
        allow = sat.nof_vars() + 1
        cycles = {}
        for row in rows:
            w, *others = row
            clause = []
            if len(others) >= 3 and edge[1] < 9:
                cycle = allow + 1 + len(cycles)
                sat.add_clause([-cycle, allow])
                cycles[row] = cycle
                clause = [cycle]
            for x in others:
                sat.add_clause([-same(w, x)])
                ties = [same(x, y) for y in others if x != y]
                sat.add_clause([stronger(w, x), *ties, *clause])
        if sat.solve(assumptions=[-allow]):
            digits = decode(sat.get_model(), cells)
            assert all(choose(r, digits, edge, False) == r[0] for r in rows)
            return digits, False
        if not cycles:
            return None, False
        # Refine only rows where the proposed cancellation was spurious.
        while sat.solve():
            digits = decode(sat.get_model(), cells)
            bad = [r for r in rows if choose(r, digits, edge) != r[0]]
            if not bad:
                return digits, True
            for row in bad:
                require_cycle(sat, row, edge, cycles.pop(row))
    return None, False


def translate(job):
    edge, grid, rows = job
    # Omitting one endpoint leaves nine totally ordered symbols.
    used = sorted(set("".join(grid)))
    if len(used) <= 9:
        levels = [a for a in range(10) if a != edge[0]]
        mapping = dict(zip(used, levels))
        digits = [mapping[c] for c in "".join(grid)]
        needed = False
    else:
        digits, needed = solve(rows, edge)
    result = None
    if digits is not None:
        result = ["".join(map(str, digits[i : i + 7])) for i in range(0, 42, 7)]
    return result, needed


def reduce_levels(job):
    """Try the common nine-level suborder once before sweeping the edges."""
    grid, rows = job
    if len(set("".join(grid))) == 10:
        with solver() as sat:
            sat.append_formula(list(rules(rows)))
            if sat.solve(assumptions=[-threshold(x, 9) for x in range(42)]):
                return ordered_grid(sat.get_model())
    return grid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    here = Path(__file__).resolve().parent
    parser.add_argument("--solution", type=Path, default=here.parent / "solution")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 1, 16))
    parser.add_argument("--edge", type=int, nargs=2, metavar=("LOW", "HIGH"))
    parser.add_argument(
        "--per-position",
        action="store_true",
        help="allow each starting position its own replacement",
    )
    args = parser.parse_args()
    edges = [(a, b) for a, b in combinations(range(10), 2) if a + 1 < b]
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.edge:
        if tuple(args.edge) not in edges:
            parser.error("expected 0 <= LOW < HIGH <= 9, at least two apart")
        edges = [tuple(args.edge)]
    key, branches, diagrams = load(args.solution)
    run = here / "runs" / key
    run.mkdir(parents=True, exist_ok=True)
    traces = cached_traces(args.solution, run, branches, diagrams, args.jobs)
    if args.per_position:
        diagrams = [diagrams[branches[p]] for p in traces]
        groups = list(traces.values())
    else:
        groups = [set() for _ in diagrams]
        for p, rows in traces.items():
            groups[branches[p]].update(rows)
        groups = [sorted(g) for g in groups]
    with mp.Pool(args.jobs) as pool:
        diagrams = pool.map(reduce_levels, zip(diagrams, groups), chunksize=1)
        groups = [
            g if len(set("".join(d))) == 10 else [] for g, d in zip(groups, diagrams)
        ]
        for edge in edges:
            jobs = [(edge, g, groups[i]) for i, g in enumerate(diagrams)]
            results = pool.map(translate, jobs, chunksize=1)
            grids = [g for g, _ in results]
            needed = [i for i, (_, n) in enumerate(results) if n]
            ok = sum(g is not None for g in grids)
            suffix = ""
            if args.per_position:
                grids = dict(zip(traces, grids, strict=True))
                keys = list(traces)
                needed = [keys[i] for i in needed]
                positions = ok
                suffix = "-positions"
            else:
                positions = sum(grids[branches[p]] is not None for p in traces)
            a, b = edge
            data = {
                "edge": edge,
                "grids": grids,
                "needs_cancellation": needed,
                "positions": positions,
            }
            (run / f"reversal-{a}-{b}{suffix}.json").write_text(
                json.dumps(data, indent=2) + "\n"
            )
            print(
                f"{b} beats {a}: {ok}/{len(grids)} translated, "
                f"{len(needed)} need cancellation, {positions} positions",
                flush=True,
            )


if __name__ == "__main__":
    main()
