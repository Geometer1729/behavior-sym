"""Minimize an exact WeakC4 cover with a 26-letter alphabet."""

import argparse
import os
from collections import defaultdict
from functools import partial
from itertools import combinations
from pathlib import Path
from string import ascii_uppercase

from pysat.solvers import Solver

from behavior import cached_traces, flip, load, validator
from optimize import orient, write_json
from search import feasible, partition
from synthesis import comparisons, equal, less, profile


def level(x, n):
    return equal(41, 41) + 25 * x + n


def ordered():
    return Solver(name="cadical195", bootstrap_with=comparisons(25, level))


def ring_comparisons():
    """x beats y if 1 <= x-y <= 12, or y-x >= 13, or y is Z and x isn't."""
    for x in range(42):
        for n in range(1, 25):
            yield [-level(x, n + 1), level(x, n)]
    for a, b in combinations(range(42), 2):
        if a % 7 == b % 7:
            continue
        eq = equal(a, b)
        yield [eq, less(a, b), less(b, a)]
        yield [-less(a, b), -less(b, a)]
        for x, y in ((a, b), (b, a)):
            gt = less(x, y)
            near = level(41, 25) + 1 + 42 * x + y
            yield [-gt, -eq]
            yield [-gt, -level(x, 25)]
            for n in range(1, 26):
                yield [-eq, -level(x, n), level(y, n)]
            # near: x strictly above y, by at most 12.
            yield [-near, level(x, 1)]
            yield [-near, -level(y, 25)]
            for n in range(1, 25):
                yield [-near, -level(y, n), level(x, n + 1)]
                if n > 12:
                    yield [-near, -level(x, n), level(y, n - 12)]
            # Otherwise y must be at least min(x+13, 25).
            yield [-gt, near, level(y, 13)]
            for n in range(1, 13):
                yield [-gt, near, -level(x, n), level(y, n + 13)]


def ring_solver():
    return Solver(name="cadical195", bootstrap_with=ring_comparisons())


def require_cycle(sat, row, gate):
    """If Z wins, every other uncancelled cell must lose to another survivor."""
    w, *others = row
    for x in others:
        clause = [-level(w, 25)]
        if gate:
            clause.append(-gate)
        for y in others:
            if x == y:
                continue
            witness = sat.nof_vars() + 1
            sat.add_clause([-witness, less(y, x)])
            for z in others:
                if y != z:
                    sat.add_clause([-witness, -equal(y, z)])
            clause.extend([equal(x, y), witness])
        sat.add_clause(clause)


def refine(by_winner, sat, model, gate):
    digits = None
    for w, rows in by_winner.items():
        if model[level(w, 25) - 1] < 0:
            continue
        if digits is None:
            digits = decode(model)
        for row in rows:
            if choose([digits[x] for x in row], True) != 25:
                require_cycle(sat, row, gate)
                return True
    return False


def ring_profile(rows):
    # With fewer than three opponents Z can only win by ordinary cancellation.
    forward, reverse, short = profile([r for r in rows if len(r) < 4])
    blocked = {(c[0] - less(0, 0)) // 42 for c in short if len(c) == 1}
    by_winner = defaultdict(list)
    for row in rows:
        if len(row) >= 4 and row[0] not in blocked:
            by_winner[row[0]].append(row)
    f, r, clauses = profile(rows, {w: level(w, 25) for w in by_winner})
    return forward | f, reverse | r, short + clauses, partial(refine, by_winner)


def decode(model):
    return [sum(model[level(x, n) - 1] > 0 for n in range(1, 26)) for x in range(42)]


def choose(values, ring, fallback=True):
    live = [v for v in values if values.count(v) == 1]
    if not ring:
        return min(live, default=None)
    for a in live:
        if a != 25 and all(b == 25 or (a - b) % 25 <= 12 for b in live):
            return a
    return 25 if 25 in live and (fallback or len(live) == 1) else None


def render(groups, traces, factory, make_profile, ring):
    positions = list(traces)
    output = []
    for group in groups:
        rows = [
            row
            for i, f in group
            for row in (flip(traces[positions[i]]) if f else traces[positions[i]])
        ]
        with factory() as sat:
            candidate = make_profile(rows)
            sat.append_formula(candidate[2])
            if not feasible(sat, [(None, candidate)]):
                raise ValueError(f"Infeasible group: {group}")
            digits = decode(sat.get_model())
        for row in rows:
            values = [digits[x] for x in row]
            if choose(values, ring, make_profile is ring_profile) != values[0]:
                raise ValueError(f"Wrong answer: {row} with labels {values}")
        grid = "".join(ascii_uppercase[a] for a in digits)
        output.append(
            {
                "positions": {positions[i]: bool(f) for i, f in group},
                "grid": [grid[j : j + 7] for j in range(0, 42, 7)],
            }
        )
    return output


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rule", choices=["ordered", "strict", "ring"], default="ring")
    parser.add_argument("--solution", type=Path, default=here.parent / "solution")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 1, 16))
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    key, branches, diagrams = load(args.solution)
    run = here / "runs" / key
    run.mkdir(parents=True, exist_ok=True)
    traces = cached_traces(args.solution, run, branches, diagrams, args.jobs)
    v = validator(args.solution)
    symmetric = {
        i
        for i, p in enumerate(traces)
        if v.board_key(p) == v.mirror_key(v.board_key(p))
    }
    path = run / (args.rule + "26")
    path.mkdir(exist_ok=True)
    factory = ordered if args.rule == "ordered" else ring_solver
    make_profile = ring_profile if args.rule == "ring" else profile
    cover = partition(
        traces, symmetric, path, len(diagrams), args.jobs, factory, make_profile
    )
    groups = [orient(g, symmetric) for g in cover["groups"]]
    output = render(groups, traces, factory, make_profile, args.rule != "ordered")
    write_json(path / "diagrams.json", output)
    print(
        f"{len(output)} diagrams, {cover['pairs']} compatible pairs, verified: {path}"
    )


if __name__ == "__main__":
    main()
