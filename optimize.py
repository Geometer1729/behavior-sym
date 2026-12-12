"""Find the smallest behavior-preserving cover of a WeakC4 solution."""

import argparse
import json
import multiprocessing as mp
import os
import subprocess
import sys
from pathlib import Path

from behavior import cached_traces, collect, flip, load, trace, validator
from search import partition
from synthesis import synthesize

HERE = Path(__file__).resolve().parent


def merge(solution, branches, diagrams, positions):
    """Try one group without computing the complete compatibility graph."""
    v = validator(solution)
    rows = []
    sources = []
    for p in positions:
        key = v.board_key(p)
        for old, i in branches.items():
            if not isinstance(i, int):
                continue
            if v.board_key(old) == key:
                d = diagrams[i]
            elif v.mirror_key(v.board_key(old)) == key:
                d = v.mirror_diagram(diagrams[i])
            else:
                continue
            break
        else:
            raise SystemExit(f"{p}: not a steady-state position")
        decisions = trace(v, p, d)
        print(f"{p}: diagram {i}, {len(decisions)} decisions")
        rows.extend(decisions)
        sources.append((p, d))
    try:
        result = synthesize(rows)
    except ValueError:
        raise SystemExit(
            "No single diagram preserves these decisions in these orientations."
        )
    for p, d in sources:
        trace(v, p, d, result)
    print(*result, sep="\n")


def orient(group, symmetric):
    # Fix a symmetric leaf's orientation first; otherwise minimize key changes.
    flips = {f for i, f in group if i in symmetric}
    if len(flips) > 1:
        raise ValueError("Conflicting orientations for symmetric boards")
    reverse = flips.pop() if flips else 2 * sum(f for _, f in group) > len(group)
    return [(i, f ^ reverse) for i, f in group]


def combine(traces, groups, jobs):
    rows = list(traces.values())
    tasks = (
        [decision for i, f in group for decision in (flip(rows[i]) if f else rows[i])]
        for group in groups
    )
    with mp.Pool(jobs) as pool:
        return list(pool.imap(synthesize, tasks))


def export(v, positions, branches, groups, diagrams):
    mapping = {}
    replacements = {}
    for index, group in enumerate(groups):
        for i, f in group:
            p = positions[i]
            mapping[p] = (v.mirror_position(p) if f else p, index)
            replacements[p] = (
                v.mirror_diagram(diagrams[index]) if f else diagrams[index]
            )
    if len(mapping) != len(positions) or sum(map(len, groups)) != len(positions):
        raise ValueError("Expected a partition of all leaves")
    updated = dict(mapping.get(p, (p, x)) for p, x in branches.items())
    if len(updated) != len(branches):
        raise ValueError("Duplicate output key")
    return updated, replacements


def write_json(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2) + "\n")
    temp.replace(path)


def validate(solution, output, jobs):
    # Use upstream's CLI, including its multiprocessing checks, on the candidate
    # files. The validator normally reads JSON relative to its own module.
    script = """
import sys
from pathlib import Path
import validate_solution as v
out = Path(sys.argv.pop(1))
v.BRANCHES = out / 'branches.json'
v.STEADY_STATES = out / 'steady_states.json'
v.main()
"""
    subprocess.run(
        [sys.executable, "-B", "-c", script, str(output), "--jobs", str(jobs)],
        cwd=solution,
        check=True,
    )


def optimize(solution, run, branches, diagrams, jobs):
    run.mkdir(parents=True, exist_ok=True)
    v = validator(solution)
    traces = cached_traces(solution, run, branches, diagrams, jobs)
    positions = list(traces)
    symmetric = {
        i
        for i, p in enumerate(positions)
        if v.board_key(p) == v.mirror_key(v.board_key(p))
    }
    print(
        f"{len(positions)} positions; {sum(map(len, traces.values())):,} decisions",
        flush=True,
    )
    cover = partition(traces, symmetric, run, len(diagrams), jobs)
    groups = [orient(group, symmetric) for group in cover["groups"]]
    groups.sort(key=lambda g: min(i for i, _ in g))
    result = combine(traces, groups, jobs)
    updated, replacements = export(v, positions, branches, groups, result)
    print(f"Replaying {len(diagrams)} → {len(result)} diagrams", flush=True)
    collect(solution, branches, diagrams, jobs, replacements)

    output = run / "solution"
    output.mkdir(exist_ok=True)
    write_json(output / "branches.json", updated)
    write_json(output / "steady_states.json", result)
    validate(solution, output, jobs)
    write_json(
        run / "report.json",
        {
            "input": run.name,
            "original": len(diagrams),
            "optimized": len(result),
            "positions": len(positions),
            "compatible_pairs": cover["pairs"],
            "independent": [positions[i] for i in cover["anchors"]],
            "groups": [
                {positions[i]: "mirror" if f else "same" for i, f in group}
                for group in groups
            ],
        },
    )
    print(f"Verified output: {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--solution",
        type=Path,
        default=HERE.parent / "solution",
        help="WeakC4 solution directory (default: ../solution)",
    )
    parser.add_argument(
        "--runs", type=Path, default=HERE / "runs", help="cache and results"
    )
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 1, 16))
    parser.add_argument(
        "positions", nargs="*", help="only try merging these positions as written"
    )
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    solution = args.solution.resolve()
    key, branches, diagrams = load(solution)
    if args.positions:
        merge(solution, branches, diagrams, args.positions)
    else:
        optimize(solution, args.runs.resolve() / key, branches, diagrams, args.jobs)


if __name__ == "__main__":
    main()
