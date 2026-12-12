# behavior-sym

Find the fewest steady-state diagrams that reproduce a [WeakC4](https://github.com/2swap/WeakC4)
solution move for move. A diagram can serve several positions, possibly flipped.
The unit of the search is a starting position, so positions that used to share
a diagram can go into different groups.

On [WeakC4 `b26e0ac`](https://github.com/2swap/WeakC4/tree/b26e0ac), the search
reduces **229 diagrams to 181** for the same 522 starting positions. The
rendered graph has the same 1,480 nodes and 1,592 edges. This minimum applies
to the fixed decisions and the existing ten-level language. Allowing Red to
choose other winning moves is a different problem.

## Run

Use Python 3.11+ with `python -m pip install -r requirements.txt` in a virtual
environment. The only dependency is Python-SAT with CaDiCaL. From this directory:

```sh
# Try a single merge, in the orientations given.
python optimize.py 43667555355712 444441566666233324

# Search the whole solution, including both orientations.
python optimize.py --jobs 8

python -m unittest -v
```

Or with Nix:

```sh
nix shell --impure --expr 'with import <nixpkgs> {}; python3.withPackages (p: [p.python-sat])' -c python3 optimize.py
```

The source defaults to `../solution`. Pass `--solution /path/to/WeakC4/solution`
for a separate checkout. The tool imports that directory's `validate_solution.py`
and reads its `branches.json` and `steady_states.json`.

The full run prints its output path under `runs/<input hash>/`. The hash
includes both input files and the validator. Rerunning resumes completed
traces, pair-scan rows and the completed partition. Use `--runs <fresh-dir>`
for an independent run. The tool replays and validates on every run.

- `solution/branches.json` and `solution/steady_states.json` are the two
  candidate files for upstream. The source checkout is left alone.
- `report.json` lists the original positions grouped by new diagram index,
  including which keys were mirrored, and the mutually incompatible positions.
- `traces.json` holds the decision constraints; `pairs.jsonl` and `cover.json`
  are intermediate search results. Indices refer to positions in trace order.

## How it works

**Record behavior.** During exhaustive play, record the landing squares and
the selected square at every Red decision. Wins, blocks and single legal
moves are independent of the diagram. A trace row `[w, a, b, ...]` says to
choose `w` when those cells are playable. Cells are numbered 0–41 in row-major
order from the top left. The example above combines 58 and 5 such constraints.

**Solve for labels.** Each cell gets a priority from 0 to 9. For every
competitor `x` in a row:

1. Its priority must differ from `w`'s.
2. Either `w` has a lower number than `x`, or some other competitor has the
   same number as `x` and they cancel.

These conditions are necessary and sufficient for `w` to be the lowest
unique priority. Combining traces is conjunction. Cells that are never
consulted impose no constraints. A failure to merge says only that these
particular decisions cannot coexist.

**Minimize globally.** Check every pair in both relative orientations. MaxSAT
finds a largest set of mutually incompatible positions. Each needs its own
diagram, so use them as anchors. Starting at that lower bound, SAT assigns
every position to a slot and orientation. Pair compatibility alone is
insufficient: `a < b`, `b < c` and `c < a` work in pairs but not together.
Check each proposed group and use an unsatisfiable subset to exclude that
combination in every slot and its reflection. Increase the slot count only
after exhausting the current bound. For `b26e0ac` the lower bound was 180;
the group checks ruled out 180, and 181 worked.

**Render and check.** For each chosen group, minimize the number of priority
levels, then minimize the number of cells other than `9`. The weakest level
is displayed as `9` and remains active. Replay the original game trees in
both orientations, checking each replacement move against the original.
Matching every move preserves the set of reachable boards by induction.
Finally run all nine upstream checks on the exported files.
