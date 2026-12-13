"""Explore compatible positions in both orientations."""

import json
import multiprocessing as mp
from itertools import combinations

from pysat.card import CardEnc
from pysat.examples.rc2 import RC2
from pysat.formula import WCNF
from pysat.solvers import Solver

from behavior import flip
from synthesis import profile, solver


def _init(profiles, factory):
    global profiles_by_orientation, make_solver
    profiles_by_orientation = profiles
    make_solver = factory


def _pool(profiles, jobs, factory=solver):
    # Share the read-only clause lists where fork is available.
    ctx = mp.get_context("fork" if "fork" in mp.get_all_start_methods() else None)
    return ctx.Pool(jobs, initializer=_init, initargs=(profiles, factory))


def feasible(sat, active):
    """Solve for the active profiles, refining lazy constraints when supplied."""
    gates = [gate for gate, _ in active if gate]
    refiners = [(gate, p[3]) for gate, p in active if len(p) > 3]
    while sat.solve(assumptions=gates):
        if not refiners:
            return True
        model = sat.get_model()
        if not any(refine(sat, model, gate) for gate, refine in refiners):
            return True
    return False


def _scan(i):
    # Fix the first position in the original orientation. Each bit of a
    # neighbor mask permits a relative orientation (1=same, 2=reflected).
    profiles = profiles_by_orientation
    forward, _, clauses = profiles[i][0][:3]
    matches = []
    with make_solver() as sat:
        sat.append_formula(clauses)
        base = (None, profiles[i][0])
        if not feasible(sat, [base]):
            raise ValueError(f"Cannot reproduce trace {i}")
        for j in range(i + 1, len(profiles)):
            mask = 0
            for orientation, candidate in enumerate(profiles[j]):
                _, reverse, other = candidate[:3]
                if forward & reverse:
                    continue
                gate = sat.nof_vars() + 1
                sat.append_formula([[-gate, *c] for c in other])
                if feasible(sat, [base, (gate, candidate)]):
                    mask |= 1 << orientation
                sat.add_clause([-gate])
            if mask:
                matches.append((j, mask))
    return i, matches


def pairs(profiles, run, jobs, factory=solver):
    path = run / "pairs.jsonl"
    size = len(profiles)
    graph = [{} for _ in profiles]
    done = set()

    def add(i, matches):
        for j, mask in matches:
            graph[i][j] = graph[j][i] = mask
        done.add(i)

    if path.exists():
        with path.open("rb+") as stream:
            while line := stream.readline():
                if not line.endswith(b"\n"):
                    stream.truncate(stream.tell() - len(line))
                    break
                add(*json.loads(line))
    if len(done) < size:
        with _pool(profiles, jobs, factory) as pool, path.open("a") as out:
            pending = (i for i in range(size) if i not in done)
            for row in pool.imap_unordered(_scan, pending):
                add(*row)
                print(json.dumps(row), file=out, flush=True)
                if len(done) % 100 == 0:
                    print(f"Checked {len(done)}/{size} rows", flush=True)
    return graph


def independent(graph):
    """A maximum set of mutually incompatible leaves, via unit-weight MaxSAT."""
    formula = WCNF()
    for i, neighbors in enumerate(graph):
        formula.append([i + 1], weight=1)
        for j in sorted(neighbors):
            if j > i:
                formula.append([-i - 1, -j - 1])
    with RC2(formula, solver="cadical195", adapt=True) as rc:
        return [x - 1 for x in rc.compute() if x > 0]


def assignments(sat, graph, anchors, limit):
    """Place each leaf once, with a choice of orientation and diagram slot."""
    slots = [{} for _ in range(limit)]
    options = [[] for _ in graph]
    fixed = set(anchors)
    n = 0
    for slot, choices in enumerate(slots):
        anchor = anchors[slot] if slot < len(anchors) else None
        for i in range(len(graph)):
            if i in fixed:
                mask = int(i == anchor)
            else:
                mask = 3 if anchor is None else graph[anchor].get(i, 0)
            for orientation in range(2):
                if mask & (1 << orientation):
                    n += 1
                    choices[i, orientation] = n
                    options[i].append(n)
        for (i, a), (j, b) in combinations(choices, 2):
            if i != j and not graph[i].get(j, 0) & (1 << (a ^ b)):
                sat.add_clause([-choices[i, a], -choices[j, b]])
    for lits in options:
        sat.add_clause(lits)
        if len(lits) > 1:
            atmost = CardEnc.atmost(lits, bound=1, top_id=n)
            n = max(n, atmost.nv)
            sat.append_formula(atmost.clauses)
    return slots


def _check(group):
    """Return an incompatible subset, or an empty tuple for a valid group."""
    with make_solver() as sat:
        first = sat.nof_vars() + 1
        active = []
        for gate, (i, orientation) in enumerate(group, first):
            candidate = profiles_by_orientation[i][orientation]
            active.append((gate, candidate))
            sat.append_formula([[-gate, *c] for c in candidate[2]])
        if feasible(sat, active):
            return ()
        return tuple(sorted(group[v - first] for v in sat.get_core()))


def exclude(sat, slots, core):
    # A conflict holds in any slot, in either orientation.
    for choices in slots:
        for flip_all in (0, 1):
            lits = [choices.get((i, f ^ flip_all)) for i, f in core]
            if all(lits):
                sat.add_clause([-v for v in lits])


def cover(graph, profiles, anchors, upper, jobs, factory=solver):
    """Minimize slots. Add missing higher-order conflicts as they arise."""
    known = set()
    conflicts = set()
    with _pool(profiles, jobs, factory) as pool:
        for limit in range(len(anchors), upper + 1):
            with Solver(name="cadical195") as sat:
                slots = assignments(sat, graph, anchors, limit)
                for core in sorted(conflicts):
                    exclude(sat, slots, core)
                while sat.solve():
                    model = sat.get_model()
                    groups = [
                        tuple(k for k, v in choices.items() if model[v - 1] > 0)
                        for choices in slots
                    ]
                    pending = [g for g in groups if len(g) > 2 and g not in known]
                    results = pool.map(_check, pending)
                    if not any(results):
                        return [g for g in groups if g]
                    before = len(conflicts)
                    for group, core in zip(pending, results):
                        if core:
                            conflicts.add(core)
                            exclude(sat, slots, core)
                        else:
                            known.add(group)
                    if len(conflicts) // 100 != before // 100:
                        print(
                            f"{limit} slots: {len(conflicts)} group conflicts",
                            flush=True,
                        )
                print(f"Ruled out {limit} slots", flush=True)
    raise ValueError("Even the original number of diagrams was infeasible")


def partition(
    traces, symmetric, run, upper, jobs, factory=solver, make_profile=profile
):
    path = run / "cover.json"
    if path.exists():
        return json.loads(path.read_text())
    profiles = [
        (make_profile(rows), make_profile(flip(rows))) for rows in traces.values()
    ]
    graph = pairs(profiles, run, jobs, factory)
    # A symmetric starting board has no separate reflected lookup. Two such
    # leaves in one group must agree on the absolute orientation.
    for i, j in combinations(sorted(symmetric), 2):
        if graph[i].get(j, 0) & 1:
            graph[i][j] = graph[j][i] = 1
        else:
            graph[i].pop(j, None)
            graph[j].pop(i, None)
    anchors = independent(graph)
    count = sum(map(len, graph)) // 2
    print(
        f"{count} compatible pairs; {len(anchors)} mutually incompatible leaves",
        flush=True,
    )
    groups = cover(graph, profiles, anchors, upper, jobs, factory)
    result = {"anchors": anchors, "pairs": count, "groups": groups}
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(result))
    temp.replace(path)
    return result
