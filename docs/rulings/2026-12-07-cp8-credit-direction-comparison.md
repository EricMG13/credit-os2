# Ruling: CP-8 writes the Credit Direction comparison; the risk gauge draws only that

by: user
date: 2026-12-07

This is a decision record. It authorises no provider call and changes no pathway cap, custom cap
or price constant. It adds to [the CP-8 history ruling](2026-11-30-cp8-history.md) and replaces
nothing in it. It adds no delivery exception to `AGENTS.md`.

The Risk score gauges may show an earlier run's date beside Credit Direction only when CP-8 has
written that the two views are comparable. Python copies the two views. CP-8 judges whether they
can be set side by side. Delivery selects what CP-8 wrote and decides nothing.

The decisions below were given by the owner on 2026-12-07 in the coordinating session for the W6
integration. The design they were ruled on was a working file of that session and is not kept in
the repository; this record restates what it rules.

## D387. A structured comparison in the producer and the publication contract

Before this ruling the gauge inferred a comparison from a date and from cells written for display.
That is removed. Four parts replace it.

**1. Pack entry.** The comparison pack gains a top-level key `credit_direction`
([`changes.py`](../../src/deploy_workflow/changes.py)).

- It is present only when the plan carries `HandoffPlan.direction_comparison` and the current run
  has a credit analysis (CP-2) handoff. Otherwise the key is absent.
- Each side holds the view that run's CP-2 wrote in its credit assessment table: `Improving`,
  `Stable` or `Deteriorating`. Where no view is written the view is null and a fixed sentence
  says why.
- Each side holds the SHA-256 of the CP-2 handoff bytes it was read from. A run with no CP-2
  handoff has no source.
- `comparable` is `judge` when both views are written and `no` when either is not. It is never
  `yes`.
- The flag is set at launch when an earlier run is pinned. A plan refuses the flag without a
  prior. The flag is left out of the manifest when false, so an older plan reads and writes
  byte for byte as before ([`cpos.py`](../../src/deploy_workflow/owners/cpos.py),
  [`cpos_launch.py`](../../src/deploy_workflow/owners/cpos_launch.py)).
- That holds for serialization only. Preparing an existing run folder whose manifest predates
  this change and pins an earlier run is refused. The launcher rebuilds the request with the flag
  set and checks CP-8's hold before it compares manifests, on both launch routes. Which refusal
  it gives depends on how far preparation gets.
  - CP-8's first request, with the allowance and the longer instructions, is over the cap or
    the model's context limit. The refusal is the `--cap` one. It advises no new `--out`.
  - Preparation reaches the manifest comparison. The rebuilt request's bytes differ from the
    held manifest, and the refusal advises a new `--out`.

  Both are the intended fail-closed outcome. A held manifest with no pinned prior is unaffected.
- The pack schema names are not changed. The contract is the presence of the key.

**2. CP-8 register.** When the pack holds the entry, CP-8 writes one more register under
`## Findings` ([`cp8.md`](../../src/deploy_vii/methods/cp8.md)):

```markdown
### Credit direction comparison

| Assessment | Earlier | Current | Comparability | Reason |
| --- | --- | --- | --- | --- |
```

It has exactly one row. Assessment is `Credit Direction`. Earlier and Current copy the pack's two
views, or `Not stated` for a null view. Comparability is one of three closed words: `Comparable`,
`Not comparable`, `Not assessed`. Reason is one sentence. The row says only whether the two views
can be compared. It states no view of CP-8's own.

**3. Check K15.** The CP-8 check refuses the handoff, naming the rule
([`changes_check.py`](../../src/deploy_workflow/changes_check.py)). It runs only when the pack
holds the entry.

| Rule | Refused when |
| --- | --- |
| K15a | The heading is absent, appears more than once or is not under `## Findings`, or it does not hold one readable table with exactly the five columns. |
| K15b | The table does not have exactly one data row, or its first cell is not `Credit Direction`. |
| K15c | Earlier or Current is not the pack's view for that side, or `Not stated` for a null view. |
| K15d | Comparability is not one of the three words. |
| K15e | The pack says `no` and Comparability is not `Not assessed`. |
| K15f | The two runs are of different pathways and Comparability is `Comparable` (D404). |
| K15g | Reason is empty or a placeholder. |

**4. Published record.** The library build publishes `verdicts.credit_direction` for the run
([`update_library.py`](../../src/deploy_workflow/update_library.py)).

- `state` is `comparable`, `not_comparable` or `not_assessed`: CP-8's word in lower case.
- `reason` is CP-8's Reason cell.
- `earlier` and `current` each carry the run, its as-of date, the assessment and its CP-2 source.
  The assessments and sources come from the pack entry, never from the row.
- `source` names CP-8, the hash of the handoff the build read, and the line of the row.
- The key is omitted when the pack has no entry. Earlier publications are unchanged.
- The build reads the row with the same reader the check uses. Two failures publish differently.
  - The CP-8 handoff is readable and its register fails any K15 rule, a readable row with a
    refused Reason included. The record says `not_assessed` with the fixed reason
    `CP-8's Credit Direction comparison could not be read.`, the line is null, and the build
    records one issue. The two views are kept. The comparison is withheld, not guessed.
  - The CP-8 handoff no longer has the hash the build holds, or cannot be read. No verdict is
    published for the run, this record included. The run's comparison carries a problem naming
    the handoff, and the build records it.

**5. Gauge marker.** On the Risk score gauges of the credit analysis page, the Credit Direction
tile shows `<view> · vs <earlier as-of date>` only when all of these hold
([`publishedReport.ts`](../../web/src/pages/connected/publishedReport.ts),
[`RiskScoreGauges.tsx`](../../web/src/pages/connected/report/RiskScoreGauges.tsx)):

- the run pair validates by the existing check (`comparisonForRun`);
- the record's state is `comparable`, each side names a run and an as-of date, and its source
  names CP-8 with a hash and a line;
- the record names that pair, by run and by as-of date on both sides;
- both assessments are written;
- the record's current side is the CP-2 handoff on the page (same hash) and its assessment is the
  view the tile shows;
- the run's selected CP-8 handoff has no parse error, has the record's hash, and the record's
  line resolves in it, as a heading, a block or a table row.

When shown, the tile carries a second trace control that opens the selected CP-8 handoff at the
record's line. Publication supplies that line as the register row's (part 4). The gauge checks
that the line resolves and the fields it needs to select the marker. It does not check that the
line is that row, the Reason, or the earlier side's source. In every other case the tile is as
for a run with no comparison: the CP-2 view, its basis and one trace control. The gauge reads no
register and no prose.

## D402. CP-8 writes the comparability

Whether two Credit Direction views were formed the same way is analysis. CP-8 writes it in its
handoff. The pack producer supplies the two views and compares nothing. Delivery does not compute
the state: the build copies CP-8's word and the gauge tests it.

This changes CP-8's instructions. A run launched after this change that has a pinned earlier run
and a CP-2 handoff is asked for one more table. CP-2's prompt, contract and output do not change.
CP-8 stays optional to the run: if its handoff is not accepted, the run is delivered without it
and the gauge shows no marker.

## D403. Merged on labelled synthetic fixtures

The change is accepted on synthetic fixtures. The tests written for it carry the word `synthetic`
in their names ([`test_changes_direction.py`](../../tests/test_changes_direction.py),
[`test_cp8_direction_reservation.py`](../../tests/test_cp8_direction_reservation.py),
[`test_update_library.py`](../../tests/test_update_library.py),
[`RiskScoreGauges.direction.test.tsx`](../../web/src/pages/connected/report/RiskScoreGauges.direction.test.tsx)).

No retained paid CP-8 response is claimed. No code gates the marker on one: publication and the
gauge do not look at how a run was executed, and the synthetic comparable case publishes a
`comparable` record. The outstanding evidence is a CP-8 response from an owner-approved paid run
consumed by the library. Until it exists a marker on a real issuer run is unproven. The safe
default is part 5: the marker is withheld whenever any of its checks fails. A valid `comparable`
record is not enough. The marker is also withheld when the run pair fails validation or the
selected CP-8 handoff has a parse error. The `VERIFICATION.md` entry for this change states its
scope as synthetic.

## D404. A pathway change is never `Comparable`

When the two runs are of different pathways, CP-8 writes `Not comparable`, or `Not assessed`.
`Not assessed` is required whenever either view is missing (K15e), across pathways as within one.
`Comparable` is refused (K15f), and CP-8's method says the same. The history ruling says a change
of pathway qualifies a comparison. The marker has no room for a qualifier, so it is withheld.

## D407. An unreadable scorecard gets one fixed sentence in the pack entry

When a run's CP-2 scorecard cannot be parsed, that side of the entry has a null view and the gap
`The credit scorecard could not be read.` The parser's own diagnostic is not copied into the
entry. This amends the design, which copied it.

- The side's digest still identifies the original handoff bytes.
- The parser still produces its diagnostic for other consumers, including the history's
  `scorecard_gap`.
- The entry still tells apart four gaps: no CP-2 handoff, no credit assessment table, Credit
  Direction written as `Not assessed`, and an unreadable scorecard.

The reason is the launch reservation below. A diagnostic echoes the cell it refuses and has no
length limit, so no allowance sized from it is a bound. A fixed sentence makes the largest entry
known before CP-2 has written anything.

The reservation rule below depends on this decision. Without the fixed sentence the allowance is
not a bound.

## Launch reservation

CP-8's first-call hold is computed at launch, before CP-2 has written its handoff. The rule:

- **The allowance is the largest possible entry for the pinned prior.** The prior side is sized
  from the pinned prior's actual CP-2 handoff, or its absence. The current side is sized at its
  largest fixed outcome, the missing-table gap, with the full width of a SHA-256 digest
  (`credit_direction_reservation_bytes` in [`changes.py`](../../src/deploy_workflow/changes.py)).
  With D407 no accepted CP-2 handoff can produce a larger entry.
- **When it applies.** The plan carries the flag and CP-2 is planned in this run. It applies on
  both launch routes: a frozen history and a single earlier run
  (`_projected_pack_bytes` in [`cpos_launch.py`](../../src/deploy_workflow/owners/cpos_launch.py)).
- **Plans without the flag reserve exactly what they did before.** Their allowance is zero and
  their pack is built without the entry, byte for byte as before.
- **No cap or price constant changes.** The allowance and the longer CP-8 instructions feed the
  existing hold. When CP-8's hold exceeds the cap, a new launch is planned again without CP-8 and
  its note says so. A frozen launch (a held manifest or an approved history) is refused.

The guarantee covers the bytes of the `credit_direction` entry. A history launch adds the
allowance to a pack projected from the immediate prior's handoffs, as under the history ruling.
A legacy pair (one earlier run, no frozen history) projects no pack: it adds only the allowance
to its existing estimate of CP-8's first request.

## D385. Capital structure is placed by structured columns only

Recorded here because it was ruled in the same integration and for the same cause: a view decided
from text written for display. On the capital structure view
([`CapitalStructureView.tsx`](../../web/src/pages/connected/report/CapitalStructureView.tsx)):

- The named Reported, Issuer-Adjusted and Covenant EBITDA columns are filled only from a unique
  handoff column with an exact supported header.
- Every other multiple is drawn as written, on its own row under its written header, with its
  written basis, its period where written and its own trace.
- Basis prose and facility-name matching decide nothing: not a column, not whether a row is
  drawn, not the Principal figure. A chart Amount is never shown as Principal.
- Rows are drawn in written order, grouped by where they were written (the facility register,
  the debt stack).

The earlier answer key that placed a multiple under a named column from its basis sentence is
superseded.

## How this relates to other records

- **[CP-8 comparison history](2026-11-30-cp8-history.md).** This record adds one register and one
  published record to what CP-8 writes. Selection of priors, the 25-run window, pins, `--prior`
  and the trajectory are unchanged. Resume is unchanged except for the refusal in part 1: an
  existing run folder from before this change with a pinned prior. D404 applies that ruling's
  sentence on pathway changes to this one comparison.
- **`AGENTS.md` delivery exceptions.** None is added. Delivery adds no analysis here. The marker
  selects three written values: CP-2's view, the earlier run's as-of date from the pack, and
  CP-8's `Comparable`. The equality tests in part 5 are selection guards, not arithmetic. The
  date is drawn in compact notation under the third exception
  ([redo review](2026-11-30-redo-review.md)). Source references stay in the trace controls.
- **Caps and paid runs.** The caps in `AGENTS.md` and the separate approval of a paid run are
  unchanged.
