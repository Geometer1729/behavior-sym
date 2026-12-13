"""Search for one diagram at an earlier Red turn, allowing new winning lines."""

import argparse
import json
import multiprocessing as mp
from itertools import combinations
from pathlib import Path

from behavior import flip, load, validator
from optimize import write_json
from swap import choose, exact
from swap_cover import solver, swap_profile
from synthesis import decode, profile
from synthesis import solver as ordered_solver


def children(v, branches):
    lookup = {v.board_key(p): p for p in branches}
    edges = {}
    for p, move in branches.items():
        if not isinstance(move, str):
            continue
        edges[p] = []
        for c in "1234567":
            if (p + move).count(c) == 6:
                continue
            key = v.board_key(p + move + c)
            q = lookup.get(key, lookup.get(v.mirror_key(key)))
            if q is not None:
                edges[p].append((q, lookup.get(key) != q))
    return edges


def conflicts(edges, traces, path):
    """A pair of incompatible descendants rules out exact replay at the parent."""
    masks = {}
    with path.open() as f:
        graph = dict(json.loads(line) for line in f)
    if len(graph) != len(traces):
        raise ValueError("Incomplete pair graph")
    for i, neighbors in graph.items():
        for j, mask in neighbors:
            masks[i, j] = mask
    below = {p: {(i, False)} for i, p in enumerate(traces)}
    result = {}
    for p in sorted(edges, key=len, reverse=True):
        below[p] = {(i, f ^ g) for q, g in edges[p] for i, f in below[q]}
        result[p] = sum(
            not masks.get((i, j), 0) & (1 << (f ^ g))
            for (i, f), (j, g) in combinations(sorted(below[p]), 2)
            if i != j
        )
    return result


def entry(v, p, move):
    board = v.board_from_position(p)
    forced = v.query_steady_state(board, ["9999999"] * 6)
    if forced:
        assert int(move) == forced
        return []
    cells = [(5 - v.col_height(board, x)) * 7 + x for x in range(7)]
    w = cells.pop(int(move) - 1)
    return [(w, *sorted(x for x in cells if x >= 0))]


def play(v, p, grid, swap):
    """On a loss the verifier short-circuits along the last DFS path.

    Keep the free Red choices on that path. Any successful replacement
    must change at least one, including an undefined choice at the end.
    """
    original = v.query_steady_state
    blank = ["9999999"] * 6
    path = []
    digits = list(map(int, "".join(grid)))

    def move(board, _):
        heights = [v.col_height(board, x) for x in range(7)]
        depth = (sum(heights) - len(p)) // 2
        del path[depth:]
        forced = original(board, blank)
        if forced:
            path.append(None)
            return forced
        cells = tuple(sorted((5 - y) * 7 + x for x, y in enumerate(heights) if y < 6))
        values = [digits[x] for x in cells]
        if swap:
            label = choose(values, 4)
        else:
            label = min((a for a in values if values.count(a) == 1), default=None)
        w = next((x for x in cells if digits[x] == label), None)
        path.append((cells, w))
        return None if w is None else w % 7 + 1

    v.query_steady_state = move
    try:
        if v.verify_leaf(grid, v.board_from_position(p)):
            return None
        return [r for r in path if r]
    finally:
        v.query_steady_state = original


def library(job):
    solution, grid = job
    v = validator(solution)
    _, branches, _ = load(solution)
    wins = []
    for p, m in branches.items():
        if not isinstance(m, str):
            continue
        for f, candidate in enumerate((grid, v.mirror_diagram(grid))):
            for swap in (False, True):
                if play(v, p, candidate, swap) is None:
                    wins.append((p, f, swap))
    return wins


def search(v, p, seed, fixed, swap, attempts):
    make = swap_profile if swap else profile
    root = make(fixed)
    with solver() if swap else ordered_solver() as sat:
        sat.append_formula(root[2])
        sat.set_phases(
            [lit for x, a in enumerate("".join(seed)) for lit in exact(x, int(a))]
        )
        options = {}
        for n in range(attempts):
            while sat.solve():
                model = sat.get_model()
                active = [(None, root)] + [
                    (g, q) for g, q in options.values() if model[g - 1] > 0
                ]
                if not any(q[3](sat, model, g) for g, q in active if len(q) > 3):
                    break
            else:
                return "unsat", n, None
            grid = decode(model)
            loss = play(v, p, grid, swap)
            if loss is None:
                return "win", n + 1, grid
            clause = []
            for cells, w in loss:
                for x in cells:
                    if x == w:
                        continue
                    key = (cells, x)
                    if key not in options:
                        gate = sat.nof_vars() + 1
                        q = make([(x, *(y for y in cells if x != y))])
                        sat.append_formula([[-gate, *c] for c in q[2]])
                        options[key] = gate, q
                    clause.append(options[key][0])
            sat.add_clause(clause)
    return "limit", attempts, None


def work(job):
    solution, p, children_, attempts, swap = job
    v = validator(solution)
    _, b, d = load(solution)
    root = entry(v, p, b[p])
    visits = []
    for q, ref, rows in children_:
        if isinstance(b[q], str):
            continue
        seed = v.mirror_diagram(d[b[q]]) if ref else d[b[q]]
        rows = flip(rows) if ref else rows
        visits.append((len(rows), seed, rows))
    visits.sort(reverse=True)
    seeds = [s for _, s, _ in visits]
    # Try to keep one entire child intact; also search with only the
    # committed parent move fixed, letting the continuation change freely.
    trials = [(seed, root + rows) for _, seed, rows in visits]
    trials.extend((s, root) for s in seeds[:2])
    log = []
    for seed, fixed in trials:
        status, n, grid = search(v, p, seed, fixed, swap, attempts)
        log.append((len(fixed), status, n))
        if grid:
            return p, swap, log, grid, play(v, p, grid, not swap) is None
    return p, swap, log, None, None


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", type=Path, default=here.parent / "solution")
    parser.add_argument("--jobs", type=int, default=16)
    parser.add_argument("--attempts", type=int, default=64)
    parser.add_argument(
        "--library",
        action="store_true",
        help="test the two 181-grid covers instead of synthesizing",
    )
    args = parser.parse_args()
    if args.jobs < 1 or args.attempts < 1:
        parser.error("positive jobs and attempts required")
    k, b, _ = load(args.solution)
    run = here / "runs" / k
    traces = json.loads((run / "traces.json").read_text())
    edges = children(validator(args.solution), b)
    exact_counts = conflicts(edges, traces, run / "swap4" / "pairs.jsonl")
    direct = [p for p, kids in edges.items() if any(q in traces for q, _ in kids)]
    print(
        len(edges),
        "branches;",
        len(direct),
        "immediate parents;",
        sum(not n for n in exact_counts.values()),
        "without conflicts",
        flush=True,
    )
    if args.library:
        path = run / "swap4"
        grids = json.loads((path / "fixed.json").read_text())
        grids += [g["grid"] for g in json.loads((path / "diagrams.json").read_text())]
        with mp.Pool(args.jobs) as pool:
            results = pool.map(
                library, [(args.solution, g) for g in grids], chunksize=1
            )
        print(len(grids), "grids;", sum(map(len, results)), "wins")
        write_json(path / "library.json", results)
        return
    jobs = [
        (
            args.solution,
            p,
            [(q, f, traces.get(q, [])) for q, f in edges[p]],
            args.attempts,
            swap,
        )
        for p in sorted(direct, key=exact_counts.get)
        for swap in (True, False)
    ]
    results = []
    with mp.Pool(args.jobs) as pool:
        for result in pool.imap_unordered(work, jobs):
            results.append(result)
            if result[3]:
                print("Won", result, flush=True)
    for mode in (False, True):
        batch = [row for row in results if row[1] == mode]
        print(
            "swap",
            mode,
            "parents",
            len(batch),
            "candidates",
            sum(n for row in batch for _, _, n in row[2]),
            "wins",
            sum(bool(row[3]) for row in batch),
        )
    write_json(
        run / "swap4" / f"parents-{args.attempts}.json",
        {"conflicts": exact_counts, "results": sorted(results)},
    )


if __name__ == "__main__":
    main()
