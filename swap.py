"""Exchange the two priorities immediately after a crowded digit."""

import argparse
import multiprocessing as mp
from itertools import combinations
from pathlib import Path

from pysat.solvers import Solver

from behavior import cached_traces, flip, load
from optimize import write_json
from rotation import initial
from synthesis import comparisons, decode, equal, less, profile, threshold


def choose(values, minimum):
    order = list(range(10))
    for a in range(8):
        if values.count(a) >= minimum:
            order[a + 1], order[a + 2] = order[a + 2], order[a + 1]
    return next((a for a in order if values.count(a) == 1), None)


def matches(grid, rows, minimum):
    digits = list(map(int, "".join(grid)))
    return all(
        choose([digits[x] for x in row], minimum) == digits[row[0]] for row in rows
    )


def exact(x, a):
    return ([threshold(x, a)] if a else []) + ([-threshold(x, a + 1)] if a < 9 else [])


def synthesize(rows, minimum, original=None):
    if original and matches(original, rows, minimum):
        return original
    with Solver(name="cadical195", bootstrap_with=initial(rows)) as sat:
        sat.append_formula(profile([r for r in rows if len(r) < minimum + 2])[2])
        while sat.solve():
            grid = decode(sat.get_model())
            ds = list(map(int, "".join(grid)))
            for row in rows:
                if len(row) < minimum + 2:
                    continue
                w, *others = row
                if choose([ds[x] for x in row], minimum) == ds[w]:
                    continue
                groups = {}
                for x in others:
                    groups.setdefault(ds[x], []).append(x)
                # Restrict the new clauses to this partition of the losers.
                reps = [g[0] for g in groups.values()]
                guard = [equal(x, y) for x, y in combinations(reps, 2)]
                guard.extend(-equal(g[0], x) for g in groups.values() for x in g[1:])
                # With two surviving candidates there is room for at most
                # one triple among seven columns.
                a = next((g[0] for g in groups.values() if len(g) >= minimum), None)
                for g in groups.values():
                    if len(g) > 1:
                        continue
                    x = g[0]
                    if a is None:
                        sat.add_clause([*guard, less(w, x)])
                        continue
                    # w can beat a stronger x only if (a,x,w) are consecutive.
                    for n in range(10):
                        cond = [*guard, less(w, x), *[-lit for lit in exact(x, n)]]
                        if n in (0, 9):
                            sat.add_clause(cond)
                            continue
                        for lit in exact(a, n - 1) + exact(w, n + 1):
                            sat.add_clause([*cond, lit])
                        # Conversely (a,w,x) cannot be consecutive.
                        forbidden = exact(a, n - 1) + exact(w, n) + exact(x, n + 1)
                        sat.add_clause(guard + [-lit for lit in forbidden])
                break
            else:
                assert matches(grid, rows, minimum)
                return grid
    return None


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", type=Path, default=here.parent / "solution")
    parser.add_argument("--minimum", type=int, choices=(3, 4), default=4)
    parser.add_argument("--jobs", type=int, default=12)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    key, branches, diagrams = load(args.solution)
    run = here / "runs" / key
    run.mkdir(parents=True, exist_ok=True)
    traces = cached_traces(args.solution, run, branches, diagrams, args.jobs)
    groups = [[] for _ in diagrams]
    for p, rows in traces.items():
        groups[branches[p]].extend(rows)
    with mp.Pool(args.jobs) as pool:
        grids = pool.starmap(
            synthesize, [(r, args.minimum, g) for r, g in zip(groups, diagrams)]
        )
        missing = [p for p in traces if grids[branches[p]] is None]
        replacements = pool.starmap(
            synthesize, [(traces[p], args.minimum) for p in missing]
        )
    print(
        "Groups:",
        sum(map(bool, grids)),
        "unchanged:",
        sum(g == h for g, h in zip(grids, diagrams)),
    )
    print("Positions:", len(traces) - replacements.count(None))
    left, right = traces["46232645"], traces["4265624443"]
    for other in (right, flip(right)):
        with Solver(
            name="cadical195",
            bootstrap_with=comparisons(41, lambda x, n: equal(41, 41) + 41 * x + n),
        ) as sat:
            sat.append_formula(profile(left + other)[2])
            if sat.solve():
                raise ValueError("Example works with ordinary ordering")
    example = synthesize(left + flip(right), args.minimum)
    if not example:
        raise ValueError("Example failed")
    print("46232645 and reflected 4265624443:", *example, sep="\n")
    write_json(
        run / f"swap{args.minimum}.json",
        {
            "grids": grids,
            "individual": dict(zip(missing, replacements)),
            "example": example,
        },
    )


if __name__ == "__main__":
    main()
