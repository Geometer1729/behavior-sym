"""Can a visible miai pair select which cells cancel each other?"""

import argparse
import json
from pathlib import Path

from pysat.card import ITotalizer
from pysat.solvers import Solver

from behavior import load, validator
from optimize import write_json
from parents import entry
from siblings import siblings
from synthesis import comparisons, equal, profile, threshold

# A square can carry either or both flags. Cell numbers count from top left.
FLAGS = {
    "43656644": {30: "A", 32: "B"},
    "426366": {39: "A", 41: "B"},
    "42656144": {32: "A", 25: "B", 26: "AB"},
}


def mode(flags, cells):
    visible = "".join(flags.get(x, "") for x in cells)
    a, b = (visible.count(flag) == 1 for flag in "AB")
    if a == b:
        return 0
    return 1 if a else 2


def fit(flags, rows):
    """Minimize the number of cells needing more than one digit."""
    stride = equal(41, 41)
    changes = [3 * stride + 1 + x for x in range(42)]
    with Solver(name="cadical195") as sat:
        for j in range(3):
            selected = [r for r in rows if mode(flags, r) == j]
            offset = stride * j
            for clause in [*comparisons(), *profile(selected)[2]]:
                sat.add_clause(
                    [lit + offset if lit > 0 else lit - offset for lit in clause]
                )
            if j:
                for x in range(42):
                    for n in range(1, 10):
                        a = threshold(x, n)
                        sat.add_clause([changes[x], -a, a + offset])
                        sat.add_clause([changes[x], a, -a - offset])
        with ITotalizer(lits=changes, ubound=42, top_id=sat.nof_vars()) as count:
            sat.append_formula(count.cnf.clauses)
            for limit, gate in enumerate(count.rhs):
                if sat.solve(assumptions=[-gate]):
                    model = sat.get_model()
                    digits = [
                        [
                            sum(
                                model[j * stride + threshold(x, n) - 1] > 0
                                for n in range(1, 10)
                            )
                            for x in range(42)
                        ]
                        for j in range(3)
                    ]
                    assert sum(len(set(triple)) > 1 for triple in zip(*digits)) == limit
                    return digits, limit
    raise ValueError("Cannot fit these flag locations")


def verify(v, p, rows, flags, digits):
    """Replay from the parent, including all Yellow continuations."""
    table = {tuple(sorted(row)): row[0] for row in rows}
    if any(table[tuple(sorted(row))] != row[0] for row in rows):
        raise ValueError(f"Conflicting silhouettes at {p}")
    seen = set()
    original = v.query_steady_state
    blank = ["9999999"] * 6

    def query(board, _):
        forced = original(board, blank)
        if forced:
            return forced
        cells = tuple(
            sorted(
                (5 - h) * 7 + x for x in range(7) if (h := v.col_height(board, x)) < 6
            )
        )
        seen.add(cells)
        active = digits[mode(flags, cells)]
        values = [active[x] for x in cells]
        winning = min(a for a in values if values.count(a) == 1)
        x = cells[values.index(winning)]
        assert x == table[cells]
        return x % 7 + 1

    v.query_steady_state = query
    try:
        if not v.verify_leaf(blank, v.board_from_position(p)) or seen != table.keys():
            raise ValueError(f"Replay failed: {p}")
    finally:
        v.query_steady_state = original


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    here = Path(__file__).resolve().parent
    parser.add_argument("--solution", type=Path, default=here.parent / "solution")
    args = parser.parse_args()
    key, b, _ = load(args.solution)
    run = here / "runs" / key
    traces = json.loads((run / "traces.json").read_text())
    v = validator(args.solution)
    tabs = dict(siblings(v, b, traces))
    output = {}
    for p, flags in FLAGS.items():
        rows = entry(v, p, b[p]) + [row for group in tabs[p].values() for row in group]
        digits, changes = fit(flags, rows)
        verify(v, p, rows, flags, digits)
        grid = []
        for x, triple in enumerate(zip(*digits)):
            value = (
                str(triple[0]) if len(set(triple)) == 1 else "".join(map(str, triple))
            )
            grid.append(flags.get(x, "") + value)
        output[p] = [grid[i : i + 7] for i in range(0, 42, 7)]
        print(p, len(rows), "decisions;", changes, "conditional cells")
    write_json(run / "switch.json", output)


if __name__ == "__main__":
    main()
