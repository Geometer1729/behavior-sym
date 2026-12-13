"""What information is missing when sibling diagrams disagree?"""

import argparse
import json
import multiprocessing as mp
from collections import defaultdict
from functools import lru_cache
from itertools import combinations
from pathlib import Path
from random import Random

from behavior import flip, load, validator
from optimize import write_json
from parents import children


def siblings(v, branches, traces):
    for p, edges in children(v, branches).items():
        if all(q in traces for q, _ in edges):
            tabs = {}
            for q, f in edges:
                key = v.board_key(q)
                if f:
                    key = v.mirror_key(key)
                base = p + branches[p]
                c = next(
                    c
                    for c in "1234567"
                    if base.count(c) < 6 and v.board_key(base + c) == key
                )
                tabs[c] = flip(traces[q]) if f else traces[q]
            yield p, tabs


def collisions(tabs):
    choices = defaultdict(dict)
    for c, rows in tabs.items():
        for row in rows:
            choices[tuple(sorted(row))][c] = row[0] % 7 + 1
    return {k: v for k, v in choices.items() if len(set(v.values())) > 1}


def colors(cols, clashes):
    """Fewest persistent child tags sufficient for an arbitrary lookup table."""
    edges = {
        (a, b) for v in clashes.values() for a, b in combinations(v, 2) if v[a] != v[b]
    }

    def visit(assigned, limit):
        if len(assigned) == len(cols):
            return assigned
        x = cols[len(assigned)]
        for n in range(min(limit, max(assigned.values(), default=-1) + 2)):
            if not any((y, x) in edges and i == n for y, i in assigned.items()):
                result = visit({**assigned, x: n}, limit)
                if result:
                    return result

    for limit in range(1, len(cols) + 1):
        if visit({}, limit):
            return limit


# Six playable bits and a separator per column, bottom first.
BOTTOM = sum(1 << (7 * x) for x in range(7))
BOARD = BOTTOM * 63


def four(bits):
    for shift in (1, 6, 7, 8):
        pair = bits & (bits >> shift)
        if pair & (pair >> (2 * shift)):
            return True
    return False


def wins(red, yellow):
    @lru_cache(maxsize=300000)
    def force(r, y, turn):
        moves = (r + y + BOTTOM) & BOARD
        if not moves:
            return False
        me, them = (r, y) if turn else (y, r)
        block = 0
        legal = []
        while moves:
            m = moves & -moves
            moves ^= m
            if four(me | m):
                return turn
            if four(them | m):
                block |= m
            legal.append(m)
        if block:
            if block.bit_count() > 1:
                return not turn
            legal = [block]
        for m in legal:
            ok = force(r | m, y, False) if turn else force(r, y | m, True)
            if ok == turn:
                return turn
        return not turn

    cols = []
    moves = (red + yellow + BOTTOM) & BOARD
    while moves:
        m = moves & -moves
        moves ^= m
        if four(red | m) or force(red | m, yellow, False):
            cols.append((m.bit_length() - 1) // 7 + 1)
    force.cache_clear()
    return cols


def boards(base, tabs, clashes):
    """Collect all distinct boards at each ambiguous silhouette."""
    out = defaultdict(dict)

    def collect(c, rows):
        start = base + c
        table = {tuple(sorted(row)): row[0] % 7 for row in rows}
        visited = set()

        def walk(r, y, h, path):
            if (r, y) in visited:
                return
            visited.add((r, y))
            free = [(x, 1 << (7 * x + a)) for x, a in enumerate(h) if a < 6]
            if any(four(r | bit) for x, bit in free):
                return
            x = next((j for j, bit in free if four(y | bit)), None)
            if x is None:
                if len(free) == 1:
                    x = free[0][0]
                else:
                    row = tuple(sorted(7 * (5 - h[j]) + j for j, _ in free))
                    x = table[row]
                    if row in clashes:
                        out[row].setdefault((r, y), {})[c] = (path, x + 1)
            rr = r | (1 << (7 * x + h[x]))
            h[x] += 1
            for j, a in enumerate(h):
                if a == 6:
                    continue
                h[j] += 1
                walk(rr, y | (1 << (7 * j + a)), h, path + str(x + 1) + str(j + 1))
                h[j] -= 1
            h[x] -= 1

        bits = [0, 0]
        heights = [0] * 7
        for i, a in enumerate(start):
            x = int(a) - 1
            bits[i % 2] |= 1 << (7 * x + heights[x])
            heights[x] += 1
        walk(*bits, heights, start)

    for c, rows in tabs.items():
        collect(c, rows)
    assert out.keys() == set(clashes)
    return out


def analyze(job):
    p, move, tabs, limit = job
    clashes = collisions(tabs)
    result = {"clashes": len(clashes), "tags": colors(list(tabs), clashes)}
    if not clashes:
        return p, result
    actual = boards(p + move, tabs, clashes)
    same = 0
    solved = 0
    disjoint = 0
    for row, cases in sorted(
        actual.items(), key=lambda z: sum(1 + x // 7 for x in z[0])
    ):
        empty = sum(1 + x // 7 for x in row)
        for variants in cases.values():
            if len({z[1] for z in variants.values()}) > 1:
                same += 1
                result["transposition"] = list(variants.values())
                break
        if empty > limit:
            continue
        solved += 1
        samples = []
        for state, variants in cases.items():
            options = wins(*state)
            assert all(x in options for _, x in variants.values())
            samples.append([next(iter(variants.values()))[0], options])
        if not set.intersection(*(set(x) for _, x in samples)):
            disjoint += 1
            for a, b in combinations(samples, 2):
                if not set(a[1]) & set(b[1]):
                    result.setdefault("example", [a, b])
                    if len(a[1]) == len(b[1]) == 1:
                        result.setdefault("forced", [a, b])
                        break
    result.update(same=same, solved=solved, disjoint=disjoint)
    return p, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=12)
    parser.add_argument("--empty", type=int, default=14)
    here = Path(__file__).resolve().parent
    parser.add_argument("--solution", type=Path, default=here.parent / "solution")
    args = parser.parse_args()
    if args.jobs < 1 or args.empty < 0:
        parser.error("positive jobs and nonnegative empty count required")
    k, b, _ = load(args.solution)
    run = here / "runs" / k
    t = json.loads((run / "traces.json").read_text())
    tabs = dict(siblings(validator(args.solution), b, t))
    sample = Random(42).sample(list(tabs), 5)
    jobs = [(p, b[p], tabs[p], args.empty) for p in tabs]
    with mp.Pool(args.jobs) as pool:
        results = dict(pool.imap_unordered(analyze, jobs))
    for p in sample:
        print(p, results[p])
    for name in ("clashes", "same", "solved", "disjoint", "forced"):
        print(
            name,
            sum(bool(x.get(name)) for x in results.values()),
            sum(x.get(name, 0) for x in results.values()) if name != "forced" else "",
        )
    write_json(run / f"siblings-{args.empty}.json", dict(sorted(results.items())))


if __name__ == "__main__":
    main()
