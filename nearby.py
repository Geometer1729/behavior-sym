"""Look for ordinary grids covering additional entries via new winning lines."""

import argparse
import ctypes
import json
import multiprocessing as mp
from itertools import chain
from pathlib import Path

from behavior import load, validator
from optimize import export, orient, validate, write_json

HERE = Path(__file__).resolve().parent


def native():
    global play, matches
    lib = ctypes.CDLL(str(HERE / "runs/lines.so"))
    play = lib.play
    play.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_bool]
    matches = lib.matches
    matches.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_uint64), ctypes.c_int]
    matches.restype = ctypes.c_bool


def initialize(solution):
    global positions, diagrams, groups, orientations, v, run, branches
    key, branches, diagrams = load(solution)
    run = HERE / "runs" / key
    run.mkdir(parents=True, exist_ok=True)
    v = validator(solution)
    positions = [p for p in branches if isinstance(branches[p], int)]
    groups = [[p for p in positions if branches[p] == i] for i in range(len(diagrams))]
    orientations = [
        (p, f, q.encode())
        for p in positions
        for f, q in enumerate((p, v.mirror_position(p)))
    ]


def edits(grid):
    """One changed square, including insertion of a new priority level."""
    levels = list(map(int, "".join(grid)))
    seen = set()
    for i in range(42):
        for value in range(-1, 20):
            values = [2 * x for x in levels]
            values[i] = value
            distinct = sorted(set(values))
            if len(distinct) > 10:
                continue
            ranks = dict(zip(distinct, range(len(distinct))))
            ranks[distinct[-1]] = 9
            code = bytes(48 + ranks[x] for x in values)
            if code not in seen:
                seen.add(code)
                yield code


def scan(i):
    source = [p.encode() for p in groups[i]]
    targets = [(p, f, q) for p, f, q in orientations if branches[p] != i]
    hits = {}
    tested = kept = 0
    for grid in edits(diagrams[i]):
        tested += 1
        if any(play(grid, p, False) >= 0 for p in source):
            continue
        kept += 1
        extra = tuple((p, f) for p, f, q in targets if play(grid, q, False) < 0)
        if extra:
            hits.setdefault(extra, grid.decode())
    return i, tested, kept, [(grid, extra) for extra, grid in hits.items()]


def pack(rows):
    bits = [1 << (7 * (x % 7) + 5 - x // 7) for x in range(42)]
    flat = [num for row in rows for num in (sum(bits[x] for x in row), bits[row[0]])]
    return (ctypes.c_uint64 * len(flat))(*flat)


def unpack(code):
    return [code[i : i + 7] for i in range(0, 42, 7)]


def library():
    for i, _, _, hits in json.loads((run / "edits.json").read_text()):
        base = [(p, 0) for p in groups[i]]
        yield i, "".join(diagrams[i]), base
        for code, extra in hits:
            yield i, code, base + extra


def unmodified():
    """Include the actual original even when a variant had identical coverage."""
    for i, grid in enumerate(diagrams):
        code = "".join(grid).encode()
        yield (
            i,
            code.decode(),
            [(p, f) for p, f, q in orientations if play(code, q, False) < 0],
        )


def broader(i):
    # Drop the requirement that one grid still covers its whole original group.
    # Only keep a new option when at least two hard entries can share it.
    hits = {}
    for grid in edits(diagrams[i]):
        hard = [(p, f) for p, f, q in rare if play(grid, q, False) < 0]
        if len({p for p, f in hard}) < 2:
            continue
        rest = [(p, f) for p, f, q in easy if play(grid, q, False) < 0]
        hits.setdefault(tuple(hard + rest), grid.decode())
    return [(i, grid, items) for items, grid in hits.items()]


def broaden(args):
    global rare, easy
    sources = {p: set() for p in positions}
    for i, _, entries in library():
        for p, f in entries:
            sources[p].add(i)
    rare = [(p, f, q) for p, f, q in orientations if len(sources[p]) <= 4]
    easy = [(p, f, q) for p, f, q in orientations if len(sources[p]) > 4]
    with mp.get_context("fork").Pool(args.jobs) as pool:
        data = [
            rec for hits in pool.imap(broader, range(len(diagrams))) for rec in hits
        ]
    print(len(data), "distinct sets", flush=True)
    write_json(run / "broader.json", data)


def weights(data):
    """Price a new grid by which bottleneck positions it covers."""
    import numpy as np
    from scipy.optimize import linprog
    from scipy.sparse import csc_matrix

    index = {p: i for i, p in enumerate(positions)}
    pairs = [
        (index[p], j)
        for j, (_, _, items) in enumerate(data)
        for p in {q for q, f in items}
    ]
    matrix = csc_matrix((np.ones(len(pairs)), tuple(zip(*pairs))))
    opt = linprog(np.ones(len(data)), -matrix, -np.ones(len(positions)))
    return {p: -x for p, x in zip(positions, opt.ineqlin.marginals) if x < -1e-6}


def improve(seed):
    source, code, items = seed
    # Retain at least one expensive entry. A new grid is useful if its total
    # price exceeds one; fill in the other positions only on those hits.
    held = [q for p, f, q in rare if (p, f) in items]
    hits = {}
    for grid in edits(unpack(code)):
        if all(play(grid, q, False) >= 0 for q in held):
            continue
        hard = tuple((p, f) for p, f, q in rare if play(grid, q, False) < 0)
        if sum(price[p] for p in {p for p, f in hard}) <= 1.00001:
            continue
        if hard in hits:
            continue
        rest = [(p, f) for p, f, q in easy if play(grid, q, False) < 0]
        hits[hard] = source, grid.decode(), [*hard, *rest]
    return list(hits.values())


def close_pairs(task):
    """Find near-misses among single edits, then repair with a second edit."""
    source, code, anchor = task
    base = anchor.encode()
    targets = [q for p, f, q in rare if p != anchor]
    best = {}
    wins = set()
    for grid in edits(code):
        if play(grid, base, False) >= 0:
            continue
        for q in targets:
            if q in wins:
                continue
            score = play(grid, q, True)
            if score < 0:
                wins.add(q)
            elif score > best.get(q, (0, None))[0]:
                best[q] = score, grid
    seeds = {}
    for q, (score, grid) in best.items():
        if q not in wins:
            seeds.setdefault(grid, []).append(q)
    results = []
    for seed, guests in seeds.items():
        for grid in edits(seed.decode()):
            if not any(play(grid, q, False) < 0 for q in guests):
                continue
            if play(grid, base, False) >= 0:
                continue
            items = [(p, f) for p, f, q in orientations if play(grid, q, False) < 0]
            results.append((source, grid.decode(), items))
            guests = [q for q in guests if play(grid, q, False) >= 0]
            if not guests:
                break
    return results


def pair_sweep(task):
    """Every pair of edits of a grid, kept when it beats the LP prices.

    The task is an original index, or (source index, 42 digits). Test the
    priced entries first; most variants stop there.
    """
    i, code = (task, "".join(diagrams[task])) if isinstance(task, int) else task
    seen = set()
    hits = {}
    for first in edits(code):
        for grid in edits(first.decode()):
            if grid in seen:
                continue
            seen.add(grid)
            hard = tuple((p, f) for p, f, q in rare if play(grid, q, False) < 0)
            if sum(price[p] for p in {p for p, _ in hard}) <= 1.00001:
                continue
            if hard not in hits:
                rest = [(p, f) for p, f, q in easy if play(grid, q, False) < 0]
                hits[hard] = i, grid.decode(), [*hard, *rest]
    print(i, len(seen), "pairs,", len(hits), "useful", flush=True)
    return list(hits.values())


def extend(args, data):
    global price, rare, easy
    if args.keep_first:
        boards = {p: v.board_from_position(p) for p in positions}
        moves = {
            p: v.query_steady_state(boards[p], diagrams[branches[p]]) for p in positions
        }
        filtered = []
        for i, code, items in data:
            grid = unpack(code)
            variants = grid, v.mirror_diagram(grid)
            kept = [
                (p, f)
                for p, f in items
                if v.query_steady_state(boards[p], variants[f]) == moves[p]
            ]
            filtered.append((i, code, kept))
        data = filtered
    price = weights(data)
    rare = [(p, f, q) for p, f, q in orientations if p in price]
    easy = [(p, f, q) for p, f, q in orientations if p not in price]
    seeds = {}
    for i, code, items in data:
        key = tuple(sorted((p, f) for p, f in items if p in price))
        if not key or code == "".join(diagrams[i]):
            continue
        # Include different edits of the same base if they win at different
        # moderately rare positions.
        weight = len({branches[p] for p, f in items})
        seeds.setdefault((key, i), []).append((weight, code))
    tasks = [
        (i, code, key)
        for (key, i), choices in seeds.items()
        for _, code in sorted(set(choices), reverse=True)[: args.width]
    ]
    work = close_pairs if args.near else improve
    if args.near:
        tasks = [(branches[p], "".join(diagrams[branches[p]]), p) for p in price]
    if args.pairs:
        tasks, work = range(len(diagrams)), pair_sweep
    if args.around:
        selected = json.loads((run / args.around / "selected.json").read_text())
        tasks, work = [(i, code) for i, code, _ in selected], pair_sweep
    print(
        len(price),
        "priced entries;",
        sum(price.values()),
        "bound;",
        len(tasks),
        "seeds",
        flush=True,
    )
    with mp.get_context("fork").Pool(args.jobs) as pool:
        additions = [x for hits in pool.imap(work, tasks) for x in hits]
    print(len(additions), "new options", flush=True)
    write_json(run / f"{args.extend}.json", additions)


def check_mirror(job):
    p, grid = job
    return v.verify_leaf(
        v.mirror_diagram(grid), v.board_from_position(v.mirror_position(p))
    )


def check(args, out):
    validate(args.solution, out, args.jobs)
    updated = json.loads((out / "branches.json").read_text())
    grids = json.loads((out / "steady_states.json").read_text())
    tasks = [(p, grids[i]) for p, i in updated.items() if isinstance(i, int)]
    with mp.get_context("fork").Pool(args.jobs) as pool:
        for (p, _), win in zip(tasks, pool.imap(check_mirror, tasks)):
            if not win:
                raise ValueError(f"Mirror failed for {p}")
    print(len(tasks), "mirrors passed", flush=True)


def cover(args, candidates, name):
    import numpy as np
    from scipy.optimize import LinearConstraint, milp
    from scipy.sparse import csc_matrix

    from behavior import cached_traces

    traces = cached_traces(args.solution, run, branches, diagrams, args.jobs)
    index = {p: i for i, p in enumerate(positions)}
    packed = {p: pack(rows) for p, rows in traces.items()}
    boards = {p: v.board_from_position(p) for p in positions}
    first = {
        p: v.query_steady_state(boards[p], diagrams[branches[p]]) for p in positions
    }
    # A small penalty for needing a different winning line, a larger one for
    # changing a first move. The primary objective remains diagram count.
    n = len(positions)
    masks = {}
    for source, code, entries in candidates:
        grid = unpack(code)
        variants = [grid, v.mirror_diagram(grid)]
        raw = ["".join(g).encode() for g in variants]
        scores = {}
        for p, f in entries:
            i = index[p]
            if matches(raw[f], packed[p], len(packed[p])):
                change = 0
            elif first[p] == v.query_steady_state(boards[p], variants[f]):
                change = 1
            else:
                change = 2
            if args.keep_first and change == 2:
                continue
            scores[i] = min(
                (change, source != branches[p], f), scores.get(i, (3, 0, 0))
            )
        diff = sum(a != b for a, b in zip(code, "".join(diagrams[source])))
        penalty = int(diff > 0) + diff / 100
        key = tuple(sorted((i, c) for i, (c, _, _) in scores.items()))
        if key not in masks or masks[key][0] > penalty:
            masks[key] = penalty, source, code, scores
    options = list(masks.values())
    costs = [100000 + penalty for penalty, *_ in options] + [10] * n + [50] * n
    edges = [
        (i + n * k, j)
        for j, (*_, scores) in enumerate(options)
        for i, (c, _, _) in scores.items()
        for k in range(3 - c)
    ]
    edges.extend((n + i, len(options) + n + i) for i in range(n))
    edges.extend((2 * n + i, len(options) + i) for i in range(n))
    rows, cols = zip(*edges)
    matrix = csc_matrix((np.ones(len(edges)), (rows, cols)), shape=(3 * n, len(costs)))
    result = milp(
        costs,
        integrality=1,
        constraints=LinearConstraint(matrix, lb=1),
        options={"time_limit": 60, "mip_rel_gap": 0},
    )
    selected = [opt for opt, x in zip(options, result.x) if x > 0.5]
    print(
        len(options),
        "options;",
        len(selected),
        "selected;",
        result.fun,
        result.mip_dual_bound,
        flush=True,
    )
    assigned = [[] for _ in selected]
    changes = {}
    for i, p in enumerate(positions):
        (change, _, f), j = min(
            (scores[i], j) for j, (*_, scores) in enumerate(selected) if i in scores
        )
        assigned[j].append((i, f))
        if change:
            changes[p] = change
    print(
        len(changes),
        "changed entries;",
        sum(x == 2 for x in changes.values()),
        "changed first moves",
        flush=True,
    )
    report = [
        [source, code, [(positions[i], f) for i, f in members]]
        for (_, source, code, _), members in zip(selected, assigned, strict=True)
    ]
    out = run / name
    out.mkdir(exist_ok=True)
    write_json(out / "changes.json", changes)
    save(args, out, report)


def save(args, out, report):
    index = {p: i for i, p in enumerate(positions)}
    symmetric = {
        i
        for i, p in enumerate(positions)
        if v.board_key(p) == v.mirror_key(v.board_key(p))
    }
    grids, partition = [], []
    for _, code, items in report:
        members = [(index[p], f) for p, f in items]
        group = orient(members, symmetric)
        grid = unpack(code)
        if group != members:
            grid = v.mirror_diagram(grid)
        grids.append(grid)
        partition.append(group)
    updated, _ = export(v, positions, branches, partition, grids)
    out.mkdir(exist_ok=True)
    write_json(out / "branches.json", updated)
    write_json(out / "steady_states.json", grids)
    write_json(out / "selected.json", report)
    check(args, out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=16)
    parser.add_argument("--cover", nargs="?", const="one-edit")
    parser.add_argument("--replay", type=Path)
    parser.add_argument("--extend")
    parser.add_argument("--near", action="store_true")
    parser.add_argument(
        "--pairs", action="store_true", help="every pair of edits of every grid"
    )
    parser.add_argument("--around", help="every pair of edits of a saved cover")
    parser.add_argument("--width", type=int, default=3)
    parser.add_argument("--keep-first", action="store_true")
    parser.add_argument("--include", nargs="*", default=[])
    parser.add_argument("--broader", action="store_true")
    args = parser.parse_args()
    initialize(args.solution)
    if args.replay:
        return save(args, run / args.replay.stem, json.loads(args.replay.read_text()))
    native()
    if args.broader:
        return broaden(args)
    if args.cover or args.extend:
        candidates = list(
            chain(
                library(),
                *(
                    json.loads((run / f"{key}.json").read_text())
                    for key in args.include
                ),
            )
        )
        if args.extend:
            return extend(args, candidates)
        return cover(args, chain(unmodified(), candidates), args.cover)
    for p in positions:
        assert play("".join(diagrams[branches[p]]).encode(), p.encode(), False) == -1
    with mp.get_context("fork").Pool(args.jobs) as pool:
        result = list(pool.imap_unordered(scan, range(len(diagrams))))
    write_json(run / "edits.json", sorted(result))
    print(
        sum(x for _, x, _, _ in result),
        "variants;",
        sum(y for _, _, y, _ in result),
        "keep host",
    )
    extra = {p for *_, hits in result for _, entries in hits for p, _ in entries}
    print(
        len(extra),
        "entries can move;",
        [i for i, g in enumerate(groups) if set(g) <= extra],
        "groups",
    )


if __name__ == "__main__":
    main()
