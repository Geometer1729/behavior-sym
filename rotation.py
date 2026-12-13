"""Test fixed rotations of the ten priorities, with no per-grid parameters."""

import argparse
import json
import multiprocessing as mp
import os
from collections import Counter
from itertools import combinations
from pathlib import Path

from pysat.solvers import Solver

from behavior import cached_traces, flip, load, validator
from synthesis import comparisons, decode, equal, less, threshold

PIVOTS = tuple(str(i) for i in range(1, 9))
RULES = (
    "first",
    "last",
    "sum",
    "excess",
    "count",
    "step",
    "twice",
    "triple",
    "majority",
    "four",
    "five",
    *PIVOTS,
)


def pivot(rule, repeats, size):
    """Cases in which relative order alone determines the cut."""
    if rule == "first":
        return min(repeats)
    if rule == "last" or (rule == "twice" and len(repeats) > 1):
        return max(repeats)
    minimum = {"triple": 3, "majority": size // 2 + 1, "four": 4, "five": 5}.get(rule)
    if minimum:
        # With at least two singletons there is room for at most one triple.
        return next((a for a, n in repeats.items() if n >= minimum), None)
    if len(repeats) == 1 and (
        rule == "sum" or (rule == "excess" and sum(repeats.values()) == 2)
    ):
        return next(iter(repeats))
    return None


def rotation(rule, repeats, size):
    if not repeats:
        return 0
    if rule in ("first", "last", "twice", "triple", "majority", "four", "five"):
        a = pivot(rule, repeats, size)
        return (a + 1) % 10 if a is not None else 0
    if rule == "sum":
        return sum(a + 1 for a in repeats) % 10
    if rule == "excess":
        return sum((a + 1) * (n - 1) for a, n in repeats.items()) % 10
    if rule == "count":
        return len(repeats)
    if rule == "step":
        return 1
    if rule in PIVOTS:
        return int(rule) + 1 if int(rule) in repeats else 0
    raise ValueError(rule)


def choose(rule, values):
    counts = Counter(values)
    live = [a for a, n in counts.items() if n == 1]
    if len(live) < 2:
        return next(iter(live), None)
    cut = rotation(rule, {a: n for a, n in counts.items() if n > 1}, len(values))
    return min(live, key=lambda a: (a - cut) % 10)


def initial(rows):
    """A winner is unique; with no cancellations the order is ordinary."""
    yield from comparisons()
    for x, y in combinations(range(42), 2):
        yield [less(x, y), less(y, x), equal(x, y)]
    different = {equal(r[0], x) for r in rows for x in r[1:]}
    for lit in different:
        yield [-lit]
    for w, *others in rows:
        ties = [
            equal(x, y)
            for x, y in combinations(others, 2)
            if equal(x, y) not in different
        ]
        for x in others:
            yield [less(w, x), *ties]


def refine(sat, rule, row, digits, gate):
    """Constrain this equality pattern, leaving the labels themselves free."""
    w, *others = row
    groups = {}
    for x in others:
        groups.setdefault(digits[x], []).append(x)
    reps = [g[0] for g in groups.values()]
    # Negation of the partition seen in this model.
    guard = [equal(x, y) for x, y in combinations(reps, 2)]
    guard.append(-gate)
    guard.extend(-equal(g[0], x) for g in groups.values() for x in g[1:])
    repeats = {a: len(g) for a, g in groups.items() if len(g) > 1}
    if not repeats:
        raise ValueError("Unrotated order violated")
    a = pivot(rule, repeats, len(row))
    if a is not None:
        anchor = groups[a][0]
        for other in repeats.keys() - {a}:
            y = groups[other][0]
            if rule in ("first", "last", "twice"):
                guard.append(less(y, anchor) if rule == "first" else less(anchor, y))
        after = less(anchor, w)

        def before(x):
            return less(x, anchor)
    else:
        cut = rotation(rule, repeats, len(row))
        if rule in ("sum", "excess", *PIVOTS):
            # These rules can depend on the absolute labels of the duplicates.
            for a in repeats:
                x = groups[a][0]
                if a > 0:
                    guard.append(-threshold(x, a))
                if a < 9:
                    guard.append(threshold(x, a + 1))
        after = threshold(w, cut) if cut else None

        def before(x):
            return -threshold(x, cut)

    for g in groups.values():
        if len(g) == 1:
            x = g[0]
            # w precedes x clockwise iff at least two of
            # pivot < w, w < x, x < pivot hold.
            if after is None:
                sat.add_clause([*guard, less(w, x)])
            else:
                for a, b in combinations([after, less(w, x), before(x)], 2):
                    sat.add_clause([*guard, a, b])


def sweep(rules, rows):
    """Reuse the order and uniqueness constraints across different rules."""
    rows = sorted(set(rows))
    answers = {}
    with Solver(name="cadical195", bootstrap_with=initial(rows)) as sat:
        if not sat.solve():
            return answers
        for rule in rules:
            gate = sat.nof_vars() + 1
            while sat.solve(assumptions=[gate]):
                grid = decode(sat.get_model())
                digits = list(map(int, "".join(grid)))
                bad = 0
                for row in rows:
                    values = [digits[x] for x in row]
                    if choose(rule, values) != values[0]:
                        refine(sat, rule, row, digits, gate)
                        bad += 1
                        if bad == 50:
                            break
                if not bad:
                    answers[rule] = grid
                    break
            sat.add_clause([-gate])
    return answers


def pair_bound(traces):
    """Test only decisions with at most four open columns, with 42 priorities.

    One duplicate pair and two singletons is the only case in which
    rotation can affect these decisions. How larger sets work is irrelevant.
    """
    levels = comparisons(41, lambda x, n: equal(41, 41) + 41 * x + n)
    impossible = []
    with Solver(name="cadical195", bootstrap_with=levels) as sat:
        for x, y in combinations(range(42), 2):
            sat.add_clause([less(x, y), less(y, x), equal(x, y)])
        for p, rows in traces.items():
            gate = sat.nof_vars() + 1
            for row in rows:
                if len(row) > 4:
                    continue
                w, *others = row
                ties = [equal(i, j) for i, j in combinations(others, 2)]
                for x in others:
                    sat.add_clause([-gate, -equal(w, x)])
                    sat.add_clause([-gate, less(w, x), *ties])
                    if len(others) == 3:
                        i, j = [y for y in others if y != x]
                        # When i and j cancel and x survives, w must come
                        # before x clockwise from i. Three equal losers
                        # leave only w, so no comparison is needed.
                        order = [less(i, w), less(w, x), less(x, i)]
                        for a, b in combinations(order, 2):
                            sat.add_clause([-gate, -equal(i, j), equal(i, x), a, b])
            if not sat.solve(assumptions=[gate]):
                impossible.append(p)
            sat.add_clause([-gate])
    return impossible


def challenge(job):
    i, j, left, right, reflect, rules = job
    grids = sweep(rules, left + right)
    result = {rule: (False, g) for rule, g in grids.items()}
    remaining = [rule for rule in rules if rule not in grids]
    if remaining and reflect:
        reflected = sweep(remaining, left + flip(right))
        result.update({rule: (True, g) for rule, g in reflected.items()})
    return i, j, result


def challenges(run, traces, v, rules, pool):
    """Fixed benchmark: pairs gained by the 26-letter ring over 26 ordered levels."""
    positions = list(traces)
    symmetric = {
        i
        for i, p in enumerate(positions)
        if v.board_key(p) == v.mirror_key(v.board_key(p))
    }

    def pairs(name):
        path = run / name / "pairs.jsonl"
        with path.open() as f:
            graph = dict(json.loads(line) for line in f)
        if len(graph) != len(traces):
            raise ValueError(f"Incomplete pair scan: {path}")
        return {
            (i, j)
            for i, neighbors in graph.items()
            for j, mask in neighbors
            if i not in symmetric or j not in symmetric or mask & 1
        }

    cases = sorted(pairs("ring26") - pairs("ordered26"))
    jobs = (
        (
            i,
            j,
            traces[positions[i]],
            traces[positions[j]],
            i not in symmetric or j not in symmetric,
            rules,
        )
        for i, j in cases
    )
    wins = {rule: [] for rule in rules}
    for i, j, results in pool.imap_unordered(challenge, jobs):
        for rule, (reflected, grid) in results.items():
            wins[rule].append([positions[i], positions[j], reflected, grid])
    for rule, entries in wins.items():
        (run / f"rotate-{rule}-merges.json").write_text(
            json.dumps(sorted(entries)) + "\n"
        )
        print(rule, len(entries), "/", len(cases))


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rule", choices=(*RULES, "bound"), nargs="+")
    parser.add_argument("--solution", type=Path, default=here.parent / "solution")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 1, 16))
    parser.add_argument("--per-position", action="store_true")
    parser.add_argument("--challenge", action="store_true")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    key, branches, diagrams = load(args.solution)
    run = here / "runs" / key
    run.mkdir(parents=True, exist_ok=True)
    traces = cached_traces(args.solution, run, branches, diagrams, args.jobs)
    if "bound" in args.rule:
        if args.rule != ["bound"] or args.challenge or args.per_position:
            parser.error("run bound on its own")
        impossible = pair_bound(traces)
        (run / "rotate-bound.json").write_text(json.dumps(impossible) + "\n")
        print(
            len(impossible),
            "positions impossible even with 42 levels and ≤4 open columns",
        )
        return
    groups = (
        {p: list(rows) for p, rows in traces.items()}
        if args.per_position
        else {i: [] for i in range(len(diagrams))}
    )
    if not args.per_position:
        for p, rows in traces.items():
            groups[branches[p]].extend(rows)
    with mp.Pool(args.jobs) as pool:
        if args.challenge:
            challenges(run, traces, validator(args.solution), args.rule, pool)
            return
        outputs = pool.starmap(
            sweep, [(args.rule, rows) for rows in groups.values()], chunksize=1
        )
        for rule in args.rule:
            name = f"rotate-{rule}" + ("-positions" if args.per_position else "")
            path = run / (name + ".json")
            results = [out.get(rule) for out in outputs]
            path.write_text(json.dumps(dict(zip(groups, results)), indent=2) + "\n")
            print(
                name, sum(g is not None for g in results), "/", len(groups), flush=True
            )


if __name__ == "__main__":
    main()
