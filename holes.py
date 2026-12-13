"""Find two-open-column comparisons that all the original strategies can avoid."""

import argparse
import json
from itertools import combinations
from pathlib import Path

from behavior import cached_traces, load, validator
from synthesis import decode, rules, solver, threshold

PAIRS = tuple(combinations(range(10), 2))


def different(x, digit):
    """Disjunction: x < digit or x >= digit + 1."""
    if digit:
        yield -threshold(x, digit)
    if digit < 9:
        yield threshold(x, digit + 1)


def restrict(sat, rows, pairs):
    """Gate each removed comparison separately to test arbitrary subsets."""
    sat.append_formula(list(rules(rows)))
    start = sat.nof_vars() + 1
    gates = {pair: start + i for i, pair in enumerate(pairs)}
    for row in rows:
        if len(row) != 2:
            continue
        x, y = row
        # The ordinary rules already force digit(x) < digit(y).
        for (a, b), gate in gates.items():
            sat.add_clause([-gate, *different(x, a), *different(y, b)])
    return gates


def used_pairs(grid, rows):
    digits = list(map(int, "".join(grid)))
    return {(digits[r[0]], digits[r[1]]) for r in rows if len(r) == 2}


def verify(grid, rows, holes):
    """Replay the partial rule, rejecting even correctly answered holes."""
    digits = list(map(int, "".join(grid)))
    for row in rows:
        values = [digits[x] for x in row]
        if len(row) == 2 and tuple(sorted(values)) in holes:
            raise ValueError(f"Reached a removed pair: {values}")
        singles = [v for v in values if values.count(v) == 1]
        if not singles or min(singles) != values[0]:
            raise ValueError(f"Changed decision on {row}: {values}")


def maximal(groups, diagrams):
    """All inclusion-maximal sets of holes shared by all groups."""
    used = [used_pairs(d, g) for d, g in zip(diagrams, groups, strict=True)]
    candidates = set(PAIRS)
    for rows, seen in zip(groups, used):
        # The source grid itself witnesses every pair outside `seen`.
        if candidates & seen:
            with solver() as sat:
                gates = restrict(sat, rows, sorted(candidates & seen))
                for pair, gate in gates.items():
                    if not sat.solve(assumptions=[gate]):
                        candidates.remove(pair)

    # Feasibility is downward closed. On failure split a set by dropping
    # one member of the unsatisfiable core, retaining maximal subsets only.
    frontier = {frozenset(candidates)}
    for rows, seen in zip(groups, used):
        if not candidates & seen:
            continue
        with solver() as sat:
            gates = restrict(sat, rows, sorted(candidates))
            pending = set(frontier)
            frontier = set()
            while pending:
                holes = max(pending, key=len)
                pending.remove(holes)
                if any(holes <= h for h in frontier):
                    continue
                if not holes & seen or sat.solve(
                    assumptions=sorted(gates[p] for p in holes)
                ):
                    frontier.add(holes)
                else:
                    core = set(sat.get_core())
                    pending.update(holes - {p} for p in holes if gates[p] in core)
    return sorted((sorted(h) for h in frontier), key=lambda h: (-len(h), h))


def remove(rows, grid, holes):
    if not used_pairs(grid, rows).intersection(holes):
        return grid
    with solver() as sat:
        gates = restrict(sat, rows, holes)
        if not sat.solve(assumptions=list(gates.values())):
            raise ValueError("These holes cannot be removed together")
        result = decode(sat.get_model())
    return result


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", type=Path, default=here.parent / "solution")
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument(
        "--bound",
        action="store_true",
        help="minimize groups with all two-column decisions ignored",
    )
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    key, branches, diagrams = load(args.solution)
    run = here / "runs" / key
    run.mkdir(parents=True, exist_ok=True)
    traces = cached_traces(args.solution, run, branches, diagrams, args.jobs)
    groups = [set() for _ in diagrams]
    for p, rows in traces.items():
        groups[branches[p]].update(rows)
    groups = [sorted(g) for g in groups]
    sets = maximal(groups, diagrams)
    print("Individually removable:", sorted(set().union(*sets)))
    print("Maximal sets:", sets)
    holes = sets[0]
    grids = [remove(g, d, holes) for g, d in zip(groups, diagrams)]
    for grid, rows in zip(grids, groups):
        verify(grid, rows, set(holes))
    print("Rewritten diagrams:", sum(d != g for d, g in zip(diagrams, grids)))
    data = {"maximal": sets, "removed": holes, "grids": grids}
    out = run / "holes.json"
    out.write_text(json.dumps(data, indent=2) + "\n")
    print(out)
    if args.bound:
        from search import partition

        v = validator(args.solution)
        relaxed = {p: [r for r in rows if len(r) > 2] for p, rows in traces.items()}
        symmetric = {
            i
            for i, p in enumerate(traces)
            if v.board_key(p) == v.mirror_key(v.board_key(p))
        }
        path = run / "relax-two"
        path.mkdir(exist_ok=True)
        bound = partition(relaxed, symmetric, path, len(diagrams), args.jobs)
        print("Minimum ignoring two-column decisions:", len(bound["groups"]))


if __name__ == "__main__":
    main()
