"""Collect and replay the decisions of WeakC4's own exhaustive verifier."""

import hashlib
import importlib.util
import json
import multiprocessing as mp


def validator(solution):
    spec = importlib.util.spec_from_file_location(
        "validate_solution", solution / "validate_solution.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load(solution):
    files = ["branches.json", "steady_states.json", "validate_solution.py"]
    contents = [(solution / name).read_bytes() for name in files]
    key = hashlib.sha256(b"behavior-v1\0" + b"\0".join(contents)).hexdigest()
    return key, json.loads(contents[0]), json.loads(contents[1])


def trace(v, position, diagram, replacement=None):
    """A decision is (chosen cell, other playable cells...), numbered in JSON order.

    Observe every Red turn *before* the verifier makes its move. When replaying
    a replacement, comparing on that same tree is sufficient by induction.
    """
    original = v.query_steady_state
    decisions = set()

    def observe(board, policy):
        move = original(board, policy)
        if replacement is not None:
            if original(board, replacement) != move:
                raise ValueError(f"Changed move below {position} on {board}")
        elif move is not None and original(board, blank) is None:
            # The all-equal diagram can only act on wins, blocks and single
            # legal moves. All three are independent of the assigned levels.
            tops = [(5 - v.col_height(board, x)) * 7 + x for x in range(7)]
            winner = tops.pop(move - 1)
            decisions.add((winner, *sorted(t for t in tops if t >= 0)))
        return move

    blank = ["9999999"] * 6
    v.query_steady_state = observe
    try:
        if not v.verify_leaf(diagram, v.board_from_position(position)):
            raise ValueError(f"Invalid source diagram at {position}")
    finally:
        v.query_steady_state = original
    return sorted(decisions)


def _work(job):
    solution, p, d, replacement = job
    v = validator(solution)
    rows = trace(v, p, d, replacement)
    if replacement is not None and v.board_key(p) != v.mirror_key(v.board_key(p)):
        trace(
            v, v.mirror_position(p), v.mirror_diagram(d), v.mirror_diagram(replacement)
        )
    return p, rows


def collect(solution, branches, diagrams, jobs, replacements=None):
    tasks = [
        (
            solution,
            p,
            diagrams[i],
            replacements[p] if replacements is not None else None,
        )
        for p, i in branches.items()
        if isinstance(i, int)
    ]
    with mp.Pool(jobs) as pool:
        return dict(pool.imap(_work, tasks))


def cached_traces(solution, run, branches, diagrams, jobs):
    path = run / "traces.json"
    if not path.exists():
        data = collect(solution, branches, diagrams, jobs)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, separators=(",", ":")))
        temp.replace(path)
        return data
    return {
        p: list(map(tuple, rows)) for p, rows in json.loads(path.read_bytes()).items()
    }


def mirror(i):
    return i // 7 * 7 + 6 - i % 7


def flip(rows):
    return [(mirror(w), *sorted(map(mirror, others))) for w, *others in rows]
