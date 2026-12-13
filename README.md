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

**177 with ordinary priorities.** Allowing different winning replies below
seven leaves saves another four diagrams. The [verified branch](https://github.com/Geometer1729/WeakC4/tree/reuse-177)
uses the upstream validator as-is. See [the four merges](LANGUAGE.md#177-with-the-ordinary-rule)
for the exact edits. Run `python reuse.py --solution /path/to/WeakC4/solution`
against the 181-diagram commit `d2c133a` to reproduce and validate it.

**114 with ordinary priorities, 120 keeping all first moves.** Small
priority edits and reassignment of individual entries give another 63
reductions from 177. [Reproduce these solutions](LANGUAGE.md#nearby-winning-strategies-with-ordinary-priorities)
with `python nearby.py --solution /path/to/reuse-177/solution --replay nearby-114.json`
or use `nearby-120.json` to preserve the first move at all 522 entries.

**95 with conditional miai, 107 with one flag type.** An experimental
rule uses markings on the visible cells to select which digit to read.
Both [95](switch-95.json) and [107](switch-107.json) preserve every move
of the 177 solution, at the cost of extra annotations per sheet.
See [the benchmark](LANGUAGE.md#conditional-miai-on-the-177-sheet-solution)
for counts, costs and reproduction instructions.

## Run

Use Python 3.11+ with `python -m pip install -r requirements.txt` in a virtual
environment. The ordinary search only needs Python-SAT with CaDiCaL. The extended
experiments also use SciPy and NetworkX, and `nearby.py` searches need a
C++20 compiler (see [its reproduction steps](LANGUAGE.md#reproduction)).
From this directory:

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

## Experiment: cyclic priorities

See [What can a steady-state diagram afford to forget?](LANGUAGE.md)
for the experiments, two worked examples, and a different construction:
`python holes.py --bound` finds comparisons that can be removed while
preserving every strategy, then tests the compression limit of changing
the two-open-column rule.

`python cyclic.py --solution /path/to/WeakC4/solution` tests whether one
replacement per diagram can preserve all its reachable decisions in the
stored orientations. Add `--per-position` to allow separate replacements,
or `--no-fallback` to disable cycle cancellation. Results in
`runs/<input hash>/cyclic*.json` contain a witness grid or `null` for each
diagram index or position. These grids require a different move rule:

1. Keep immediate wins and blocks. Cancel repeated labels as before.
2. Among `0`–`8`, `a` beats `b` when `(a - b) % 9` is in `1..4`.
   All eight alternatives to a given ring symbol split evenly into wins
   and losses. Every ring symbol beats `9`.
3. Select a surviving symbol that beats all other survivors. If none does,
   cycle cancellation leaves a singleton `9` to play, if present. Otherwise
   the move is undefined.

On WeakC4 `d2c133a`, 22/181 whole diagrams translate with or without cycle
cancellation. Independently, 298/522 positions translate with cancellation
and 297 without. The extra position is `42656141`.

### Reverse one comparison

`python reversal.py --edge 0 8` keeps the original ordering except that `8`
beats `0`. Omit `--edge` to sweep all 36 nonadjacent pairs. Reversing
adjacent symbols merely renames them. Use `--per-position` to split groups.
The output files `runs/<input hash>/reversal-*.json` include replacement
grids and the cases that require cycle cancellation.

After duplicate cancellation, the only possible cycle involves both
endpoints and at least one symbol between them. If no stronger symbol
survives, cancel the entire interval and take the strongest remaining
symbol. Omitting one endpoint gives a nine-level ordinary ordering, so
only cases that require all ten original levels need a new SAT search.

On `d2c133a`, `8` beating `0` translates 151/181 diagrams. The best
single reversals by diagram count are `8` beating `1` or `2` (158/181).
With separate diagrams per position, `2` beating `0` wins (515/522).

### A larger alphabet

`python alphabet.py` minimizes the global cover with a 25-letter ring and
`Z` as the fallback. Use `--rule strict` to disable cycle cancellation or
`--rule ordered` for a total order on 26 letters. See the [results and
worked cycle](LANGUAGE.md#experiment-3-make-the-alphabet-deliberately-generous).

### Rotate on cancellation

`python rotation.py bound` tests how far always starting after a cancelled
pair can get with unlimited priorities. `python rotation.py 2 five` tests
two more selective rules: rotate after a repeated `2`, or after five copies
of any digit. Add `--per-position` to allow separate grids. Both preserve
all 522 positions. `python pivot.py 2` and `python pivot.py five` compute
the exact minimum of 181 diagrams for each. See the
[rule comparison and counterexample](LANGUAGE.md#experiment-4-let-a-cancellation-move-the-start-of-the-order).
