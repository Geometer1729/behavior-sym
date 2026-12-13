"""Test smaller single-star alphabets and borrowing a digit from above."""

import argparse
import json
import multiprocessing as mp
from functools import lru_cache
from itertools import product
from math import log2
from pathlib import Path

from pysat.card import ITotalizer
from pysat.solvers import Solver

from behavior import cached_traces, flip, load, mirror, validator
from optimize import write_json
from synthesis import comparisons, equal, rules, threshold

HERE = Path(__file__).resolve().parent
STRIDE = equal(41, 41)
BORROW = ("above", "above-fixed", "arrow")
TRIGGERS = (2, 4, 6, 8)
LONG = ((0, 8), (1, 9), (8, 0), (9, 1))


def marker(x):
    return 2 * STRIDE + x + 1


def borrowing(sat, kind):
    """Every alternate is the raw digit on this cell or the one above it."""
    for x in range(42):
        up = marker(42 + x)
        star = marker(x)
        if x < 7:
            sat.add_clause([-up])
        elif kind == "above":
            sat.add_clause([up])
        else:
            sat.add_clause([-up, -star])
            if kind == "above-fixed":
                sat.add_clause([up, star])
        for lit, source in ((-up, x), (up, x - 7)):
            if source < 0:
                continue
            for n in range(1, 10):
                a = threshold(source, n)
                b = threshold(x, n) + STRIDE
                sat.add_clause([-lit, -a, b])
                sat.add_clause([-lit, a, -b])


def patterns():
    static = {(x, x) for x in range(10)}
    marks = {(d, d) for d in TRIGGERS}
    for step in range(1, 10):
        changes = {
            (x, y) for x in range(10) for y in (x - step, x + step) if 0 <= y < 10
        }
        yield f"signed{step}", ((static - marks) | changes, marks)
        if step == 4:
            for mask in range(16):
                extra = {p for i, p in enumerate(LONG) if mask >> i & 1}
                yield f"long{mask}", ((static - marks) | changes | extra, marks)

    def palette(extra, stars):
        return static | set(extra), {(d, d) for d in stars}

    yield "plain-stars", palette(product(range(10), repeat=2), range(10))
    yield "square", palette(product(range(4), repeat=2), [0, 1, 2, 9])
    yield "reverse", palette(((x, 9 - x) for x in range(10)), [0, 1, 2, 3, 4, 9])
    yield "halves", palette(((x, (x + 5) % 10) for x in range(10)), [0, 1, 2, 3, 4, 9])
    yield "adjacent", palette(((x, x ^ 1) for x in range(10)), [0, 1, 2, 3, 4, 9])
    yield "step", palette(((x, (x + 1) % 10) for x in range(10)), [0, 1, 2, 3, 4, 9])
    yield "mute", palette(((x, 9) for x in range(9)), [0, 1, 2, 3, 4, 5, 9])
    yield "wake", palette(((9, x) for x in range(9)), [0, 1, 2, 3, 4, 5, 9])
    yield (
        "edges",
        palette(
            ((a, b) for x in range(1, 7) for a, b in [(x, 0), (0, x)]), [0, 1, 2, 9]
        ),
    )
    yield (
        "double",
        palette(((x, 2 * x % 9) for x in range(9)), [0, 1, 2, 3, 4, 5, 6, 9]),
    )
    yield "transpose", palette(((x, 3 * (x % 3) + x // 3) for x in range(9)), range(10))
    yield "stride2", palette(((x, (x + 5) % 10) for x in range(10)), range(10))
    for n in (2, 3, 4):
        yield (
            f"cross{n}",
            palette(
                ((x, y) for x, y in product(range(10), repeat=2) if x % n == y % n),
                range(10),
            ),
        )
    yield (
        "grid",
        palette(
            (
                (x, y)
                for x, y in product(range(10), repeat=2)
                if (x // 2 + y // 2) % 5 == 4
            ),
            [0, 1, 2, 3, 4, 9],
        ),
    )
    yield (
        "invert",
        palette(
            ((x, y) for x, y in product(range(10), repeat=2) if x + y in (8, 9, 10)),
            range(10),
        ),
    )
    yield (
        "fold",
        palette(
            (
                (x, y)
                for x, y in product(range(10), repeat=2)
                if x + y == 9 or abs(x - y) == 5
            ),
            [0, 1, 2, 3, 4, 9],
        ),
    )
    yield "flip", palette(((x, 9 - x) for x in range(10)), range(10))
    yield (
        "skip",
        palette(((x, (x + i) % 10) for i in (3, 6) for x in range(10)), range(10)),
    )
    for name, stars in [
        ("ends", [0, 1, 8, 9]),
        ("spread", [0, 3, 6, 9]),
        ("middle", [2, 4, 6, 8]),
        ("front", [0, 1, 2, 3]),
        ("even", [0, 2, 4, 6, 8, 9]),
    ]:
        for delta in (3, 4):
            pairs, marks = palette(
                (
                    (x, y)
                    for x in range(10)
                    for y in range(10)
                    if x % delta == y % delta
                ),
                stars,
            )
            yield f"mod{delta}-{name}", (pairs, marks)
            if delta == 4:
                yield f"mod{delta}-implicit-{name}", (pairs - marks, marks)
    for n in (3, 4, 5, 6):
        # All low/high pairs separated by n or more.
        yield (
            f"gap{n}",
            palette(
                ((x, y) for x in range(10) for y in range(10) if abs(x - y) >= n),
                range(10),
            ),
        )
    mod4 = {(x, y) for x, y in product(range(10), repeat=2) if (x - y) % 4 == 0}
    for name, marks in [
        ("outer", {(a, b) for a, b in mod4 if abs(a - b) == 8}),
        ("up", {(a, b) for a, b in mod4 if a - b == 4}),
        ("down", {(a, b) for a, b in mod4 if b - a == 4}),
        ("inner", {(a, a) for a in (2, 3, 6, 7)}),
        ("odd", {(a, a) for a in (1, 3, 5, 7)}),
        ("mid", {(a, a) for a in (3, 4, 5, 6)}),
        ("twin", {(a, a) for a in (2, 4, 5, 7)}),
        ("far", {(0, 8), (1, 9), (8, 0), (9, 1), (4, 4), (5, 5)}),
        ("corners", {(0, 8), (1, 9), (2, 6), (3, 7)}),
        ("sides", {(a, a) for a in (1, 4, 5, 8)}),
    ]:
        yield name, (mod4 - marks, marks)


def exclude(x, d, offset):
    if d:
        yield -threshold(x, d) - offset
    if d < 9:
        yield threshold(x, d + 1) + offset


def restrict(sat, x, pairs, gate):
    for a, b in product(range(10), repeat=2):
        if (a, b) not in pairs:
            sat.add_clause([-gate, *exclude(x, a, 0), *exclude(x, b, STRIDE)])


def prepare(flags, rows):
    parts = [[], []]
    for row in rows:
        parts[sum(x in flags for x in row) == 1].append(row)
    sat = Solver(name="cadical195")
    for offset, part in zip((0, STRIDE), parts):
        for clause in [*comparisons(), *rules(part)]:
            sat.add_clause([l + offset if l > 0 else l - offset for l in clause])
    return sat


def minimize(sat, gate):
    """Minimize ordered pairs, including on squares only seen in one mode."""
    start = sat.nof_vars() + 1
    for x in range(42):
        for n in range(1, 10):
            a = threshold(x, n)
            sat.add_clause([start + x, -a, a + STRIDE])
            sat.add_clause([start + x, a, -a - STRIDE])
    with ITotalizer(
        lits=list(range(start, start + 42)), ubound=42, top_id=sat.nof_vars()
    ) as card:
        sat.append_formula(card.cnf.clauses)
        lo, hi = 0, 42
        while lo < hi:
            mid = (lo + hi) // 2
            if sat.solve(assumptions=[gate, -card.rhs[mid]]):
                hi = mid
            else:
                lo = mid + 1
        if not sat.solve(assumptions=[gate] + ([-card.rhs[lo]] if lo < 42 else [])):
            raise ValueError("Lost feasible palette while minimizing")
        return sat.get_model()


def solve(sat, flags, palette, limit=10000, compact=False):
    gate = sat.nof_vars() + 1
    for x in range(42):
        restrict(sat, x, palette[x in flags], gate)
    sat.conf_budget(limit)
    status = sat.solve_limited(assumptions=[gate])
    model = sat.get_model() if status else None
    if status and compact:
        model = minimize(sat, gate)
    sat.add_clause([-gate])
    if not model:
        return status
    out = []
    for x in range(42):
        a, b = (
            sum(model[offset + threshold(x, n) - 1] > 0 for n in range(1, 10))
            for offset in (0, STRIDE)
        )
        assert (a, b) in palette[x in flags]
        out.append(("A" if x in flags else "") + (str(a) if a == b else f"{a}{b}"))
    return [" ".join(out[i : i + 7]) for i in range(0, 42, 7)]


def work(job):
    flags, rows = job
    with prepare(flags, rows) as sat:
        results = {name: solve(sat, flags, pal) for name, pal in patterns()}
    with prepare(flags, rows) as sat:
        # In the arrow formula a square can always keep its digit. Force all
        # nonstars to borrow for the second test. For the third, drop the
        # no-borrow-on-star assumptions; the row partition is already fixed.
        borrowing(sat, "arrow")
        marks = [marker(x) if x in flags else -marker(x) for x in range(42)]
        results["arrow"] = sat.solve(assumptions=marks)
        results["above-fixed"] = sat.solve(
            assumptions=marks + [marker(42 + x) for x in range(7, 42) if x not in flags]
        )
        results["above"] = sat.solve(assumptions=[marker(42 + x) for x in range(7, 42)])
        return results


def records(source, v, traces):
    for item in source:
        flags = {
            i for i, x in enumerate(" ".join(item["grid"]).split()) if x.startswith("A")
        }
        rows = {
            row
            for p in item["positions"]
            for row in (
                traces[p] if p in traces else flip(traces[v.mirror_position(p)])
            )
        }
        yield flags, sorted(rows)


@lru_cache(maxsize=512)
def constraints(i, f, stars):
    rows = base[i][f]
    if not stars:
        return list(rules(rows))
    a, b = [], []
    for row in rows:
        (b if sum(x in stars for x in row) == 1 else a).append(row)
    return [
        *rules(a),
        *([v + STRIDE if v > 0 else v - STRIDE for v in c] for c in rules(b)),
    ]


def template(palette):
    sat = prepare(set(), [])
    if isinstance(palette, str):
        borrowing(sat, palette)
        return sat
    for x in range(42):
        mark = 2 * STRIDE + x + 1
        restrict(sat, x, palette[0], -mark)
        restrict(sat, x, palette[1], mark)
    return sat


def init(table, palettes, budget):
    global base, solvers, limit
    base = table
    solvers = {name: template(p) for name, p in palettes.items()}
    limit = budget


def test(hit):
    i, j, f, x, y = hit
    flags = frozenset(x or y)
    clauses = constraints(i, 0, frozenset(x)), constraints(j, f, frozenset(y))
    assumptions = [(2 * STRIDE + 1 + c) * (1 if c in flags else -1) for c in range(42)]
    result = []
    for name, sat in solvers.items():
        gate = sat.nof_vars() + 1
        for side in clauses:
            sat.append_formula([[-gate, *c] for c in side])
        sat.conf_budget(limit)
        if sat.solve_limited(assumptions=[gate, *assumptions]):
            result.append(name)
        sat.add_clause([-gate])
    return result


def init_long(bundles):
    init(bundles, {"long15": dict(patterns())["long15"]}, -1)
    sat = solvers["long15"]
    for k, (a, b) in enumerate(LONG):
        for x in range(42):
            sat.add_clause([-marker(42 + k), *exclude(x, a, 0), *exclude(x, b, STRIDE)])


def long_options(hit):
    """Find the inclusion-minimal sets of long symbols permitting a merge."""
    i, j, f, x, y = hit
    sat = solvers["long15"]
    flags = frozenset(x or y)
    assumptions = [marker(c) if c in flags else -marker(c) for c in range(42)]
    gate = sat.nof_vars() + 1
    for side in (constraints(i, 0, frozenset(x)), constraints(j, f, frozenset(y))):
        sat.append_formula([[-gate, *c] for c in side])
    feasible = []
    for mask in range(16):
        if any(mask & old == old for old in feasible):
            continue
        forbidden = [marker(42 + k) for k in range(4) if not mask >> k & 1]
        if sat.solve(assumptions=[gate, *assumptions, *forbidden]):
            feasible.append(mask)
    sat.add_clause([-gate])
    return feasible


def ablate(args, r, groups, bundles, count):
    """Rescan merges found with the full mod-4 rule but missing under ±4."""
    from switch_cover import cover

    short = json.loads((r / "expanded-signed4.json").read_text())
    full = json.loads((r / "expanded-mod4-implicit-middle.json").read_text())
    known = {str(h) for h in short}
    pending = [h for h in full if str(h) not in known]
    with mp.get_context("fork").Pool(
        args.jobs, initializer=init_long, initargs=(bundles,)
    ) as pool:
        results = pool.map(long_options, pending, chunksize=16)
    write_json(r / "long-options.json", list(zip(pending, results)))
    for mask in range(16):
        data = short + [
            h
            for h, opts in zip(pending, results)
            if any(mask & need == need for need in opts)
        ]
        write_json(r / f"expanded-long{mask}.json", data)
        n = len(cover(groups, data, count, 42))
        print(mask, n, n * log2(22 + mask.bit_count()), flush=True)


def draw_arrows(sat, kind, marks):
    borrowing(sat, kind)
    for x in range(42):
        sat.add_clause([marker(x) if x in marks else -marker(x)])
    if not sat.solve():
        raise ValueError("Lost a feasible borrowing diagram")
    if kind == "arrow":
        gate = sat.nof_vars() + 1
        sat.add_clause([gate])
        model = minimize(sat, gate)
    else:
        model = sat.get_model()
    digits = [
        sum(model[threshold(x, n) - 1] > 0 for n in range(1, 10)) for x in range(42)
    ]
    out = []
    for x, a in enumerate(digits):
        b = sum(model[STRIDE + threshold(x, n) - 1] > 0 for n in range(1, 10))
        symbol = "A" if x in marks else ""
        if kind == "arrow" and a != b:
            assert not symbol and x >= 7 and b == digits[x - 7]
            symbol = "^"
        out.append(symbol + str(a))
    return [" ".join(out[i : i + 7]) for i in range(0, 42, 7)]


def resolve(kind, record):
    """Expand a stored sheet to the single-star reader, never following a chain."""
    cells = [s for row in record["grid"] for s in row.split()]
    out = []
    for x, s in enumerate(cells):
        if s[:-1] not in ("", "A", "^") or s[-1] not in "0123456789":
            raise ValueError(f"Bad cell: {s}")
        if s.startswith("^") and (x < 7 or kind != "arrow"):
            raise ValueError(f"Bad arrow: {s} at {x}")
        marked = s.startswith("A")
        up = x >= 7 and (
            kind == "above"
            or (kind == "above-fixed" and not marked)
            or s.startswith("^")
        )
        a = s[-1]
        b = cells[x - 7][-1] if up else a
        out.append(("A" if marked else "") + a + (b if b != a else ""))
    return {
        "positions": record["positions"],
        "grid": [" ".join(out[i : i + 7]) for i in range(0, 42, 7)],
    }


def signed_symbols(key):
    """Translate compact printed annotations into the single-star reader."""
    if key == "mod4-implicit-middle":
        key = "long15"  # All four double steps.
    if not key.startswith(("signed", "long")):
        return None
    step = 4 if key.startswith("long") else int(key.removeprefix("signed"))
    symbols = {}
    for d in range(10):
        symbols[str(d)] = ("A" if d in TRIGGERS else "") + str(d)
        for suffix, alt in (("+", d + step), ("-", d - step)):
            if 0 <= alt < 10:
                symbols[f"{d}{suffix}"] = f"{d}{alt}"
    if key.startswith("long"):
        mask = int(key.removeprefix("long"))
        for i, (d, alt) in enumerate(LONG):
            if mask >> i & 1:
                symbols[str(d) + ("++" if d < alt else "--")] = f"{d}{alt}"
    return symbols


def translate(record, symbols):
    return {
        "positions": record["positions"],
        "grid": [" ".join(symbols[x] for x in row.split()) for row in record["grid"]],
    }


def verify(args, key, records):
    from switch_cover import check

    if key in BORROW:
        decoded = [resolve(key, entry) for entry in records]
    elif symbols := signed_symbols(key):
        decoded = [translate(rec, symbols) for rec in records]
    else:
        normal, stars = dict(patterns())[key]
        for rec in records:
            for row in rec["grid"]:
                for token in row.split():
                    ds = token.removeprefix("A")
                    if len(ds) not in (1, 2) or (int(ds[0]), int(ds[-1])) not in (
                        stars if token.startswith("A") else normal
                    ):
                        raise ValueError(f"Invalid {key} mark: {token}")
        decoded = records
    symbols = {x for entry in records for row in entry["grid"] for x in row.split()}
    print(key, len(symbols), "symbols used", len(records), "sheets", flush=True)
    if key not in BORROW:
        size = sum(map(len, dict(patterns())[key]))
        print(f"Alphabet {size}; score {len(records) * log2(size):.2f}", flush=True)
    check(args.solution, decoded, args.jobs)


def redraw(task):
    name, marks, rows = task
    with prepare(marks, rows) as sat:
        if name in BORROW:
            return draw_arrows(sat, name, marks)
        grid = solve(sat, marks, dict(patterns())[name], -1, compact=True)
        if not grid:
            raise ValueError(f"Lost a feasible merge: {name}")
        return grid


def save(args, r, t, b, d, v, table, packing, key):
    from optimize import orient

    source = list(t)
    symmetric = {
        i for i, p in enumerate(t) if v.board_key(p) == v.mirror_key(v.board_key(p))
    }
    normal = (
        dict(patterns())[key][0] if key not in BORROW else {(x, x) for x in range(10)}
    )
    records = []
    tasks = []
    for raw, flags in packing:
        group = orient(raw, symmetric)
        marks = set(flags) if group == raw else {mirror(x) for x in flags}
        items = [v.mirror_position(source[i]) if f else source[i] for i, f in group]
        rows = sorted({row for i, f in group for row in table[i][f]})
        if flags:
            tasks.append((key, marks, rows))
            records.append({"positions": items, "grid": None})
        else:
            i, f = group[0]
            grid = d[b[source[i]]]
            if f:
                grid = v.mirror_diagram(grid)
            grid = [
                " ".join(x if (int(x), int(x)) in normal else "A" + x for x in row)
                for row in grid
            ]
            records.append({"positions": items, "grid": grid})
    with mp.get_context("fork").Pool(args.jobs) as pool:
        grids = iter(pool.map(redraw, tasks, chunksize=1))
    for rec in records:
        if rec["grid"] is None:
            rec["grid"] = next(grids)
    if pairs := signed_symbols(key):
        notation = {value: symbol for symbol, value in pairs.items()}
        records = [translate(rec, notation) for rec in records]
    verify(args, key, records)
    write_json(r / f"palette-{key}-{len(records)}.json", records)


def expanded(groups, table, symmetric, count, path):
    """Also allow the other source sheets to split or receive an entry."""
    from switch_cover import bundles, jobs

    known = {tuple(g) for g in groups}
    for g in groups[:count]:
        if 1 < len(g) <= 6:
            groups.extend([[a] for a in g if (a,) not in known])
    if path.exists():
        return json.loads(path.read_text())
    data = bundles(groups, table)
    hits = []
    for i, j, f in jobs(groups, symmetric, data):
        if i < count or j >= count or len(groups[i]) > 1 or groups[i][0] in groups[j]:
            continue
        t, u = data[i][0], data[j][f]
        x, a = t.isolate(u)
        y, b = u.isolate(t)
        if x and a.bit_count() <= 50:
            hits.append((i, j, f, x, []))
        if y and b.bit_count() <= 50:
            hits.append((i, j, f, [], y))
    write_json(path, hits)
    return hits


def search(args, r, t, b, d, v):
    from switch_cover import cover, matching, split

    groups = [[] for _ in d]
    for i, p in enumerate(t):
        groups[b[p]].append((i, 0))
    table = [(rows, flip(rows)) for rows in t.values()]
    name = "matched"
    if args.split:
        groups, _ = split(
            groups,
            json.loads((r / "private.json").read_text()),
            table,
            {
                i
                for i, p in enumerate(t)
                if v.board_key(p) == v.mirror_key(v.board_key(p))
            },
            args.jobs,
            r,
        )
        name = "split"
    if args.expand:
        symmetric = {
            i for i, p in enumerate(t) if v.board_key(p) == v.mirror_key(v.board_key(p))
        }
        extra = expanded(
            groups, table, symmetric, len(d), r / "expanded-candidates.json"
        )
        name = "expanded"
    if args.export:
        key = args.export
        data = json.loads((r / f"{name}-{key}.json").read_text())
        packing = (
            cover(groups, data, len(d), 42)
            if args.split
            else matching(groups, data, 42)
        )
        return save(args, r, t, b, d, v, table, packing, key)
    hits = extra if args.expand else json.loads((r / f"{name}-single.json").read_text())
    bundles = [
        tuple([row for i, z in g for row in table[i][z ^ f]] for f in (0, 1))
        for g in groups
    ]
    if args.ablate:
        return ablate(args, r, groups, bundles, len(d))
    palettes = {
        key: key if key in BORROW else dict(patterns())[key] for key in args.scan
    }
    wins = {
        key: json.loads((r / f"split-{key}.json").read_text())
        if args.expand and not args.full
        else []
        for key in palettes
    }
    if args.expand:
        done = {
            (i, j, f, tuple(x), tuple(y))
            for i, j, f, x, y in json.loads((r / "split-single.json").read_text())
        }
        hits = [
            hit
            for hit in hits
            if (hit[0], hit[1], hit[2], tuple(hit[3]), tuple(hit[4])) not in done
        ]
        print(len(hits), "additional candidates", flush=True)
        if args.full:
            hits = json.loads((r / "split-single.json").read_text()) + hits
    with mp.get_context("fork").Pool(
        args.jobs, initializer=init, initargs=(bundles, palettes, args.budget)
    ) as pool:
        for i, (hit, success) in enumerate(
            zip(hits, pool.imap(test, hits, chunksize=36))
        ):
            for key in success:
                wins[key].append(hit)
            if i % 4000 == 3999:
                print(i + 1, {key: len(data) for key, data in wins.items()}, flush=True)
    for key, data in wins.items():
        write_json(r / f"{name}-{key}.json", data)
        result = (
            cover(groups, data, len(d), 42)
            if args.split
            else matching(groups, data, 42)
        )
        print(key, len(data), "merges", len(result), "sheets", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=16)
    command = parser.add_mutually_exclusive_group()
    names = [*dict(patterns()), *BORROW]
    command.add_argument(
        "--scan", nargs="+", choices=names, help="test cached single-star merges"
    )
    command.add_argument(
        "--export", choices=names, help="redraw and replay a completed search"
    )
    command.add_argument("--check", nargs=2, metavar=("RULE", "FILE"))
    command.add_argument(
        "--ablate", action="store_true", help="compare subsets of the four long jumps"
    )
    parser.add_argument("--split", action="store_true")
    parser.add_argument("--expand", action="store_true")
    parser.add_argument(
        "--full", action="store_true", help="test both candidate sets in one run"
    )
    parser.add_argument("--budget", type=int, default=1000)
    args = parser.parse_args()
    if args.full or args.ablate:
        args.expand = True
    if args.jobs < 1 or args.budget < 1:
        parser.error("positive jobs and budget required")
    if args.check:
        key, path = args.check
        return verify(args, key, json.loads(Path(path).read_text()))
    if args.expand:
        args.split = True
    key, b, d = load(args.solution)
    r = HERE / "runs" / key
    r.mkdir(parents=True, exist_ok=True)
    t = cached_traces(args.solution, r, b, d, args.jobs)
    v = validator(args.solution)
    if args.scan or args.export or args.ablate:
        return search(args, r, t, b, d, v)
    source = json.loads((HERE / "switch-107.json").read_text())
    with mp.Pool(args.jobs) as pool:
        results = pool.map(work, records(source, v, t), chunksize=1)
    for name in BORROW:
        print(name, sum(row[name] for row in results), "fits")
    for name, palette in patterns():
        used = {
            b[p if p in b else v.mirror_position(p)]
            for item, out in zip(source, results)
            if not out[name]
            for p in item["positions"]
        }
        n = sum(bool(out[name]) for out in results)
        print(
            name,
            sum(map(len, palette)),
            n,
            "fits",
            sum(out[name] is None for out in results),
            "timeouts",
            n + len(used),
            "with fallback",
        )
    write_json(r / "palettes.json", results)


if __name__ == "__main__":
    main()
