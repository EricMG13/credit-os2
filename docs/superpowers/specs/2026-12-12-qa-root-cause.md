# QA root-cause programme: checks that test what they report, and a Codex host harness to prove it

Status: revision 3 (owner rulings D665 to D670, coordinator rulings D-C1 to D-C16 and the `/advisor` findings of `.superpowers/sdd/cp6-qa-audit/ADVISOR-1.md` applied); awaiting owner approval with the plan
[`docs/superpowers/plans/2026-12-12-qa-root-cause.md`](../plans/2026-12-12-qa-root-cause.md).
Decision record: `docs/rulings/2026-12-12-qa-root-cause.md`, written in slice S0.
Base: `origin/main` at `53b6b4bbb`. The audit read `876f6f195`; `git diff 876f6f195 origin/main -- src docs/reuse` is empty, so every cited line holds.
Evidence: `.superpowers/sdd/cp6-qa-audit/` (`report.html`, `reports/*.md`, `BRIEF-2-patterns.md`), the fault key `~/cos-live/cp5-hybrid-trial/fault-key.md` (K1 to K22) and the CP-6 reading list `trial/reading/v2/CP-6.md` (55 items).

## Outcome

On the TransDigm deep run as of 2024-09-30, every acceptance review reported no issues and no method check disagreed, yet 22 statements were wrong against the filings. Four further audits (instructions at HEAD, a Sol 6.2 run, 11 runs on other issuers, a scan of 70 runs) show the same machinery in current code: checks that record agreement they did not test, instructions that hide or contradict their own rules, and three places where Python reads a module's figure differently from the module.

After this programme:

- a check records "agreed" only when it compared a value;
- a module is told its rules in text it can see, and its gate is enforced by the engine;
- the Forecast page shows the path the forecast module wrote;
- the issuer library shows a Blocked module as Blocked and a posture as the posture written;
- the fixes are proven by running every module through a Codex host session, at no API charge, and by reading the result in a real browser.

It changes no cost cap, authorises no paid issuer run and selects no new method file.

## Who reads what

| Persona | Where | What changes for them |
| :--- | :--- | :--- |
| Portfolio manager, committee member | Issuer library | Blocked shown as Blocked; a call band with the written posture, or withheld with a reason; a Forecast that equals the module's tables; a proposed recommendation marked "to review" when its capping scores are contradicted; a note when a module's context was summarised |
| Analyst, reviewer | Evidence page, trace drawer | Check status "present" kept apart from "agreed"; the model that wrote each handoff; document dates |
| Module (a model) | Its instructions and tools | Visible rules, no contradictory stop line, a search tool that says what it matches, a notice when a producer is Blocked |
| Coordinator, owner | Driver log, `VERIFICATION.md` | Each live run scored against the frozen keys, per slice and per issuer |

## Root causes

| Pattern | Root cause in current code | Slice |
| :--- | :--- | :--- |
| P1 upstream conclusion not carried | No acceptance check that a required producer is cited; the re-anchor rule sits in an HTML comment (`cpos_launch_methods.py:274` keeps comment lines) and demands a `run_id` no handoff carries (`REF_CP-4_STEPS.md:46`); CP-2G's method lists its producers CP-2, CP-2A and CP-2D as consumers (audit A1) | S4, S5 |
| P2 hidden or contradictory rules | 54 rule comments in 12 modules; "Missing/Blocked … stop" in 16 methods against `TRANSPORT_RULES`; `PRESENCE_RULE` (`cpos_launch_prompts.py:281-286`) names a gate register the scope list cuts; CP-4's transport text (`method_scripts_cp4.py:55`) requires a Compliant / At threshold / Breached label on every T4C.4 row (cp3d F3) | S5 |
| P3 basis mismatch | No basis rule in CP-2A, CP-2D, CP-3C, CP-6 or CP-2's scorecard; CP-2A T2DS.5 cut | S5 |
| P4 false "not supplied" | `cpos.py:1912-1915` compares a retained answer's self-declared `source_hashes` with the current set; `RetainedHandoff` (`cpos.py:143`) records no origin | S3 |
| P5 literal search read as absence | `handoff.py:1823-1847` escapes the whole query as one phrase and stops at 20 hits; the tool text (`handoff.py:458-462`) says neither | S2 |
| P6 agreement not tested | `method_scripts_completeness.py:283` records column presence as "agreed"; `_gap_row` (`:185-196`) lets one gap cell void a register's column check | S4 |
| P7 required registers cut | `CPOS_REGISTER_SCOPE.md`: 41 cut across 11 modules | S5 |
| P8 module passes its own gate | `registry.py:112-121` says a required producer blocks its consumer; the run loop never acts on a Blocked producer | S5 (notice), S4 |
| P9 Python reads a module value differently | `cp2g.py:514-520` applies `rate_increase` to CP-2G's forward interest (1,525.1) though the module stated it over CP-2A's base (1,158); `cpos_facilities.py:105-114` ignores maturity; `cp2g.py` holds undrawn flat; `recommendation.py:35` floors scored before CP-2D and CP-3C run | S6, S7 |
| P10 compaction not disclosed | `cpos.py:773-795` keeps a note only; `copilot.py:53` `TOKEN_LIMITS` names `gpt-6.1-sol` alone | S2, S3 |
| P11 delivery misstates state | `markdown_delivery.py:390` `status="candidate"`; `cp6_committee.py:153` four values; `cpos_launch.py:1080-1082` scope from config | S8 |
| P12 arithmetic hygiene | Model faults; found by the per-module audit | S9 |

## Owner decisions (2026-12-12, recorded as given; not reopened)

| ID | Decision |
| :--- | :--- |
| D653 | CP-5: hybrid (per-module audit after each module + one cross-module CP-5) behind a pathway flag; a limitation the audited module declared is never graded a fault; default stays end-of-run until a Codex re-test shows ≥80% precision of criticals. |
| D656 | Register scope: restore the 14 tied to confirmed faults (CP-2A T2DS.5; CP-3 T3.1, T3.4, T3B.2, T3B.5; CP-2G T2H.1, T2H.2, T2H.9; CP-5 T5.2, T5.4–T5.8) by default; ALSO run one Codex test case with all 41 restored to compare (quality and tokens). Needs an amending ruling file. |
| D659 | Forecast: CP-2G states per facility repaid / refinanced / expires; Python follows it (also for undrawn availability after expiry); acceptance compares every published row (debt, cash, interest, FCF, leverage) between the module's tables and Python's figures. |
| D660 | Credit Score floors: keep CP-2's scores; add a check that flags a CP-2 Liquidity or Maturity profile score contradicted by CP-2D runway or CP-3C maturities, and label the proposed recommendation "to review". |
| D661 | Blocked upstream: engine adds a Blocked-producer notice quoting the consumer's own gate; acceptance refuses a consumer that neither restricts the dependent work nor declares Blocked. |
| D665 | "Add a small ledger slice first that admits Sol ultrafast (writers and xhigh review), then dispatch as you routed". Built as slice S0b. |
| D666 | "Liquidity Strong/Good with CP-2D runway <12 months; Maturity Strong/Good with CP-3C maturities within 24 months above CP-2D's liquidity". The contradiction rule of D660. |
| D667 | "Yes: add a ninth exception line in AGENTS.md citing the new ruling (label + count-and-link marker, no other module's text drawn)". Written in S0. |
| D668 | "Yes, for this historical TDG case and the second issuer's retained inputs only; nothing else leaves the machine". The data rule for Codex host runs. |
| D669 | "also test using luna vs sol for per model cp-5" and "also compare luna at high effort". The per-module audit stage of the S9 re-test runs in three arms; the route choice for that stage goes to the owner with the numbers. |
| D670 | "TDG deep_credit_assessment; Caesars earnings_update (10-K, Q2 10-Q, release); ARCC covenant_refinancing (10-K + legal captures)". Three test issuers: baselines on all three before any fix, finals on all three. D668's data rule extends to these three issuers' inputs. It replaces "ARCC or Ford Otosan". |

D656 covers 14 register ids (D-C4); the ruling file lists the 14.

## Choices applied by the coordinator (reversible; redirect by ID)

| ID | Choice |
| :--- | :--- |
| D-A1 | `search_source`: the tool text states that the query is matched as one literal phrase, case-insensitive, at most 20 excerpts in page order. On "no hits" for a query of two or more words the tool runs a tokenised all-words page search and returns those pages marked `all words on page, not as a phrase`. CP-DR and CP-NEWS may record "unresolved" only after both searches. |
| D-A2 | Replay: a manifest whose sources include a retained answer's own sha is refused. `RetainedHandoff` records the origin request's source set, read from the origin request file, and that set is compared; self-declared hashes prove nothing. |
| D-A3 | Checks: a presence-only check is recorded "present", never "agreed". One gap cell no longer voids a register's column check. The false "removed N sourced value" alert is fixed. |
| D-A4 | `rate_increase` is defined as the increase over CP-2G's own forward cash interest (base and check: D-C5). The repair text "restate … from Python's computation" (`cpos_launch.py:3318-3326`) is removed. |
| D-A5 | Compaction: a module whose context was summarised is refused or disclosed, in its handoff's limitations and in delivery. `gpt-6.2-sol` is added to `TOKEN_LIMITS` from measured metadata only. |
| D-A6 | Upstream carry check: every required producer except CP-0 is cited in at least one Basis line; a Blocked producer's status is named in Limitations. |
| D-A7 | Instructions: (a) the upstream re-anchor rule is visible text, not a comment; (b) "Missing/Blocked → stop" in 16 methods is replaced by the corrected line; (c) a basis rule for ratios and thresholds in CP-2A, CP-2D, CP-3C, CP-6 and CP-2's scorecard; (d) a Blocked module's gate register is exempt from scope cuts; (e) CP-2A "Connection notes" are not sent; (f) CP-4's EDGAR instruction matches its tools; (g) methods stop naming upstreams that cannot be routed or that are inverted (D-C12). |
| D-A8 | Delivery: (a) module status from the handoff, Blocked shown Blocked, never "candidate"; (b) delivery accepts every posture value the CP-6 method defines (D-C1); (c) the call band is withheld with a reason when there is no canonical posture line; (d) module pages flag downstream audit findings; (e) the scope line names the model that wrote each handoff; (f) Sources "Document date" is filled when the document states it. |
| D-A9 | Dropped from this programme by D-C2. It read: a pre-launch check refuses campaign instructions that contain answer-key values. |
| D-A10 | Method files under `docs/reuse/selected-methods/skills/` keep their bytes and manifest hashes. Every instruction change is made where the block is sent (`cpos_launch_methods.py`, `cpos_launch_prompts.py`), as `trim_method` already does, the route ruling `2026-12-06-cp2a-downside-designation.md` took ("a change to its prompt and not its method"). `CPOS_REGISTER_SCOPE.md` is project-written and is edited. |
| D-A11 | Each new acceptance check runs only on instructions that carry its contract marker (the pattern of `Cash conversion contract G29 v1`). A retained run resumed on old instructions is judged as it was. |
| D-A12 | Host mode covers every module of the run's pathway. CP-DR and CP-NEWS get no web tool in a host session and record gaps as a live run does with web lookup off. `--prior` is accepted, so the Changes page can be proven. The seven-module set `layer1-cp2` stays. |
| D-A13 | D-A8(d) draws a marker only: a count by severity and a link to the Validation & review page. It draws none of CP-5's sentences on another module's page, because `AGENTS.md` says text written for another module is drawn nowhere. D667 records it, with D660's label, as the ninth exception in `AGENTS.md`. |
| D-A14 | A host run's writer is what the launching session declares (`--host-writer`), shown as "declared by the host session". The launcher cannot observe it. |
| D-C1 | Delivery accepts every value the CP-6 method defines: the six sizing postures and the eight action-bias values. An unknown value withholds the call with a stated reason, never "pending". |
| D-C2 | D-A9 (campaign pre-launch check) is dropped: the campaign files were hand-written outside the repository and no launcher exists. It is parked in the end batch. S10 is the end batch of Lows only. |
| D-C3 | Final-run pass rule: every K-fault whose cause a slice fixed is absent; a fresh reviewer's sampled audit finds no new High or Medium; the CP-6 reading score is at or above the B0 baseline on the 55-item list; the scan signatures for fixed causes (carry 0-cite, presence counted as agreed, forecast row mismatch) are zero. |
| D-C4 | D656 covers 14 register ids; "14" is stated everywhere. |
| D-C5 | (H1) CP-2G's forecast inputs block carries `rate_increase`, restated over CP-2G's own forward cash interest, and `rate_increase_base`, the forward cash interest it used. Acceptance checks that (1 + `rate_increase`) × `rate_increase_base` equals CP-2A's stressed interest within rounding, and that the base equals CP-2G's forward interest operand. This amends `docs/rulings/2026-12-06-cp2a-downside-designation.md`; S0 names it as amended. |
| D-C6 | (H2) D668 is enforced, not stated: the driver refuses a bundle file outside the run's pinned set, and check L1 scans each call's Codex `--json` events for any file path outside the bundle and fails the run. `-s read-only` stops writes, not reads. |
| D-C7 | (H3) S1 extends `HOST_READING` to every tool a host session lacks: `search_source`, `calculate`, `read_pages`, `web_search` and any other the built-instruction dump names (`sec_efts_search` and `signal_search` are named at `cpos_launch_prompts.py:425`). One key row per tool. |
| D-C8 | (M4) S9 owns the re-test harness, with model, effort and tier set per stage. Frozen handoffs are fed as stage inputs, not through launcher replay, so the replay refusal of S3 does not apply. Live-test Codex calls are test runs, not dispatches: they run outside the dev ledger and are logged in the run record with requested and observed model and tier. |
| D-C9 | (M5) The driver logs token and compaction events from `--json`; check L5 fails a call whose context Codex compacted. |
| D-C10 | (M7) The visible re-anchor wording drops `run_id`: no handoff carries it. It keeps the datapoints and the period. |
| D-C11 | (M6, M8) Missing key rows are added (plan). S5 depends on S2. S7 lands before S8. S3 owns no `cpos_launch*.py` file: the Blocked-producer notice moves to S5, which owns the instruction text it quotes, so the quoted gate sentence is the one S5 leaves. |
| D-C12 | (M9) Into S5: CP-2G's instructions name CP-2, CP-2A and CP-2D as producers and tell it to use CP-2D's bridge (A1); CP-4's transport no longer forces a compliance label on incurrence and stress rows, which may read `Not tested: <reason>` (cp3d F3, a prompt cause). |
| D-C13 | (M10, M11) S7 has a fixture-backed `proof:connected` capture showing the label. The 41-register variant is generated by S1's driver into the run folder at test time and is never merged. |
| D-C14 | (M12, Lows) S0b is restated against `tools/dev_ledger.py:649-690` and the attempt role at `:915`. S6 adds `mutmut` (pre-approved) to the dev dependencies and `uv.lock`; mutation also runs on the sensitive files of S0b, S3 and S9. Tiers are written with the ledger's ids everywhere (`default`, which the coordinator calls standard; `fast`; `ultrafast`); the driver maps `fast` to Codex `priority`. Each `VERIFICATION.md` write trims the oldest entries to stay under 1,000 lines. |
| D-C15 | Riskiest assumption (a Codex host session behaves as a live run does): B0 on TDG is also scored beside the retained live TDG handoffs of the Sol medium run on K1–K22, so host-against-live drift is measured, not assumed. |
| D-C16 | (D670) Ceiling: 14 host runs (11 planned, 3 kept for a rerun after a driver or Codex failure only), 1,100 Codex host calls, ten days. Expected values for Caesars and ARCC are written from the filings by a reviewer who did not build the fixes, and frozen before that issuer's B0 output is read. |

## Contracts

Each contract names its owner file. Exact signatures and answer keys are in the plan.

### Search (S2, `model/handoff.py`)

`search_source` returns phrase hits as today. When there are none and the query has two or more words, it returns up to 20 pages on which every word appears, first line `no phrase match; pages with all words:`. One word, or no page with all words: `no hits`, as today. A word is a run of letters, digits or one of `.,%$` inside digits, compared case-insensitively. Nothing else about the tool changes.

### Replay (S3, `owners/cpos.py`)

- Refused, nothing written: a manifest in which any `sources` entry has the sha256 of a retained answer (`cpos_retained_self_source: <module>`).
- `RetainedHandoff.origin_sources`: the origin request's source names and hashes, taken from the origin request file by the launcher, never typed by a caller. A replay is accepted only when, for every source name the origin request held, the current hash is the same, and the current run adds no source. A difference is `cpos_retained_sources: <module>: <names>`.
- A manifest without `origin_sources` is refused for a new run. A finished folder is still read, so nothing delivered becomes unreadable.

### Blocked producer (S5 engine notice, S4 acceptance)

- When a required producer's accepted handoff states `module_status: Blocked`, the consumer's request carries one notice, built by Python: the producer's title, its status, and the consumer's own gate sentence quoted from its built instructions as S5 leaves them (D-C11). No gate sentence found: the notice says so and quotes nothing.
- Acceptance refuses a consumer that received the notice and neither declares `module_status: Blocked` nor names the producer's status in `### Limitations`.
- Not changed: `registry.py`'s edge rules, and CP-4's source gate.

### Compaction and token limits (S2 executor, S3 run loop, S8 delivery)

- Live runs. A module whose answer was written after its context was summarised is disclosed: one Python-written limitation line in the delivered module and one line on its module page. It is never silent. Refusal (the run stops before the call) applies when the first prompt's estimate exceeds the model's limit less the output reserve.
- `TOKEN_LIMITS["gpt-6.2-sol"]` is the `tokenLimit` read from retained raw bodies of a Sol 6.2 run, cited in the comment as the 6.1 value is. If no retained body carries it, the entry is not added and the guard refuses an unknown model's oversized prompt by the lowest known limit. No guessed number.
- Host runs (D-C9). Codex compacts without telling the launcher. The driver reads the `--json` events, logs tokens and any compaction per call, and L5 fails a compacted call; the run is not scored on that module.

### Checks (S4, `method_scripts_completeness.py`, `credit_os/evidence.py`, `prose_checks.py`, new `owners/cpos_launch_carry.py`)

- Status vocabulary gains `present`. Evidence counts it apart from `agreed`.
- A gap cell voids its own row, not the register's columns.
- `lost_values` does not report a value still written in the new draft.
- Carry check (D-A6), on marked instructions only: for each required producer other than CP-0, at least one `Basis:` line names it. The line naming a Blocked producer's status is exempt from the repeated-limitation rule (`prose_checks.py:561`).

### Instructions and register scope (S5)

- `trim_method` gains a table of exact replacements, each applied only where its source text is found exactly once, otherwise `ValueError` at prepare (the `for_host` rule). No silent miss.
- The corrected stop line: `Missing, Blocked or mismatched upstream: restrict only the work that depends on it, state the gap, infer nothing.` It agrees with `TRANSPORT_RULES`.
- The visible re-anchor rule (D-C10): `Upstream re-anchor: at this gate, re-read the upstream module outputs this module consumes and restate the exact datapoints and period used. If a required upstream value is absent or its period differs from this run, mark [Insufficient Information], gate the dependent step, and do not re-derive the value.`
- Basis rule (one paragraph, five modules): every ratio or threshold names its EBITDA basis (reported, issuer-defined, or the agreement's defined term), gross or net, and the date basis; a comparison with a covenant level uses the agreement's basis or states that it cannot.
- `CPOS_REGISTER_SCOPE.md` restores D656's registers and exempts gate registers of a Blocked module.
- Upstreams (D-A7(g), D-C12): no module's instructions name as an upstream a module the registry does not route to it. CP-2G's name CP-2, CP-2A and CP-2D as producers and say to take the EBITDA-to-cash bridge from CP-2D's handoff.
- CP-4 (D-C12): a T4C.4 row that is not a tested maintenance covenant with a stated level may read `Not tested: <reason>`; the label is still owed on tested rows.
- CP-DR and CP-NEWS write "unresolved" only after both searches of S2 return nothing, so S5 depends on S2.
- S5 also builds the Blocked-producer notice (above), in a new small module with one wiring line where instructions are assembled (`cpos_launch.py:1405`).

### Forecast (S6, money)

- CP-2G's forecast inputs name, per facility, one of `repaid`, `refinanced`, `expires`, with the date. Python's schedule repays a `repaid` facility at maturity, carries a `refinanced` one, and removes an `expires` facility's undrawn amount from the year after expiry.
- `rate_increase` scales CP-2G's forward cash interest once (D-A4). The inputs block carries `rate_increase` and `rate_increase_base` (D-C5). Acceptance refuses the handoff when the base is absent, when it differs from the forward interest Python schedules for that year, or when (1 + `rate_increase`) × base differs from CP-2A's stressed interest by more than one unit in the last place CP-2A states. TDG: CP-2A's stressed interest is 1,554.0 (1,158 × 1.3420); CP-2G's forward interest is 1,525.1; the restated increase is 0.01895, not 0.3420.
- Acceptance compares every published row with the module's tables (debt, cash, interest, FCF, total and net leverage, base and downside, each year) to one unit in the last place the module states. A difference sends the handoff back naming the rows. No instruction tells the module to copy Python.
- The existing documented fail-opens of `_downside_issues` stay, logged, and each withholds the forecast in delivery.

### Credit Score cross-check (S7, money)

CP-2's scores are kept. A Python check compares CP-2's Liquidity and Maturity profile scores with CP-2D's written runway and CP-3C's written maturities under D666's rule: a Liquidity score of Strong or Good is contradicted when CP-2D writes a runway under 12 months; a Maturity profile score of Strong or Good is contradicted when CP-3C writes maturities inside 24 months above CP-2D's written liquidity. A contradiction labels the proposed recommendation `proposed · to review` and shows the two figures used. No score is changed and no recommendation is recomputed.

### Delivery (S8)

Module status is read from the handoff's front matter. The call band accepts every value the CP-6 method defines (D-C1): the six sizing postures (`Include`, `Avoid`, `Resize-Reduce`, `Resize-Increase`, `Maintain-Hold`, `Requires More Work`) and the eight action-bias values (`Avoid`, `Watchlist`, `Starter Position`, `Core Hold`, `Add / Increase`, `Reduce / Trim`, `Exit`, `Requires More Work`). With no canonical posture line, or an unknown value, the call is withheld with the reason shown, never "pending". The rest is D-A8, D-A13 and D-A14.

### Ledger admission (S0b, D665; restated on `53b6b4bbb`, D-C14)

On the base, `valid_route` (`tools/dev_ledger.py:649-661`) refuses a route whose `service_tier` is `fast` or `ultrafast` when the model is Astra or the effort is `xhigh`; `admissible_route` (`:664-671`) refuses every tier other than `default`; `writer_route` (`:674-684`) requires an admissible route. S0b changes these three for `gpt-6.2-sol` with `service_tier` `ultrafast` only: valid and admissible at `medium`, `high` and `xhigh`; a writer route at `medium` and `high`, never `xhigh`. The ledger has no reviewer-route function: the role is the attempt's `role` (`builder` or `reviewer`, `:915`), and `dev_dispatch.py:739-743` asks `writer_route` for a builder and `admissible_route` otherwise. So "reviewer at `xhigh`" means admissible and not a writer route. Unchanged: every other model and tier, the metered policy (`:501` excludes Sol), and `dev_dispatch.py`.

### CP-5 hybrid (S9, D653)

A pathway flag, off by default, adds a per-module audit after each analytical module and keeps one cross-module CP-5 that reads those audits. Both carry the rule that a limitation the audited module declared is never graded a fault. With the flag on, each audit runs directly after its module and before the next module starts; a resumed run does not repeat an accepted audit; an audit has the module's three attempts; and the audits' estimates count inside the pathway's existing cap, the run being refused at planning when they do not fit. The flag becomes the default only by a later owner ruling on the re-test result.

Re-test harness (D-C8), owned by S9: `tools/qa_cp5_retest.py` takes a model, effort and tier per stage, reads the frozen handoffs as stage input files (no launcher replay, so S3's refusal does not apply), calls Codex through the driver's call function, and writes a run record with requested and observed model, effort and tier per call. These calls are test runs outside the dev ledger.

Re-test arms (D669), per-module stage only, on the same handoffs, prompts, bundle and fault key: `gpt-6.2-sol` at `medium` (`ultrafast`); `gpt-6-luna` at `medium`; `gpt-6-luna` at `high`. Luna runs on tier `fast` (the driver sends Codex `priority`). The cross-module stage runs on Sol for every arm. Two readers who do not know the model score each arm by the `cp5-hybrid-trial` method: recall on K1–K22, precision of criticals under the declared-limitation rule, tokens and wall time. The report says which arms meet D653's ≥80%; the owner chooses the route.

### Codex host harness (S1)

- `--config host` accepts every module of the pathway (D-A12), for the three pathways of D670. `HOST_READING` names every tool the host lacks and what to do instead (D-C7); a module whose host instructions still name an absent tool fails at prepare. All other host rules of `docs/superpowers/specs/2026-12-03-host-mode-port.md` stand: one module at a time, three attempts, the unchanged checker, no provider call, exit 3 with a request block. Amended 2026-12-16 (D1173, `docs/rulings/2026-12-16-host-mode-parallel.md`), from the merge SHA of the single combined PR recorded there: one module at a time by default (2 at once by default from the same merge, that ruling's P6, D1313, owner, 2026-12-17), up to `MAX_MODULE_WIDTH` with `--parallel-modules N` or `CREDIT_OS_PARALLEL_MODULES`.
- `tools/host_codex_driver.py` answers each request block with
  `XLOOP_CHILD=1 codex exec -m gpt-6.2-sol -c model_reasoning_effort=<medium|high> -c service_tier="ultrafast" -s read-only --skip-git-repo-check --ephemeral --json -C <bundle> -o <answer> -`
  and relaunches until delivery. Model, effort and tier are driver options, for D669's arms; the command above is the default. `--tier` takes the ledger's ids: `default` sends no tier, `fast` sends `priority`, `ultrafast` sends `ultrafast`.
- The bundle holds the request block and the named method, source and handoff files, outside the run folder. A named file outside the run's pinned set stops the driver before any call (D-C6). The driver keeps each call's `--json` events beside its log; `--check-events` fails when an event names a file path outside the bundle.
- `--restore-all-registers` (C41, D-C13): the driver writes a scope file with no cut into the new run folder and passes it to the host launcher; the repository's `CPOS_REGISTER_SCOPE.md` is not changed, and a live launch refuses the option.
- The driver writes only the printed `Answer:` path. A failed or empty Codex reply stops the driver; it never writes a placeholder answer. It logs, per call, module, attempt, requested and observed model, effort and tier, tokens in and out, compaction events and wall time, outside the run folder (D-C9).
- Subscription only: no API key is read, and the engine makes no provider call.

## Live testing and browser validation

| Run | When | Case | Scored against |
| :--- | :--- | :--- | :--- |
| B0-TDG, B0-CZR, B0-ARCC | After S1, on base code | The three cases below | TDG: K1–K22 (Fixed / Repeats / Not applicable, as audit B scored), the CP-6 55-item list, pattern signatures, and the retained live Sol medium handoffs on K1–K22 (D-C15). Caesars, ARCC: the issuer's expected-values key and pattern signatures |
| R-n | After each slice that changes module output: S4, S5, S6, S9 | TDG | Same as B0-TDG, compared with it |
| C41 | With S5 | TDG, all 41 registers restored by the driver | Quality and tokens against R-S5 (D656) |
| P5 re-test | With S9 | The frozen bundle `~/cos-live/cp5-hybrid-trial/bundle`, three arms (D669) | Per arm: found of 22; precision of criticals, target ≥80% (D653); tokens; wall time |
| F-TDG, F-CZR, F-ARCC | After the last slice | The three cases | All of the above, each against its own B0 |

| Case (D670) | Pathway | Sources (read-only predecessor folders, copied into the run bundle) |
| :--- | :--- | :--- |
| TransDigm, as of 2024-09-30 | `deep_credit_assessment` | As the audited run pinned them |
| Caesars | `earnings_update` | `~/Documents/final-workflow/cases/czr-2026q2-earnings-update/documents/`: `CZR_FY2025_10K.txt`, `CZR_Q2_2026_10Q.txt`, `CZR_Q2_2026_Earnings_Release.txt` |
| ARCC | `covenant_refinancing` | `~/Documents/final-workflow/runs/arcc-2024-001/sources/`: `ARCC-FY2024-10K.pdf` and the legal captures (`legal-web-captures.json`, `legal-retrieval.json`) |

Expected values for Caesars and ARCC (D-C16): a reviewer who did not build the fixes writes, from the filings alone, at least 30 values per issuer (statement figures with period and unit, each debt facility with amount and maturity, covenant levels and tested ratios where the filing states them), each with file, page or line and the exact text. The key is frozen before that issuer's B0 output is read. A figure the run does not write is a gap, not a fault; a figure that differs is a fault.

Every run goes in a new folder under `~/cos-live/qa-root-cause/`. No historical run folder is written.

Data rule (D668, extended by D670): Codex host calls may be sent the inputs of these three cases only. Nothing else leaves the machine: the driver refuses a bundle file outside the run's pinned sources, method block and handoffs, and L1 fails a run whose Codex events name any other path (D-C6).

Pass rule for the finals (D-C3). F-TDG: every K-fault whose cause a slice fixed is absent (K3, K6, K9, K20; K2 and K7 by offline test); CP-6 scores at or above B0 on the 55-item list. F-CZR and F-ARCC: no value of the issuer's key is contradicted, and the count of key values written correctly is at or above B0's. All three: a fresh reviewer's sampled audit finds no new High or Medium; the scan counts for carry 0-cite, presence counted as agreed and forecast row mismatch are zero; no call was compacted.

Every analyst-visible slice (S4, S5, S6, S7, S8, S9) is proven in a real browser on the candidate build with `npm --prefix web run proof:connected`: Overview, Changes, Modules, Forecast, Evidence and Deliverables drawn from the Codex run's handoffs, asserted against the examples below, with the Impeccable critique and `docs/design/web-interface-checklist.md`. S7's label is proven on a fixture run built to trip D666, because no test issuer is known to trip it (D-C13). Missing proof leaves the slice built, not done.

## Acceptance examples

Written from the audit's evidence, independent of the code under change. The plan gives each as a test.

1. Search: a page holding `cumulative total` and, a line later, `return … Aerospace & Defense Select Index`. Query `cumulative total return Aerospace Index` today returns `no hits`; after S2 it returns that page under `no phrase match; pages with all words:`.
2. Replay: the LQD shape, a manifest whose sources include the retained CP-3 answer's own sha, is refused. The TDG shape, an origin request of 6 sources replayed into a run that adds `TDG market quotes 2024-09-30.md`, is refused naming that file.
3. Checks: a register with every declared column and no recomputed value is recorded `present`. Sol 6.2 run: 272 of 435 "agreed" become `present`.
4. Forecast, double count: the module's FY2025 downside is interest 1,554.0, cover 2.16x, FCF 614.4, closing cash 2,434.4, net leverage 6.66x. Python today publishes 2,046.74, 1.64x, 121.56, 1,941.56, 6.81x (1,525.1 × 1.3420). After S6 the retained answer as written (0.3420, no base) is rejected naming those rows; the same answer with the increase restated as 0.01895 over base 1,525.1 publishes the module's rows.
5. Forecast, maturity: the 487 receivables facility is `repaid` on 2025-07-11. Published FY2025 debt is 24,306, not 24,793; FY2027 downside cash 3,042, not 3,477; downside gross leverage 7.38x, not 7.53x. Undrawn availability after its expiry is not 1,006.
6. Blocked: a consumer of a Blocked Market-implied risk handoff that neither restricts nor declares Blocked is refused. The library shows that module as Blocked, and the call band is not "Assessment pending" for that reason.
7. Call band: a CP-6 handoff with `Final Sizing Posture: Requires More Work.` shows "Requires More Work". With no posture line, or a value the method does not define, the band reads withheld, with the reason; it never reads "pending".
8. Carry: a CP-6 handoff that cites Fundamental credit in 0 of 26 Basis lines is refused, naming the producer.
9. Instructions: the built instructions of all 22 modules hold no rule inside an HTML comment that the visible text lacks, and none holds the old stop line.
10. Scope: CP-3's built instructions no longer forbid T3B.2; a Blocked CP-3 may write T3.1.
11. Live: the three finals meet the pass rule D-C3; where the pathway runs the forecast, the Forecast page equals CP-2G's tables on every row; on TDG, CP-6 cites Fundamental credit.
12. Data rule: a request block naming a source outside the pinned set stops the driver before Codex is called; a call whose events show a read of a path outside the bundle fails L1.

## What does not change

- Method file bytes and `manifest.json` hashes (D-A10). The paid-run rules, caps and rulings in `AGENTS.md`.
- A live run's instructions and manifest, except the text changes named above; each is diffed in review.
- CP-2's scores and the recommendation table (D660). The registry's edges.
- A delivered run: its folder still verifies and draws.

## Prior art

Searched this repository: `cpos_launch_host.py` (host mode, seven modules), `tools/dev_dispatch.py` (`--client codex`, service tiers), `tools/swarm/` (absent; deferred in the host-mode plan), the trial folders' `run1.sh` and `build_stage2.py` under `~/cos-live/cp5-hybrid-trial/` (Codex with shell access, outside the launcher). Decision: repurpose host mode and add a driver. Public GitHub was not searched: this is a change inside existing code. The other slices are fixes inside existing code and need no search.

## Limits

- Riskiest assumption: that a Codex host session behaves as a live run does. It has none of the live tools (`search_source`, `calculate`, `read_pages`, `web_search`), compacts its context by its own rule, is another model route, and each arm is one run. Mitigation (D-C15): B0-TDG is scored beside the retained live Sol medium handoffs on K1–K22 and the drift is reported; it is measured on one issuer and one run.
- S2's search and live compaction contracts are proven by offline tests only; no host run exercises them.
- A host run's handoffs are new answers by another model. K1–K22 and the 55-item list were written for the retained answers, so a "Fixed" may be the model, not the fix. B0 on base code is the control for that, with one run per arm: an observation, not a measured difference. The Caesars and ARCC keys are new and smaller than the TDG keys.
- Host runs are labelled "Host session · no independent QA" and are not live model success under `AGENTS.md`.
- `method_scripts_cp4.py:128-165` still records agreement on subtraction and sign only; S4's `present` rule covers it only where no value is recomputed.
- Not in this programme: the campaign pre-launch check (D-C2, end batch); routing CP-2E to CP-2A, CP-2G and CP-3 (K8); a check that reconciles `## Calculations` rows with tool results; a comparison of figures with cited pages. Recorded for the owner.
- K1, K4, K10–K15, K17–K19, K21 and K22 are model faults. Nothing here prevents them; S9's audit is meant to find them.

## Open questions

One, for the owner. `dev_dispatch.py:747` already requires `--service-tier ultrafast` for Sol, and that flag is separate from the route's `service_tier` field the ledger checks. If the base admits Sol dispatched `ultrafast` on a route whose field is `default` (writer `medium`/`high`, reviewer `xhigh`), S0b changes nothing needed and D665 is met without it. Pre-flight step 2 settles which; S0b is built only if the base refuses.

Not verified: no host run of a module beyond CP-2 has been made, and none on `earnings_update` or `covenant_refinancing`; the module lists of those two pathways, whether either runs CP-2G, and the as-of dates of the Caesars and ARCC cases (set at pre-flight); which ARCC files count as "legal captures" beyond the two named; that `codex exec` accepts the listed flags, the `ultrafast` and `priority` tiers and both models on this account; that Codex `--json` events carry file paths read, token counts and a compaction event (D-C6 and D-C9 rest on it; if they do not, L1 and L5 cannot pass and the runs stop for the owner); where the launcher reads the scope file, so how `--restore-all-registers` reaches it; that a Sol 6.2 raw body with `tokenLimit` is retained; the near-limit event the audit cites (`first_prompt_near_limit`) was not found by name in `src/`; the origin request files of older retained runs still exist for D-A2; the counts of 16 methods and 54 comments are the audit's; D656's 14 ids were checked against `CPOS_REGISTER_SCOPE.md` only for four modules; the shape of `rate_increase` in the inputs block (one figure or one per year) and that 1,158 is CP-2A's base as the advisor read it; CP-4's transport text was located (`method_scripts_cp4.py:55`), not read in full; whether a Blocked notice can ride in the request without changing pinned instruction hashes; the ledger functions were read at `53b6b4bbb`, not exercised by a dispatch; that `AGENTS.md`, at its 200-line cap, takes the ninth exception inside the existing bullet; token use and wall time of a host run; the retained live Sol medium TDG handoffs were not opened; public GitHub was not searched.
