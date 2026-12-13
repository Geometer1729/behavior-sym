"""SAT encoding for simultaneous, exact reproduction of Red's decisions."""

from collections import defaultdict
from itertools import combinations

from pysat.card import ITotalizer
from pysat.solvers import Solver


def threshold(x, d):
    """Variable: cell x has level >= d, for d = 1..9."""
    return 9 * x + d


def less(x, y):
    return 42 * 9 + 1 + 42 * x + y


def equal(x, y):
    return 42 * (9 + 42) + 1 + 42 * min(x, y) + max(x, y)


def comparisons(last=9, level=threshold):
    """One-way implications suffice: the trace uses only positive literals."""
    for x in range(42):
        for d in range(1, last):
            yield [-level(x, d + 1), level(x, d)]
    for a, b in combinations(range(42), 2):
        eq = equal(a, b)
        yield [-less(a, b), -less(b, a)]
        for x, y in [(a, b), (b, a)]:
            lt = less(x, y)
            yield [-lt, -eq]
            yield [-lt, level(y, 1)]
            yield [-lt, -level(x, last)]
            for d in range(1, last + 1):
                yield [-eq, -level(x, d), level(y, d)]
                if d < last:
                    yield [-lt, -level(x, d), level(y, d + 1)]


def rules(rows, fallback=None):
    """The winner is unique. Every other cell is weaker or has a tie.

    Cell pairs seen as winner/competitor anywhere in this trace can never
    tie. Remove them, then keep just the inclusion-minimal sets of possible
    ties per (winner, competitor). A smaller set implies every superset.
    An optional winner-specific fallback literal relaxes dominance only,
    never uniqueness. Its caller must check that fallback separately.
    """
    different = [1 << i for i in range(42)]
    for w, *others in rows:
        for x in others:
            different[w] |= 1 << x
            different[x] |= 1 << w
    ties = defaultdict(set)
    for w, *others in rows:
        mask = sum(1 << x for x in others)
        for x in others:
            ties[w, x].add(mask & ~different[x])

    for (w, x), choices in sorted(ties.items()):
        extra = [fallback[w]] if fallback and w in fallback else []
        if 0 in choices and not extra:
            yield [less(w, x)]
            continue
        # The tie witnesses were eliminated for pairs with unequal values;
        # explicitly require inequality even if every competitor cancels.
        yield [less(w, x), less(x, w)]
        minimal = []
        for mask in sorted(choices, key=lambda m: (m.bit_count(), m)):
            if all(prev & mask != prev for prev in minimal):
                minimal.append(mask)
                yield (
                    [less(w, x)]
                    + [equal(x, y) for y in range(42) if mask >> y & 1]
                    + extra
                )


def profile(rows, fallback=None):
    clauses = list(rules(rows, fallback))
    forward = reverse = 0
    for clause in clauses:
        if len(clause) == 1:
            x, y = divmod(clause[0] - less(0, 0), 42)
            forward |= 1 << (42 * x + y)
            reverse |= 1 << (42 * y + x)
    return forward, reverse, clauses


def solver():
    return Solver(name="cadical195", bootstrap_with=comparisons())


def decode(model):
    positive = {lit for lit in model if lit > 0}
    values = [sum(threshold(x, d) in positive for d in range(1, 10)) for x in range(42)]
    return ["".join(map(str, values[i : i + 7])) for i in range(0, 42, 7)]


def synthesize(rows):
    """Fewest distinct levels, then fewest marks other than 9."""
    with solver() as sat:
        sat.append_formula(list(rules(rows)))
        used = sorted({x for row in rows for x in row})
        # Gaps do not matter: levels 0..k-1 represent every k-level policy.
        for k in range(1, 11):
            bounds = [-threshold(x, k) for x in used] if k < 10 else []
            if sat.solve(assumptions=bounds):
                break
        else:
            raise ValueError("Incompatible decisions")
        if k == 1:
            return ["9999999"] * 6
        for lit in bounds:
            sat.add_clause([lit])
        marks = [-threshold(x, k - 1) for x in used]
        with ITotalizer(lits=marks, ubound=len(marks), top_id=sat.nof_vars()) as total:
            sat.append_formula(total.cnf.clauses)
            lo, hi = 0, len(marks)
            while lo < hi:
                mid = (lo + hi) // 2
                if sat.solve(assumptions=[-total.rhs[mid]]):
                    hi = mid
                else:
                    lo = mid + 1
            cap = [-total.rhs[lo]] if lo < len(marks) else []
            if not sat.solve(assumptions=cap):
                raise RuntimeError("Lost a feasible diagram during minimization")
            grid = decode(sat.get_model())
        return [
            "".join(
                c if i * 7 + j in used and int(c) < k - 1 else "9"
                for j, c in enumerate(row)
            )
            for i, row in enumerate(grid)
        ]
