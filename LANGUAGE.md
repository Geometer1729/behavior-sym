# What can a steady-state diagram afford to forget?

WeakC4 gives every square a digit, but a player never sees all 42 digits
at once. After checking immediate wins and blocks, Red reads the landing
square in each open column. Repeated digits cancel, and the smallest
remaining digit wins. If none survives, the diagram has no instruction.

This note asks two different questions:

1. Can we replace the ordering with something that admits cycles?
2. Can we first **stop answering some questions**, show that the remaining
   language suffices, and then give the missing answers new meanings?

The second approach gives us a guarantee the first one lacks. We can test
whether we have preserved the old strategies *before* deciding what new
behavior to introduce.

## What counts as the same strategy?

The reference is [WeakC4 `d2c133a`](https://github.com/Geometer1729/WeakC4/tree/d2c133a8a8ca0bc4f659caf01963071db277fcec),
the 181-diagram solution from [PR #32](https://github.com/2swap/WeakC4/pull/32).
For each of 522 starting positions we follow the reference strategy against
every Yellow reply. Whenever the digits matter, record the set of playable
squares and which square Red chose. There are 724,092 such distinct
decisions counting each starting position separately.

A replacement must make the same choice on every recorded set. This
suffices by induction: until the first different Red move the two games
reach the same boards, so that move would have been recorded. Immediate
wins and blocks use the same code throughout.

For a **whole diagram** we require one replacement to satisfy all positions
that share it, in their stored orientations. In the **individual** test we
give every position its own replacement. Neither test asks whether a
different winning line might work.

### Symmetry depends on what we observe

Take a diagram used only after the opening `4`. Its bottom-center square
is already occupied. Changing that digit has no effect on play. In fact,
all 522 starting positions here begin with `4`. We could reserve that
square as a mode selector, but that would rely on a particular opening.

There is a more interesting freedom even on squares that *are* read.
If the playable digits are `1, 1, 4, 7`, Red chooses `4`. Changing both
`1`s to `3`s preserves that move. Changing just one does not. Whether
this is a symmetry of a whole strategy depends on **every other occasion
those squares appear**.

For each group of starting positions, treat two grids as equivalent when
they give the same answers on that group's reachable decisions. The SAT
solver searches this equivalence class for a convenient representative.
These are local equivalences, not necessarily permutations of the ten
digits that work on every board.

## A comparison the original language cannot make

Here are three reachable Red turns. In each, five columns are full and
the other two are empty. Neither a win nor a block is immediate. Exhaustive
endgame search gives one winning move and one losing move in each case.

| Move history | Play | Lose |
|---|---:|---:|
| `462323372233227444463666677774` | 1 | 5 |
| `436763663111111334444667477773` | 5 | 2 |
| `436375665754336336654447777554` | 2 | 1 |

One grid would need its bottom squares to satisfy `1 beats 5`, `5 beats 2`
and `2 beats 1` (column numbers). With two contestants equality leaves
no move, and a strict numerical order cannot cycle. More priority levels
would not help. The silhouettes differ, so the obstruction is in the
ordering, not in the restriction to silhouettes.

This is a test of sharing one grid across those three **continuations**.
They are not three whole starting positions from the 522.

## Experiment 1: replace the order everywhere

Keep duplicate cancellation. On the surviving labels, orient each pair
so exactly one beats the other. A label that beats every other survivor
is the natural winner. When there is none, take the smallest nonempty
set whose members all beat every outsider (the Smith set), remove it,
and repeat. If nothing remains, the move is undefined. With an ordinary
ordering the first set is always a singleton whenever any digit survives.

**Ring.** Label `a` beats `b` on `0`–`8` if `(a - b) % 9` is in `1..4`.
All beat `9`. If the surviving ring has no winner, its whole membership
cancels: the four labels beating any outsider would themselves be
totally ordered, so a cyclic top set cannot have a ring outsider.
That leaves a unique `9` if present. Five consecutive ring symbols plus
`9` give six ordered levels; seven are impossible because no label beats
six others. All 20 reference diagrams requiring at most six levels
translate, plus just two of the remaining 161.

**One reversal.** Keep the numerical order except that `b` beats `a`
for one pair `a < b`. Adjacent reversals just rename labels. Each of the
36 other reversals creates a cycle with every interior label and leaves a
nine-level order if one endpoint is omitted. If both endpoints and an
interior label survive, and nothing stronger than `a` survives, the whole
surviving interval cancels.

| Rule | Whole diagrams / 181 | Individual positions / 522 |
|---|---:|---:|
| Ordinary order | 181 | 522 |
| Ring and fallback | 22 | 298 |
| `8` beats `0` | 151 | 511 |
| `8` beats `1` | 158 | 511 |
| `8` beats `2` | 158 | 509 |
| `5` beats `2` | 157 | 514 |
| `2` beats `0` | 154 | 515 |

All 36 reversals handle the three endgames. None translates all 181
diagrams. Even allowing a different reversal per diagram only gets to
180: diagram 60, used by `4265664447`, defeats them all. This rules out
single reversals for its current decisions, not all non-transitive rules.

## Experiment 2: remove an answer before replacing it

Restrict attention to turns with **exactly two open columns**, before
duplicate cancellation. With three or more open columns keep the ordinary
rule, even when only two labels survive. In the two-column case there are
45 unordered pairs of distinct digits. All 45 occur in the reference.

For a set of pairs `H`, make the rule undefined on those pairs. A valid
grid in this partial language must avoid them on every reachable decision.
For example, to remove `{1,4}` from a recorded two-column decision in
which square `x` beats `y`, add one clause:

```text
digit(x) != 1  OR  digit(y) != 4
```

The old rule already enforces `digit(x) < digit(y)`, so the other
orientation cannot occur. Every other constraint stays in place.
The question is whether **each** of the 181 groups has **some** equivalent
grid avoiding **the same** `H`. The solver may move priorities around;
it may not change a move, split a group, or choose separate holes per grid.

Eight pairs can be removed individually: `01 12 14 15 24 27 34 45`.
They are not independent. If a set fails, every superset fails too.
Using unsatisfiable subsets to prune the search gives six inclusion-maximal
sets, of which exactly one has size five:

```text
14  24  27  34  45
```

These five pairs accounted for 291 recorded decisions. Rewriting 53 grids
eliminates all five pairs while keeping the other 128 grids byte-for-byte.
The result still plays all 724,092 decisions. Five is optimal **within this
family of two-column restrictions**, for the fixed grouping and orientations.

Now fill the holes. Each can independently select either contestant.
That gives 32 completions with a common set of witness grids. The old
ordering is one. Here is a more useful one:

> With exactly two open columns, choose the larger digit for `14` and
> `45`. In all other cases use the ordinary rule.

Now `1` beats `5`, `5` beats `4`, and `4` beats `1`. With three or more
columns open we never have to adjudicate the cycle: the ordinary rule
applies. No extra diagram bit is needed. The old and new languages extend
the same partial language; neither inclusion between the full languages
follows from this argument.

### A gain we can demonstrate

The grid on the left plays all three endgames above. Look at columns
1, 5 and 2 of its bottom row. The grid on the right plays both starting
positions `4364444761` and `44444456233652` in their stored orientations.

```text
0999999     0001400
9999999     5550055
0999999     0000701
9999999     5950401
0999999     3020506
1499599     0500400
```

The second example matters because these are **whole** starting positions.
SAT rules out a shared ordinary grid even after reflecting one position.
The new grid uses `5` over `4` in four distinct two-column decisions.
Both examples were replayed against every Yellow continuation, including
the reflected games. The two starting positions come from different groups;
the new grid need not work for the other members of either group.

### Where this idea stops helping

To test how much the two-column rule can possibly buy, give it an oracle.
Drop all constraints on those turns, keep the other recorded decisions,
and solve the global grouping problem again, including reflections.
The number of compatible position pairs rises from 29,985 to 30,019.
But 180 mutually incompatible positions remain, and the group constraints
still rule out 180 diagrams. The relaxed minimum is **181**.

Thus no change confined to two-open-column choices can shrink this cover
while keeping all the moves and the ordinary rule elsewhere. The new
language is more expressive on a concrete task, yet that task is not the
bottleneck for compression. This distinction suggests a useful order for
the next experiment:

1. **Locate the constraint.** Drop a family of decisions, such as those with
   three or four open columns. Does the lower bound on the cover move?
2. **Find the freedom.** Within a promising family, look for inputs that
   equivalent representatives can all avoid. The shared partial rule is
   the sublanguage we know suffices.
3. **Spend it on a conflict.** Choose new answers to help an incompatible
   group from the cover search. Test the new grouping, not just the count
   of newly compatible pairs.

## Experiment 3: make the alphabet deliberately generous

Number `A` through `Y` from 0 through 24. Each beats the previous twelve
letters modulo 25; all beat `Z`. Keep duplicate cancellation. In the
**strict** version a survivor must beat all the others. In the **ring**
version, when there is no such winner, cancel the surviving ring and play
a singleton `Z` if present. The same argument as for the nine-symbol ring
applies. Thirteen consecutive letters and `Z` give fourteen ordered levels,
so we can embed every ten-digit diagram. The test now is how much further
we can compress the solution by regrouping the 522 positions.

| Rule | Compatible pairs | Minimum diagrams |
|---|---:|---:|
| 10 ordered digits | 29,985 | 181 |
| 26 ordered letters | 30,440 | 179 |
| 25-letter ring plus `Z`, strict | 31,194 | 179 |
| 25-letter ring plus `Z`, cycle cancellation | 32,064 | **177** |

With 26 **ordered** letters we need 179 diagrams. Giving the ordering even
more letters cannot improve this: the solver found 179 mutually incompatible
positions and rechecked every pair in that set with 42 priorities, enough
to assign a different priority to every square. Conversely, one optimal
179-group partition requires at most 14 ordered levels per group.

The strict ring also needs 179 diagrams, despite adding 754 compatible
pairs involving 340 distinct starting positions. None of those 754 pairs
works with even 42 ordered levels. This is a real gain in what we can say
with a diagram, but an extra edge in the compatibility graph need not let
us eliminate a group.

**Cycle cancellation changes the optimum.** It adds 870 more compatible
pairs and reduces the minimum to 177. The full rule admits every pair
that works in the 26-letter ordering, plus 1,624 more involving 448
starting positions. The lower bound is a set of 177 pairwise incompatible
positions. The matching upper bound is a verified partition into 177 grids.

In the resulting partition, 16 grids actually use cycle cancellation.
Holding those groups and orientations fixed, 13 cannot be synthesized
under the strict ring rule at all. Yet cancellation occurs on just 30
of the 724,092 recorded decisions. Independent Smith-set replay checked
4,571,411 Red turns in each orientation. In the stored orientation the 30
cancellations occur in 30 different positions: 28 on entry to the diagram,
one two plies later, and one four plies later. All have six or seven open
columns. These frequencies describe this particular witness, not a minimum.

This suggests a different experiment: can a small silhouette-only rule
handle the first few turns of a shared strategy, leaving ordinary priorities
to handle the rest? For instance, test a special rule when six or seven
columns are open. This condition is readable from the silhouette without
remembering when the diagram was entered.

This is a test of expressiveness, not a smaller file format. A raw
42-cell base-26 number needs up to 198 bits versus 140 for base 10.

### A cycle forced by two complete opening strategies

`4364467553` and `444441566666233326` have 601 and 24 recorded decisions.
This one strict-ring diagram satisfies both in their stored orientations:

```text
QYRSPPI
ILZIFIM
QFTOPJM
ZUIGXNK
QHFGOFM
IOFGHJR
```

Here is a small certificate for why ordering fails. Number cells 0–41
from top left, and put the chosen cell first in each decision. If `x` is
chosen while `y` is present, they can never share a label, even in another
decision. Use that fact to rule out cancellation:

| Decision | Forced comparison | Other decisions that prevent the loser from tying |
|---|---|---|
| `[2,27,29]` | 2 beats 27 | `[27,19,23,29]` |
| `[27,9,21,25]` | 27 beats 25 | `[25,9,13,21]` |
| `[25,2,21,34]` | 25 beats 2 | `[2,21,34]` |

For example, in the second row, 25 cannot tie either 9 or 21 because
it has to win against both elsewhere. So 27 must actually beat 25.
Reading the letters at cells 2, 27 and 25 gives `R` beats `K` beats `X`
beats `R`. SAT also rules out an ordered merge after reflection.

## What are the first moves doing?

Examine the same moves on actual boards, counting each board once per
starting position. A threat means a square where Red could win on its next
turn if Yellow did nothing. This is an observation about the play, not an
extra input to the silhouette rule.

Of 522 entries, 16 start with an automatic block. The other 506 split as
follows. The last column counts all 30 uses of cycle cancellation in the
177-grid cover, including two that occur after entry.

| Result of Red's move | On entry | At a cycle cancellation |
|---|---:|---:|
| Two winning squares | 29 | 13 |
| One, directly above Red's move | 131 | 13 |
| One, in another column | 67 | 4 |
| No immediate threat | 279 | 0 |

All 30 cancellations occur on **forcing moves**. A fork ends the need for
instructions: every Yellow reply loses immediately. A single threat leaves
at most one Yellow reply that needs another instruction. This makes a
one-use instruction unusually valuable: after Red lands on that square it
can never be read again, and almost none of its children need to read the
diagram. This describes one optimized cover, not a theorem that forcing
moves require cycle cancellation.

Two common shapes are especially easy to recognize. In 28 of the 29 entry
forks, Red makes a horizontal three with both ends playable. And of the
131 threats directly above the move, Yellow's block is followed by Red
switching columns in 121 cases, continuing in the same column in six, and
having to block in four.

### An interruptible target

For a quiet move, record what Red does after each legal Yellow reply.
Ignore automatic wins and blocks. A *standing target* `t` means at least
two distinct Yellow columns other than `t` lead Red to `t`, and whenever
Yellow plays elsewhere Red either answers in that column or plays `t`.
Infer this from moves alone. A reply in the same column need not be a
full Claimeven strategy.

At `41536766`, Red plays 4:

```text
Yellow:  1 2 3 4 5 6 7
Red:     1 5 5 5 4 5 5
```

Red wants 5. Answer 1 locally, and take 4 if Yellow takes 5. This pattern
fits 166/279 quiet entry moves (59%), falling to 13,587/58,128 (23%) on
Red's fifth turn in the diagram. The later sample counts reachable boards,
not equally weighted starting positions.

Does the target survive an interruption? Where Yellow `j` would have led
Red to the target, insert Yellow `i`, Red `i` before `j`, with `i` a
different non-target column that Red answers locally. Exclude cases where
the new reply is automatic. Red still plays the target in 763/789 tests
across 144 entries. This is a test of persistence, not a need for memory:
the target square is still visible.

### A remote veto

At `444245`, Red plays 2. In the ten-digit grid the visible labels and the
labels that Yellow could uncover are:

```text
Column:       1 2 3 4 5 6 7
Visible:      4 3 6 9 5 9 9
Next:         4 6 9 2 3 1 2
Red response: 2 1 2 4 1 6 7
```

Column 2 is the default. Yellow can take it directly **or play 5**, which
uncovers another `3` and cancels the default. Either way Red takes 1.
Unlike a simple paired response, play in a third column redirects the
choice between two untouched squares.

For all 1,713 nonautomatic replies after quiet entries, compare the visible
digits just before and after Yellow plays. A single column changes. Red
can play in that column (496 even-row and 217 odd-row replies), keep the
previously winning digit (672), take the remaining member of a pair
Yellow split (141), switch because Yellow occupied the target (173), or
switch because Yellow uncovered a duplicate of the target (14). Count
these in that order to resolve overlaps. These counts depend on the
ten-digit encoding; the standing-target test above does not.

## Experiment 4: let a cancellation move the start of the order

If permuting columns must permute the answer, two columns with the same
label cannot win: swapping them fixes the input but would move the answer.
This explains why we only play singletons. It does **not** require ignoring
the other labels when choosing among singletons. As before, the rule is
partial when there are none.

Read the ten digits clockwise from `0`, skipping every repeated digit.
What if cancellations could tell us where to start instead? For example,
starting just after a repeated `5` makes `7` beat `0` on `0 5 5 7`, but
`0` still beats `7` on `0 7`. The order is transitive for each fixed cut.
All rules below are global. SAT can redesign every grid but cannot change
the rule between grids.

### Why rotating past every pair breaks miai

Four reachable decisions from `436446755537` are enough. Name the labels
on cells 10, 27, 35 and 8 respectively `A`, `B`, `C` and `D`. In this
table letters refer to those cells, even if their labels coincide.

| Visible cells | Required winner | Consequence |
|---|---|---|
| `B C` | `B` | `B < C` |
| `A B C` | `A` | `A < B < C` |
| `D B C` | `C` | `D = B`, or `B` would win |
| `A D B C` | `A` | `A` must win on `A B B C` |

The last row is impossible if a single cancelled pair always starts the
order just after itself: that picks `C`. No choice of alphabet size or
handling of *multiple* cancellations helps. The reference uses `3 8 9 8`
for `A B C D`. This particular four-row pattern occurs in 19 starting
positions, so it explains only part of the observed losses.

The obstruction is widespread. Keep only decisions with at most four
open columns and allow 42 priority levels, enough for any ordering of the
board. The only possible rotation that affects an answer here is a single
pair with two surviving candidates. **190 of 522 positions are already
impossible** if we always rotate past that pair. This bound assumes
ordinary order without duplicates; it places no constraints on play with
five, six or seven open columns.

### Translation results

With no repeats always start at `0`. Otherwise let `R` be the set of
repeated digits and `n(a)` their multiplicities. All starts are modulo 10.
An unmet condition means start at `0`.

| Start rule | Whole diagrams / 181 | Individual positions / 522 |
|---|---:|---:|
| After the smallest repeat | 27 | 261 |
| After the largest repeat | 29 | 268 |
| Sum `a+1` over `R` | 26 | 267 |
| Sum `(a+1)(n(a)-1)` over `R` | 25 | 261 |
| Number of distinct repeats | 111 | 474 |
| `1` if anything repeats | 148 | 511 |
| After the largest repeat if at least two digits repeat | 122 | 444 |
| After a digit appearing at least three times | 149 | 491 |
| After a strict majority of the open columns | 153 | 496 |
| After a digit appearing at least four times | 169 | 513 |
| After a digit appearing at least five times | 179 | **522** |

Alternatively, rotate only if a particular digit repeats, starting just
after it. `0` and `9` are equivalent to ordinary ordering as pivots.

| Pivot | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Whole diagrams | 177 | 174 | 169 | 169 | 162 | 171 | 171 | 175 |
| Individual positions | 519 | **522** | 517 | 514 | 514 | 513 | 516 | 517 |

### Regrouping the two rules that preserve every position

| Rule | Compatible pairs | Gained vs ordinary | Lost vs ordinary | Minimum grids |
|---|---:|---:|---:|---:|
| Ordinary | 29,985 | — | — | 181 |
| Rotate past a repeated `2` | 30,451 | 595 | 129 | 181 |
| Rotate past five copies | 30,043 | 90 | 32 | 181 |

The `2` rule has 180 mutually incompatible positions, and the cover search
rules out 180 slots. Five copies already gives 181 mutually incompatible
positions. For each rule the matching 181-grid solution was reconstructed
with a separate SAT encoding and checked against all 724,092 decisions.
In those solutions the cut changes the ordinary winner on 101 decisions
in 10 grids for `2`, and four decisions in four grids for five copies.
Respectively six and four groups cannot be expressed with even 42 ordered
levels in their selected orientations. These are properties of the chosen
solutions, not minimum usage counts.

Here is a concrete gain. These seven columns work for **both** `4265624443`
and `462126` in their stored orientations with the `2` rule:

```text
2024202
2827272
2222222
7524207
6232521
4272622
```

Two reachable silhouettes show opposite preferences between the very same
squares: cell 1 (column 2, label `0`) and cell 32 (column 5, label `5`).

```text
Column       1 2 3 4 5 6 7
4265624443   4 0 3 7 5 - 1   choose column 2
462126       6 0 2 2 5 7 2   choose column 5
```

Neither a 42-level order nor the 26-letter ring with cycle cancellation
can merge these whole strategies, even with reflection. The `2` rule admits
270 pairs beyond that ring, despite needing more grids overall. The
five-copy rule admits 54. On seven columns five copies can matter **only**
with precisely two singletons and no full columns, since a lone singleton
wins regardless of the cut.

## Experiment 5: keep pairs inert and swap two adjacent priorities

One useful miai condition is that inserting two copies of an **absent**
digit leaves the winner unchanged. By removing such pairs one by one,
every input containing only pairs and singletons reduces to its singletons.
If distinct digits use ordinary order, the first freedom is therefore on
a triple with two singletons: at least five open columns. This condition
is about a fresh pair, not two more copies of a digit already present.

Try this order before choosing the first singleton:

> If a digit `d` occurs at least four times, swap `d+1` and `d+2`.
> Both must exist; there is no wraparound.

A pair is inert. A singleton `0` always wins, so a pair of `0`s still
implements an urgent miai response when one disappears. A singleton `1`
also still beats everything except `0`. The rule uses no distinguished
digit, and four copies constitute a majority of all seven columns.

| Trigger | Unchanged grids | Translatable groups | Individual positions |
|---|---:|---:|---:|
| At least three copies | 174 | 180 / 181 | 522 / 522 |
| At least four copies | 180 | **181 / 181** | 522 / 522 |

For four copies the single rewritten grid avoids the new comparison
entirely. This gives a common set of 181 witness grids for both rules
(ordinary and four-copy swap), preserving all 724,092 decisions.
The new comparison can also do useful work. Here is a grid shared by
`46232645` and the reflection of `4265624443`:

```text
2022202
2222282
2222222
3065422
1232525
4222222
```

On `4 2 3 2 5 2 2`, the four `2`s exchange `3` and `4`. Red plays
column 1 instead of 3. This is the only changed comparison needed in
the example. At `462326444522`, the same grid under the ordinary rule
plays 3 instead, and `35 32 13` lets Yellow win. This refutes that grid,
not every continuation from 3. Exhaustive replay with the swap checked
204 Red turns in each orientation.
No ordinary ordering, even with 42 levels, can share these two strategies
in either relative orientation. This is a new merge, not a global optimum.

### What happens to all 181 sheets?

On sheet 11, exchange every `4` and `5`. This repairs the eight decisions
at `415655` where four `5`s would demote a `6` below a `7`. Eight cells
carry `5` and one carries `4`; minimizing the number of changed cells by SAT
rules out any fix in fewer than nine edits. The other 180 sheets stay
unchanged. Both rules then give identical moves over all 724,092 recorded
decisions. Direct replay checked 4,571,411 Red turns in each orientation.

The four-copy rule permits 30,038 pairs of positions, gaining 54 over the
ordinary rule and losing one. Every one of the 16,290 pairs of whole
sheets still contains at least one incompatible pair of positions, even
allowing reflection. Regrouping gives a lower bound of 180 from mutually
incompatible positions; the cover search rules out 180 and finds 181.
That optimum holds **only for the original decisions**.

## 177 with the ordinary rule

The [177-sheet branch](https://github.com/Geometer1729/WeakC4/commit/d10a6e56282fe20be26f5d59778f10fe9542ab8c)
uses ordinary ten-digit priorities. It is separate from the 177-grid
26-letter experiment above. While testing the four-copy rule, we tried
reusing a grid on other sheets' positions in both orientations, including
alternative encodings found in the cover search. This time a candidate
only had to win against every Yellow continuation. Four disjoint merges
worked. All four also work without the swap.

Indices below are zero-based in `d2c133a`. The listed positions are the
original keys, before reflection.

| Retire | Reuse | Mirror keys? | Positions reassigned |
|---:|---:|---|---|
| 106 | 65 | no | `45244127` |
| 107 | 22 | yes | `43644764`, `43644767`, `436764` |
| 111 | 108 | no | `4524412242` |
| 122 | 16 | yes | `4366755353`, `44414453` |

Only sheet 108 needs editing. Make room for one more priority by
simultaneously relabeling `2345` as `3456`. Change the `1` in column 7,
second row from the bottom, to the newly freed `2`:

```text
2329100     3439100
4390199     5490199
4399500     5499600
4909199     5909199
4999501     5999602
9959999     9969999
```

This keeps every decision at `4524412247` and also wins at `4524412242`.
Move sheets 180, 179, 178, 177 into slots 106, 107, 111, 122 respectively
and update their indices. The ordinary-rule branch keeps the original
sheet 11; to use the same solution with the four-copy rule, exchange `4`
and `5` on that sheet as described above.

The first Red move at each of the seven reassigned positions is the same.
The first differences occur two or four plies after entry. The other 515
positions preserve all Red moves. All nine upstream checks passed, as did
mirror validation for the affected entries and the protobuf round trip.
The web graph keeps the same 1,480 nodes and 1,592 edges. The serialized
solution shrinks from 5,829 to 5,741 bytes. The two JSON files are the
only changes. This is an upper bound, not a proof of minimality.

## Nearby winning strategies with ordinary priorities

| Search | Diagrams | Entries keeping every Red move | Entries keeping their first move |
|---|---:|---:|---:|
| `d10a6e5`, baseline | 177 | 522 | 522 |
| One edit, retaining each host's original coverage | [138](nearby-138.json) | 414 | 514 |
| Up to two edits, allowing splits | [119](nearby-119.json) | 345 | 507 |
| Further edits, keep all first moves | [120](nearby-120.json) | 339 | 522 |
| Further edits, allow new first moves | [114](nearby-114.json) | 330 | 514 |

The 114-grid solution uses 60 original grids, 33 with one edited square,
15 with two, four with three and two with four, up to reflection and
order-preserving renumbering. The opening graph has identical adjacency
(1,480 nodes and 1,592 edges). Protobuf round-trips at 4,227 bytes,
down from 5,741 for 177. The 120-grid solution takes 4,359 bytes.

Instead of merging two whole diagrams, try moving each of their starting
positions independently. One small edit can make a grid useful to part of
another group. That can be enough to retire the other grid if its remaining
positions can go elsewhere.

For example, in `d10a6e5` grid 60 is used at `4265664447`. Change D4
from 9 to 0 (third row from the top: `1799217` → `1790217`). That keeps
all 1,913 recorded decisions at this entry and wins from `4265655644`
and `4265664445` too. All three keep their first move. In the 119-grid
cover, the last entry on grid 57 (`444441566666233326`) moves to a
variant of grid 11, reflected. Now 57 can go away.

### Search

For each of the 177 grids, try reassigning one square to any existing
priority or inserting a new level anywhere in the order, subject to the
ten-level limit. Renumber the remaining priorities in order. This can
change many printed digits while preserving all comparisons and ties
between the other 41 cells. Of 106,594 variants (including their bases),
44,441 still win from every entry on the source grid. Try these from
other entries in both orientations. Solve set cover on the successful
assignments, charging a small penalty for changing a strategy and a
larger one for changing its first move.

Then drop the requirement to keep the original group together. Look for
grids that cover several entries with few alternate homes. The linear
relaxation of set cover assigns weights to the hard entries so that each
known grid covers at most one unit of weight. Try another one-square
edit on promising grids, looking for more than one unit. Recompute
weights as the library grows. Also try repairing near misses, scored by
how many turns it takes to discover a losing line when trying Yellow
replies from either side. These are heuristics; the counts are verified
upper bounds, not lower bounds for the game.

`lines.cpp` screens candidates by bitboard search. The final authority
is the original `validate_solution.py` on the exported JSON, plus a
separate exhaustive check of every reflected entry. The opening moves,
entry boards up to reflection, ten digits and interpretation are fixed.

### Reproduction

The saved JSON files contain `[source index, 42 digits, entries]`, where
each entry is `[original position, reflect position?]`. Use the solution
directory at `d10a6e5` as `$S`. Replay needs only the regular Python
dependencies; it writes both solution files under `runs/<hash>/nearby-114/`.

```sh
python nearby.py --solution "$S" --replay nearby-114.json
```

To search from scratch, use Linux, a C++20 compiler, Python-SAT and SciPy.
The cover search may select different tied solutions across solver versions.

```sh
mkdir -p runs
g++ -std=c++20 -O3 -march=native -fPIC -shared lines.cpp -o runs/lines.so
python nearby.py --solution "$S"
python nearby.py --solution "$S" --broader
python nearby.py --solution "$S" --include broader --extend two --width 5
python nearby.py --solution "$S" --include broader two --extend next --width 12
python nearby.py --solution "$S" --include broader two next --extend close --near
python nearby.py --solution "$S" --include broader two next close --keep-first --extend fixed --width 9
python nearby.py --solution "$S" --include broader two next close fixed --cover merged
python nearby.py --solution "$S" --include broader two next close fixed --cover fixed-first --keep-first
```

## Can the diagram start one turn earlier?

There are 132 explicit Red decisions. Of these, 109 have at least one
steady-state child after Yellow replies, and 56 have no further explicit
Red decisions among their children. For each branch, collect the
orientation of every steady-state descendant. All 132 contain an
incompatible pair under the four-copy rule, even if either member of
the pair can be freely reflected. So no parent can be collapsed
to a grid that preserves all those moves. Rechecking after the seven
changed continuations in the 177 solution gives the same obstruction to
exact replay: 131 still have a conflicting pair of unchanged descendants,
and the other one fails a combined SAT check.

`444144` comes closest by pair count. After Red plays 5, five of seven
replies leave a single diagram decision before Red can win automatically.
Only `44414453` and `44414456` conflict. The new mirrored sheet 16 at
`44414453` still doesn't combine with the existing line at `44414456`.

For a win-only search, `parents.py --library` tries the repaired sheets
and the regrouped sheets (362 grids, both orientations) on every branch.
`parents.py --attempts 64` instead builds new diagrams for the 109 direct
parents. It keeps the parent move fixed, first trying to preserve one
child strategy and then seeding the search with child grids without
requiring those strategies. Every failed replay gives a Yellow line on
which at least one free Red decision must change. Add that constraint
and try again. The attempt limit applies per trial. Exhausting it is not
an impossibility proof.

Neither search found a winning parent. The library test found none
under either rule across all 132 branches. Across the 109 direct parents,
the synthesis run checked 52,289 ordinary candidates and 52,246 four-copy
swap candidates, counting repeats across trials. For every parent, the
search fixing only the parent move reached the attempt limit under both
rules. Whether a different winning strategy exists remains open.

## What keeps sibling strategies apart?

Take the 56 parents where every nonterminal Yellow reply goes straight
to a steady state. Orient the children back into the parent's coordinates.
Sample five parents in branch-file order with Python's `Random(42).sample`.
A collision is one set of playable squares where two children prescribe
different nonautomatic moves. Count each set once per parent.

| Parent | Collisions | Including an identical board with different moves | Checked with ≤14 empty squares | No common winning move |
|---|---:|---:|---:|---:|
| `4366755666` | 494 | 55 | 51 | 0 |
| `42656242` | 81 | 8 | 3 | 0 |
| `4156` | 1,811 | 1,449 | 196 | 0 |
| `44444153` | 729 | 158 | 53 | 0 |
| `43637566` | 387 | 134 | 173 | 14 |
| All 56 parents | 26,362 | 8,804 | 6,281 | 70 |

**Different plans for the same board.** Compare `41565547` and `41565745`.
Yellow played 5 and 7 in opposite orders around Red's 4. Even the piece
colors are identical. One sheet plays 2, threatening 3; the other plays
4, threatening another 4. Both win. This happens at 52 parents. Matching
both moves would require history, but winning from the common board only
needs one good continuation.

**Different boards that really require different moves.** For each
colliding silhouette with at most 14 empty squares, enumerate all boards
reached there on nonautomatic turns, compute each board's full set of
winning moves by minimax, and intersect those sets. At 70 silhouettes
across 16 parents there is no common winning move. The other 6,211 have
at least one in common; that doesn't establish that those choices can
all be implemented together.

Here is a pair from `43637566`, also checked by independent win/draw/loss
search using the upstream board routines. Only columns 1 and 2 are open.
Both contain one Yellow piece. Neither board has an immediate win or block.

| History | Red plays 1 | Red plays 2 |
|---|---|---|
| `43637566545533624443347556677771` | Win | Draw |
| `43637566554744413363345556677772` | Loss | Win |

No annotation on the landing squares can distinguish these boards.
A winning shared sheet would have to avoid at least one of these lines
earlier. This is an obstruction at the continuations, not an impossibility
proof at the parent.

**A pairing that changes with context.** Only three parents have no
collisions. Consider `426366`. Write A–G for columns, row 1 at the bottom.
These are three reachable decisions, listing all playable cells.

| History | Playable cells | Red |
|---|---|---|
| `4263664544533343355554` | A1 B2 F4 G1 | F4 |
| `4263664544533341411113355551` | B2 F4 G1 | B2 |
| `42636647447446677776` | A1 B2 C2 E1 | B2 |

F4 is unique in the first row, so it is also unique in the second. Thus
B2 must outrank F4. To let F4 win in the first row, B2 has to tie with
A1: the other two cells were also present when B2 won. Yet the last row
requires B2 to win alongside A1. The first two rows have G1 playable and
E1 covered; the last has the reverse. Even if E1 and G1 can reorder
priorities, **the equality between A1 and B2 itself has to change**.

### A diagnostic extension: let miai select a pairing

Give a cell up to two flags, `A` and `B`, and three possible digits
(ordinary, A, B). Count flags on playable squares only. A flag survives
if present exactly once. If just one flag survives, read that digit on
every visible cell; otherwise read the ordinary digit. Then apply the
standard lowest-singleton rule. A single digit means all three are equal.
This rule uses only the silhouette and is equivariant under permutations
of columns.

| Parent | Flag A | Flag B | Both flags | Cells with conditional digits | Decisions |
|---|---|---|---|---:|---:|
| `426366` | E1 | G1 | — | 12 | 2,169 |
| `43656644` | C2 | E2 | — | 16 | 3,154 |
| `42656144` | E2 | E3 | F3 | 15 | 5,071 |

With these flag placements fixed, minimize the number of cells that need
more than one digit. All three sheets win from the parent against every
Yellow continuation, reproducing the original choices. At `426366`,
one solution marks A1 as `7` and B2 as `147`. With only flag B visible
they both read `7`; with only A visible, B2 reads `4`. The cost of 12–16
conditional cells suggests a change of plan involving many squares,
rather than one exceptional comparison. These are research witnesses,
not diagrams in the upstream ten-digit format.

## Conditional miai on the 177-sheet solution

Use the [177-sheet solution](https://github.com/Geometer1729/WeakC4/tree/reuse-177)
at `d10a6e5` as input. Keep the 522 entry positions, the explicit branches
and every subsequent move fixed. A sheet can be reflected. The score counts
sheets, not distinct priority orders or bytes. On exactly these 717,935
decisions, `optimize.py` finds 176 mutually incompatible positions with
ordinary priorities, excludes 176 slots by group checks and fits 177.
So regrouping alone cannot save a sheet on this input.

For each pair of sheets in each relative orientation, first reject any
disagreement on identical playable squares. Look for squares visible in
one sheet's recorded decisions but never in the other's. Greedily mark
such squares A for the first sheet and B for the second, maximizing the
number of decisions seeing exactly one mark of their type. Each private
mode can use its original priorities. When neither flag survives, both
strategies must agree on a common labeling; check those rows jointly by
SAT. This is a sufficient condition, not an exhaustive search for flags.

For whole sheets, 12,641 oriented pairs pass the silhouette test, and
2,161 pass this construction. Maximum matching gives 63 disjoint pairs,
leaving 51 ordinary sheets, for **114 sheets**. To go further, find all
original sheets that could be unmatched in a maximum matching. Try
moving individual entries from those sheets, and pairs of entries from
three- and four-entry sheets, to other such sheets. A set cover over
the resulting candidates gives **98 sheets**.

To form triples, take two successful single-flag merges with the same
ordinary host. Assign A to one guest and B to the other. Require that
neither sees the other's markers, and that at least one guest always
sees exactly one of its own. Then the host only needs to accommodate
shared-mode decisions from the other guest. Including 261,257 such
candidates gives **95 sheets**: 41 covering entries from three original
sheets, 49 covering two, and five covering one. The search is heuristic,
including a time limit on set cover. These counts are upper bounds for
the extended language, not proofs of optimality.

Once a cover is fixed, minimize the number of cells with conditional
digits on each sheet for those specific flag placements. A single digit
applies in every mode. Two digits on an A-only sheet specify ordinary and
A; three digits specify ordinary, A and B. Count digits and flag letters
without JSON punctuation to compare written annotations. This is not
a compressed file size.

**One flag type suffices to cross 140.** Mark squares with a star. If
exactly one star is visible, use the second digit wherever one is written.
Then make the usual lowest-singleton choice. There is no B flag or third
digit. With whole sheets and at most three stars per grid this gives 136.
Allowing split sheets and more stars gives 107. In that solution 103 of
the 522 starting positions see both modes during their continuation
trees. The other 419 see only one, so part of the gain comes from using
the silhouette to recognize which strategy to read at entry.

| Search | Sheets | Conditional cells | Flag marks |
|---|---:|---:|---:|
| Ordinary, exact minimum | 177 | 0 | 0 |
| One flag type, at most three marks, whole sheets | 136 | 443 | 95 |
| Two flag types, whole sheets | 114 | 743 | 298 |
| One flag type, regrouped | 107 | 828 | 290 |
| Two flag types, regrouped pairs | 98 | 1,018 | 527 |
| Two flag types, including triples | 95 | 1,061 | 436 |

The single-flag solution has 4,494 base digits, 828 alternate digits
and 290 stars, or 5,612 written characters versus 7,434 ordinary digits.
Most of the squares (3,666 of 4,494) still have a single digit. The
95-sheet solution takes 6,499 characters. The simpler rule retains
70 of the 82 saved sheets (85%) with fewer written annotations.

For a small example, see sheet 56 (zero-based) in [the 107-sheet
witness](switch-107.json). A single star on C1 changes F3 from 1 to 0
while C1 is playable. This handles ten entries. Always reading 1 at F3
would change one decision below `4266`; always reading 0 would change 76
below `42636445` and 104 below `436445`. There are no other conditional
digits on that sheet.

`switch_cover.py` replays every position and its mirror with the original
win/block rule, checks the selected column against the original strategy,
and verifies the win against every Yellow response. The extended covers
each passed 9,139,416 Red turns across both orientations.

Run on Linux with `python-sat`, `networkx` and `scipy` installed. The
`--solution` directory needs the validator and both JSON files from
`d10a6e5`. `--check` verifies a saved witness from scratch without the
search cache. Each witness lists the positions oriented as played on
each grid, with space-separated cells in top-to-bottom row order.
Results under `runs/<input hash>/` include a partition, branch
assignments, annotated diagrams and a verification report. The extended
diagrams need this experimental reader.

```sh
python switch_cover.py --solution /path/to/reuse-177/solution --check switch-95.json
python switch_cover.py --solution /path/to/reuse-177/solution --check switch-107.json
python optimize.py --solution /path/to/reuse-177/solution
python switch_cover.py --solution /path/to/reuse-177/solution
python switch_cover.py --solution /path/to/reuse-177/solution --single --cap 3
python switch_cover.py --solution /path/to/reuse-177/solution --split
python switch_cover.py --solution /path/to/reuse-177/solution --split --single
python switch_cover.py --solution /path/to/reuse-177/solution --split --triples
```

### Can the alternate digit come from the square above?

The unrestricted single-star alphabet has 200 symbols (100 ordered
digit pairs, with or without a star). The saved 107-sheet cover uses
113 of them. Try storing just a digit with one of two or three markings.
With exactly one visible star, a borrowing square reads the **printed
digit** one row higher. No chaining; the top row keeps its own digit.
As a storage scheme this can be expanded into playable annotations once
when loading a diagram. Strictly, the two printed squares are needed
for that expansion: the digit above cannot be deduced from the visible
symbol alone.

| Borrowing rule | Stored symbols | Redraws with groups and stars fixed (of 107) | Best cover found |
|---|---:|---:|---:|
| Everyone borrows | 20 | 5 | 177 |
| All except the star borrow | 20 | 7 | 177 |
| Only arrows borrow; a star cannot be an arrow | 30 | 15 | [173](palette-arrow-173.json) |

On sheet 56 the following redraw uses one arrow and one star. `A1`
means a star on a digit 1. At `4266` the leftmost playable square reads
0 from above, tying the 0 in column 2. The two 1s and two 3s also
cancel, leaving the 9 in column 5. Without the star the arrow reads 8.

```text
 0  0  1  5  5  0  0
 8  8  1  2  0  8  8
 0  0  7  2  8  5  4
 8  8  3  3  0  1  4
 0  0  7  3  9  1  6
^8  9 A1  3  9  9  3
```

There is a simple failure mode. On sheet 13 below `44444432655553`,
with only F2 and G2 playable, F2 is starred and Red must choose G2.
When F3 and G3 are playable instead, neither is starred and Red must
choose F3. Mandatory borrowing would read the exact same two digits
in both cases. With the original star locations, 94 of the 107 sheets
have a collision of this kind (identical sets of digit sources with
different required columns). Optional arrows remove that particular
obstruction but still couple neighboring priorities.

### Two smaller alphabets that retain independent digits

- [Signed mod 4: 26 symbols, 132 sheets](palette-mod4-implicit-middle-132.json).
  Count the playable **bare** `2`, `4`, `6`, `8` symbols as stars.
  If exactly one is visible, apply each `+` or `-` as a step of four,
  without wrapping. Otherwise ignore all signs. For example, `4+` is
  never a star and reads as 4 or 8. The four double steps are `0++`,
  `1++`, `8--`, `9--`. This gives every ordered pair of digits equal
  modulo 4. Ordinary sheets still work because bare digits never change.
- [44 symbols, 112 sheets](palette-cross3-112.json). Allow two digits
  equal modulo 3, giving 34 ordered pairs. Add ten starred constant digits.

In both rules a single visible star selects the second digits, then
ordinary lowest-singleton selection applies. The covers above all preserve
the same 177-sheet strategies. They are upper bounds. The search tests
27,304 previous single-star candidates and 40,820 additional placements
of individual entries against original sheets. It limits SAT conflicts
per candidate and does not enumerate all star placements. The final saved
covers passed exhaustive replay of 522 entries and their mirrors.

```sh
# From the experimental repository; S is the solution directory of d10a6e5.
python palette.py --solution "$S" --check arrow palette-arrow-173.json
python palette.py --solution "$S" --check mod4-implicit-middle palette-mod4-implicit-middle-132.json
python palette.py --solution "$S" --check cross3 palette-cross3-112.json

# Search after running switch_cover.py --split --single as above.
python palette.py --solution "$S" --split --scan above above-fixed arrow cross3
python palette.py --solution "$S" --split --scan mod4-implicit-middle --budget 650
python palette.py --solution "$S" --expand --scan above above-fixed arrow --budget 700
python palette.py --solution "$S" --expand --scan cross3 --budget 650
python palette.py --solution "$S" --expand --scan mod4-implicit-middle --budget 600
python palette.py --solution "$S" --expand --export arrow
```

### Do we need jumps of eight?

Use `+` and `-` for one step of four, without wraparound. Thus `4+`
reads 4 normally and 8 when triggered, and `6-` reads 6 or 2. Only the
**unsigned** symbols `2 4 6 8` are triggers. As before, exactly one
trigger must be visible. The ten constants, six plus signs (`0+` through
`5+`) and six minus signs (`4-` through `9-`) give 22 symbols. The four
extra symbols `0++ 1++ 8-- 9--` restore the full mod-4 alphabet.

The saved 132-sheet solution contains 327 double steps across 100 sheets.
Fix the groups, orientations and trigger squares, then allow all digits
to be redrawn. Only 53 sheets fit without double steps. The other 79
require at least one long symbol under these restrictions.

Regrouping over 68,124 candidate merges gave a [150-sheet signed
solution](palette-signed4-150.json), verified on all 522 entries and their
mirrors. For a closer comparison, take the union of the successful
merges from the 22- and 26-symbol searches. Test each subset of the
four long symbols by SAT, then solve set cover again. These are best
counts within the candidate library, not global lower bounds.

| Extra symbols | Best subset at that size | Alphabet | Sheets | Sheets × log₂(alphabet) |
|---:|---|---:|---:|---:|
| 0 | — | 22 | 150 | 668.9 |
| 1 | `1++` | 23 | 143 | 646.9 |
| 2 | `1++ 8--` | 24 | 137 | 628.1 |
| 3 | omit any one except `1++` | 25 | 135 | 626.9 |
| 4 | all four | 26 | 132 | 620.5 |

For comparison, [steps of five](palette-signed5-150.json) gave the same
150 verified sheets with 20 symbols (score 648.3). Each digit has only
one legal direction, so one toggle suffices: `0↔5 1↔6 2↔7 3↔8 4↔9`.
Ordinary priorities score 588.0 (177 × log₂ 10); the 44-symbol rule
scores 611.5 (112 × log₂ 44). Thus the 22-symbol language needs 139
sheets or fewer to beat the 26-symbol score and 131 to beat ordinary.
This proxy assumes one fixed alphabet for the entire solution. If
encoding individual grids, 85 of the 150 signed grids use only ordinary
digits. One format bit per sheet plus a packed 42-digit integer per
sheet costs `150 + 85 × 140 + 65 × 188 = 24,270` bits, versus
`177 × 140 = 24,780` for ordinary grids, excluding branch assignments.

```sh
python palette.py --solution "$S" --check signed4 palette-signed4-150.json
python palette.py --solution "$S" --check signed5 palette-signed5-150.json
# After the single-star and mod4-implicit-middle searches above:
python palette.py --solution "$S" --full --scan signed4
python palette.py --solution "$S" --expand --export signed4
python palette.py --solution "$S" --ablate
```

## Reproducing the experiments

Use the [README setup](README.md#run) and point `--solution` at the
`solution/` directory of `d2c133a`, **not** the earlier 229-diagram input.

```sh
python cyclic.py
python cyclic.py --per-position
python reversal.py
python reversal.py --per-position
python holes.py --bound
python alphabet.py --rule ordered
python alphabet.py --rule strict
python alphabet.py --rule ring
python openings.py --turns 5
python rotation.py bound
python rotation.py first last sum excess count step twice triple majority four five 1 2 3 4 5 6 7 8
python rotation.py --per-position first last sum excess count step twice triple majority four five 1 2 3 4 5 6 7 8
python pivot.py 2
python pivot.py five
python swap.py --minimum 3
python swap.py --minimum 4
python swap_cover.py
python parents.py --library
python parents.py --attempts 64
python reuse.py
python siblings.py --empty 14
python switch.py
```

The commands use `../solution` by default. `holes.py` writes the maximal
sets, chosen holes and 181 replacement grids to `runs/<input hash>/holes.json`
and checks every recorded decision. `--bound` also runs the relaxed cover
search in `relax-two/`. The relaxed cover is a bound, not a playable policy.
The alphabet runs write `pairs.jsonl`, `cover.json` and the replay-checked
`diagrams.json` in separate `ordered26/`, `strict26/` and `ring26/`
directories. Each position's boolean says whether to reflect the grid.
`openings.py` reads the ring result and original grids, prints statistics
by turn, and writes `openings.json` with the starting position, move
history, Red move, threat type, winning columns, response map and cycle flag.
The map uses `W` for a win, `B` for a block and `-` for a full column.
`rotation.py` writes replacement grids (or `null` for impossible translations)
to `rotate-<rule>[-positions].json`. `pivot.py` does the global searches
in `pivot2/` and `pivotfive/`. The rule `5` tests digit five; `five` tests
five occurrences of any digit.
`siblings.py` writes `siblings-14.json` with collision counts, sample
histories and endgame witnesses. `switch.py` synthesizes and verifies the
three flagged grids in `switch.json`. Flags precede the digits, so `B199`
carries flag B and reads `1`, `9`, `9` in ordinary, A, B modes.
