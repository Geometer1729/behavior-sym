"""Reproduce the four winning-line merges from WeakC4 d2c133a."""

import argparse
from pathlib import Path

from behavior import load, validator
from optimize import validate, write_json


def reuse(v, branches, diagrams):
    if len(diagrams) != 181 or diagrams[108][4] != "4999501":
        raise ValueError("Expected the 181 diagrams from d2c133a")
    # Split one occurrence of 1 into its own level, immediately after 1.
    grids = diagrams.copy()
    grids[108] = [row.translate(str.maketrans("2345", "3456")) for row in grids[108]]
    grids[108][4] = grids[108][4][:6] + "2"
    # Reuse old indices so only the last four diagrams need renumbering.
    targets = {106: 65, 107: 22, 111: 108, 122: 16}
    for i in list(targets):
        targets[len(grids) - 1] = i
        grids[i] = grids.pop()
    updated = {
        (v.mirror_position(p) if m in (107, 122) else p): targets.get(m, m)
        for p, m in branches.items()
    }
    return updated, grids


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    here = Path(__file__).resolve().parent
    parser.add_argument("--solution", type=Path, default=here.parent / "solution")
    parser.add_argument("--jobs", type=int, default=12)
    args = parser.parse_args()
    solution = args.solution.resolve()
    key, branches, diagrams = load(solution)
    updated, grids = reuse(validator(solution), branches, diagrams)
    output = here / "runs" / key / "reuse177"
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "branches.json", updated)
    write_json(output / "steady_states.json", grids)
    validate(solution, output, args.jobs)
    print(output)


if __name__ == "__main__":
    main()
