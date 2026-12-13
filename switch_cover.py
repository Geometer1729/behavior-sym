"""Pack winning strategies into sheets with silhouette-selected priorities."""

import argparse
import json
import multiprocessing as mp
import re
from itertools import combinations
from pathlib import Path

import networkx as nx

from behavior import cached_traces, flip, load, mirror, validator
from optimize import export, orient, write_json
from switch import fit, mode
from synthesis import equal, less, solver


class Trace:
    def __init__(self, rows):
        self.rows = rows
        self.all = (1 << len(rows)) - 1
        self.visible = [0] * 42
        for j, row in enumerate(rows):
            bit = 1 << j
            for x in row:
                self.visible[x] |= bit

    def isolate(self, other):
        """Mark squares never visible opposite. Prefer covering more rows."""
        avail = [x for x in range(42) if self.visible[x] and not other.visible[x]]
        covered = repeat = 0
        flags = []
        while avail:
            gain, x = max(
                (
                    (
                        (self.visible[x] & ~covered).bit_count()
                        - (self.visible[x] & (covered ^ repeat)).bit_count()
                    ),
                    x,
                )
                for x in avail
            )
            if gain <= 0:
                break
            flags.append(x)
            repeat |= covered & self.visible[x]
            covered |= self.visible[x]
            avail.remove(x)
        return flags, self.all ^ (covered ^ repeat)


def add_row(sat, row, gate):
    w, *others = row
    for x in others:
        sat.add_clause([-gate, less(w, x), less(x, w)])
        sat.add_clause([-gate, less(w, x), *(equal(x, y) for y in others if y != x)])


def residual(t, a, u, b):
    """The two private modes can copy their source; fit the shared mode."""
    if not a or not b:
        return True
    # Check small observations first; usually a contradiction appears early.
    global sat
    if sat.nof_vars() > equal(41, 41) + 64:
        sat.delete()
        sat = solver()
    gate = sat.nof_vars() + 1
    try:
        batch = 24
        while a or b:
            a = extend(t, a, gate, batch)
            b = extend(u, b, gate, batch)
            if not sat.solve(assumptions=[gate]):
                return False
            batch *= 3
        return True
    finally:
        sat.add_clause([-gate])


def extend(tr, mask, gate, batch):
    for _ in range(batch):
        if not mask:
            break
        bit = mask & -mask
        mask ^= bit
        add_row(sat, tr.rows[bit.bit_length() - 1], gate)
    return mask


def init(t):
    global traces, sat
    traces = t
    sat = solver()


def pair(job):
    i, j, f = job
    t, u = traces[i][0], traces[j][f]
    x, a = t.isolate(u)
    y, b = u.isolate(t)
    if (x or y) and residual(t, a, u, b):
        return i, j, f, x, y


def single(hit):
    i, j, f, x, y = hit
    t, u = traces[i][0], traces[j][f]
    out = []
    if x and residual(t, t.isolate(u)[1], u, u.all):
        out.append((i, j, f, x, []))
    if y and residual(t, t.all, u, u.isolate(t)[1]):
        out.append((i, j, f, [], y))
    return out


def single_hits(groups, table, hits, path, workers):
    if not path.exists():
        data = bundles(groups, table)
        with mp.get_context("fork").Pool(
            workers, initializer=init, initargs=(data,)
        ) as pool:
            result = [x for part in pool.imap(single, hits, chunksize=8) for x in part]
        write_json(path, result)
    return json.loads(path.read_text())


def bundles(groups, table):
    return [
        [
            Trace(
                sorted(
                    {r for i, f in g for r in table[i][f ^ z]},
                    key=lambda r: (len(r), r),
                )
            )
            for z in (0, 1)
        ]
        for g in groups
    ]


def jobs(groups, symmetric, data):
    # Index (silhouette, decision) by the bundles containing it.
    prev = {}
    for i, g in enumerate(groups):
        blocked = [0, 0]
        for row in data[i][0].rows:
            for w, masks in prev.get(tuple(sorted(row)), {}).items():
                if row[0] != w:
                    for z in (0, 1):
                        blocked[z] |= masks[z]
        for z in (0, 1):
            for row in data[i][z].rows:
                prev.setdefault(tuple(sorted(row)), {}).setdefault(row[0], [0, 0])[
                    z
                ] |= 1 << i
            for j in range(i):
                if blocked[z] >> j & 1:
                    continue
                if (
                    z
                    and any(a in symmetric for a, _ in g)
                    and any(a in symmetric for a, _ in groups[j])
                ):
                    continue
                yield i, j, z


def scan(groups, table, symmetric, workers, path, eligible=None):
    data = bundles(groups, table)
    work = [
        j for j in jobs(groups, symmetric, data) if eligible is None or eligible(*j)
    ]
    print(len(work), "collision-free combinations", flush=True)
    hits = []
    with mp.get_context("fork").Pool(
        workers, initializer=init, initargs=(data,)
    ) as pool:
        for n, r in enumerate(pool.imap_unordered(pair, work, chunksize=8), 1):
            if r:
                hits.append(r)
            if n % 2000 == 0:
                print(n, len(hits), "merges", flush=True)
    print(len(hits), "merges", flush=True)
    write_json(path, sorted(hits))


def split(groups, hits, table, symmetric, workers, run):
    """Try dissolving sheets that can be unmatched in a maximum matching."""
    graph = nx.Graph()
    graph.add_nodes_from(range(len(groups)))
    graph.add_edges_from((i, j) for i, j, *_ in hits)

    def size(g):
        return len(nx.max_weight_matching(g, maxcardinality=True))

    target = size(graph)
    free = []
    for i in graph:
        g = graph.copy()
        g.remove_node(i)
        if size(g) == target:
            free.append(i)
    parts = groups.copy()
    owner = list(range(len(groups)))
    for i in free:
        g = groups[i]
        if len(g) < 2:
            continue
        for n in range(1, 3 if 3 <= len(g) <= 4 else 2):
            for c in combinations(g, n):
                parts.append(list(c))
                owner.append(i)

    def eligible(i, j, f):
        return i >= len(groups) and j in free and j != owner[i]

    path = run / "split.json"
    if not path.exists():
        scan(parts, table, symmetric, workers, path, eligible)
    return parts, hits + json.loads(path.read_text())


def matching(groups, hits, cap):
    graph = nx.Graph()
    graph.add_nodes_from(range(len(groups)))
    for i, j, f, x, y in hits:
        if len(x) + len(y) > cap:
            continue
        cost = len(x) + len(y)
        if graph.has_edge(i, j) and graph[i][j]["weight"] >= -cost:
            continue
        graph.add_edge(i, j, weight=-cost, merge=(i, j, f, x, y))
    matched = nx.max_weight_matching(graph, maxcardinality=True)
    used = set()
    result = []
    for a, b in sorted(matched):
        i, j, f, x, y = graph[a][b]["merge"]
        flags = markers(x, y)
        result.append((groups[i] + [(k, z ^ f) for k, z in groups[j]], flags))
        used.update([i, j])
    return result + [(g, {}) for i, g in enumerate(groups) if i not in used]


def markers(x, y):
    return {c: "A" for c in (x or y)} | ({c: "B" for c in y} if x else {})


def triples(groups, table, symmetric, singles, cap):
    """Attach two independently isolated groups to the same ordinary host.

    At least one guest must be fully isolated. The other may have some
    shared-mode decisions, already checked jointly with the host.
    """
    guests = [[] for _ in groups]
    visible = []
    for g in groups:
        visible.append(
            [
                sum(
                    1 << c
                    for c in {c for i, z in g for row in table[i][z ^ f] for c in row}
                )
                for f in (0, 1)
            ]
        )
    for i, j, f, x, y in singles:
        if x:
            i, j = j, i
            y = [mirror(z) if f else z for z in x]
        mask = sum(1 << z for z in y)
        if mask & visible[i][0]:
            raise ValueError("Flag visible to host")
        full = all(
            sum(c in y for c in row) == 1
            for k, z in groups[j]
            for row in table[k][z ^ f]
        )
        guests[i].append((j, f, y, mask, full))
    result = {}
    for i, options in enumerate(guests):
        for (a, f, x, m, r), (b, z, y, n, s) in combinations(options, 2):
            if not (r or s) or a == b or len(x) + len(y) > cap:
                continue
            if visible[a][f] & n or visible[b][z] & m:
                continue
            group = (
                groups[i]
                + [(j, h ^ f) for j, h in groups[a]]
                + [(j, h ^ z) for j, h in groups[b]]
            )
            key = frozenset(j for j, _ in group)
            if (
                len(key) < len(group)
                or len({h for j, h in group if j in symmetric}) > 1
            ):
                continue
            if key not in result or len(result[key][1]) > len(x) + len(y):
                result[key] = (group, markers(x, y))
    print(len(result), "three-way candidates", flush=True)
    return result.values()


def cover(groups, hits, count, cap, extra=()):
    """Minimum cover within the generated candidates; trim duplicate entries."""
    import numpy as np
    from scipy.optimize import LinearConstraint, milp
    from scipy.sparse import csc_matrix

    options = [(g, {}) for g in groups[:count]]
    for i, j, f, x, y in hits:
        if len(x) + len(y) <= cap:
            flags = markers(x, y)
            options.append((groups[i] + [(k, z ^ f) for k, z in groups[j]], flags))
    options.extend(extra)
    rows, cols = zip(*((k, j) for j, (g, _) in enumerate(options) for k, _ in g))
    matrix = csc_matrix((np.ones(len(rows)), (rows, cols)))
    # Use a small tiebreaker for the number of marked squares.
    costs = [1 + len(flags) / (count * 43) for _, flags in options]
    fit = milp(
        costs,
        integrality=1,
        constraints=LinearConstraint(matrix, lb=1),
        options={"time_limit": 60, "mip_rel_gap": 0.00001},
    )
    print("Cover", fit.fun, fit.mip_dual_bound, flush=True)
    seen = set()
    result = []
    for j in np.flatnonzero(fit.x > 0.5):
        g, flags = options[j]
        remaining = [(i, f) for i, f in g if i not in seen]
        if remaining:
            result.append((remaining, flags))
            seen.update(i for i, _ in remaining)
    return result


def encode(job):
    group, flags, original = job
    if original is not None:
        return [list(row) for row in original]
    rows = sorted({row for i, f in group for row in traces[i][f]})
    digits, _ = fit(flags, rows)
    single_mode = "B" not in flags.values()
    grid = []
    for x, triple in enumerate(zip(*digits)):
        active = triple[:2] if single_mode else triple
        value = str(active[0]) if len(set(active)) == 1 else "".join(map(str, active))
        grid.append(flags.get(x, "") + value)
    return [grid[i : i + 7] for i in range(0, 42, 7)]


def replay(job):
    solution, p, old, grid = job
    v = validator(solution)
    original = v.query_steady_state
    blank = ["9999999"] * 6
    count = switched = 0
    for ref in (0, 1):
        if ref:
            p = v.mirror_position(p)
            old = v.mirror_diagram(old)
            grid = v.mirror_diagram(grid)
        flat = [x for row in grid for x in row]
        flags = {x: cell.rstrip("0123456789") for x, cell in enumerate(flat)}
        labels = [cell.lstrip("AB") for cell in flat]

        def query(board, _, old=old, flags=flags, labels=labels, p=p):
            nonlocal count, switched
            count += 1
            automatic = original(board, blank)
            if automatic:
                return automatic
            cells = [
                (5 - h) * 7 + x for x in range(7) if (h := v.col_height(board, x)) < 6
            ]
            which = mode(flags, cells)
            switched += bool(which)
            values = [
                labels[x][which] if len(labels[x]) > 1 else labels[x] for x in cells
            ]
            best = min(a for a in values if values.count(a) == 1)
            move = cells[values.index(best)] % 7 + 1
            if move != original(board, old):
                raise ValueError(f"Changed decision at {p} on {board}")
            return move

        v.query_steady_state = query
        if not v.verify_leaf(blank, v.board_from_position(p)):
            raise ValueError(f"Lost below {p}")
    return count, switched


def check(solution, witnesses, workers):
    """Check a saved cover in its exported orientations, without the search cache."""
    v = validator(solution)
    _, branches, grids = load(solution)
    remaining = {p for p, i in branches.items() if isinstance(i, int)}
    tasks = []
    for entry in witnesses:
        grid = [row.split() for row in entry["grid"]]
        if (
            len(grid) != 6
            or any(len(row) != 7 for row in grid)
            or not entry["positions"]
        ):
            raise ValueError("Invalid sheet dimensions or empty group")
        if any(not re.fullmatch(r"A?B?[0-9]{1,3}", x) for row in grid for x in row):
            raise ValueError("Invalid cell annotation")
        for p in entry["positions"]:
            q = p if p in remaining else v.mirror_position(p)
            if q not in remaining:
                raise ValueError(f"Unknown or repeated entry {p}")
            remaining.remove(q)
            if p != q:
                grid_at_q = v.mirror_diagram(grid)
                if v.board_key(p) == v.board_key(q):
                    raise ValueError(f"Reflected symmetric board {q}")
            else:
                grid_at_q = grid
            tasks.append((solution, q, grids[branches[q]], grid_at_q))
    if remaining:
        raise ValueError(f"Missing entries: {sorted(remaining)}")
    with mp.get_context("fork").Pool(workers) as pool:
        counts = pool.map(replay, tasks, chunksize=1)
    print(
        len(witnesses),
        "sheets;",
        len(tasks),
        "entries; both orientations:",
        list(map(sum, zip(*counts))),
        flush=True,
    )
    return counts


def certificate(branches, grids):
    return [
        {
            "positions": [p for p, j in branches.items() if j == i],
            "grid": [" ".join(row) for row in grid],
        }
        for i, grid in enumerate(grids)
    ]


def render(solution, output, packing, symmetric, table, workers):
    v = validator(solution)
    _, b, d = load(solution)
    positions = [p for p, i in b.items() if isinstance(i, int)]
    groups = []
    tasks = []
    for group, flags in packing:
        g = orient(group, symmetric)
        if g != group:
            flags = {mirror(x): a for x, a in flags.items()}
        groups.append(g)
        i, f = g[0]
        same = all(b[positions[j]] == b[positions[i]] and z == f for j, z in g)
        old = d[b[positions[i]]] if same else None
        if old and f:
            old = v.mirror_diagram(old)
        tasks.append((g, flags, old))
    output.mkdir(exist_ok=True)
    write_json(output / "packing.json", packing)
    with mp.get_context("fork").Pool(
        workers, initializer=init, initargs=(table,)
    ) as pool:
        grids = pool.map(encode, tasks, chunksize=1)
    updated, _ = export(v, positions, b, groups, grids)
    cells = [x for grid in grids for row in grid for x in row]
    conditional = sum(len(x.lstrip("AB")) > 1 for x in cells)
    marks = sum(len(x.rstrip("0123456789")) for x in cells)
    print(
        len(grids),
        "sheets;",
        conditional,
        "conditional cells;",
        marks,
        "flags",
        flush=True,
    )
    write_json(output / "branches.json", updated)
    write_json(output / "steady_states.json", grids)
    witnesses = certificate(updated, grids)
    write_json(output / "witness.json", witnesses)
    counts = check(solution, witnesses, workers)
    write_json(
        output / "report.json",
        {
            "sheets": len(grids),
            "conditional": conditional,
            "marks": marks,
            "characters": sum(map(len, cells)),
            "turns": sum(a for a, _ in counts),
            "switched": sum(z for _, z in counts),
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=16)
    parser.add_argument(
        "--check", type=Path, help="verify a saved witness instead of searching"
    )
    parser.add_argument("--cap", type=int, default=42)
    parser.add_argument("--split", action="store_true")
    rule = parser.add_mutually_exclusive_group()
    rule.add_argument("--single", action="store_true")
    rule.add_argument("--triples", action="store_true")
    args = parser.parse_args()
    if args.jobs < 1 or args.cap < 0:
        parser.error("expected positive jobs and nonnegative cap")
    if args.check:
        check(args.solution, json.loads(args.check.read_text()), args.jobs)
        return
    key, b, d = load(args.solution)
    run = Path(__file__).resolve().parent / "runs" / key
    run.mkdir(parents=True, exist_ok=True)
    t = cached_traces(args.solution, run, b, d, args.jobs)
    table = [(rows, flip(rows)) for rows in t.values()]
    v = validator(args.solution)
    symmetric = {
        i for i, p in enumerate(t) if v.board_key(p) == v.mirror_key(v.board_key(p))
    }
    groups = [[] for _ in d]
    for i, p in enumerate(t):
        groups[b[p]].append((i, 0))
    path = run / "private.json"
    if not path.exists():
        scan(groups, table, symmetric, args.jobs, path)
    hits = json.loads(path.read_text())
    name = "split" if args.split else "matched"
    if args.split:
        groups, hits = split(groups, hits, table, symmetric, args.jobs, run)
    extra = ()
    if args.single or args.triples:
        singles = single_hits(
            groups, table, hits, run / f"{name}-single.json", args.jobs
        )
        if args.single:
            hits = singles
            name += "-single"
        else:
            extra = triples(groups, table, symmetric, singles, args.cap)
            name += "-triples"
    if args.split or args.triples:
        packing = cover(groups, hits, len(d), args.cap, extra)
    else:
        packing = matching(groups, hits, args.cap)
    print(len(packing), "sheets", flush=True)
    render(
        args.solution, run / f"{name}-{args.cap}", packing, symmetric, table, args.jobs
    )


if __name__ == "__main__":
    main()
