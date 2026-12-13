"""Measure early strategies by moves and replies rather than diagram labels."""

import argparse
import json
import multiprocessing as mp
from collections import Counter
from pathlib import Path

from behavior import load, validator


def cancellations(grid, position, reflected, traces):
    """Which reachable silhouettes in this position use cycle cancellation?"""
    digits = "".join(line[::-1] if reflected else line for line in grid)
    for row in traces[position]:
        if digits[row[0]] == "Z":
            values = [digits[x] for x in row]
            if any(a != "Z" and values.count(a) == 1 for a in values):
                yield tuple(sorted(row))


def reply_kinds(heights, diagram, replies):
    """Yellow removes one visible label and exposes at most one new one."""
    before = [diagram[5 - y][x] if y < 6 else None for x, y in enumerate(heights)]
    singles = [a for a in before if a is not None and before.count(a) == 1]
    target = before.index(min(singles)) if singles else None
    for j, response in enumerate(replies):
        if not response.isdigit():
            continue
        x = int(response) - 1
        if x == j:
            yield "echo even" if heights[j] % 2 == 0 else "echo odd"
        elif x == target:
            yield "continue"
        elif before[x] == before[j] and before.count(before[x]) == 2:
            yield "unlock pair"
        elif j == target:
            yield "target occupied"
        elif (
            target is not None
            and heights[j] < 5
            and diagram[4 - heights[j]][j] == before[target]
        ):
            yield "remote cancellation"
        else:
            raise ValueError(f"Unexplained response: {before}, {replies}, {j + 1}")


def standing_target(replies):
    """Infer a target from behavior alone, without reading the labels.

    Two distinct off-column replies must point to it. On all other free
    replies either Yellow took the target or Red answered in Yellow's column.
    """
    cross = [
        (str(i), x) for i, x in enumerate(replies, 1) if x.isdigit() and str(i) != x
    ]
    for t, count in Counter(x for _, x in cross).items():
        if count >= 2 and all(j == t or x == t for j, x in cross):
            return t
    return None


def interruptions(v, path, diagram, replies, target):
    """Insert a same-column exchange before a move that led to the target."""
    for i, x in enumerate(replies, 1):
        if x != str(i) or x == target:
            continue
        for j, y in enumerate(replies, 1):
            if y != target or str(j) == target:
                continue
            board = v.board_from_position(path + x + x + str(j))
            if not v.query_steady_state(board, ["9999999"] * 6):
                yield str(v.query_steady_state(board, diagram)) == target


def inspect(job):
    solution, start, diagram, cycles, turns = job
    v = validator(solution)
    blank = ["9999999"] * 6
    seen = {}
    stats = Counter()
    examples = []

    def threats(board):
        return [
            str(x + 1)
            for x in range(7)
            if (y := v.col_height(board, x)) < 6 and v.makes_four(board, x, y, 1)
        ]

    def visit(p, turn):
        board = v.board_from_position(p)
        key = tuple(map(tuple, board))
        if key in seen:
            return seen[key]
        forced = v.query_steady_state(board, blank)
        move = forced or v.query_steady_state(board, diagram)
        x = move - 1
        h = v.col_height(board, x)
        board[h][x] = 1
        won = v.makes_four(board, x, h, 1)
        action = "W" if won else "B" if forced else str(move)
        seen[key] = action
        if won or turn > turns:
            return action
        replies = "".join(
            "-"
            if v.col_height(board, j) == 6
            else visit(p + str(move) + str(j + 1), turn + 1)
            for j in range(7)
        )
        if forced:
            stats[turn, "forced block"] += 1
            return action
        wins = threats(board)
        kind = (
            "quiet"
            if not wins
            else "fork"
            if len(wins) > 1
            else ("above" if action in wins else "elsewhere")
        )
        stats[turn, kind] += 1
        if kind == "quiet":
            heights = [v.col_height(board, j) for j in range(7)]
            kinds = list(reply_kinds(heights, diagram, replies))
            stats.update((turn, "replies", k) for k in kinds)
            stats.update((turn, "maps", k) for k in set(kinds))
            target = standing_target(replies)
            if target:
                stats[turn, "standing target"] += 1
                if turn == 1:
                    tests = list(interruptions(v, p + action, diagram, replies, target))
                    stats.update((turn, "resumed", ok) for ok in tests)
                    if tests:
                        stats[turn, "always resumed", all(tests)] += 1
        elif kind == "above" and replies[x].isdigit():
            stats[
                turn, "after above", "same" if replies[x] == action else "switch"
            ] += 1
        elif len(wins) == 2:
            left, right = [int(c) - 1 for c in wins]
            y = v.col_height(board, left)
            if (
                right - left == 4
                and v.col_height(board, right) == y
                and board[y][left + 1 : right] == [1, 1, 1]
            ):
                stats[turn, "open horizontal three"] += 1
        board[h][x] = 0
        row = tuple(
            sorted(
                (5 - y) * 7 + j for j in range(7) if (y := v.col_height(board, j)) < 6
            )
        )
        cycle = row in cycles
        if turn == 1 or cycle:
            examples.append((start, p, action, kind, "".join(wins), replies, cycle))
        return action

    visit(start, 1)
    return stats, examples


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solution", type=Path, default=here.parent / "solution")
    parser.add_argument("--jobs", type=int, default=12)
    parser.add_argument("--turns", type=int, default=3)
    args = parser.parse_args()
    if args.jobs < 1 or args.turns < 1:
        parser.error("--jobs and --turns must be positive")
    key, branches, diagrams = load(args.solution)
    run = here / "runs" / key
    traces = json.loads((run / "traces.json").read_text())
    cover = json.loads((run / "ring26/diagrams.json").read_text())
    jobs = [
        (
            args.solution,
            p,
            diagrams[branches[p]],
            set(cancellations(group["grid"], p, f, traces)),
            args.turns,
        )
        for group in cover
        for p, f in group["positions"].items()
    ]
    total = Counter()
    entries = []
    with mp.Pool(args.jobs) as pool:
        for stats, examples in pool.imap_unordered(inspect, jobs):
            total.update(stats)
            entries.extend(examples)
    for key, count in sorted(total.items()):
        print(key, count)
    print("Cycle cancellations:", Counter(row[3] for row in entries if row[-1]))
    (run / "openings.json").write_text(json.dumps(sorted(entries), indent=2) + "\n")


if __name__ == "__main__":
    main()
