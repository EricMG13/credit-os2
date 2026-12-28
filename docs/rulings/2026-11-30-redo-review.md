# Redo review: display rules, fixed layouts, and the Coverage, Evidence and Library redesigns

by: user
date: 2026-11-30

This is a decision record. It does not lift the paid-run pause and carries no `lifts:` or
`configs:` line. No provider was called in writing it. The owner reviewed 62 screenshots of the
application at `origin/main` `98050ac` (folder `~/Desktop/redo`, taken from a local preview of a
synthetic Northbridge run, a retained TransDigm test assembly and eight partial swarm runs) and
answered one question at a time. Each decision below was put to the owner as a recommendation and
answered "approved", "yes", "agreed" or with the change quoted. The wording of each rule is the
recording session's; the approvals and the quoted words are the owner's. It approves the rules,
not a build: the spec and plan are `docs/superpowers/specs/2026-11-30-redo-redesign.md` and
`docs/superpowers/plans/2026-11-30-redo-redesign.md`.

## What it replaces

| Earlier rule | Where | Replaced by |
|---|---|---|
| A figure and its period are drawn as the module wrote them | `AGENTS.md` delivery bullet; `2026-11-24-coverage-page.md`; web tests that require `FY2024 / 2024-09-30` and unrounded digits | D-1, D-18: display notation only. The written value stays in the trace drawer and on Evidence |
| One top bar holds the areas | `DESIGN.md` "Shell" (2026-11-25) | D-47: a left panel that collapses, and a slim top bar |
| "Not: Pie or donut" | `DESIGN.md` "Choosing the form" | D-28: a donut for a single-period mix only |
| Coverage's closed list of five computations; periods matched as written; no fitted curve; no composite; no live feed | `2026-11-26-coverage-analytics.md` | D-8 to D-13 |
| Consequential limitations are placed inline beside the judgement (`OD-03`) | `DESIGN.md` "Gaps" | D-19, D-20, D-22: in the source pane, signalled by the icon |
| Figures are set in Geist Mono | `DESIGN.md` "Type" | D-24: tabular numerals in the text face |
| Motion is for live run state only | `DESIGN.md` "Motion" | D-27: one draw-in when a figure first appears |
| Red is never used for a finding | `DESIGN.md` "Tokens" | D-20, D-33, D-42, D-43 |
| A module page draws the sections its handoff holds | built behaviour | D-38, D-49: a fixed layout per module |

Asked whether the new decisions replace the first three rows, the owner answered "51 - yes". The
Coverage row was approved amendment by amendment (D-8 to D-13) and the last row as D-49. The rows
on inline limitations, the type face of figures, motion and the uses of red follow from decisions
the owner approved (D-19, D-22, D-24, D-27, D-33, D-43) but were not put as separate questions;
they are listed so the owner can strike any of them.

## App-wide display rules

- **D-1 Period notation.** Owner: "Remove double dates and this format for charts and metrics
  like FY2024 / 2024-09-30, in general. just use conventions like FY24, Sep-24, Q3, Q3-24, LTM
  Q3-24, YTD, PYTD, H2-24, QoQ, YoY, bps. … if you dont use formats like this you cannot compare
  data properly, and use more space than required. note quaters to date can differ for issuers
  reporting (q3 no 30/09/2024 could any other date, issuer reporting will specify)." Labels:
  `FY24`, `FY25E`, `Q3-24`, `H1-24`, `9M-24`, `LTM Q3-24`, `YTD`, `PYTD`, `PF LTM`, `Sep-24` for a
  balance date, `FY30+` for later years; changes as `YoY`, `QoQ`, `bps`, `pp`, `CAGR`.
- **D-2 One label, issuer's own period.** A label is the issuer's fiscal period. Cross-issuer
  views group by the calendar quarter the period ends in, read from the issuer's reported end
  date; the end month is added (`Q3-24 · Jun-24`) where the label alone would mislead. The exact
  date is drawn only in the trace drawer and on Evidence.
- **D-18 Rounding.** Screens draw `x` to 2 decimal places, `%` to 1, money as whole millions with
  thousands separators; a change in a percentage is in `bps`. The written value stays in the trace
  drawer.
- **D-19 Short basis.** Owner: "these sections need to be short throughout the app. this
  information provided is important and should always be retrievable, but visually ruins the
  design shape. they could be included in the source pane, with icon changing colour to highligt
  gaps, limitations etc." A figure carries a period and one basis tag (Reported, Adjusted,
  Covenant, PF, RR). A pro forma figure is a second value on the tile. Explanation is in the
  source pane.
- **D-20 Source icon.** One icon, four states by priority: gap (red), limitation (amber), note
  (blue), source only (grey). Each state has its own shape, accessible label and count. The pane
  reads findings, limitations, basis, source references, in that order.
- **D-21 Section contents.** A module's section menu is a sticky list of one-to-three-word labels
  with the current section marked and the icon state beside a section that has a gap or
  limitation. Owner: "also fits my prior prompt about ruin design shape and layout with
  information about what isnt there."
- **D-22 What is not there.** A missing value is `–` with the icon red and the reason in the pane.
  Rows whose every value is missing collapse to one line that opens. Chart notes move to the
  chart's pane. A module's limitations are a count in its header and a list on Evidence. An empty
  card is hidden.
- **D-24 Spacing.** One standard in `DESIGN.md`: a 4 px grid; table rows 40 px, 32 px compact;
  card padding 16 px; 24 px between cards, 40 px between sections; line height at least 1.5 and
  lines of about 72 characters; figures tabular, right-aligned, not monospaced. Owner, on the
  first table mock: "like the design but spacing is bad hard to see."
- **D-27 When a visual.** Owner: "cannot be distracting. key is deciding when charts and visuals
  can convey the same information faster, better and present trends and connections than blocks
  of text. or present shaping text to better show connections." Components come from the sources
  `DESIGN.md` lists. Motion is one draw-in when a figure first appears, off under reduced motion.
  The owner approves a mock-up of the look before it is applied.
- **D-33, D-42, D-43 Colour.** Owner: "only qualitative opposites (ex pros and cons), finance use
  red for declining and gren for positive, but this primarily for numerical trends."; "blue and
  red only applies to models and forecast"; "only from warm to hot - anything lower no colour".
  1. Qualitative opposites (pros and cons, supports and pressures, consensual to coercive): blue
     and red.
  2. A number that moved, outside models and Forecast: green better, red worse, by the direction
     table in `DESIGN.md`; grey where there is no direction.
  3. Models and Forecast: a signed figure (growth, margin change, a delta) is blue when positive
     and red when negative.
  4. Credit temperature: a tint behind the figure in the warm and hot bands only, by the table in
     the spec; an admin may edit the bands.
- **D-38 Handoffs are a data source.** Owner: "main issues are some information is useful but
  packed into a single column and hard to understand what is trying to show. handoffs only hold
  information for audit and inter-module communication. the user does not want looks likfe for
  like renders of the markdown. they are just a source of information and data. prsenting that
  information cleary and easy way is important." A cell that holds several facts is drawn as
  separate fields; where a reader cannot split it reliably the module writes a typed field.
- **D-49 Fixed layout per module.** Asked why the synthetic issuer and TransDigm looked like two
  designs (the page followed the shape of each handoff), the owner approved: every module page and
  report view has fixed slots filled from typed fields, with readers for older handoffs. An empty
  slot is `–` with the red icon. A section no slot uses is under Records and Evidence's Audit tab.

## Navigation and Library

- **D-46** The "Highlight source icons" switch is removed. "Earlier runs" becomes a run switcher
  beside the report title with "Compare with…", which opens Changes.
- **D-47** Owner: "use left side auot collapse panel". A 56 px rail (Coverage, Library, Signal,
  Runs) that opens on hover or focus and can be pinned; Account & settings, Help, the account
  menu and the Admin section at its foot; search, Start run and Notifications in a slim top bar.
- **D-48** Library is the report shelf: one compact row per issuer with its runs nested, next
  event, news count and Open; no metric tiles; "View in Coverage"; one preview notice per page.

## Coverage (D-3 to D-17)

- **D-3** Owner: "everything about coverage is wrong and poorly desgined. the entore section
  needs to be redone. apply this every image related to them."
- **D-4** Owner: "is supposed to be a combination analytics dashboard and research analysis
  platform. with more functions then just A and B. it can be used a means for looking credit to
  look at from library. a reader would like use the data collected from coverage as the first
  place they would looking in the app. eg if im looking for issuers rated BB or lower, in
  technology, 350 3-yr DM and how to compare with other issuers, who are above or below metrics
  and trends. and can see that easily. i can click the issuers name and go to their report? is
  there any news related to the issuer in signal?" Coverage is the application's first screen.
- **D-5, D-6, D-8 Market data.** Owner: "use suggestion - but change from refreshing RV for every
  run to every hour. admin should have cotrol over this, the user should not see this." Source: a
  Bloomberg Excel file a desk PC saves to a path the admin sets (owner: "a"). The application
  reads it on the admin's interval, 60 minutes by default. A failed read keeps the last data.
  Readers see only an "as of" time and a stale mark. This is a third source for Coverage beside
  handoffs and a run's own RV book: drawn as the file gives it, labelled "Market data" with the
  time read, never overwriting a module's figure. Ratings entered at run start are the dated
  fallback. A run's RV book stays with that run's report. The Bloomberg API may replace the file
  later behind the same reader.
- **D-7 Page.** One page: saved screens, an "as of" time and search on top; a filter rail (rating,
  sector, tenor bucket, DM, spread, yield, fundamentals, trend, pathway or state, recent news);
  results as Grid, Scatter or Trend; a side panel on a row with the issuer's figures against the
  group, its nearest peers, its latest three Signal stories and Open report. The issuer's name
  opens its report everywhere.
- **D-9 Fitted line.** The scatter may draw one ordinary least-squares line when five or more
  issuers are plotted, labelled "fitted line, computed" with its R² and count; a point's distance
  is in bps, worded "above line" or "below line". Off until the reader turns it on.
- **D-10 Comparable periods.** Two issuers' periods are one group when they are the same kind
  (FY, LTM, quarter, half, nine months) and end in the same calendar quarter by each issuer's
  Period table. An issuer whose end date is not stated is left out with that reason. The header
  says when end months differ within the quarter.
- **D-11 Ratings.** Owner: "both composite and each agency"; later, "each agency gets a column".
  The composite is the index rule (middle of three, lower of two, the one), labelled computed;
  Moody's, S&P and Fitch are columns as written with their dates; a filter may use the composite
  or one agency; `NR` is a filter value.
- **D-12 Trend words.** "better", "worse", "no change", by measure and by YoY or QoQ, with the
  direction table deciding; "up" and "down" with no colour where there is no direction. Never
  improving, deteriorating, cheap or rich.
- **D-13 Shading.** A fundamental is shaded by its distance from the median of the filtered
  issuers in the same period group. DM, spread and yield are compared only within the same
  seniority, tenor bucket, composite rating bucket, currency and measure. A group of fewer than
  three is not shaded, and the tooltip names the group.
- **D-14 Peers.** The three nearest peers are those the issuer's Peer benchmark names that are in
  Coverage; otherwise same sector, then same rating bucket, then closest net leverage in the same
  period group, labelled computed. Fewer than three is said. Owner: "consider there many data
  points from the methodology for comparison."
- **D-15 Typed Coverage data.** Each module writes a typed "Coverage data" table (the list is in
  the spec), checked at acceptance. An older run shows "not in this run" in those cells.
- **D-16 Saved screens.** Personal by default; the owner of a screen may share it; an admin may
  mark a shared screen a desk default. A screen may notify in the application when an issuer
  enters or leaves it, when a watched figure crosses a level, or on a new Signal story.
- **D-17 Signal.** A Signal issuer is linked to a Library issuer by CIK, then ticker, then an
  exact name or alias; the rest go to an admin list, and an admin may link or unlink in settings.
  The News column shows the seven-day count and a mark for a rating action or filing.

## Report pages

- **D-18** Downside is one scenario table, a column per case. **D-35** Its cases use one severity
  scale; each panel marks the covenant level and the module's break points, and each bar its
  distance to the nearest line. Forecast's "What breaks" uses the same lines.
- **D-23** Margins and KPIs is a table: `FY23 | FY24 | Δ YoY` in bps with a small bar. A dumbbell
  is used only when the change can be seen at the chart's scale.
- **D-25** Restated leverage is a ladder: Reported, Adjusted, Quality-adjusted, with EBITDA,
  leverage and the difference from reported, on bars from zero.
- **D-26, D-29** The flow figures are one two-lane diagram (supports credit, pressures credit),
  each node once, the line style showing the kind of evidence. Ownership and legal entities are
  one corporate and debt structure chart with the debt beside the entity that issued it. Owner:
  "design is very flat and boring for what should be a visual."
- **D-28** Owner: "one period mixes such as revenue and KPIs mixes, end markets etc are present
  as pie charts. look a real company lender presentations, OMs, annual and quarterly reports for
  references." A single-period mix is a donut with labels on the chart; change over time is bars.
- **D-30** Issuer history is a capital-allocation timeline: the last 24 months to scale, older
  events behind an axis break, an icon by kind, size by amount, an LTM totals strip.
- **D-31** Strengths and weaknesses are ranked and mirrored, each with Why and Credit effect on
  separate lines and one linked figure.
- **D-32** Overview's leverage, cover and headroom card and its metric tiles become one credit
  gauges strip; no figure is drawn twice on the page. Owner: "this can be better presented
  visually."
- **D-34** Each prose paragraph opens with a lead of at most 15 words that the module writes; the
  page shows the lead, which opens to the paragraph. Outlook is a strip by horizon. Contrary
  evidence is "Against the view" and "What would change it". Prose that repeats a structured
  figure on the page is behind "Read the module's text".
- **D-36** One assumptions grid for the model and Forecast: years across, drivers down with their
  units, the base value and the other cases only where they differ.
- **D-37** Relative value is a comparables table with a column per agency, the issuer's
  instrument pinned as the reference, peers and benchmarks apart, the difference in bps as a bar,
  and a DM-against-maturity scatter.
- **D-39** Liability-management paths are a feasibility by likelihood grid; paths not assessed
  are one row beneath.
- **D-40** Covenants are a ladder of the tests on one scale and a basket table. Asked whether
  Financial foundation's reported leverage may be marked against Legal & covenants' tests,
  labelled as not the tested ratio, the owner answered "yes".
- **D-41** Owner: "main issue include large block of text uder a chart. hard to understand,
  missing growth rates, margins, which should be blue for positive and red for negative. missing
  (could be missing from just this case): credit metrics, business units revenues, cogs (net
  margin, not all companies report cogs as cogs), gross profit, opex, EBIT, DA, EBITDA, add backs,
  and cash proxy - call it FCF. use colour as a signal for credit metrics (temperature scale,
  highly levered = red = 7.0x, IC = <2.0x etc)." Forecast is a model in the lender layout, and
  uses of cash is a sources and uses waterfall by year.

## Evidence

- **D-44** Owner: "entire thing should be redone to hard to navigate and use or understanding".
  Gap severity is a typed field with four values (Critical, Material, Minor, Scope limit); an
  older run's words are mapped to one of them and shown as written in the pane.
- **D-45** Four tabs: Trust, Find a figure, What's missing, Audit (handoffs, hashes and checks,
  closed by default).

## Delivery

- **D-50** The owner confirmed the replaced rules above.
- **D-51** Owner: "wrote plans and specs, split work across new sol 6.2 xhigh sessions, with this
  session as coordinator and PR reviewer."

## Applied by the recording session, for the owner to redirect

- A-1 A negative amount is in parentheses in a table or grid and carries a minus sign elsewhere.
- A-2 Rounding is half-up on the written decimal text. A figure that is not zero and rounds to
  zero is drawn `<0.1%` (or the unit's smallest step), so a written zero stays distinct.
- A-3 Money stays in whole millions; the page does not switch to billions on its own.
- A-4 A quarter label carries the issuer's fiscal year (`Q3-24` is the third quarter of FY24).
- A-5 Tenor buckets are under 3 years, 3 to 5 years, over 5 years, from the market file's
  maturity and its read time.
- A-6 Rating buckets are BBB and above, BB, B, CCC and below, NR.

## The `AGENTS.md` change this needs

Sentence added to the delivery bullet, after the second exception: "A third exception
(`docs/rulings/2026-11-30-redo-review.md`): outside Evidence and the trace drawer, delivery may
draw a period in compact notation and round a figure for display, the written value kept in the
trace drawer; a module page has a fixed layout whatever the shape of its handoff; Coverage may
also read the admin's market file, group periods by the calendar quarter they end in, and draw a
composite rating and one fitted line, each labelled computed; and Legal & covenants may mark
Financial foundation's reported leverage against its tests, labelled as not the tested ratio."

## Evidence scope

Decisions were taken on screenshots of a synthetic run, a retained TransDigm test assembly on
FY2024 evidence (USD 0, not a delivery) and partial swarm runs. No decision was tested on a
completed live report. The typed module output (D-15, D-34, D-38, D-41, D-44) needs new runs;
paid execution stays a separate, explicit action.

## Amendment, 2026-12-04: the flow figures of D-26 and D-29 (owner decisions D202, D212)

D-26 and D-29 made the flow figures "one two-lane diagram (supports credit, pressures credit)".
Two owner decisions taken in the quality loop replace the two lanes. Each quoted line is the
option the owner chose. The behaviour stated is what the named local branch does; neither branch
was merged to `main` when this was written. It is display only.

- **D202, the stress map (Downside).** Owner: "One neutral lane unless the handoff states a side;
  re-key the two tests that assert both headings". Branch `ql/fix-high-stress-lanes`: the Stress
  flow figure draws the map in one lane headed "Stress paths". The "Supports credit" and
  "Pressures credit" headings and the sentence "No supporting paths in this stress map." are no
  longer drawn. Of the two tests the quoted line names, the row of
  `web/src/pages/connected/report/leads/draws.test.tsx` is D202's: it asserted both headings and
  asserts the one heading and the absence of the two. The other, in `cp1a.test.tsx`, is re-keyed
  on the D212 branch.
- **D212, the operating model (Business).** Owner: "Yes: one neutral lane unless the handoff states
  a side". Branch `ql/fix-medium-operating-flow`: "Operating model to credit" draws its paths in
  one lane headed "Operating paths", and no relationship wording is read to place a path on a
  side or to keep it out. The row of `web/src/pages/connected/report/leads/cp1a.test.tsx` that
  read the two lanes reads the one.
- On both branches the map a handoff writes has no field that states a side, so every run draws
  the neutral lane. Drawing sides for a handoff that states one is decided, and is not built on
  either branch.

The rest of D-26 and D-29 stands: each node once, the line style showing the kind of evidence,
and the corporate and debt structure chart.
