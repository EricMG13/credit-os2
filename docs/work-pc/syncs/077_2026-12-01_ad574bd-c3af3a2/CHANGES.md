# Changes for the work PC

From `ad574bdba9ce` (the version the work PC last adapted) to `c3af3a275179` (2026-12-01T02:01:36Z). 4554 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

| Item | Before | After |
|---|---|---|
| dependencies | pydantic==2.14.1, pypdf==6.21.2, openpyxl==3.1.5, github-copilot-sdk==1.0.28, issuer-library | pydantic==2.14.1, pypdf==6.21.2, openpyxl==3.1.5, github-copilot-sdk==1.0.28, msal==1.39.0 |

### uv.lock installed versions (direct and transitive)

| Item | Before | After |
|---|---|---|
| cffi | (absent) | 2.1.1 |
| charset-normalizer | (absent) | 3.5.3 |
| cryptography | (absent) | 50.0.2 |
| issuer-library | 0.1.0 | (removed) |
| msal | (absent) | 1.39.0 |
| pycparser | (absent) | 3.12 |
| pyjwt | (absent) | 2.15.1 |
| pypdfium2 | (absent) | 5.15.2 |
| requests | (absent) | 2.34.2 |
| urllib3 | (absent) | 2.8.0 |

## Changes merged to main (oldest first)

- `e02928e0` 2026-11-15 Base unified credit-os2 on RBOT-HTML and retain prototype history
- `b271d90d` 2026-11-15 Unify the RBOT-HTML workflow in the existing React interface
- `3f78f4fd` 2026-11-16 Unify Credit OS reporting on RBOT-HTML 256101a with verified evidence links (Merge pull request #1 from EricMG13/codex/rbot-react)
- `63d7edd2` 2026-11-16 Improve connected report loading and source performance (Merge pull request #2 from EricMG13/codex/connected-performance)
- `24531dae` 2026-11-16 Update RBOT-HTML backend to be953752 and adapt Credit OS integration (Merge pull request #4 from EricMG13/codex/rbot-backend-be953752)
- `ed26598a` 2026-11-16 Add a Run activity section to the connected interface (Merge pull request #3 from EricMG13/claude/run-activity-section-81a806)
- `c88773d8` 2026-11-16 Resolve six frontend audit findings while preserving Credit OS design (Merge pull request #5 from EricMG13/codex/fallow-six-cleanup)
- `76ed9dde` 2026-11-16 Start a run: four steps and one plain review (Merge pull request #6 from EricMG13/claude/start-run-a-four-steps)
- `2ae5f8e0` 2026-11-16 docs: verification record, product record and brief for the four-step Start flow (Merge pull request #7 from EricMG13/claude/start-run-docs-record)
- `8c4abeb7` 2026-11-16 docs: plan for the Start flow's remaining pull requests (Merge pull request #8 from EricMG13/claude/start-run-plan-b-d)
- `9056dbb0` 2026-11-16 Report reader: move record tables to Evidence, visible traces, cleaner charts and wayfinding (Merge pull request #9 from EricMG13/claude/fable-reviewers-critique-b4de59)
- `8868f96d` 2026-11-16 Start a run: group readiness limits into decisions (1 of 2) (Merge pull request #11 from EricMG13/claude/start-run-b1-limit-groups)
- `915b0f79` 2026-11-16 Start a run: limits as grouped decisions on the review (2 of 2) (Merge pull request #12 from EricMG13/claude/start-run-b-limit-decisions)
- `52f798f8` 2026-11-16 Issuer calendar: year strip over a year-grouped list, with category toggles (Merge pull request #10 from EricMG13/claude/calendar-compact-strip)
- `446a0e84` 2026-11-16 Verification record: Start a run limits as grouped decisions (#11, #12) (Merge pull request #14 from EricMG13/claude/pr-review-merge-46e9d6)
- `7fcff960` 2026-11-16 Reader: plain module names, CP-1's own lead and labels, confidence score (Merge pull request #13 from EricMG13/claude/frontend-credit-os-review-7449a3)
- `05911300` 2026-11-16 Verification record: reader plain module names, CP-1 lead, confidence score (#13) (Merge pull request #15 from EricMG13/claude/verification-13)
- `8bbb74ab` 2026-11-16 Issuer calendar: one shape per category, category word visible in each row (Merge pull request #16 from EricMG13/claude/calendar-category-shapes)
- `f41ab956` 2026-11-16 Start a run: state before Submit that the research module searches the web (Merge pull request #17 from EricMG13/claude/start-web-search-statement)
- `32260ab1` 2026-11-16 Reader: CP-8 limitations ledger on Changes; passages in fixed order with gaps (Merge pull request #18 from EricMG13/claude/reader-2a-ledger-passages)
- `a7fd48ad` 2026-11-16 Verification record: calendar shapes (#16), web-search statement (#17), reader 2a (#18) (Merge pull request #19 from EricMG13/claude/verification-16-17-18)
- `fe0ee6d3` 2026-11-16 Browser proof: update two assertions that predate the merged reader (Merge pull request #22 from EricMG13/claude/proof-forecast-every-scenario)
- `b18d6a7c` 2026-11-16 Start a run: typed row editor (PR C, part 1) (Merge pull request #20 from EricMG13/claude/start-run-c1-row-editor)
- `bbb5b3dd` 2026-11-16 Reader and Start: one rule for module codes on screen (Merge pull request #23 from EricMG13/claude/module-codes-one-rule)
- `ab661d8d` 2026-11-16 Start a run: context as typed rows (PR C, part 2) (Merge pull request #21 from EricMG13/claude/start-run-c2-rows-in-page)
- `c0ed25c8` 2026-11-16 Verification record: module codes (#23), typed rows (#20, #21), proof on merged main (Merge pull request #24 from EricMG13/claude/verification-23-prc)
- `1748db76` 2026-11-16 Reader Overview: one bottom line per module and the run's limitations (Merge pull request #25 from EricMG13/claude/reader-2b-overview)
- `5df9c29b` 2026-11-16 Reader: unnamed module brackets keep their attribution; the Changes page states no-comparison in plain words (Merge pull request #26 from EricMG13/claude/reader-codes-followup)
- `aa01456d` 2026-11-16 Verification record: reader Overview (#25), module brackets and Changes note (#26) (Merge pull request #27 from EricMG13/claude/verification-25-26)
- `a9a9420b` 2026-11-16 Wayfinding test: wait up to 5 s for the first render (Merge pull request #28 from EricMG13/claude/wayfinding-test-wait)
- `7e2724b8` 2026-11-16 Final audit: stage briefs and cloud launch prompt (Merge pull request #29 from EricMG13/claude/app-final-audit-review-76d0da)
- `8c76c434` 2026-11-16 Start a run: errors on their fields (PR D, part 1) (Merge pull request #31 from EricMG13/claude/start-run-d1-field-errors)
- `4be1e30d` 2026-11-16 Start a run: focus, announcements and readiness (PR D, part 2) (Merge pull request #30 from EricMG13/claude/start-run-d2-focus-readiness)
- `403d65d5` 2026-11-16 Verification record: Start PR D (#31, #30), audit briefs (#29), wayfinding test wait (#28) (Merge pull request #32 from EricMG13/claude/verification-prd-28-29)
- `3c96a3a2` 2026-11-16 Final audit: the app works entirely offline (ruling R8) (Merge pull request #33 from EricMG13/claude/audit-offline-rule)
- `94110a54` 2026-11-16 Run activity: list runs that ended without a report (Merge pull request #34 from EricMG13/claude/run-activity-ended-runs)
- `e70380c5` 2026-11-16 Run activity: no absolute path in a run's reason; an unreadable record no longer fails the list (Merge pull request #36 from EricMG13/claude/run-reasons-and-bad-records)
- `85292995` 2026-11-16 Reader: company band, one money format, gray links, year-on-year comparator and colour signals (Merge pull request #37 from EricMG13/claude/reports-formatting-updates-cfb43a)
- `d6282d80` 2026-11-16 Final audit: lead coordinator and sub-sessions (Merge pull request #35 from EricMG13/claude/audit-sub-sessions)
- `de41f139` 2026-11-16 Reader: judge revenue and adjusted EBITDA, not cash; drop the Undrawn card; note when the ratings module differs (Merge pull request #38 from EricMG13/claude/reports-formatting-updates-cfb43a)
- `82f0fceb` 2026-11-16 Keep the library and the scheduler working beside an unreadable run record (Merge pull request #39 from EricMG13/claude/bad-run-record-tolerance)
- `a438cb9f` 2026-11-16 Teams run cards and the analyst's name (resolved onto main) (Merge pull request #40 from EricMG13/claude/teams-cards-on-main)
- `a3c49780` 2026-11-16 Start pages: route the new name refusal and give tests and the proof a valid name (Merge pull request #41 from EricMG13/claude/legacy-start-page-name)
- `a89353cd` 2026-11-16 Start a run: leave out modules that will refuse, fields in place of JSON, no raw data shown (Merge pull request #42 from EricMG13/claude/module-removal-pathways-1d072a)
- `0bca1822` 2026-11-16 Earnings Update runs CP-1A (Merge pull request #43 from EricMG13/claude/earnings-update-cp1a)
- `39f1803f` 2026-11-17 A run works in the currency its source files report in (PR 2) (Merge pull request #49 from EricMG13/claude/reporting-currency)
- `d64bdf81` 2026-11-17 CP-4 acceptance enforces its source gate (Merge pull request #45 from EricMG13/claude/stoic-ritchie-c2ewq1)
- `4f8a375a` 2026-11-17 Prose figures are backed only by stated table values (Merge pull request #47 from EricMG13/claude/confident-wozniak-sk2z8o)
- `6469726d` 2026-11-17 Proof declares a synthetic executed agreement so CP-4 passes its source gate (Merge pull request #53 from EricMG13/claude/proof-cp4-gate)
- `284081c8` 2026-11-17 Module routine repairs: upload names keep their extension; page table cells separated (Merge pull request #50 from EricMG13/claude/module-routine-repairs)
- `859b3ae1` 2026-11-17 CP-DR may read finance.yahoo.com (owner, 2026-11-17) (Merge pull request #52 from EricMG13/claude/cpdr-yahoo-allowlist)
- `92f015ad` 2026-11-17 Review sheet shows every input Submit sends, in plain words (PR 3) (Merge pull request #51 from EricMG13/claude/review-sheet-every-input)
- `414ff016` 2026-11-17 VERIFICATION.md: entries for #34, #36, #39 and #52 (Merge pull request #55 from EricMG13/claude/verification-entries)
- `2b881075` 2026-11-17 Read run state once from event log; handle delivered runs (Merge pull request #54 from EricMG13/claude/jolly-gauss-0erxtn)
- `1acebff6` 2026-11-17 Complete the Credit OS 2 final audit (Merge pull request #60 from EricMG13/audit/final-repairs)
- `b2b23601` 2026-11-17 Fix post-audit findings in the Credit OS app (Merge pull request #61 from EricMG13/codex/connected)
- `bbef9800` 2026-11-18 Redesign Forecast comparison and show module confidence (Merge pull request #62 from EricMG13/codex/forecast-review)
- `82d782a4` 2026-11-18 Resolve Fallow complexity warnings in connected reports and intake (Merge pull request #63 from EricMG13/codex/fallow-forecast-cleanup)
- `bcc00302` 2026-11-18 Refine the desktop Credit OS workflow (Merge pull request #64 from EricMG13/codex/impeccable-screen-refinement)
- `c1439225` 2026-11-18 Fix desktop workflow review findings (Merge pull request #65 from EricMG13/codex/desktop-review-followup)
- `2e488751` 2026-11-18 Route Credit OS through Copilot CLI (Merge pull request #66 from EricMG13/codex/copilot-core-integrated)
- `df16f96f` 2026-11-18 Read each source and the publication once; check the connected app on PRs (Merge pull request #67 from EricMG13/claude/epic-johnson-oc2fn4)
- `51d142ca` 2026-11-18 Fix review findings from #67; cache fonts, cut imports, reuse publication work (Merge pull request #69 from EricMG13/claude/epic-johnson-oc2fn4)
- `13b7d43b` 2026-11-18 Draw connected pages sooner and stop redrawing the report on unrelated changes (Merge pull request #70 from EricMG13/claude/epic-johnson-oc2fn4)
- `f6cfe841` 2026-11-24 Fix forecast case identity and streamline connected views (Merge pull request #72 from EricMG13/codex/performance-fixes-main)
- `96bd0ef3` 2026-11-24 Let CP-OS run independent modules at once, as an opt-in (default off) (Merge pull request #71 from EricMG13/claude/epic-johnson-oc2fn4)
- `d4bc442e` 2026-11-24 Rewrite PRODUCT.md and add DESIGN.md for the frontend redesign
- `5493abb0` 2026-11-24 Record the chosen design direction and tokens in DESIGN.md
- `7555dd9c` 2026-11-24 Apply the new theme tokens and rebuild the shell as a top bar
- `ca7defc9` 2026-11-24 Record the theme and shell fidelity check
- `2c6c53be` 2026-11-24 Work in progress: rebuild the report Overview as a bento
- `f6554219` 2026-11-24 Work in progress: segmented report navigation and bento tile primitives
- `c3ad8ab9` 2026-11-24 Work in progress: Overview limitations, pipeline and dates tiles
- `7a3a9b30` 2026-11-24 Work in progress: Overview call, figure and judgement tiles
- `05c66f7a` 2026-11-24 Add the screen and module map; add Overview structure and stress tiles
- `97ea9120` 2026-11-24 Merge main into the redesign branch: Coverage page and review fixes
- `12658389` 2026-11-24 Add the redesign implementation plan, shared kit and lead-visual contract
- `46c9f373` 2026-11-24 Record the redesign sessions and their branches in the plan
- `41ba9a78` 2026-11-24 Remove an unnecessary type assertion in the stage table
- `e72c25bd` 2026-11-24 Type the stage groups so the Other group fits without an assertion
- `5e6a8623` 2026-11-24 Record the reviewer model change in the redesign plan
- `ead118f4` 2026-11-25 Add a rendered browser check for redesigned screens and the three-round rule
- `c68a69ca` 2026-11-25 Merge the redesigned Run activity, Run progress and module pipeline
- `aaf5add3` 2026-11-25 Merge the redesigned Evidence page, search and trace drawer
- `88959fe5` 2026-11-25 Merge the redesigned Changes and Calendar pages
- `d097d0de` 2026-11-25 Merge the redesigned report header, Overview and History
- `af974d08` 2026-11-25 Merge the redesigned Library and Coverage pages
- `42e47fd2` 2026-11-25 Rendered check: do not measure the content of a closed disclosure
- `49483f31` 2026-11-25 Drop exports nothing imports in the Trend layout and Run activity parts
- `685b9d70` 2026-11-25 Rendered check: measure page height until it settles
- `a84ae66a` 2026-11-25 Top bar on a phone: one row, no sideways scroll
- `b9e786a3` 2026-11-25 Merge the redesigned Forecast page
- `255575c2` 2026-11-25 Merge the redesigned module page frame
- `936dd911` 2026-11-25 Type a lead's draws in the shared lead types
- `5bc0eb2e` 2026-11-25 Merge the redesigned module leads for sources, financials, validation and decision
- `fbc5846c` 2026-11-25 Reader wording: say output, not handoff, outside Evidence
- `7df3ce63` 2026-11-25 Module frame: always draw a drawing section the module wrote as prose
- `53e3ca6e` 2026-11-25 Trace control 32 px with a 44 px touch area; breadcrumb link a full target
- `4ff4ca0b` 2026-11-25 Merge the redesigned Start run
- `efd1d238` 2026-11-25 Merge the redesigned module leads for credit, structure and market
- `4dad8258` 2026-11-25 Event lane and portfolio targets full size; stacked stress titles fit
- `7b8cf40a` 2026-11-25 Plan the follow-on work the redesign cannot do in the frontend
- `c3b826dd` 2026-11-25 Design documents: DESIGN.md matches what was built; old brand tokens removed
- `c632e843` 2026-11-25 Module records by address; currency proof reads the redesigned pages
- `86471e18` 2026-11-25 Changes links draw in the link colour; class check skips test-only fixtures
- `3759f229` 2026-11-25 A records address with a malformed escape still draws the module
- `f7088423` 2026-11-25 Repair what the integration review found
- `948baae6` 2026-11-25 Record the redesign merge and the integration review in VERIFICATION.md
- `b40da32f` 2026-11-25 Event-lane marks keep a 32 px pointer area each
- `ac9e9cf5` 2026-11-25 VERIFICATION.md: final render check and gates results
- `aabbc140` 2026-11-25 Merge main into the redesign branch
- `e6aff0e5` 2026-11-25 Apply main's decision rule to the redesigned Overview, History and Library
- `bb5428ca` 2026-11-25 Decision rule: main's left-out limitations, wording and tests on the redesign
- `f805f13a` 2026-11-25 A specialist run's call leads with its purpose findings
- `259d4dc4` 2026-11-25 Record the merge with main; follow-on items it leaves open
- `4d5e9371` 2026-11-25 Repair what the final review found before merging
- `a7fbf352` 2026-11-25 Export PDF is a full phone target; merge results recorded
- `9331b6b9` 2026-11-25 Trim the oldest verification entry to stay under 1,000 lines
- `4aaec9d1` 2026-11-25 Restyle the Export PDF control and the PDF preview to the redesign
- `f6cebbd0` 2026-11-25 Layer 1 modules in Lite and Full; CP-DR in Lite; caps 20/30/50 (Merge pull request #79 from EricMG13/claude/busy-shannon-x4bwy3)
- `9e6c5867` 2026-11-25 PR 0: rulings, AGENTS.md amendments and methodology for deliverables and recommendations (Merge pull request #80 from EricMG13/claude/peaceful-curie-i7rcmq)
- `0b18fdbe` 2026-11-25 CP-2 credit scorecard: instructions, presence check, parser (PR 1 of the Credit Snapshot plan) (Merge pull request #81 from EricMG13/claude/gracious-newton-razc2t)
- `73912078` 2026-11-25 Charts show every supplied period in one order, periods on X (Merge pull request #82 from EricMG13/claude/intelligent-mccarthy-id4tfi)
- `92d3df60` 2026-11-25 Reference portfolios: intake, index holdings fetch, custom portfolio at the launcher (PR 3) (Merge pull request #84 from EricMG13/claude/cool-gates-o27q8z)
- `9ddf7ddb` 2026-11-25 Coordinator + sub-agent + /advisor setup for all sessions (Merge pull request #88 from EricMG13/claude/coordinator-sub-sessions-approach-42b984)
- `a35c03bc` 2026-11-25 Record cloud agent-loading result (Merge pull request #89 from EricMG13/claude/coordinator-sub-sessions-approach-42b984)
- `060ba52f` 2026-11-25 Minimal project settings: .env deny and per-edit lint hook (Merge pull request #90 from EricMG13/claude/minimal-project-settings)
- `9ed6589b` 2026-11-25 Rulings on the /advisor critique: AGENTS.md import, scope, review order (Merge pull request #91 from EricMG13/claude/advisor-rulings)
- `afb03e89` 2026-11-25 Record rtk hook vs auto mode fix (Merge pull request #92 from EricMG13/claude/rtk-ruling)
- `c3946f80` 2026-11-25 Name the design component sources (Merge pull request #94 from EricMG13/claude/design-sources)
- `51687adb` 2026-11-25 Turn prose rules into checks: repo-rules tests and gitleaks in CI (Merge pull request #95 from EricMG13/claude/prose-to-checks)
- `bc0a0259` 2026-11-25 PR 2: recommendation calculation (roll-up, table, valuation bands, limit caps) (Merge pull request #96 from EricMG13/claude/pr-2-recommendation-80b887)
- `6eb2c01c` 2026-11-25 Signal: React screens on the service, groups, digests, AI pass, issuers, filings, market post (Merge pull request #83 from EricMG13/claude/lucid-feynman-bvglyi)
- `f0718ad8` 2026-11-25 HTTP base: delete the parameters no service sets (Merge pull request #93 from EricMG13/claude/zealous-wright-h66pam)
- `5e4f9aee` 2026-11-25 Screen review, and the reader on a real TDG Deep replay: rendered failures and real-handoff reading fixed (Merge pull request #97 from EricMG13/claude/replay-render-fixes)
- `9f4a822e` 2026-11-25 Require a GitHub prior-art search before building anything new (Merge pull request #98 from EricMG13/claude/global-project-settings-refine-b10e99)
- `15d7699e` 2026-11-25 To-do list, registration passcode ruling, Signal fetch ruling and AI-pass amendment (Merge pull request #86 from EricMG13/claude/app-architecture-discussion-7j21c1)
- `151f8bf8` 2026-11-26 Instruction length: review, CP-4 trial, repeats removed from every method, reading notes (Merge pull request #85 from EricMG13/claude/inspiring-volta-ucshl2)
- `bf06af10` 2026-11-26 PR 4a: recommendation rests on the best result across instruments; Unrated against 'and below' is not read (Merge pull request #100 from EricMG13/claude/hungry-fermat-cc596c)
- `034190f6` 2026-11-26 Record the PR 4a verification (Merge pull request #101 from EricMG13/claude/verification-pr-4a)
- `94abef3d` 2026-11-26 PR 6: Credit screening pathway (CP-0, CP-1, CP-DR, five-screen CP-L10; cap USD 10) (Merge pull request #102 from EricMG13/claude/pr-6-credit-screening-8b2b76)
- `8dcb3c0b` 2026-11-26 Drop needless exports and share the company register helpers (Merge pull request #104 from EricMG13/claude/fallow-codebase-audit-fd54ac)
- `7fc5a150` 2026-11-26 Opus 5.5 xhigh fallback when Fable usage is exhausted (Merge pull request #107 from EricMG13/claude/opus-5-5-xhigh-fable-alt-d5aa53)
- `93ce1355` 2026-11-26 Add the Credit Screening cap to the AGENTS.md cap sentence (Merge pull request #106 from EricMG13/docs/agents-credit-screening-cap)
- `2526034a` 2026-11-26 Resolve the replay's open items: downside check, EBITDA label, reader and Evidence fixes (Merge pull request #103 from EricMG13/claude/replay-open-items)
- `ef005f64` 2026-11-26 Codex lint hook resolves from the checkout's git root; Geist ignored as overused-font (Merge pull request #105 from EricMG13/claude/codex-hook-path-geist-7c3c1a)
- `9725f8b9` 2026-11-26 Add Bloomberg formulas to the to-do list (work PC only) (Merge pull request #109 from EricMG13/docs/todo-bloomberg-formulas)
- `43b2ad92` 2026-11-26 Portfolio check: keep a cell's percent format, unit and operator (H5) (Merge pull request #110 from EricMG13/claude/high-fixes-b-percent-cells)
- `6cfa34b2` 2026-11-26 Signal digests: catch stories stored after a run but published before it (H2) (Merge pull request #111 from EricMG13/claude/high-fixes-c-digest-scope)
- `077870aa` 2026-11-26 Fix the connected proof: the standing-portfolios Desk and stale checks (Merge pull request #112 from EricMG13/claude/heuristic-sutherland-8d06e4)
- `bc3154c8` 2026-11-26 Fix CP-3C maturity wall in another currency (H3) and stated bps change (H6) (Merge pull request #114 from EricMG13/claude/high-fixes-a)
- `5d21c4a0` 2026-11-26 Add gates:local for the web checks CI does not run (Merge pull request #115 from EricMG13/claude/web-test-suite-ci-gate-be7824)
- `032957cc` 2026-11-26 To-do list: items left by the High fixes (PR 114) (Merge pull request #116 from EricMG13/claude/zen-cray-2bqynw)
- `932e252c` 2026-11-26 Copilot GPT Sol and GPT-6 Luna sessions at 1M context (Merge pull request #117 from EricMG13/claude/copilot-1m-context-795226)
- `542c2276` 2026-11-26 Draw money units as currency symbols ($m, £m, €m) (Merge pull request #118 from EricMG13/claude/module-currency-labels-34fdbf)
- `3cfcc52f` 2026-11-26 CP-1 instructions: bridge Add-Back ID, T4.18 asset type, pro forma interest and cover (Merge pull request #120 from EricMG13/claude/bold-edison-te1h7c)
- `f09549b5` 2026-11-26 PR 7a: custom routing with whole modules (Merge pull request #121 from EricMG13/claude/custom-routing-whole-modules-9b4d3b)
- `b6a41003` 2026-11-26 Fix two flaky Coverage page tests (Merge pull request #113 from EricMG13/claude/fix-flaky-coverage-trend)
- `36c39519` 2026-11-26 Confidence-review loop: 24 sections, root-cause fixes and owner items 1-14 (Merge pull request #122 from EricMG13/claude/sonnet-confidence-review-sections-7c3290)
- `cebb1726` 2026-11-26 PR 4: Credit Snapshot workbook, download endpoint and fidelity check (Merge pull request #124 from EricMG13/claude/pr-4-snapshot-workbook-c830c3)
- `c403ccd1` 2026-11-26 Merge pull request #125 from EricMG13/codex/deliverables-custom-phases
- `c8c9b448` 2026-11-26 Merge pull request #126 from EricMG13/codex/deliverables-cp1d-add-back-id
- `4aa6cef1` 2026-11-26 Merge pull request #127 from EricMG13/codex/deliverables-page
- `246c2dbc` 2026-11-26 Add the Credit Snapshot Model sheet (Merge pull request #128 from EricMG13/codex/deliverables-model-sheet)
- `030805f4` 2026-11-26 Merge pull request #130 from EricMG13/codex/deliverables-workbook-joins
- `f3e13da2` 2026-11-26 Resolve parked deliverables review findings (Merge pull request #132 from EricMG13/codex/deliverables-parked-lows)
- `4c1e14fa` 2026-11-27 Sign-in slice 1: account store, passcodes, lockout, accounts command line (Merge pull request #108 from EricMG13/claude/sign-in-accounts-slice-1-2e1016)
- `e56fdb51` 2026-11-27 Sign-in slice 2: sessions, the one check, the switch and /auth/me (Merge pull request #119 from EricMG13/claude/sign-in-slice-2)
- `5b8a68c6` 2026-11-27 Sign-in slice 3: offline Entra flow and account registration (Merge pull request #129 from EricMG13/codex/sign-in-slice-3)
- `481076f0` 2026-11-27 Sign-in slice 4: Signal account identity and legacy migration (Merge pull request #131 from EricMG13/codex/sign-in-slice-4)
- `73d33316` 2026-11-27 Add browser Admin controls to signed-in Signal (Merge pull request #133 from EricMG13/codex/sign-in-slice-5)
- `3e9bc2fc` 2026-11-27 Gate run preparation and submission by profile (Merge pull request #135 from EricMG13/codex/sign-in-slice-6)
- `d802a8f1` 2026-11-27 Restore retained handoffs in issuer previews (Merge pull request #134 from EricMG13/repair/transdigm-preview-latest)
- `f300698c` 2026-11-27 Coverage analytics: ruling, spec, plan, mockup and answer key (docs only) (Merge pull request #136 from EricMG13/claude/codex-signal-review-7d03fc)
- `c814ba29` 2026-11-27 docs(claude): run the /ship code review on each PR before merge without waiting (Merge pull request #138 from EricMG13/claude/auto-ship-code-review-pr-ac4acd)
- `9b4fbe78` 2026-11-27 Colour as signal, PR 1: signal tokens, scales.ts and better/worse marks (Merge pull request #137 from EricMG13/claude/nice-mayer-fy8gmh)
- `834edecb` 2026-11-27 Coverage ruling: name the RV book in AGENTS.md and the ruling (review fixes for #136) (Merge pull request #139 from EricMG13/claude/coverage-ruling-rv-book)
- `4f9689bd` 2026-11-27 Sign-in parked Low and Info batch (after slice 6) (Merge pull request #147 from EricMG13/claude/sign-in-parked-batch)
- `3dc404da` 2026-11-27 Restore the desktop connected browser proof (Merge pull request #163 from EricMG13/codex/connected-proof-desktop-2026-11-27)
- `41b4db37` 2026-11-27 Apply the Codex final sweep (Merge pull request #161 from EricMG13/codex/final-sweep-2026-11-27)
- `0563bccc` 2026-11-27 Tighten Stage 6 sweep dispatch and desktop verification (Merge pull request #176 from EricMG13/codex/sweep-proof-workflow)
- `cb0a438f` 2026-11-27 Share event timeline activation handlers (Merge pull request #177 from EricMG13/codex/updated-sweep-0563)
- `2e2635e2` 2026-11-27 Preserve Foundation comparisons and Signal digest ownership (Merge pull request #181 from EricMG13/codex/foundation-signal-followup-main)
- `bd3f5826` 2026-11-27 Colour reference mockups 1/4 · Overview, Library, Changes and Deliverables (Merge pull request #152 from EricMG13/codex/colour-mockups-1)
- `fd0bf799` 2026-11-27 Colour reference mockups 2/4 · Module screens (Merge pull request #153 from EricMG13/codex/colour-mockups-2)
- `4db37947` 2026-11-27 Colour reference mockups 3/4 · Forecast, Calendar and Signal (Merge pull request #154 from EricMG13/codex/colour-mockups-3)
- `84393a1f` 2026-11-27 Colour reference mockups 4/4 · Evidence, Run start and Run activity (Merge pull request #155 from EricMG13/codex/colour-mockups-4)
- `40ada2dd` 2026-11-27 Layout docs for the shared kit and starter screens (Merge pull request #164 from EricMG13/codex/layout-build-docs-1)
- `cc81aa61` 2026-11-27 Layout docs for report detail and workspace screens (Merge pull request #165 from EricMG13/codex/layout-build-docs-2)
- `fbe88c80` 2026-11-27 Layout docs for Overview, Changes and module groups (Merge pull request #166 from EricMG13/codex/layout-build-docs-3)
- `b7a5ce0a` 2026-11-27 Coverage analytics A: exact arithmetic, cohorts and direction (Merge pull request #151 from EricMG13/codex/coverage-analytics-a)
- `700b7ea6` 2026-11-27 Colour as signal, PR 7: Signal feed kind dots, key and strength pips (Merge pull request #142 from EricMG13/claude/awesome-ptolemy-p0une1)
- `d5c030b4` 2026-11-27 Colour as signal · Changes page (Merge pull request #145 from EricMG13/claude/gifted-carson-v72vfr)
- `d2e459d2` 2026-11-27 Colour as signal, PR 6a: run start, run progress and the spend meter bands (Merge pull request #146 from EricMG13/claude/compassionate-davinci-ldd1at)
- `9232a359` 2026-11-27 Colour as signal, PR 2: Overview maturity wall, capital stack and downside colours (Merge pull request #140 from EricMG13/claude/gifted-archimedes-hrx1ki)
- `0f8de5d4` 2026-11-27 Coverage analytics B · tab shell and left-out list (Merge pull request #159 from EricMG13/codex/coverage-analytics-b)
- `b786de55` 2026-11-27 Colour as signal, PR 6b: Evidence and Deliverables (draft) (Merge pull request #149 from EricMG13/claude/modest-cannon-qhan09)
- `ecb893d6` 2026-11-27 Colour as signal, PR 4c: earnings and debt in category colours; amount-step bars in module records (Merge pull request #144 from EricMG13/claude/peaceful-cray-bjdj3l)
- `685a141f` 2026-11-27 Colour as signal · Segments and shared Sparkline (Merge pull request #141 from EricMG13/claude/fervent-cerf-pgsh25)
- `5754c16c` 2026-11-27 Colour as signal, PR 5: Forecast (draft) (Merge pull request #148 from EricMG13/claude/busy-davinci-f47pjh)
- `3bf0037c` 2026-11-27 Colour as signal · Maturity and Debt stack (Merge pull request #158 from EricMG13/codex/colour-141-followup)
- `b32e5457` 2026-11-27 Complete the Layout build documentation (Merge pull request #167 from EricMG13/codex/layout-build-docs-4)
- `80b8e2ba` 2026-11-27 Colour as signal · Break points and Legal & covenants (Merge pull request #143 from EricMG13/claude/gracious-volta-nrvtv6)
- `3a70e8d2` 2026-11-27 Coverage Monitor grid (Merge pull request #160 from EricMG13/codex/coverage-analytics-c)
- `5305eb1a` 2026-11-27 Complete Coverage Monitor analytics (Merge pull request #162 from EricMG13/codex/coverage-analytics-c-details)
- `09ca578e` 2026-11-27 Coverage Patterns scatter views (Merge pull request #168 from EricMG13/codex/coverage-analytics-d)
- `cc8a8261` 2026-11-27 Coverage analytics D2: cohort history and difference grid (Merge pull request #169 from EricMG13/codex/coverage-analytics-d-history)
- `61fcac08` 2026-11-27 Coverage analytics D3: preserve chronological axes (Merge pull request #170 from EricMG13/codex/coverage-analytics-d-ordering)
- `eb00da6e` 2026-11-27 Coverage analytics E1: exact mini amount columns (Merge pull request #171 from EricMG13/codex/coverage-analytics-e-mini)
- `cda76c54` 2026-11-27 Coverage analytics E2: Refinancing maturity wall (Merge pull request #172 from EricMG13/codex/coverage-analytics-e-refi)
- `d2a2bcb3` 2026-11-27 Coverage analytics E3: Refinancing chart and evidence regressions (Merge pull request #173 from EricMG13/codex/coverage-analytics-e-refi-tests)
- `863fb388` 2026-11-27 Coverage analytics E4: covenant and rating Headroom (Merge pull request #174 from EricMG13/codex/coverage-analytics-e-headroom)
- `94a8c7fc` 2026-11-27 Coverage analytics F: Market observations and explicit gaps (Merge pull request #175 from EricMG13/codex/coverage-analytics-f)
- `d390ad19` 2026-11-27 Colour as signal · Library home (Merge pull request #157 from EricMG13/codex/colour-145-library)
- `9eb21a4d` 2026-11-27 Implement the Credit OS2 development coordinator and live verification loop (Merge pull request #178 from EricMG13/codex/dev-coordinator)
- `fa6142be` 2026-11-27 Colour as signal · Downside cases and module headline (Merge pull request #156 from EricMG13/codex/colour-143-followup)
- `79a53eba` 2026-11-27 Track live progress in the development coordinator (Merge pull request #182 from EricMG13/codex/dev-progress)
- `06e1c997` 2026-11-27 Show Flightdeck-style activity in the development coordinator (Merge pull request #183 from EricMG13/codex/dev-flightdeck)
- `5311a08f` 2026-11-28 Sectioned code review of the app (in progress; handoff) (Merge pull request #150 from EricMG13/claude/compassionate-cori-rjp34q)
- `549fa926` 2026-11-28 Add Gemini settings, retire static issuer-library frontend, and clear React Fallow findings (Merge pull request #184 from EricMG13/gemini_model_settings)
- `f42427ae` 2026-11-28 Clear the Fallow duplicate exports PR #150 introduced and run Fallow in CI (Merge pull request #186 from EricMG13/fallow-pr150-duplicate-exports)
- `959b3232` 2026-11-28 Integrate verified outstanding slices (office proxy, Signal logs, FX proof, Copilot budget, Sector RV refresh, docs) (Merge pull request #185 from EricMG13/gemini/outstanding-slices-integration)
- `a7c0fa0d` 2026-11-28 Fix Linux CI PermissionError in inbox fixture teardown (Merge pull request #187 from EricMG13/gemini/fix-inbox-teardown-permission-error)
- `c090d11e` 2026-11-28 Institutional voice, prose/fidelity rules, calc verifier, and host-session provenance (Merge pull request #188 from EricMG13/swarm_tone_analysis_reports)
- `92f408a2` 2026-11-28 Resolve PR #188 follow-ups: credit screening byte pins, lint/mypy cleanup, and CI fast-tests (Merge pull request #189 from EricMG13/chore/pr188-followups-ci-lint-pins)
- `71e13372` 2026-11-29 chore: add .agents/environment.json for cloud environment setup (Merge pull request #190 from EricMG13/chore/environment-setup)
- `f7c5a135` 2026-11-29 feat: Monday-load stress harness and react_frontend concurrency/scaling fixes (Merge pull request #191 from EricMG13/feat/stress-testing)
- `c6175c83` 2026-11-29 fix(signal): live end-to-end proof fixes (CSP-safe logos, FRED/ECB/FCA/SEC fetch & parsing, digest budget, thread remove UI) (Merge pull request #193 from EricMG13/feat/signal-live-proof)
- `239de051` 2026-11-29 feat(resume): expose CP-OS accepted-handoff fault-resume flow in connected web UI (Merge pull request #192 from EricMG13/feat/run-fault-resume)
- `e4fa3e92` 2026-11-29 feat(pdf,pptx): add work-PC pypdfium2 PDF/OCR stack, Priority 1 speedups, stdlib .pptx support, and OCR benchmark (Merge pull request #194 from EricMG13/local_ocr_performance)
- `ebc0c0fc` 2026-11-29 docs(sweeps): add reusable final audit sweep plan bundle (Merge pull request #195 from EricMG13/docs/final-audit-sweep-plan)
- `91c3d1f9` 2026-11-29 feat(cp-dr): host web search, 2-pass research loop, open fetch, subprocess PDF & Start Run disclosure (PR 1a + 1b) (Merge pull request #196 from EricMG13/feat/weaker-modules-upgrade)
- `65676aa3` 2026-11-29 fix(engine): deploy_vii sparse not_applicable accounting & portfolio export fidelity (Slice 1A) (Merge pull request #205 from EricMG13/fix/phase-1a-engine-fidelity)
- `80833059` 2026-11-29 fix(extraction): PDF headers, OCR compose order, docx bounds, inline-XBRL & corrupt xlsx (Slice 1B-1) (Merge pull request #206 from EricMG13/fix/phase-1b1-doc-extraction)
- `3e73bb2d` 2026-11-29 fix(delivery): comment/citation fidelity, CP-8 parsing & recommendation rounding (Slice 1B-2) (Merge pull request #207 from EricMG13/fix/phase-1b2-delivery-cp8-rec)
- `46cf0707` 2026-11-29 fix(model): CopilotAdapter close/complete races & teardown task draining (Slice 1C-2) (Merge pull request #208 from EricMG13/fix/phase-1c2-copilot-close)
- `276756c6` 2026-11-29 fix(tooling): harden quality_gate scoping/syntax checks & Windows React packager (Slice 2B) (Merge pull request #209 from EricMG13/fix/phase-2b-gate-and-packager)
- `36493734` 2026-11-29 fix(cpos): single-writer lock ordering & Budget._make_dirs race (Slice 1C-1) (Merge pull request #210 from EricMG13/fix/phase-1c1-cpos-locking)
- `3ebfa061` 2026-11-29 fix(ci): fast-tests full discovery, independent oracles & known-failures cleanup (Slice 2A) (Merge pull request #211 from EricMG13/fix/phase-2a-ci-oracles-knip)
- `c48381c8` 2026-11-29 fix(coverage): Coverage Analytics A-F frontend fixes & render-phase setOpen (Slice 3B) (Merge pull request #212 from EricMG13/fix/phase-3b-coverage-frontend)
- `527989d4` 2026-11-29 fix(server): harden library publication, sha256 default, HTTP deadlines/per-IP & IPv6 (Slice 3A-1) (Merge pull request #213 from EricMG13/fix/phase-3a1-server-library-network)
- `90779cfb` 2026-11-29 fix(auth,coverage): passcode session rotation, serve(sign_in) guard, _blocked & _stated_gaps (Slice 3A-2) (Merge pull request #214 from EricMG13/fix/phase-3a2-auth-cards-coverage)
- `37544504` 2026-11-29 fix(start-run): align Basic-vs-Advanced visibility & Review edit parity (Slice 3C) (Merge pull request #215 from EricMG13/fix/phase-3c-startrun-basic-advanced)
- `3130a1d7` 2026-11-29 feat(signal): loopback --local-user mode, offline XML feed import & port-443 enforcement (Slice 4A) (Merge pull request #216 from EricMG13/feat/phase-4a-offline-signal-backend)
- `da7a092a` 2026-11-29 fix(signal-ui): M-40 visibility race, local-user Entra-free UI & offline XML upload (Slice 4B) (Merge pull request #217 from EricMG13/fix/phase-4b-signal-live-frontend)
- `a161e4a1` 2026-11-29 refactor(signal): retire static #/signal mount & record D-02 R10 amendment (Slice 4C-1) (Merge pull request #218 from EricMG13/refactor/phase-4c1-detach-static-signal)
- `de06f270` 2026-11-29 chore(signal): relocate retired static web/fixtures/signal.json to web/test-fixtures/signal-scenes.json (Slice 4C-2) (Merge pull request #219 from EricMG13/chore/phase-4c2-delete-static-signal-fixture)
- `3f78af2d` 2026-11-29 refactor(imports): eliminate .importlinter ignores & guard react_frontend (Slice 5A) (Merge pull request #220 from EricMG13/refactor/phase-5a-importlinter-zero-ignore)
- `5bf8adbd` 2026-11-29 refactor(credit-os): move credit_os modules into deploy_workflow (Slice 5B-1) (Merge pull request #221 from EricMG13/refactor/phase-5b1-consolidate-credit-os)
- `014eac00` 2026-11-29 refactor(packaging): fold update_library into deploy_workflow & drop issuer-library pkg (Slice 5B-2) (Merge pull request #222 from EricMG13/refactor/phase-5b2-drop-issuer-library-pkg)
- `2c1ec67f` 2026-11-29 refactor(engine): unify context_cites into deploy_vii & deduplicate cp3_relative_value (Slice 5C-1) (Merge pull request #223 from EricMG13/refactor/phase-5c1-context-cites-unification)
- `b7148c7b` 2026-11-29 fix(cleanup): extract purposeReport clone & batch verified Low fixes (Slice 5C-2) (Merge pull request #224 from EricMG13/fix/phase-5c2-frontend-clone-and-lows)
- `ede74713` 2026-11-29 feat(clean-sheet): add clean-sheet tokens, OD-03 amendment, and limitation primitives (PR-B0a) (Merge pull request #198 from EricMG13/feat/clean-sheet-s0a-tokens-limitations)
- `1a95bc70` 2026-11-29 feat(clean-sheet): add CleanShell top bar and Cmd+K CommandPalette (PR-B0b) (Merge pull request #199 from EricMG13/feat/clean-sheet-s0b-shell-palette)
- `6f13f670` 2026-11-29 feat(clean-sheet): S01 shell quick-jump registry, clean-sheet TraceDrawer, and rich-text helpers (PR-B1a) (Merge pull request #200 from EricMG13/feat/clean-sheet-s01a-shell-trace)
- `30b4b369` 2026-11-29 feat(clean-sheet): add Partial run state, clean-sheet FigureMark, and in-place CreditView trace (PR-B1b) (Merge pull request #201 from EricMG13/feat/clean-sheet-s01b-group-marks-trace)
- `7a55ede2` 2026-11-29 feat(clean-sheet): redesign IssuerRow into clean-sheet bento card and expanded drawer (PR-B1c) (Merge pull request #202 from EricMG13/feat/clean-sheet-s01c-issuer-row)
- `a64502af` 2026-11-29 feat(clean-sheet): wire LibraryIndex filter bar, palette quick-jump, and connected proof (PR-B1d) (Merge pull request #203 from EricMG13/feat/clean-sheet-s01d-library-index)
- `2a15d0fe` 2026-11-29 test(clean-sheet): add S01 Library CleanShell, CreditView, and IssuerRow regression tests (PR-B1e) (Merge pull request #204 from EricMG13/feat/clean-sheet-s01e-s01-tests)
- `39dbf783` 2026-11-30 feat(valuation): CP-DR TDR.6/TDR.7 peer pack valuation & CP-1C dual-EV comparability guards (PR 2) (Merge pull request #197 from EricMG13/feat/weaker-modules-pr2-valuation)
- `7ec20130` 2026-11-30 docs(sweeps): refresh final audit sweep bundle for main 39dbf7832 (Merge pull request #225 from EricMG13/docs/refresh-final-audit-sweep)
- `fbd687f7` 2026-11-30 Fix launcher entry, approval guidance and no-cost eligibility (Merge pull request #229 from EricMG13/codex/launcher-ux)
- `20512042` 2026-11-30 Document scoped pre-merge sweeps for Credit OS PRs (Merge pull request #234 from EricMG13/codex/scoped-pre-merge-sweeps)
- `db8832bd` 2026-11-30 Reconcile local verification and record the CP-8 history ruling (Merge pull request #231 from EricMG13/codex/local-outstanding-docs-1130)
- `509af1d1` 2026-11-30 Add account settings, administration and task-based Help to Credit OS (Merge pull request #226 from EricMG13/codex/access-help)
- `6f8a9435` 2026-11-30 Show Sector RV readiness on document inspection and run review (Merge pull request #233 from EricMG13/codex/local-outstanding-banner-1130)
- `0d985988` 2026-11-30 Complete CP-3D bond analytics and CP-3 recovery evidence (Merge pull request #235 from EricMG13/codex/gemini-wip-cp3-bond-recovery)
- `43aa2dfe` 2026-11-30 Enforce the OD-01 Tier-1 register scope (Merge pull request #236 from EricMG13/codex/gemini-wip-tier1-scope)
- `8abe8507` 2026-11-30 Build traceable multi-run CP-8 history from eligible handoffs (Merge pull request #232 from EricMG13/codex/local-outstanding-history-1130)
- `aac499bc` 2026-11-30 Final audit sweep — scan coverage, gate scope, RV and Forecast (Merge pull request #230 from EricMG13/codex/final-audit-sweep-2026-11-30)
- `12d48e65` 2026-11-30 Complete the clean-sheet application surfaces and chronological charts (Merge pull request #238 from EricMG13/codex/gemini-wip-clean-sheet)
- `89513def` 2026-11-30 Refine the issuer Library and financial direction marks (Merge pull request #237 from EricMG13/codex/gemini-wip-library-refinement)
- `98050ac9` 2026-11-30 Improve desktop Coverage, Signal and Library workflows (integrated) (Merge pull request #239 from EricMG13/codex/desktop-workflows-integrated)
- `06802c65` 2026-11-30 SEC filings at run start: ruling and spec (Merge pull request #240 from EricMG13/feat/sec-filings-1-ruling)
- `83a26fe2` 2026-11-30 Record the redo review rulings, specification and delivery plan (Merge pull request #249 from EricMG13/docs/redo-redesign-spec)
- `e3b1d531` 2026-11-30 SEC filings at run start: the stacked PRs #241–#248, merged together (Merge pull request #250 from EricMG13/feat/sec-filings-8-web-panel)
- `1c299e7a` 2026-12-01 Allow OpenChamber and approved API routes for development (Merge pull request #257 from EricMG13/docs/redo-metered-subagents)
- `7cb74c32` 2026-12-01 feat(dev): metered OpenChamber admission, Responses transport and opt-in
- `4b6cd31a` 2026-12-01 feat(dev): data-driven OpenAI model allow-list for metered dispatch
- `e6d7a45e` 2026-12-01 feat(dev): approve many models and efforts per run in the metered ledger
- `ea4bd843` 2026-12-01 Wire the worker route through the metering ledger (Merge pull request #258 from EricMG13/dev/openchamber-metered-gateway)
- `e216a2b1` 2026-12-01 Fix metered gateway URL and missing-usage settlement (Merge pull request #259 from EricMG13/dev/metered-gateway-fixes)
- `fc6314a0` 2026-12-01 Enforce the token bounds the metered reservation prices (Merge pull request #260 from EricMG13/dev/metered-gateway-cap-enforcement)
- `531519a2` 2026-12-01 Bound full billable context; add supported budget recording (Merge pull request #261 from EricMG13/dev/metered-budget-and-context)
- `1c7d665f` 2026-12-01 Support streaming and price local tool definitions (Merge pull request #262 from EricMG13/dev/metered-streaming-and-tools)
- `9e261aaf` 2026-12-01 Support the real worker request format (Merge pull request #263 from EricMG13/dev/metered-worker-format)
- `437af096` 2026-12-01 Allow and price local function-call history (Merge pull request #264 from EricMG13/dev/metered-function-call-history)
- `be21ffb9` 2026-12-01 Add opt-in loopback forward for offline gateway proof (Merge pull request #265 from EricMG13/dev/metered-loopback-forward)
- `d1642252` 2026-12-01 Pin the GPT pilot route, tier and $0.168 reservation (Merge pull request #266 from EricMG13/dev/gpt-pilot-route)
- `a1b1d6d6` 2026-12-01 Validate the worker disposable credential before reserving spend (Merge pull request #267 from EricMG13/dev/metered-worker-credential)
- `f7698288` 2026-12-01 Split oversize work-PC patches into numbered parts (Merge pull request #268 from EricMG13/dev/work-pc-pack-split)
- `c3af3a27` 2026-12-01 Allow and price reasoning history items (Merge pull request #269 from EricMG13/dev/gpt-reasoning-history)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| added | `.gitattributes` | +1 −0 | L1 |
| modified | `.gitignore` | +9 −0 | L27-35 |
| added | `.gitleaks.toml` | +14 −0 | L1-14 |
| modified | `.importlinter` | +25 −21 | removed after L3, L9, L12, removed after L17, L37-58, L70 |
| modified | `AGENTS.md` | +122 −17 | L27-31, L40-41, L44-51, L61-76, L79-80, L91-94, L98-104, L115-116, L118-193 |
| added | `CLAUDE.md` | +19 −0 | L1-19 |
| added | `DESIGN.md` | +328 −0 | L1-328 |
| added | `GEMINI.md` | +23 −0 | L1-23 |
| modified | `METHODOLOGY-REVIEW.md` | +163 −40 | L3-19, L239-240, L245-247, L253-255, L268, L270, L273-274, L370, L427-430, L464, L476, L490, L497-498, L525-530, L593, L774-775, L779, L828-873, L1038-1076, L1098-1108, L1121, L1130, L1132-1143, L1149-1150, L1187, L1192 |
| added | `PRODUCT.md` | +146 −0 | L1-146 |
| modified | `README.md` | +43 −318 | L1, L3, L7, L9, L11-12, L15, L17, L19-20, L23, L25, L27, L29, L31-38, L40-42, L44-45, L48-50, L52, L54, L56, L58, L60, L62, L64, L66-70, L72 |
| added | `Run-React-Proof.cmd` | +20 −0 | L1-20 |
| modified | `VERIFICATION.md` | +993 −973 | L7-999 |
| added | `conftest.py` | +12 −0 | L1-12 |
| modified | `pyproject.toml` | +10 −10 | L11, L14-16, removed after L32, L40-45 |
| modified | `uv.lock` | +221 −19 | removed after L4, L80-150, L169-218, L225, L231-235, L248, L252, L254, removed after L432, L478-491, L562-570, L621-634, L644-673, L702-716, L793-801 |

### .agents

| Status | File | +/- | Where |
|---|---|---|---|
| added | `.agents/agents/mx-adversary.md` | +15 −0 | L1-15 |
| added | `.agents/agents/mx-advisor.md` | +13 −0 | L1-13 |
| added | `.agents/agents/mx-architect.md` | +15 −0 | L1-15 |
| added | `.agents/agents/mx-autonomous.md` | +15 −0 | L1-15 |
| added | `.agents/agents/mx-feature.md` | +17 −0 | L1-17 |
| added | `.agents/agents/mx-invariants.md` | +15 −0 | L1-15 |
| added | `.agents/agents/mx-precise.md` | +15 −0 | L1-15 |
| added | `.agents/agents/mx-scaffold.md` | +17 −0 | L1-17 |
| added | `.agents/environment.json` | +3 −0 | L1-3 |
| added | `.agents/hooks.json` | +16 −0 | L1-16 |
| added | `.agents/hooks/lint_edited.py` | +233 −0 | L1-233 |
| added | `.agents/skills/dev/SKILL.md` | +14 −0 | L1-14 |

### .claude

| Status | File | +/- | Where |
|---|---|---|---|
| added | `.claude/agents/mx-adversary.md` | +10 −0 | L1-10 |
| added | `.claude/agents/mx-advisor.md` | +8 −0 | L1-8 |
| added | `.claude/agents/mx-architect.md` | +9 −0 | L1-9 |
| added | `.claude/agents/mx-autonomous.md` | +10 −0 | L1-10 |
| added | `.claude/agents/mx-feature.md` | +10 −0 | L1-10 |
| added | `.claude/agents/mx-invariants.md` | +10 −0 | L1-10 |
| added | `.claude/agents/mx-precise.md` | +10 −0 | L1-10 |
| added | `.claude/agents/mx-scaffold.md` | +10 −0 | L1-10 |
| added | `.claude/commands/advisor.md` | +4 −0 | L1-4 |
| added | `.claude/commands/dev.md` | +12 −0 | L1-12 |
| added | `.claude/hooks/lint-edited.sh` | +46 −0 | L1-46 |
| added | `.claude/hooks/lint_event.py` | +244 −0 | L1-244 |
| added | `.claude/settings.json` | +21 −0 | L1-21 |

### .codex

| Status | File | +/- | Where |
|---|---|---|---|
| added | `.codex/agents/mx-adversary.toml` | +7 −0 | L1-7 |
| added | `.codex/agents/mx-advisor.toml` | +5 −0 | L1-5 |
| added | `.codex/agents/mx-architect.toml` | +7 −0 | L1-7 |
| added | `.codex/agents/mx-autonomous.toml` | +7 −0 | L1-7 |
| added | `.codex/agents/mx-feature.toml` | +7 −0 | L1-7 |
| added | `.codex/agents/mx-invariants.toml` | +7 −0 | L1-7 |
| added | `.codex/agents/mx-precise.toml` | +7 −0 | L1-7 |
| added | `.codex/agents/mx-scaffold.toml` | +7 −0 | L1-7 |
| added | `.codex/hooks.json` | +28 −0 | L1-28 |
| added | `.codex/hooks/lint-edited.sh` | +3 −0 | L1-3 |

### .github

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.github/workflows/checks.yml` | +99 −26 | L18, L31-32, L36, L40-44, L48-137 |
| modified | `.github/workflows/weekly-tests.yml` | +11 −1 | L15-16, L20-28 |
| modified | `.github/workflows/work-pc-pack.yml` | +1 −0 | L22 |

### .impeccable

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.impeccable/config.json` | +12 −0 | L23-34 |
| deleted | `.impeccable/critique/2026-11-10T07-05-51Z__apps-issuer-library-credit-os-web-index-html.md` | +0 −37 | — |
| added | `.impeccable/critique/2026-11-16T02-54-56Z__web-src-pages-connected-report-forecast-tsx.md` | +62 −0 | L1-62 |
| added | `.impeccable/critique/2026-11-16T03-24-07Z__web-src-pages-connected-reportlibrary-tsx.md` | +56 −0 | L1-56 |
| added | `.impeccable/critique/2026-11-16T05-13-06Z__web-src-pages-connected-reportlibrary-tsx.md` | +122 −0 | L1-122 |
| added | `.impeccable/critique/2026-11-16T08-39-46Z__web-src-pages-connected-runprogress-tsx.md` | +111 −0 | L1-111 |
| added | `.impeccable/critique/2026-11-16T08-39-46Z__web-src-pages-connected-startrun-tsx.md` | +111 −0 | L1-111 |
| added | `.impeccable/surfaces/web-src-pages-connected-report-forecast-tsx.md` | +30 −0 | L1-30 |
| added | `.impeccable/surfaces/web-src-pages-connected-startrun-tsx.md` | +71 −0 | L1-71 |

### apps

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `apps/issuer-library/README.md` | +18 −221 | L1, L3, L5, L7, L9-10, L12, L14, L16, L18-19, L22, L24, L26, L28-30, L32 |
| modified | `apps/issuer-library/credit_os/SOURCE.md` | +17 −0 | L14-15, L281-295 |
| deleted | `apps/issuer-library/credit_os/__init__.py` | +0 −1 | — |
| deleted | `apps/issuer-library/credit_os/web/brand.css` | +0 −1 | — |
| deleted | `apps/issuer-library/credit_os/web/brand/symbol.svg` | +0 −7 | — |
| deleted | `apps/issuer-library/credit_os/web/calendar.js` | +0 −131 | — |
| deleted | `apps/issuer-library/credit_os/web/calendar.test.cjs` | +0 −176 | — |
| deleted | `apps/issuer-library/credit_os/web/changes.js` | +0 −288 | — |
| deleted | `apps/issuer-library/credit_os/web/changes.test.cjs` | +0 −607 | — |
| deleted | `apps/issuer-library/credit_os/web/components.js` | +0 −1192 | — |
| deleted | `apps/issuer-library/credit_os/web/components.test.cjs` | +0 −1563 | — |
| deleted | `apps/issuer-library/credit_os/web/events-maps.test.cjs` | +0 −292 | — |
| deleted | `apps/issuer-library/credit_os/web/evidence.js` | +0 −522 | — |
| deleted | `apps/issuer-library/credit_os/web/evidence.test.cjs` | +0 −697 | — |
| deleted | `apps/issuer-library/credit_os/web/fonts/RedHatDisplay-Bold.woff2` | binary | — |
| deleted | `apps/issuer-library/credit_os/web/fonts/RedHatDisplay-SemiBold.woff2` | binary | — |
| deleted | `apps/issuer-library/credit_os/web/fonts/RedHatMono-Medium.woff2` | binary | — |
| deleted | `apps/issuer-library/credit_os/web/fonts/RedHatMono-SemiBold.woff2` | binary | — |
| deleted | `apps/issuer-library/credit_os/web/fonts/RedHatText-Medium.woff2` | binary | — |
| deleted | `apps/issuer-library/credit_os/web/fonts/RedHatText-Regular.woff2` | binary | — |
| deleted | `apps/issuer-library/credit_os/web/fonts/RedHatText-SemiBold.woff2` | binary | — |
| deleted | `apps/issuer-library/credit_os/web/hydrate.js` | +0 −12 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/LICENSE` | +0 −43 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/activity.svg` | +0 −13 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/arrow-down.svg` | +0 −14 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/arrow-left.svg` | +0 −14 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/arrow-right.svg` | +0 −14 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/arrow-up-right.svg` | +0 −14 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/banknote.svg` | +0 −15 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/building.svg` | +0 −15 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/calendar-days.svg` | +0 −22 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/chart-no-axes-combined.svg` | +0 −18 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/check.svg` | +0 −13 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/chevron-down.svg` | +0 −13 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/chevron-right.svg` | +0 −13 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/circle-check.svg` | +0 −14 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/copy.svg` | +0 −14 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/download.svg` | +0 −15 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/file-text.svg` | +0 −17 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/files.svg` | +0 −15 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/folder-open.svg` | +0 −13 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/git-compare.svg` | +0 −16 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/globe.svg` | +0 −15 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/history.svg` | +0 −15 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/info.svg` | +0 −15 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/layers.svg` | +0 −15 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/layout-grid.svg` | +0 −16 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/panel-left.svg` | +0 −14 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/plus.svg` | +0 −14 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/refresh-cw.svg` | +0 −16 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/scale.svg` | +0 −17 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/search.svg` | +0 −14 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/settings-2.svg` | +0 −16 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/triangle-alert.svg` | +0 −15 | — |
| deleted | `apps/issuer-library/credit_os/web/icons/x.svg` | +0 −14 | — |
| deleted | `apps/issuer-library/credit_os/web/index.html` | +0 −33 | — |
| deleted | `apps/issuer-library/credit_os/web/reader.js` | +0 −493 | — |
| deleted | `apps/issuer-library/credit_os/web/reader.test.cjs` | +0 −596 | — |
| deleted | `apps/issuer-library/credit_os/web/screen.css` | +0 −1858 | — |
| deleted | `apps/issuer-library/credit_os/web/screen.js` | +0 −828 | — |
| deleted | `apps/issuer-library/credit_os/web/screening.js` | +0 −165 | — |
| deleted | `apps/issuer-library/credit_os/web/shapes.js` | +0 −178 | — |
| deleted | `apps/issuer-library/credit_os/web/shapes.test.cjs` | +0 −248 | — |
| deleted | `apps/issuer-library/credit_os/web/shared.js` | +0 −5 | — |
| deleted | `apps/issuer-library/credit_os/web/static-boot.js` | +0 −28 | — |
| deleted | `apps/issuer-library/credit_os/web/static.test.cjs` | +0 −5431 | — |
| deleted | `apps/issuer-library/credit_os/web/views.js` | +0 −1998 | — |
| modified | `apps/issuer-library/engine/run_workflow.py` | +3 −4 | L1, L3, L11 |
| modified | `apps/issuer-library/packaging/Smoke-test.ps1` | +2 −1 | L15-16 |
| modified | `apps/issuer-library/packaging/build.py` | +4 −2 | L1-4 |
| modified | `apps/issuer-library/packaging/runtime.py` | +52 −89 | L12, removed after L61, L64-66, removed after L67, L71, removed after L74, L78-101, L103-108, L113-124, L126, L130-131, L133, L152 |
| deleted | `apps/issuer-library/pyproject.toml` | +0 −19 | — |
| modified | `apps/issuer-library/update_library.py` | +4 −362 | L1, L3, removed after L5, removed after L6, L8, L11 |

### cases

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `cases/context/README.md` | +2 −1 | L1-2 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/COPILOT.md` | +110 −64 | L1-40, L45-48, L50, L52-53, removed after L54, L56-58, L60, L62, L64, L66, L69-124 |
| modified | `docs/QUALITY-GATE.md` | +19 −7 | L104, L108-121, L123-124, L126-127 |
| added | `docs/TODO.md` | +123 −0 | L1-123 |
| added | `docs/audit/2026-11-16-final/CLOUD-PROMPT.md` | +35 −0 | L1-35 |
| added | `docs/audit/2026-11-16-final/FINDINGS-SCHEMA.md` | +39 −0 | L1-39 |
| added | `docs/audit/2026-11-16-final/README.md` | +111 −0 | L1-111 |
| added | `docs/audit/2026-11-16-final/SESSIONS.md` | +83 −0 | L1-83 |
| added | `docs/audit/2026-11-16-final/output/0-baseline/api-map.md` | +99 −0 | L1-99 |
| added | `docs/audit/2026-11-16-final/output/0-baseline/baseline.md` | +151 −0 | L1-151 |
| added | `docs/audit/2026-11-16-final/output/0-baseline/clickables.jsonl` | +13293 −0 | L1-13293 |
| added | `docs/audit/2026-11-16-final/output/0-baseline/offline.md` | +87 −0 | L1-87 |
| added | `docs/audit/2026-11-16-final/output/0-baseline/probes/api-map-probe.txt` | +51 −0 | L1-51 |
| added | `docs/audit/2026-11-16-final/output/0-baseline/probes/connected/connected-inventory.cjs` | +750 −0 | L1-750 |
| added | `docs/audit/2026-11-16-final/output/0-baseline/probes/static/crawl.mjs` | +445 −0 | L1-445 |
| added | `docs/audit/2026-11-16-final/output/0-baseline/probes/static/merge.mjs` | +52 −0 | L1-52 |
| added | `docs/audit/2026-11-16-final/output/0-baseline/probes/static/offline-grep.sh` | +22 −0 | L1-22 |
| added | `docs/audit/2026-11-16-final/output/0-baseline/probes/static/show-sources.mjs` | +38 −0 | L1-38 |
| added | `docs/audit/2026-11-16-final/output/0-baseline/probes/static/static-offline-grep.txt` | +44 −0 | L1-44 |
| added | `docs/audit/2026-11-16-final/output/0-baseline/report.md` | +47 −0 | L1-47 |
| added | `docs/audit/2026-11-16-final/output/0-baseline/screens.md` | +1632 −0 | L1-1632 |
| added | `docs/audit/2026-11-16-final/output/0-baseline/sections.md` | +116 −0 | L1-116 |
| added | `docs/audit/2026-11-16-final/output/0-baseline/surface-map.md` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/1-rubrics/content-matrix.csv` | +333 −0 | L1-333 |
| added | `docs/audit/2026-11-16-final/output/1-rubrics/control-matrix.csv` | +50 −0 | L1-50 |
| added | `docs/audit/2026-11-16-final/output/1-rubrics/design-rubric.md` | +1371 −0 | L1-1371 |
| added | `docs/audit/2026-11-16-final/output/1-rubrics/harmony-report.md` | +208 −0 | L1-208 |
| added | `docs/audit/2026-11-16-final/output/1-rubrics/retired.md` | +48 −0 | L1-48 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/evidence/c1-002-library-empty-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/evidence/c1-003-ended-clipped-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/evidence/c1-003-waiting-clipped-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/evidence/c1-004-unknown-report-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/evidence/c1-004-unknown-run-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/evidence/c1-005-finished-no-report.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/evidence/c1-010-library-crash-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/evidence/c1-011-run-activity-crash-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/evidence/c1-020-history-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/evidence/c1-031-read-failure.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/evidence/c1-032-loading-run-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/evidence/c1-failed-run-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/evidence/c1-history-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/evidence/c1-library-cards-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/evidence/c1-run-activity-busy-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/findings.jsonl` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/harmony.csv` | +48 −0 | L1-48 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/probes/c1-001-snapshot-leaks-workspace-path.cjs` | +30 −0 | L1-30 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/probes/c1-002-library-empty-state.cjs` | +39 −0 | L1-39 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/probes/c1-003-run-activity-table-clipping.cjs` | +49 −0 | L1-49 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/probes/c1-004-error-states.cjs` | +59 −0 | L1-59 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/probes/c1-005-finished-run-waits-forever.cjs` | +27 −0 | L1-27 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/probes/c1-006-run-activity-no-live-region.cjs` | +30 −0 | L1-30 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/probes/c1-007-report-history-lacks-labels.cjs` | +29 −0 | L1-29 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/probes/c1-013-raw-run-reasons.cjs` | +46 −0 | L1-46 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/probes/c1-024-alert-reannounced-every-poll.cjs` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/probes/c1-031-run-activity-read-failure.cjs` | +35 −0 | L1-35 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/probes/c1-low-a11y-structure.cjs` | +51 −0 | L1-51 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/probes/c1-low-hostile-payloads.cjs` | +43 −0 | L1-43 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/probes/c1-low-narrow-and-size.cjs` | +59 −0 | L1-59 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/probes/lib.cjs` | +187 −0 | L1-187 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C1/report.md` | +83 −0 | L1-83 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/evidence/c2-context-load-error-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/evidence/c2-empty-file-error-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/evidence/c2-from-run-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/evidence/c2-name-error-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/evidence/c2-purpose-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/evidence/c2-review-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/evidence/c2-review-overflow-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/evidence/c2-submit-network-failure-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/findings.jsonl` | +28 −0 | L1-28 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/harmony.csv` | +59 −0 | L1-59 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/lib.cjs` | +263 −0 | L1-263 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p01-submit-flow.cjs` | +76 −0 | L1-76 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p02-dialog-focus.cjs` | +65 −0 | L1-65 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p03-documents.cjs` | +85 −0 | L1-85 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p04-document-types.cjs` | +56 −0 | L1-56 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p05-identity.cjs` | +81 −0 | L1-81 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p06-carry-over.cjs` | +66 −0 | L1-66 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p07-purpose.cjs` | +76 −0 | L1-76 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p08-context.cjs` | +125 −0 | L1-125 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p09-review.cjs` | +98 −0 | L1-98 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p10-navigation.cjs` | +69 −0 | L1-69 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p11-live-wording.cjs` | +68 −0 | L1-68 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p12-states.cjs` | +152 −0 | L1-152 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p13-from-run.cjs` | +61 −0 | L1-61 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p14-design-sweep.cjs` | +126 −0 | L1-126 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p15-harmony-scan.cjs` | +72 −0 | L1-72 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p16-field-wiring.cjs` | +75 −0 | L1-75 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p17-dropzone-keyboard.cjs` | +86 −0 | L1-86 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p18-screens.cjs` | +46 −0 | L1-46 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p19-long-text-review.cjs` | +56 −0 | L1-56 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p20-narrow-review-overflow.cjs` | +41 −0 | L1-41 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p21-review-actions.cjs` | +75 −0 | L1-75 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p22-submit-no-run-and-drafts.cjs` | +62 −0 | L1-62 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p23-review-order.cjs` | +34 −0 | L1-34 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p24-valuation-variants.cjs` | +60 −0 | L1-60 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/probes/p25-no-action-needed.cjs` | +39 −0 | L1-39 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C2/report.md` | +72 −0 | L1-72 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/evidence/c3-changes-1440-pack-cards.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/evidence/c3-modules-1440-after-module-switch-scrolled.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/evidence/c3-modules-cp1-1440-key-findings-entry.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/evidence/c3-overview-1440-bottom-line-by-module.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/evidence/c3-overview-1440-bottom-line-reference-fallback.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/evidence/c3-overview-1440-drawer-module-code.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/evidence/c3-overview-1440-earlier-format-no-label.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/evidence/c3-overview-1440-headline-figures-no-trace.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/evidence/c3-overview-1440-long-token-overflow.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/evidence/c3-report-1440-network-failure-error.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/evidence/c3-report-1440-unpublished-run-error.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/findings.jsonl` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/harmony.csv` | +286 −0 | L1-286 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/lib.cjs` | +143 −0 | L1-143 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p01-headline-figures-no-trace.cjs` | +14 −0 | L1-14 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p02-focus-after-module-switch.cjs` | +13 −0 | L1-13 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p03-scroll-after-module-switch.cjs` | +18 −0 | L1-18 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p04-select-navigates-on-arrow.cjs` | +13 −0 | L1-13 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p05-key-findings-label-cp1.cjs` | +20 −0 | L1-20 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p06-drawer-module-code.cjs` | +20 −0 | L1-20 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p07-report-error-states.cjs` | +19 −0 | L1-19 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p08-earlier-format-label.cjs` | +23 −0 | L1-23 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p09-long-token-overflow.cjs` | +13 −0 | L1-13 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p10-heading-outline.cjs` | +17 −0 | L1-17 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p11-changes-pack.cjs` | +38 −0 | L1-38 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p12-radiogroup-arrow.cjs` | +13 −0 | L1-13 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p13-low-observations.cjs` | +41 −0 | L1-41 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p14-injection-states.cjs` | +37 −0 | L1-37 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p15-overview-key-charts-and-module-search.cjs` | +17 −0 | L1-17 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p16-cp8-on-overview.cjs` | +22 −0 | L1-22 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p17-lead-kicker.cjs` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p18-chart-table-basis.cjs` | +20 −0 | L1-20 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p19-module-reading-order.cjs` | +21 −0 | L1-21 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p20-module-title-announce.cjs` | +18 −0 | L1-18 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p21-single-option-select.cjs` | +9 −0 | L1-9 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/probes/p22-text-under-13px.cjs` | +18 −0 | L1-18 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C3/report.md` | +109 −0 | L1-109 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/evidence/debt-stack-no-key.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/evidence/ebitda-bridge-390-labels.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/evidence/forecast-1440-notes-limits.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/evidence/forecast-390-scenario-table-clipped.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/evidence/forecast-downside-selected-header.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/evidence/forecast-long-word-overflow.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/evidence/leverage-table-no-basis.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/evidence/module-page-opens-scrolled.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/evidence/securities-yield-wrap.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/evidence/trace-drawer-generic.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/findings.jsonl` | +37 −0 | L1-37 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/harmony.csv` | +97 −0 | L1-97 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-lib.cjs` | +264 −0 | L1-264 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-offline-check.cjs` | +33 −0 | L1-33 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-001-codes-in-text.cjs` | +36 −0 | L1-36 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-002-gap-ledger.cjs` | +23 −0 | L1-23 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-003-generic-drawer.cjs` | +35 −0 | L1-35 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-004-debt-stack-key.cjs` | +28 −0 | L1-28 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-005-table-form-basis.cjs` | +30 −0 | L1-30 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-006-basis-note-units.cjs` | +21 −0 | L1-21 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-007-calendar-bad-date.cjs` | +21 −0 | L1-21 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-021-fallback-form.cjs` | +51 −0 | L1-51 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-023-024-labels.cjs` | +34 −0 | L1-34 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-025-silent-no-trace.cjs` | +38 −0 | L1-38 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-026-long-word.cjs` | +52 −0 | L1-52 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-027-amount-forms.cjs` | +57 −0 | L1-57 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-031-portfolio-loading.cjs` | +26 −0 | L1-26 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-032-chart-surface.cjs` | +23 −0 | L1-23 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-034-scroll-after-link.cjs` | +33 −0 | L1-33 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-036-breakpoint-order.cjs` | +30 −0 | L1-30 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-037-waterfall-labels.cjs` | +28 −0 | L1-28 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-probe-lows.cjs` | +59 −0 | L1-59 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-setup-run.cjs` | +14 −0 | L1-14 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/probes/c4-states.cjs` | +194 −0 | L1-194 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C4/report.md` | +72 −0 | L1-72 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/evidence/axe-results.json` | +1079 −0 | L1-1079 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/evidence/codes-on-evidence.json` | +900 −0 | L1-900 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/evidence/comparison-trace-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/evidence/confidence-drawer-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/evidence/downloads-browser.json` | +294 −0 | L1-294 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/evidence/downloads-curl.txt` | +61 −0 | L1-61 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/evidence/evidence-tabs-filter-summary.json` | +293 −0 | L1-293 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/evidence/gaps-390-metrics.txt` | +23 −0 | L1-23 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/evidence/gaps-ordinary-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/evidence/handoff-view-cp1-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/evidence/loading-artifacts-pending.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/evidence/script-checks-cp4-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/evidence/states-capture.json` | +79 −0 | L1-79 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/evidence/summary-downloads-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/evidence/trace-loop-results.jsonl` | +265 −0 | L1-265 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/findings.jsonl` | +39 −0 | L1-39 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/harmony.csv` | +114 −0 | L1-114 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/axe-evidence.cjs` | +48 −0 | L1-48 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/c5lib.cjs` | +149 −0 | L1-149 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/calculation-derivation.cjs` | +33 −0 | L1-33 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/codes-on-evidence.cjs` | +37 −0 | L1-37 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/comparison-measures.cjs` | +38 −0 | L1-38 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/confidence-drawer.cjs` | +16 −0 | L1-16 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/downloads-browser.cjs` | +70 −0 | L1-70 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/downloads.sh` | +43 −0 | L1-43 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/evidence-controls-loop.cjs` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/evidence-keyboard-switch.cjs` | +78 −0 | L1-78 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/evidence-table-fidelity.cjs` | +29 −0 | L1-29 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/evidence-tabs-filter.cjs` | +73 −0 | L1-73 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/focus-after-open-in-evidence.cjs` | +20 −0 | L1-20 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/forecast-drawer.cjs` | +24 −0 | L1-24 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/gaps-390.cjs` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/gaps-order.cjs` | +18 −0 | L1-18 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/handoff-error-states.cjs` | +37 −0 | L1-37 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/handoff-markdown-look.cjs` | +23 −0 | L1-23 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/loading-states.cjs` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/overflow-390-all.cjs` | +20 −0 | L1-20 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/scroll-regions-390.cjs` | +14 −0 | L1-14 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/select-arrow.cjs` | +17 −0 | L1-17 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/snapshot-path-leak.cjs` | +84 −0 | L1-84 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/states.cjs` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/switch-inert-on-evidence.cjs` | +21 −0 | L1-21 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/probes/trace-loop.cjs` | +108 −0 | L1-108 |
| added | `docs/audit/2026-11-16-final/output/2-sections/C5/report.md` | +41 −0 | L1-41 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/back-scroll.txt` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/clear-filters-focus.txt` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/connected-shell.txt` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/data-state-notices.txt` | +11 −0 | L1-11 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/figures-bare-addresses.txt` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/fixture-run-cap.txt` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/issuers-list-coupling.txt` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/kit-buttongroup-empty.txt` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/kit-control-sweep.txt` | +57 −0 | L1-57 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/kit-in-rail.txt` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/kit-metric-cards.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/kit-paid-run-dialog.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/mobile-overflow.txt` | +5 −0 | L1-5 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/not-a-page-rail-current.txt` | +5 −0 | L1-5 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/rail-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/rail-current-grayscale.txt` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/rail-grayscale.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/rail-label-tap.txt` | +25 −0 | L1-25 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/retired-checks.txt` | +17 −0 | L1-17 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/run-bare-cap-usd20.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/skip-link-new-tab.txt` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/small-text.txt` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/start-a-run-link.txt` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/title-and-route-change.txt` | +36 −0 | L1-36 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/tooltip-scroll-close.txt` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/evidence/trailing-slash.txt` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/findings.jsonl` | +20 −0 | L1-20 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/harmony.csv` | +19 −0 | L1-19 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/back-scroll.mjs` | +15 −0 | L1-15 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/clear-filters-focus.mjs` | +23 −0 | L1-23 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/connected-shell.mjs` | +30 −0 | L1-30 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/data-state-notices.mjs` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/evidence-screenshots.mjs` | +29 −0 | L1-29 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/figures-bare-addresses.mjs` | +43 −0 | L1-43 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/fixture-run-cap.mjs` | +17 −0 | L1-17 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/issuers-list-coupling.mjs` | +23 −0 | L1-23 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/kit-buttongroup-empty.mjs` | +18 −0 | L1-18 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/kit-control-sweep.mjs` | +38 −0 | L1-38 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/kit-in-rail.mjs` | +35 −0 | L1-35 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/mobile-overflow.mjs` | +13 −0 | L1-13 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/not-a-page-rail-current.mjs` | +14 −0 | L1-14 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/rail-current-grayscale.mjs` | +22 −0 | L1-22 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/rail-label-tap.mjs` | +17 −0 | L1-17 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/retired-checks.mjs` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/s1-lib.mjs` | +81 −0 | L1-81 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/skip-link-new-tab.mjs` | +16 −0 | L1-16 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/small-text.mjs` | +14 −0 | L1-14 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/start-a-run-link.mjs` | +20 −0 | L1-20 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/title-and-route-change.mjs` | +21 −0 | L1-21 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/tooltip-scroll-close.mjs` | +22 −0 | L1-22 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/probes/trailing-slash.mjs` | +13 −0 | L1-13 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S1/report.md` | +92 −0 | L1-92 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/evidence/S2-001-history-no-runs-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/evidence/S2-002-shipped-home-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/evidence/S2-003-module-page-opens-scrolled.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/evidence/S2-004-limitations-header-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/evidence/S2-005-long-qualifier-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/evidence/S2-008-changes-table-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/findings.jsonl` | +35 −0 | L1-35 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/harmony.csv` | +109 −0 | L1-109 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/changes-table-columns.mjs` | +23 −0 | L1-23 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/clear-filters-focus.mjs` | +20 −0 | L1-20 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/dangling-run-link.mjs` | +19 −0 | L1-19 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/dates-no-trace.mjs` | +21 −0 | L1-21 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/figure-fidelity.mjs` | +83 −0 | L1-83 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/fixture-contradictions.mjs` | +25 −0 | L1-25 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/harness.mjs` | +72 −0 | L1-72 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/history-hides-runs.mjs` | +19 −0 | L1-19 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/home-state-after-back.mjs` | +22 −0 | L1-22 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/links-back-forward.mjs` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/list-view-keyboard.mjs` | +25 −0 | L1-25 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/loading-skeleton-a11y.mjs` | +14 −0 | L1-14 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/long-qualifier.mjs` | +19 −0 | L1-19 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/module-item-chevron.mjs` | +27 −0 | L1-27 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/odd-addresses.mjs` | +21 −0 | L1-21 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/offline-fonts-title.mjs` | +22 −0 | L1-22 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/radio-arrow-keys.mjs` | +20 −0 | L1-20 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/reader-drops-yearchange.mjs` | +21 −0 | L1-21 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/reflow.mjs` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/retired-and-machinery-scan.mjs` | +36 −0 | L1-36 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/scan-type-and-targets.mjs` | +50 −0 | L1-50 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/scroll-after-navigation.mjs` | +33 −0 | L1-33 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/shipped-empty-state.mjs` | +14 −0 | L1-14 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/states.mjs` | +78 −0 | L1-78 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/probes/trace-names-and-search-label.mjs` | +19 −0 | L1-19 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S2/report.md` | +98 −0 | L1-98 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-001-after-module-link-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-002-focus-on-navy.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-003-limitations-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-004-debt-stack-table-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-005-limitations-last-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-006-navigator-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-007-no-trace-control-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-008-shipped-empty-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-009-invalid-data-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-011-forecast-hint.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-012-blocked-module-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-013-not-run-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-014-data-module-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-016-long-token-watch-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-017-limitations-clamp-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-019-loading-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-020-statement-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-021-matrix-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-028-nav-current-hidden-1366.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/evidence/S3-029-header-320.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/findings.jsonl` | +38 −0 | L1-38 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/harmony.csv` | +243 −0 | L1-243 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/probes/S3-001.mjs` | +36 −0 | L1-36 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/probes/S3-002.mjs` | +25 −0 | L1-25 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/probes/S3-003.mjs` | +27 −0 | L1-27 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/probes/S3-004.mjs` | +18 −0 | L1-18 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/probes/S3-005.mjs` | +16 −0 | L1-16 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/probes/S3-006.mjs` | +17 −0 | L1-17 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/probes/S3-007.mjs` | +26 −0 | L1-26 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/probes/S3-008.mjs` | +12 −0 | L1-12 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/probes/S3-009.mjs` | +17 −0 | L1-17 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/probes/S3-010.mjs` | +15 −0 | L1-15 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/probes/S3-011.mjs` | +19 −0 | L1-19 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/probes/S3-lows.mjs` | +122 −0 | L1-122 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/probes/_lib.mjs` | +88 −0 | L1-88 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/probes/figure-fidelity.mjs` | +65 −0 | L1-65 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S3/report.md` | +116 −0 | L1-116 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S4/evidence/data-error-raw-path--1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S4/evidence/drawer-no-sources--1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S4/evidence/gaps-table-clipped--390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S4/evidence/loading-skeleton--1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S4/evidence/record-calls-total--1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S4/evidence/shipped-empty--1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S4/evidence/summary-calculations-tile--1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S4/evidence/toast-over-nav--390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S4/evidence/trace-one-derivation--1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S4/findings.jsonl` | +26 −0 | L1-26 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S4/harmony.csv` | +115 −0 | L1-115 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S4/probes/s4-probe.mjs` | +272 −0 | L1-272 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S4/report.md` | +93 −0 | L1-93 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/evidence/empty-runs-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/evidence/forecast-strips-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/evidence/library-no-such-issuer-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/evidence/netdebt-walk-table-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/evidence/statements-table-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/evidence/unreadable-notice-1440.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/findings.jsonl` | +26 −0 | L1-26 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/harmony.csv` | +92 −0 | L1-92 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/probes/_lib.mjs` | +58 −0 | L1-58 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/probes/p-links.mjs` | +22 −0 | L1-22 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/probes/p-lows2.mjs` | +18 −0 | L1-18 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/probes/p-misc.mjs` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/probes/p-narrow-390.mjs` | +23 −0 | L1-23 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/probes/p-netdebt-sign.mjs` | +16 −0 | L1-16 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/probes/p-noforecast.mjs` | +24 −0 | L1-24 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/probes/p-touch-tooltips.mjs` | +23 −0 | L1-23 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/probes/p-trace-nav.mjs` | +17 −0 | L1-17 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S5/report.md` | +74 −0 | L1-74 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/evidence/s6-connected-run-modules.txt` | +14 −0 | L1-14 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/evidence/s6-empty-string-blank-figure.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/evidence/s6-empty-string-blank-row.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/evidence/s6-failed-run-links.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/evidence/s6-figures-probe-output.txt` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/evidence/s6-many-modules-390-label-clipped.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/evidence/s6-module-codes-drawn.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/evidence/s6-purpose-radio-focused.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/evidence/s6-raw-reader-message.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/evidence/s6-run-started-no-label.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/evidence/s6-shipped-empty-state.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/evidence/s6-start-step-320.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/evidence/s6-start-step-cap-usd20.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/findings.jsonl` | +37 −0 | L1-37 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/harmony.csv` | +63 −0 | L1-63 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/_s6lib.mjs` | +77 −0 | L1-77 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/s6-cap-fixture.mjs` | +19 −0 | L1-19 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/s6-figures.mjs` | +66 −0 | L1-66 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/s6-library-links.mjs` | +18 −0 | L1-18 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/s6-long-label.mjs` | +27 −0 | L1-27 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/s6-purpose-choice.mjs` | +16 −0 | L1-16 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/s6-purposes.mjs` | +13 −0 | L1-13 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/s6-radio-focus.mjs` | +15 −0 | L1-15 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/s6-reflow-320.mjs` | +20 −0 | L1-20 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/s6-review-sheet.mjs` | +16 −0 | L1-16 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/s6-runs-link.mjs` | +17 −0 | L1-17 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/s6-saved-example-label.mjs` | +22 −0 | L1-22 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/s6-slice-reader.mjs` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/s6-small-text.mjs` | +13 −0 | L1-13 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/s6-stepper.mjs` | +9 −0 | L1-9 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/s6-submit-focus.mjs` | +17 −0 | L1-17 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/probes/s6-try-again.mjs` | +12 −0 | L1-12 |
| added | `docs/audit/2026-11-16-final/output/2-sections/S6/report.md` | +78 −0 | L1-78 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/evidence/chart-a11y.txt` | +21 −0 | L1-21 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/evidence/charts-run.txt` | +37 −0 | L1-37 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/evidence/columns-3-clipped-label.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/evidence/columns-3-grayscale.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/evidence/components-run.txt` | +66 −0 | L1-66 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/evidence/contrary-alert-role.txt` | +11 −0 | L1-11 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/evidence/kit-scan.txt` | +93 −0 | L1-93 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/evidence/metric-cards.txt` | +21 −0 | L1-21 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/evidence/range-null-row.txt` | +51 −0 | L1-51 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/evidence/range-strip-null-range.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/evidence/stack-zero-static.txt` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/evidence/static-reader-guard.txt` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/evidence/tabs-hover.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/findings.jsonl` | +26 −0 | L1-26 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/harmony.csv` | +50 −0 | L1-50 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/probes/chart-a11y.mjs` | +28 −0 | L1-28 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/probes/charts.mjs` | +103 −0 | L1-103 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/probes/components.mjs` | +88 −0 | L1-88 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/probes/contrary-alert-role.mjs` | +20 −0 | L1-20 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/probes/harness/build.mjs` | +35 −0 | L1-35 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/probes/harness/entry.tsx` | +337 −0 | L1-337 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/probes/kit-scan.mjs` | +74 −0 | L1-74 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/probes/lib.mjs` | +70 −0 | L1-70 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/probes/metric-cards.mjs` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/probes/range-null-row.mjs` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/probes/stack-zero-static.mjs` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/probes/static-reader-guard.mjs` | +28 −0 | L1-28 |
| added | `docs/audit/2026-11-16-final/output/2-sections/X1/report.md` | +61 −0 | L1-61 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/evidence/j1-001-submit-refused-unknown-module.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/evidence/j1-002-review-will-refuse.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/evidence/j1-002-run-failed.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/evidence/j1-003-launcher-log.txt` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/evidence/j1-003-lite-run-failed.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/evidence/j1-004-earnings-update-required-tooltip.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/evidence/j1-005-name-bounce-to-step-1.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/evidence/j1-006-documents-read-unrecognised.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/evidence/j1-007-review-checks-issuer-and-dates.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/evidence/j1-019-nonempty-root-refused.txt` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/evidence/j1-journey-facts.txt` | +35 −0 | L1-35 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/evidence/j1-rail-icons-no-labels.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/evidence/j1-report-overview.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/evidence/j1-run-activity-only-failed-run.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/evidence/j1-start-from-run.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/findings.jsonl` | +19 −0 | L1-19 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/journey.md` | +68 −0 | L1-68 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/probes/_j1-common.cjs` | +124 −0 | L1-124 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/probes/j1-001-leave-out-refused-at-submit.cjs` | +53 −0 | L1-53 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/probes/j1-002-accepted-limit-fails-run.cjs` | +28 −0 | L1-28 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/probes/j1-003-synthetic-pathways-fail.cjs` | +26 −0 | L1-26 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/probes/j1-004-earnings-update-required-periods.cjs` | +22 −0 | L1-22 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/probes/j1-journey.cjs` | +106 −0 | L1-106 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/probes/j1-nonempty-root.sh` | +9 −0 | L1-9 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J1/report.md` | +26 −0 | L1-26 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-001-leave-mid-form.out.txt` | +9 −0 | L1-9 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-002-first-load-prefilled.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-002-prefilled-example-issuer.out.txt` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-003-unreadable-document-message.out.txt` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-003-unreadable-pdf-alert.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-004-duplicate-rows.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-006-wrong-type-alert.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-007-empty-file-alert.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-008-approval-cleared-silently.out.txt` | +9 −0 | L1-9 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-008-review-after-purpose-change.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-009-failed-run-page.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-009-stopped-run-no-retry.out.txt` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-011-report-history-two-rows.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-011-two-same-issuer-runs.out.txt` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-012-no-issuer-notice.out.txt` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-013-failed-submit-message-offscreen.out.txt` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-013-viewport-after-failed-submit.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-014-extra-document-fails-run.out.txt` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-015-waiting-run-unexplained.out.txt` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-015-waiting-run.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-016-report-address-while-running.out.txt` | +5 −0 | L1-5 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/evidence/j2-documents-step-mistakes.out.txt` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/findings.jsonl` | +16 −0 | L1-16 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/journey.md` | +114 −0 | L1-114 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/probes/_j2lib.cjs` | +225 −0 | L1-225 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/probes/j2-001-leave-mid-form.cjs` | +60 −0 | L1-60 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/probes/j2-002-prefilled-example-issuer.cjs` | +25 −0 | L1-25 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/probes/j2-003-unreadable-document-message.cjs` | +36 −0 | L1-36 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/probes/j2-008-approval-cleared-silently.cjs` | +33 −0 | L1-33 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/probes/j2-009-stopped-run-no-retry.cjs` | +37 −0 | L1-37 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/probes/j2-011-two-same-issuer-runs.cjs` | +46 −0 | L1-46 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/probes/j2-012-no-issuer-notice.cjs` | +34 −0 | L1-34 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/probes/j2-013-failed-submit-message-offscreen.cjs` | +33 −0 | L1-33 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/probes/j2-014-extra-document-fails-run.cjs` | +35 −0 | L1-35 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/probes/j2-015-waiting-run-unexplained.cjs` | +40 −0 | L1-40 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/probes/j2-016-report-address-while-running.cjs` | +23 −0 | L1-23 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/probes/j2-documents-step-mistakes.cjs` | +55 −0 | L1-55 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J2/report.md` | +43 −0 | L1-43 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-001-forecast-after-back.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-001-forecast-before.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-001-probe-output.txt` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-002-failed-run.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-002-probe-output.txt` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-002-review-sheet.txt` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-003-overview-show-sources-on.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-003-probe-output.txt` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-004-gaps-tab.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-004-probe-output.txt` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-005-forecast-limitations.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-005-probe-output.txt` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-006-forecast-cases.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-006-probe-output.txt` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-007-probe-output.txt` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-007-trace-tab.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-008-key-finding-drawer.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-008-overview-modules.txt` | +12 −0 | L1-12 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-009-rail-hover.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-010-overview-cover.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-011-limitations-dates.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-012-script-checks.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-013-forecast-json-fence.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-014-downside-shock-card.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-015-confidence-score.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-016-downside-module.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-017-report-history.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-021-leverage-drawer.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-calendar.txt` | +9 −0 | L1-9 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-confidence.txt` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-downside-naming.txt` | +5 −0 | L1-5 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-handoff-row-link.txt` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-proof-serve-nonempty-root.txt` | +5 −0 | L1-5 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-script-checks.txt` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/evidence/j3-titles.txt` | +15 −0 | L1-15 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/findings.jsonl` | +22 −0 | L1-22 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/journey.md` | +99 −0 | L1-99 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/probes/_j3lib.cjs` | +244 −0 | L1-244 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/probes/j3-001-back-loses-place.cjs` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/probes/j3-002-second-run-fails.cjs` | +35 −0 | L1-35 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/probes/j3-003-headline-figures-untraceable.cjs` | +42 −0 | L1-42 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/probes/j3-004-gaps-none-vs-not-supplied.cjs` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/probes/j3-005-forecast-module-codes.cjs` | +24 −0 | L1-24 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/probes/j3-006-forecast-not-tied-to-history.cjs` | +46 −0 | L1-46 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/probes/j3-007-trace-tab-no-selection.cjs` | +29 −0 | L1-29 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J3/report.md` | +28 −0 | L1-28 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-001-overview-show-sources-on.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-001-overview-tiles-no-trace.out.txt` | +13 −0 | L1-13 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-002-keyfinding-drawer.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-002-screens-disagree.out.txt` | +9 −0 | L1-9 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-003-forecast-assumptions.out.txt` | +9 −0 | L1-9 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-003-forecast-assumptions.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-004-gaps-tab.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-004-sources-and-gaps.out.txt` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-004-sources-tab.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-005-confidence-drawer.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-005-confidence-method.out.txt` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-006-calendar-duplicates.out.txt` | +5 −0 | L1-5 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-006-calendar.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-007-missing-tile-dropped.out.txt` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-007-overview-five-tiles.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-012-model-downloads.out.txt` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/evidence/j4-low-checks.out.txt` | +11 −0 | L1-11 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/findings.jsonl` | +14 −0 | L1-14 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/journey.md` | +270 −0 | L1-270 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/probes/_lib.mjs` | +227 −0 | L1-227 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/probes/j4-001-overview-tiles-no-trace.mjs` | +41 −0 | L1-41 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/probes/j4-002-screens-disagree.mjs` | +75 −0 | L1-75 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/probes/j4-003-forecast-assumptions.mjs` | +49 −0 | L1-49 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/probes/j4-004-sources-and-gaps.mjs` | +55 −0 | L1-55 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/probes/j4-005-confidence-method.mjs` | +43 −0 | L1-43 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/probes/j4-006-calendar-duplicates.mjs` | +42 −0 | L1-42 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/probes/j4-007-missing-tile-dropped.mjs` | +30 −0 | L1-30 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/probes/j4-012-model-downloads.mjs` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/probes/j4-low-checks.mjs` | +91 −0 | L1-91 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J4/report.md` | +51 −0 | L1-51 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-001-failed-run.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-001-probe-output.txt` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-002-cp6-exposures-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-002-forecast-scenarios-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-002-library-list-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-002-probe-output.txt` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-002-run-activity-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-002-scroll-sweep.txt` | +37 −0 | L1-37 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-003-focus-log.txt` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-004-one-card.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-004-probe-output.txt` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-005-changes.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-005-history.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-006-long-name-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-007-no-report.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-008-history-390.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-010-report-texts.txt` | +605 −0 | L1-605 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-010-review-limits.txt` | +30 −0 | L1-30 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-011-library-two-issuers.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/evidence/J5-low-checks.json` | +42 −0 | L1-42 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/findings.jsonl` | +11 −0 | L1-11 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/journey.md` | +106 −0 | L1-106 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/probes/_j5lib.cjs` | +267 −0 | L1-267 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/probes/j5-001-failed-run-explanation.cjs` | +30 −0 | L1-30 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/probes/j5-002-narrow-tables-cut-off.cjs` | +66 −0 | L1-66 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/probes/j5-002b-scroll-sweep.cjs` | +34 −0 | L1-34 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/probes/j5-003-focus-lost-on-navigation.cjs` | +56 −0 | L1-56 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/probes/j5-004-long-names-share-issuer-id.cjs` | +42 −0 | L1-42 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/probes/j5-010-accepted-limits.cjs` | +39 −0 | L1-39 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/probes/j5-low-checks.cjs` | +70 −0 | L1-70 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J5/report.md` | +27 −0 | L1-27 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-001-after-download-handoffs.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-001-probe-output.txt` | +5 −0 | L1-5 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-002-evidence-after-link.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-002-overview-scrolled.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-002-probe-output.txt` | +5 −0 | L1-5 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-003-probe-output.txt` | +5 −0 | L1-5 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-004-model-trace-no-such-issuer.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-004-probe-output.txt` | +5 −0 | L1-5 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-005-probe-output.txt` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-005-start-a-run-from-home.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-006-corvane-history.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-006-probe-output.txt` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-007-overview-module-rows.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-007-overview-tab-strip.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-007-probe-output.txt` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-008-probe-output.txt` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-009-probe-output.txt` | +11 −0 | L1-11 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-010-probe-output.txt` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-010-run-started-claim.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/evidence/j6-low-probe-output.txt` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/findings.jsonl` | +17 −0 | L1-17 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/journey.md` | +48 −0 | L1-48 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/probes/_j6lib.cjs` | +53 −0 | L1-53 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/probes/j6-download-link-deadend.cjs` | +34 −0 | L1-34 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/probes/j6-focus-lost-after-tab-activation.cjs` | +42 −0 | L1-42 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/probes/j6-forecast-tab-vs-module.cjs` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/probes/j6-home-cards-vs-history.cjs` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/probes/j6-low-checks.cjs` | +63 −0 | L1-63 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/probes/j6-model-links-no-such-issuer.cjs` | +40 −0 | L1-40 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/probes/j6-net-leverage-basis.cjs` | +34 −0 | L1-34 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/probes/j6-routes-without-inbound-link.cjs` | +53 −0 | L1-53 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/probes/j6-scroll-carried-across-pages.cjs` | +41 −0 | L1-41 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/probes/j6-start-run-buttons-lead-to-example.cjs` | +34 −0 | L1-34 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/probes/j6-static-submit-claims-run-started.cjs` | +51 −0 | L1-51 |
| added | `docs/audit/2026-11-16-final/output/3-journeys/J6/report.md` | +47 −0 | L1-47 |
| added | `docs/audit/2026-11-16-final/output/4-register/baseline-findings.jsonl` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/4-register/groups.md` | +126 −0 | L1-126 |
| added | `docs/audit/2026-11-16-final/output/4-register/harmony.md` | +1322 −0 | L1-1322 |
| added | `docs/audit/2026-11-16-final/output/4-register/lead-tools/build_register.py` | +194 −0 | L1-194 |
| added | `docs/audit/2026-11-16-final/output/4-register/lead-tools/check_outputs.py` | +198 −0 | L1-198 |
| added | `docs/audit/2026-11-16-final/output/4-register/lead-tools/clusters.json` | +506 −0 | L1-506 |
| added | `docs/audit/2026-11-16-final/output/4-register/lead-tools/prompt-repair-1.md` | +44 −0 | L1-44 |
| added | `docs/audit/2026-11-16-final/output/4-register/lead-tools/requirements_table.py` | +410 −0 | L1-410 |
| added | `docs/audit/2026-11-16-final/output/4-register/lead-tools/rulings.json` | +894 −0 | L1-894 |
| added | `docs/audit/2026-11-16-final/output/4-register/lead-tools/tasks.json` | +651 −0 | L1-651 |
| added | `docs/audit/2026-11-16-final/output/4-register/lead-tools/write_docs.py` | +322 −0 | L1-322 |
| added | `docs/audit/2026-11-16-final/output/4-register/owner-decisions.md` | +213 −0 | L1-213 |
| added | `docs/audit/2026-11-16-final/output/4-register/parked.md` | +37 −0 | L1-37 |
| added | `docs/audit/2026-11-16-final/output/4-register/register.jsonl` | +523 −0 | L1-523 |
| added | `docs/audit/2026-11-16-final/output/4-register/register.md` | +457 −0 | L1-457 |
| added | `docs/audit/2026-11-16-final/output/4-register/repair-findings.jsonl` | +41 −0 | L1-41 |
| added | `docs/audit/2026-11-16-final/output/4-register/report.md` | +90 −0 | L1-90 |
| added | `docs/audit/2026-11-16-final/output/4-register/tasks.md` | +751 −0 | L1-751 |
| added | `docs/audit/2026-11-16-final/output/4-register/verify/A.jsonl` | +12 −0 | L1-12 |
| added | `docs/audit/2026-11-16-final/output/4-register/verify/B.jsonl` | +15 −0 | L1-15 |
| added | `docs/audit/2026-11-16-final/output/4-register/verify/BRIEF.md` | +70 −0 | L1-70 |
| added | `docs/audit/2026-11-16-final/output/4-register/verify/C.jsonl` | +12 −0 | L1-12 |
| added | `docs/audit/2026-11-16-final/output/4-register/verify/D.jsonl` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-16-final/output/4-register/verify/E.jsonl` | +13 −0 | L1-13 |
| added | `docs/audit/2026-11-16-final/output/4-register/verify/F.jsonl` | +15 −0 | L1-15 |
| added | `docs/audit/2026-11-16-final/output/4-register/verify/G.jsonl` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-16-final/output/4-register/verify/H.jsonl` | +12 −0 | L1-12 |
| added | `docs/audit/2026-11-16-final/output/4-register/verify/I.jsonl` | +13 −0 | L1-13 |
| added | `docs/audit/2026-11-16-final/output/4-register/verify/J.jsonl` | +12 −0 | L1-12 |
| added | `docs/audit/2026-11-16-final/output/4-register/verify/K.jsonl` | +15 −0 | L1-15 |
| added | `docs/audit/2026-11-16-final/output/4-register/verify/L.jsonl` | +14 −0 | L1-14 |
| added | `docs/audit/2026-11-16-final/output/4-register/verify/R.jsonl` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/4-register/verify/R4.jsonl` | +11 −0 | L1-11 |
| added | `docs/audit/2026-11-16-final/output/5-repair/BATCH-BRIEF.md` | +54 −0 | L1-54 |
| added | `docs/audit/2026-11-16-final/output/5-repair/R4-011.md` | +119 −0 | L1-119 |
| added | `docs/audit/2026-11-16-final/output/5-repair/R4-012-last-return.md` | +111 −0 | L1-111 |
| added | `docs/audit/2026-11-16-final/output/5-repair/R4-012-round2.md` | +125 −0 | L1-125 |
| added | `docs/audit/2026-11-16-final/output/5-repair/R4-015.md` | +104 −0 | L1-104 |
| added | `docs/audit/2026-11-16-final/output/5-repair/R4-020-final-web-consequences.md` | +71 −0 | L1-71 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T01-review-2-adversarial.md` | +163 −0 | L1-163 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T01-review-2.md` | +163 −0 | L1-163 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T01-review-3-adversarial.md` | +182 −0 | L1-182 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T01-review-3.md` | +179 −0 | L1-179 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T01-review-4-adversarial.md` | +137 −0 | L1-137 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T01-review-4.md` | +71 −0 | L1-71 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T01-review-adversarial.md` | +136 −0 | L1-136 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T01-review.md` | +99 −0 | L1-99 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T01.md` | +394 −0 | L1-394 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T01b-review-adversarial.md` | +143 −0 | L1-143 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T01b-review.md` | +57 −0 | L1-57 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T01b.md` | +159 −0 | L1-159 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T01c.md` | +16 −0 | L1-16 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T02-review-2.md` | +123 −0 | L1-123 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T02-review-3-adversarial.md` | +141 −0 | L1-141 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T02-review-3.md` | +149 −0 | L1-149 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T02-review-4-adversarial.md` | +67 −0 | L1-67 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T02-review-4.md` | +70 −0 | L1-70 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T02-review-adversarial.md` | +134 −0 | L1-134 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T02-review.md` | +118 −0 | L1-118 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T02.md` | +226 −0 | L1-226 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T03-review-2.md` | +199 −0 | L1-199 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T03-review.md` | +163 −0 | L1-163 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T03.md` | +221 −0 | L1-221 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T04-review-2.md` | +149 −0 | L1-149 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T04-review.md` | +81 −0 | L1-81 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T04.md` | +401 −0 | L1-401 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T05-review.md` | +157 −0 | L1-157 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T05.md` | +210 −0 | L1-210 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T06.md` | +17 −0 | L1-17 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T07-review-2.md` | +113 −0 | L1-113 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T07-review.md` | +172 −0 | L1-172 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T07.md` | +400 −0 | L1-400 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T07/probes-that-cannot-pass.txt` | +26 −0 | L1-26 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T07/walk-carried-work.cjs` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T07/walk-case-date.cjs` | +97 −0 | L1-97 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T07/walk-leave-and-return.cjs` | +217 −0 | L1-217 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T07/walk-lib.cjs` | +103 −0 | L1-103 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T07/walk-payload.cjs` | +91 −0 | L1-91 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T07/walk-random-steps.cjs` | +109 −0 | L1-109 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T07/walk-results.txt` | +243 −0 | L1-243 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T08-review.md` | +115 −0 | L1-115 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T08.md` | +113 −0 | L1-113 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T08/probe-output.txt` | +209 −0 | L1-209 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T08/walk-results.txt` | +37 −0 | L1-37 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T08/walk-t08.cjs` | +133 −0 | L1-133 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09-review-2-adversarial.md` | +116 −0 | L1-116 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09-review-2.md` | +142 −0 | L1-142 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09-review-3-adversarial.md` | +106 −0 | L1-106 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09-review-3.md` | +125 −0 | L1-125 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09-review-adversarial.md` | +99 −0 | L1-99 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09-review.md` | +94 −0 | L1-94 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09.md` | +180 −0 | L1-180 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/after-j2-003.txt` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/after-j2-mistakes.txt` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/after-j5-004.txt` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/after-p04.json` | +150 −0 | L1-150 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/after-p05.json` | +69 −0 | L1-69 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/after-walk-issuer-id.txt` | +11 −0 | L1-11 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/after-walk-remove-bad-file.txt` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/after2-j2-003-unreadable-document-message.txt` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/after2-j2-documents-step-mistakes.txt` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/after2-j5-004-word-boundary.txt` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/after2-j5-004.txt` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/after3-j2-003.txt` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/after3-j2-mistakes.txt` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/after3-j5-004.txt` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/after3-walk-issuer-id.txt` | +12 −0 | L1-12 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/after3-walk-remove-bad-file.txt` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/before-j2-003.txt` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/before-j2-mistakes.txt` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/before-j5-004.txt` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/before-p04.json` | +154 −0 | L1-154 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/before-p05.json` | +69 −0 | L1-69 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/before-walk-remove-bad-file.txt` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/walk-issuer-id.cjs` | +104 −0 | L1-104 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T09/walk-remove-bad-file.cjs` | +62 −0 | L1-62 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T10-review-adversarial.md` | +78 −0 | L1-78 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T10-review.md` | +92 −0 | L1-92 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T10.md` | +58 −0 | L1-58 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T10/after-walk.txt` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T10/before-walk.txt` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T10/review-tails/backend-red.txt` | +100 −0 | L1-100 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T10/review-tails/capacity-red.txt` | +25 −0 | L1-25 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T10/review-tails/ui-red.txt` | +26 −0 | L1-26 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T10/walk-abandoned-drafts.cjs` | +41 −0 | L1-41 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T11-review-2.md` | +62 −0 | L1-62 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T11-review.md` | +74 −0 | L1-74 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T11.md` | +220 −0 | L1-220 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T12-review-2.md` | +138 −0 | L1-138 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T12-review.md` | +134 −0 | L1-134 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T12.md` | +230 −0 | L1-230 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T13.md` | +1018 −0 | L1-1018 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T14.md` | +259 −0 | L1-259 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T15.md` | +429 −0 | L1-429 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T16.md` | +1150 −0 | L1-1150 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T17.md` | +206 −0 | L1-206 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T18.md` | +71 −0 | L1-71 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T19.md` | +358 −0 | L1-358 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T20.md` | +702 −0 | L1-702 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T21.md` | +365 −0 | L1-365 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T22-round2.md` | +116 −0 | L1-116 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T22.md` | +54 −0 | L1-54 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T23.md` | +83 −0 | L1-83 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T24.md` | +16 −0 | L1-16 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T25.md` | +243 −0 | L1-243 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T26.md` | +90 −0 | L1-90 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T27.md` | +231 −0 | L1-231 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T28.md` | +11 −0 | L1-11 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T29.md` | +108 −0 | L1-108 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T30.md` | +85 −0 | L1-85 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T31.md` | +113 −0 | L1-113 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T32.md` | +90 −0 | L1-90 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T33.md` | +222 −0 | L1-222 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T34.md` | +104 −0 | L1-104 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T35.md` | +294 −0 | L1-294 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T36.md` | +74 −0 | L1-74 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T37.md` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T38.md` | +222 −0 | L1-222 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T39.md` | +266 −0 | L1-266 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T40.md` | +125 −0 | L1-125 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T41.md` | +199 −0 | L1-199 |
| added | `docs/audit/2026-11-16-final/output/5-repair/T42.md` | +28 −0 | L1-28 |
| added | `docs/audit/2026-11-16-final/output/5-repair/audit-data-sync.json` | +107 −0 | L1-107 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-a-review.md` | +216 −0 | L1-216 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-a.md` | +229 −0 | L1-229 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-audit-tools-review.md` | +91 −0 | L1-91 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-audit-tools-round2-review.md` | +57 −0 | L1-57 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-audit-tools-round2.md` | +59 −0 | L1-59 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-audit-tools.md` | +114 −0 | L1-114 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-b-review.md` | +178 −0 | L1-178 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-b.md` | +268 −0 | L1-268 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-b2-review.md` | +192 −0 | L1-192 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-c-review.md` | +255 −0 | L1-255 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-c.md` | +193 −0 | L1-193 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-charts-shared.md` | +112 −0 | L1-112 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-connected-evidence.md` | +103 −0 | L1-103 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-connected-shell.md` | +84 −0 | L1-84 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-connected-start.md` | +135 −0 | L1-135 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-contract-docs.md` | +112 −0 | L1-112 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-draft-review-tails.md` | +83 −0 | L1-83 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-fixture-followups-round2.md` | +56 −0 | L1-56 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-fixture-followups.md` | +95 −0 | L1-95 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-forecast.md` | +22 −0 | L1-22 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-integration.md` | +106 −0 | L1-106 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-inventory.json` | +9031 −0 | L1-9031 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-inventory.md` | +295 −0 | L1-295 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-report-followups.md` | +134 −0 | L1-134 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-runtime-metadata.md` | +152 −0 | L1-152 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-static-followups-round2.md` | +70 −0 | L1-70 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-static-followups.md` | +122 −0 | L1-122 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-static-library-run.md` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-static-pair-review.md` | +207 −0 | L1-207 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch-ui-review-tails.md` | +123 −0 | L1-123 |
| added | `docs/audit/2026-11-16-final/output/5-repair/batch.md` | +44 −0 | L1-44 |
| added | `docs/audit/2026-11-16-final/output/5-repair/charts-shared-evidence/browser-after.json` | +138 −0 | L1-138 |
| added | `docs/audit/2026-11-16-final/output/5-repair/charts-shared-evidence/metric-cards-after.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/5-repair/charts-shared-evidence/test-first-cards.txt` | +13 −0 | L1-13 |
| added | `docs/audit/2026-11-16-final/output/5-repair/charts-shared-evidence/test-first-charts.txt` | +40 −0 | L1-40 |
| added | `docs/audit/2026-11-16-final/output/5-repair/charts-shared-evidence/test-first-confidence.txt` | +9 −0 | L1-9 |
| added | `docs/audit/2026-11-16-final/output/5-repair/charts-shared-evidence/test-first-fonts.txt` | +115 −0 | L1-115 |
| added | `docs/audit/2026-11-16-final/output/5-repair/charts-shared-evidence/test-first-forecast-unit.txt` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/closure-current.json` | +24387 −0 | L1-24387 |
| added | `docs/audit/2026-11-16-final/output/5-repair/closure-current.md` | +295 −0 | L1-295 |
| added | `docs/audit/2026-11-16-final/output/5-repair/closure-planning-63a12ceb.json` | +72116 −0 | L1-72116 |
| added | `docs/audit/2026-11-16-final/output/5-repair/closure-planning-63a12ceb.md` | +294 −0 | L1-294 |
| added | `docs/audit/2026-11-16-final/output/5-repair/completion-evidence/group2/repair2-final-format.log` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/completion-evidence/group2/repair2-final-lint.log` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/completion-evidence/group2/repair2-final-types.log` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/completion-evidence/group2/repair2-r4-001-backport.log` | +9 −0 | L1-9 |
| added | `docs/audit/2026-11-16-final/output/5-repair/completion-evidence/group2/repair2-t18-t22-combined-python.log` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/5-repair/completion-evidence/group2/repair2-t18-t22-combined-web.log` | +9 −0 | L1-9 |
| added | `docs/audit/2026-11-16-final/output/5-repair/completion-evidence/group2/repair2-t18-t22-quality.log` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/contract-doc-scope.md` | +123 −0 | L1-123 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/base-main-audit-tools-quality.json` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/combined-bb94/commands.json` | +74 −0 | L1-74 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/combined-bb94/dependency-analysis.json` | +1826 −0 | L1-1826 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/combined-bb94/file-gate.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/combined-bb94/file-gate.log` | +189 −0 | L1-189 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/combined-bb94/frontend.md` | +61 −0 | L1-61 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/combined-bb94/identity-reconciliation.json` | +18 −0 | L1-18 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/combined-bb94/merge.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/combined-bb94/proof-connected.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/combined-bb94/proof-connected.log` | +19 −0 | L1-19 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/combined-bb94/python-first-pass.md` | +176 −0 | L1-176 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/combined-bb94/python-pathway-rerun.log` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/combined-bb94/quality.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/combined-bb94/quality.log` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/combined-bb94/script-tests.log` | +85 −0 | L1-85 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/combined-bb94/source-after.json` | +651 −0 | L1-651 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/combined-bb94/summary.json` | +177 −0 | L1-177 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/final-web-consequences/format.log` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/final-web-consequences/full-suite-linkstyle-red.log` | +42 −0 | L1-42 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/final-web-consequences/green.log` | +150 −0 | L1-150 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/final-web-consequences/lint.log` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/final-web-consequences/quality.log` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/final-web-consequences/red.log` | +574 −0 | L1-574 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/final-web-consequences/typecheck.log` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/issued-record-fixture/diff-check.log` | +0 −0 | — |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/issued-record-fixture/format.log` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/issued-record-fixture/green.log` | +15 −0 | L1-15 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/issued-record-fixture/green.xml` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/issued-record-fixture/import-paths.log` | +5 −0 | L1-5 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/issued-record-fixture/quality.log` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/issued-record-fixture/red.log` | +25 −0 | L1-25 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/issued-record-fixture/red.xml` | +12 −0 | L1-12 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/actual-after-chrome.json` | +221 −0 | L1-221 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/actual-after-edge.json` | +221 −0 | L1-221 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/actual-before.json` | +220 −0 | L1-220 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/actual-fixture-after.json` | +145 −0 | L1-145 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/actual-fixture-before.json` | +132 −0 | L1-132 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/adversarial-portable.mjs` | +23 −0 | L1-23 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/format.txt` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/frontend-affected.txt` | +11 −0 | L1-11 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/frontend-related.txt` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/lint.txt` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/python-final.txt` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/python.txt` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/quality-before-cleanup.txt` | +42 −0 | L1-42 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/quality-final.txt` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/quality.txt` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/red-bridge.txt` | +60 −0 | L1-60 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/red-python.txt` | +57 −0 | L1-57 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/red-web.txt` | +30 −0 | L1-30 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/source-citation-checks.json` | +26 −0 | L1-26 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/source-citation-chrome.json` | +245 −0 | L1-245 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/source-citation-edge.json` | +245 −0 | L1-245 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/source-citation-fixture.json` | +415 −0 | L1-415 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/source-citation-fixture.py` | +119 −0 | L1-119 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22-round2/typecheck.txt` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/native-source-fidelity.json` | +2871 −0 | L1-2871 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/native-source-fidelity.txt` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-C5-003-probe.txt` | +38 −0 | L1-38 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-J4-005-probe.txt` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-affected-web.txt` | +9 −0 | L1-9 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-browser-proof.json` | +2871 −0 | L1-2871 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-chrome-drawer.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-duplication.txt` | +625 −0 | L1-625 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-edge-drawer.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-final-focused.txt` | +9 −0 | L1-9 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-format.txt` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-lint.txt` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-python.txt` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-quality.txt` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-red-python.txt` | +97 −0 | L1-97 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-red-real-placeholder.txt` | +48 −0 | L1-48 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-red-split-qualification.txt` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-red-web.txt` | +344 −0 | L1-344 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-types.txt` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/evidence/t22/t22-unused.txt` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/README.md` | +346 −0 | L1-346 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/VERIFICATION-draft.md` | +18 −0 | L1-18 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after-report.md` | +116 −0 | L1-116 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/_surface.json` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/calendar.json` | +522 −0 | L1-522 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/changes-paired-run-fixture-presentation-table.json` | +124 −0 | L1-124 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/changes-paired-run-fixture.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/changes.json` | +65 −0 | L1-65 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/evidence-checks.json` | +2076 −0 | L1-2076 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/evidence-gaps.json` | +83 −0 | L1-83 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/evidence-record.json` | +821 −0 | L1-821 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/evidence-sources.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/evidence-summary.json` | +153 −0 | L1-153 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/evidence-trace.json` | +134 −0 | L1-134 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/forecast-case-downside-shock.json` | +1670 −0 | L1-1670 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/forecast.json` | +1672 −0 | L1-1672 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/history.json` | +69 −0 | L1-69 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/modules-cp-0.json` | +266 −0 | L1-266 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/modules-cp-1.json` | +498 −0 | L1-498 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/modules-cp-1a.json` | +271 −0 | L1-271 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/modules-cp-2.json` | +181 −0 | L1-181 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/modules-cp-2a.json` | +322 −0 | L1-322 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/modules-cp-2d.json` | +269 −0 | L1-269 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/modules-cp-2e.json` | +497 −0 | L1-497 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/modules-cp-2g.json` | +144 −0 | L1-144 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/modules-cp-3.json` | +345 −0 | L1-345 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/modules-cp-3c.json` | +248 −0 | L1-248 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/modules-cp-4.json` | +300 −0 | L1-300 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/modules-cp-5.json` | +163 −0 | L1-163 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/modules-cp-6.json` | +321 −0 | L1-321 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/modules-cp-dr.json` | +215 −0 | L1-215 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/modules-default.json` | +498 −0 | L1-498 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/connected/overview.json` | +462 −0 | L1-462 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/index.json` | +8036 −0 | L1-8036 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/_surface.json` | +5 −0 | L1-5 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-ardenne-cable-2026-03-31-changes.json` | +60 −0 | L1-60 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-ardenne-cable-2026-03-31-evidence-gaps.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-ardenne-cable-2026-03-31-evidence-record.json` | +159 −0 | L1-159 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-ardenne-cable-2026-03-31-evidence-sources.json` | +94 −0 | L1-94 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-ardenne-cable-2026-03-31-evidence-summary.json` | +109 −0 | L1-109 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-ardenne-cable-2026-03-31-evidence-trace.json` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-ardenne-cable-2026-03-31-modules-business-profile.json` | +92 −0 | L1-92 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-ardenne-cable-2026-03-31-modules-source-readiness.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-ardenne-cable-2026-03-31-modules.json` | +92 −0 | L1-92 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-ardenne-cable-2026-03-31-overview.json` | +103 −0 | L1-103 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-ardenne-cable-history.json` | +54 −0 | L1-54 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-brevane-marine-history.json` | +52 −0 | L1-52 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-brevane-marine-r-0412-changes.json` | +60 −0 | L1-60 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-brevane-marine-r-0412-evidence-gaps.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-brevane-marine-r-0412-evidence-record.json` | +159 −0 | L1-159 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-brevane-marine-r-0412-evidence-sources.json` | +94 −0 | L1-94 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-brevane-marine-r-0412-evidence-summary.json` | +109 −0 | L1-109 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-brevane-marine-r-0412-evidence-trace.json` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-brevane-marine-r-0412-modules-business-profile.json` | +93 −0 | L1-93 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-brevane-marine-r-0412-modules-source-readiness.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-brevane-marine-r-0412-modules.json` | +93 −0 | L1-93 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-brevane-marine-r-0412-overview.json` | +96 −0 | L1-96 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-corvane-packaging-2026-06-30-changes.json` | +60 −0 | L1-60 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-corvane-packaging-2026-06-30-evidence-gaps.json` | +111 −0 | L1-111 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-corvane-packaging-2026-06-30-evidence-record.json` | +159 −0 | L1-159 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-corvane-packaging-2026-06-30-evidence-sources.json` | +94 −0 | L1-94 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-corvane-packaging-2026-06-30-evidence-summary.json` | +109 −0 | L1-109 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-corvane-packaging-2026-06-30-evidence-trace.json` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-corvane-packaging-2026-06-30-modules-business-profile.json` | +92 −0 | L1-92 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-corvane-packaging-2026-06-30-modules-source-readiness.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-corvane-packaging-2026-06-30-modules.json` | +92 −0 | L1-92 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-corvane-packaging-2026-06-30-overview.json` | +113 −0 | L1-113 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-corvane-packaging-history.json` | +54 −0 | L1-54 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-changes.json` | +60 −0 | L1-60 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-evidence-gaps.json` | +150 −0 | L1-150 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-evidence-record.json` | +159 −0 | L1-159 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-evidence-sources.json` | +113 −0 | L1-113 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-evidence-summary.json` | +109 −0 | L1-109 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-evidence-trace.json` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-modules-business-profile.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-modules-capital-structure.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-modules-cash-flow-and-liquidity.json` | +127 −0 | L1-127 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-modules-covenants-and-documentation.json` | +127 −0 | L1-127 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-modules-credit-snapshot.json` | +129 −0 | L1-129 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-modules-environmental-social-and-govern.json` | +127 −0 | L1-127 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-modules-financial-performance.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-modules-forecast.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-modules-industry-and-competition.json` | +127 −0 | L1-127 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-modules-management-and-governance.json` | +129 −0 | L1-129 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-modules-peer-comparison.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-modules-rating-outlook.json` | +127 −0 | L1-127 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-modules-recovery.json` | +127 −0 | L1-127 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-modules.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2025-09-30-overview.json` | +174 −0 | L1-174 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-changes-presentation-table.json` | +115 −0 | L1-115 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-changes.json` | +106 −0 | L1-106 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-evidence-gaps.json` | +143 −0 | L1-143 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-evidence-record.json` | +162 −0 | L1-162 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-evidence-sources.json` | +134 −0 | L1-134 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-evidence-summary.json` | +111 −0 | L1-111 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-evidence-trace.json` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-modules-business-profile.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-modules-capital-structure.json` | +133 −0 | L1-133 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-modules-cash-flow-and-liquidity.json` | +117 −0 | L1-117 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-modules-covenants-and-documentation.json` | +132 −0 | L1-132 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-modules-credit-snapshot.json` | +133 −0 | L1-133 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-modules-environmental-social-and-govern.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-modules-financial-performance.json` | +117 −0 | L1-117 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-modules-forecast.json` | +117 −0 | L1-117 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-modules-industry-and-competition.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-modules-management-and-governance.json` | +133 −0 | L1-133 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-modules-peer-comparison.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-modules-rating-outlook.json` | +132 −0 | L1-132 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-modules-recovery.json` | +117 −0 | L1-117 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-modules.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-03-31-overview.json` | +181 −0 | L1-181 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-06-30-changes.json` | +56 −0 | L1-56 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-06-30-modules.json` | +56 −0 | L1-56 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-06-30-overview.json` | +56 −0 | L1-56 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-changes-presentation-table.json` | +162 −0 | L1-162 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-changes.json` | +160 −0 | L1-160 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-evidence-gaps.json` | +208 −0 | L1-208 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-evidence-record.json` | +278 −0 | L1-278 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-evidence-sources.json` | +171 −0 | L1-171 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-evidence-summary.json` | +111 −0 | L1-111 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-evidence-trace.json` | +609 −0 | L1-609 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-modules-business-profile.json` | +256 −0 | L1-256 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-modules-capital-structure.json` | +583 −0 | L1-583 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-modules-cash-flow-and-liquidity.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-modules-covenants-and-documentation.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-modules-credit-snapshot.json` | +132 −0 | L1-132 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-modules-environmental-social-and-govern.json` | +130 −0 | L1-130 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-modules-financial-performance.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-modules-forecast.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-modules-industry-and-competition.json` | +130 −0 | L1-130 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-modules-management-and-governance.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-modules-peer-comparison.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-modules-rating-outlook.json` | +132 −0 | L1-132 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-modules-recovery.json` | +117 −0 | L1-117 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-modules.json` | +256 −0 | L1-256 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-2026-09-30-overview.json` | +279 −0 | L1-279 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-halden-aerostructures-history.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-home.json` | +111 −0 | L1-111 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-changes.json` | +60 −0 | L1-60 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-evidence-gaps.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-evidence-record.json` | +159 −0 | L1-159 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-evidence-sources.json` | +94 −0 | L1-94 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-evidence-summary.json` | +111 −0 | L1-111 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-evidence-trace.json` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-modules-business-profile.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-modules-capital-structure.json` | +116 −0 | L1-116 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-modules-cash-flow-and-liquidity.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-modules-covenants-and-documentation.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-modules-credit-snapshot.json` | +116 −0 | L1-116 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-modules-environmental-social-and-governance.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-modules-financial-performance.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-modules-forecast.json` | +116 −0 | L1-116 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-modules-industry-and-competition.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-modules-management-and-governance.json` | +132 −0 | L1-132 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-modules-peer-comparison.json` | +116 −0 | L1-116 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-modules-rating-outlook.json` | +116 −0 | L1-116 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-modules-recovery.json` | +116 −0 | L1-116 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-modules.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-2026-09-30-overview.json` | +159 −0 | L1-159 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-lumora-health-history.json` | +45 −0 | L1-45 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-tessaly-foods-2026-09-30-changes.json` | +60 −0 | L1-60 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-tessaly-foods-2026-09-30-evidence-gaps.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-tessaly-foods-2026-09-30-evidence-record.json` | +159 −0 | L1-159 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-tessaly-foods-2026-09-30-evidence-sources.json` | +94 −0 | L1-94 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-tessaly-foods-2026-09-30-evidence-summary.json` | +109 −0 | L1-109 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-tessaly-foods-2026-09-30-evidence-trace.json` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-tessaly-foods-2026-09-30-modules-business-profile.json` | +93 −0 | L1-93 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-tessaly-foods-2026-09-30-modules-source-readiness.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-tessaly-foods-2026-09-30-modules.json` | +93 −0 | L1-93 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-tessaly-foods-2026-09-30-overview.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-tessaly-foods-history.json` | +45 −0 | L1-45 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-2025-06-30-changes.json` | +61 −0 | L1-61 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-2025-06-30-evidence-gaps.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-2025-06-30-evidence-record.json` | +173 −0 | L1-173 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-2025-06-30-evidence-sources.json` | +91 −0 | L1-91 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-2025-06-30-evidence-summary.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-2025-06-30-evidence-trace.json` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-2025-06-30-modules-financial-model-and-forecast.json` | +93 −0 | L1-93 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-2025-06-30-modules.json` | +93 −0 | L1-93 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-2025-06-30-overview.json` | +144 −0 | L1-144 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-changes.json` | +61 −0 | L1-61 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-evidence-gaps.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-evidence-record.json` | +309 −0 | L1-309 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-evidence-sources.json` | +91 −0 | L1-91 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-evidence-summary.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-evidence-trace.json` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-modules-business-profile.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-modules-capital-structure.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-modules-covenants.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-modules-credit-snapshot.json` | +116 −0 | L1-116 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-modules-documentation-review.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-modules-financial-analysis.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-modules-financial-model-and-forecast.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-modules-liquidity.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-modules-management-and-ownership.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-modules-peer-comparison.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-modules-rating-view.json` | +116 −0 | L1-116 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-modules-recovery.json` | +118 −0 | L1-118 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-modules-risks-and-watch-list.json` | +116 −0 | L1-116 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-modules.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-capped-overview.json` | +139 −0 | L1-139 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-changes.json` | +61 −0 | L1-61 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-evidence-gaps.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-evidence-record.json` | +309 −0 | L1-309 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-evidence-sources.json` | +91 −0 | L1-91 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-evidence-summary.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-evidence-trace.json` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-modules-business-profile.json` | +138 −0 | L1-138 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-modules-capital-structure.json` | +123 −0 | L1-123 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-modules-covenants.json` | +123 −0 | L1-123 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-modules-credit-snapshot.json` | +123 −0 | L1-123 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-modules-documentation-review.json` | +138 −0 | L1-138 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-modules-financial-analysis.json` | +125 −0 | L1-125 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-modules-financial-model-and-forecast.json` | +123 −0 | L1-123 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-modules-liquidity.json` | +123 −0 | L1-123 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-modules-management-and-ownership.json` | +123 −0 | L1-123 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-modules-peer-comparison.json` | +123 −0 | L1-123 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-modules-rating-view.json` | +123 −0 | L1-123 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-modules-recovery.json` | +123 −0 | L1-123 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-modules-risks-and-watch-list.json` | +123 −0 | L1-123 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-modules.json` | +138 −0 | L1-138 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-failed-overview.json` | +139 −0 | L1-139 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-changes.json` | +61 −0 | L1-61 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-evidence-gaps.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-evidence-record.json` | +309 −0 | L1-309 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-evidence-sources.json` | +91 −0 | L1-91 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-evidence-summary.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-evidence-trace.json` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-modules-business-profile.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-modules-capital-structure.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-modules-covenants.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-modules-credit-snapshot.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-modules-documentation-review.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-modules-financial-analysis.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-modules-financial-model-and-forecast.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-modules-liquidity.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-modules-management-and-ownership.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-modules-peer-comparison.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-modules-rating-view.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-modules-recovery.json` | +115 −0 | L1-115 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-modules-risks-and-watch-list.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-modules.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-finished-overview.json` | +140 −0 | L1-140 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-changes.json` | +61 −0 | L1-61 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-evidence-gaps.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-evidence-record.json` | +309 −0 | L1-309 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-evidence-sources.json` | +91 −0 | L1-91 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-evidence-summary.json` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-evidence-trace.json` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-modules-business-profile.json` | +135 −0 | L1-135 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-modules-capital-structure.json` | +135 −0 | L1-135 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-modules-covenants.json` | +122 −0 | L1-122 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-modules-credit-snapshot.json` | +120 −0 | L1-120 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-modules-documentation-review.json` | +135 −0 | L1-135 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-modules-financial-analysis.json` | +135 −0 | L1-135 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-modules-financial-model-and-forecast.json` | +120 −0 | L1-120 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-modules-liquidity.json` | +135 −0 | L1-135 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-modules-management-and-ownership.json` | +120 −0 | L1-120 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-modules-peer-comparison.json` | +120 −0 | L1-120 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-modules-rating-view.json` | +120 −0 | L1-120 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-modules-recovery.json` | +120 −0 | L1-120 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-modules-risks-and-watch-list.json` | +120 −0 | L1-120 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-modules.json` | +135 −0 | L1-135 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-activity-interrupted-overview.json` | +140 −0 | L1-140 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/library-transdigm-history.json` | +77 −0 | L1-77 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/model-runs.json` | +33 −0 | L1-33 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/model-transdigm-2025-06-30-analysis.json` | +257 −0 | L1-257 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/model-transdigm-2025-06-30-forecast.json` | +393 −0 | L1-393 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/model-transdigm-2025-06-30-front.json` | +171 −0 | L1-171 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/model-transdigm-2025-06-30-limitations.json` | +142 −0 | L1-142 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/model-transdigm-2025-06-30-portfolio-fit.json` | +253 −0 | L1-253 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/model-transdigm-2025-06-30-statements-case-downside-case.json` | +710 −0 | L1-710 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/after/static/model-transdigm-2025-06-30-statements.json` | +710 −0 | L1-710 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/_surface.json` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/calendar.json` | +518 −0 | L1-518 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/changes-paired-run-fixture-presentation-table.json` | +121 −0 | L1-121 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/changes-paired-run-fixture.json` | +125 −0 | L1-125 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/changes.json` | +62 −0 | L1-62 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/evidence-checks.json` | +2059 −0 | L1-2059 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/evidence-gaps.json` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/evidence-record.json` | +550 −0 | L1-550 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/evidence-sources.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/evidence-summary.json` | +146 −0 | L1-146 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/evidence-trace.json` | +133 −0 | L1-133 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/forecast-case-downside-shock.json` | +1637 −0 | L1-1637 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/forecast.json` | +1639 −0 | L1-1639 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/history.json` | +65 −0 | L1-65 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/modules-cp-0.json` | +246 −0 | L1-246 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/modules-cp-1.json` | +539 −0 | L1-539 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/modules-cp-1a.json` | +251 −0 | L1-251 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/modules-cp-2.json` | +161 −0 | L1-161 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/modules-cp-2a.json` | +302 −0 | L1-302 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/modules-cp-2d.json` | +249 −0 | L1-249 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/modules-cp-2e.json` | +480 −0 | L1-480 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/modules-cp-2g.json` | +123 −0 | L1-123 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/modules-cp-3.json` | +325 −0 | L1-325 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/modules-cp-3c.json` | +240 −0 | L1-240 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/modules-cp-4.json` | +280 −0 | L1-280 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/modules-cp-5.json` | +143 −0 | L1-143 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/modules-cp-6.json` | +295 −0 | L1-295 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/modules-cp-dr.json` | +195 −0 | L1-195 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/modules-default.json` | +539 −0 | L1-539 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/connected/overview.json` | +276 −0 | L1-276 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/index.json` | +134 −0 | L1-134 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/_surface.json` | +5 −0 | L1-5 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-brevane-marine-history.json` | +46 −0 | L1-46 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-brevane-marine-r-0412-changes.json` | +54 −0 | L1-54 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-brevane-marine-r-0412-evidence-gaps.json` | +107 −0 | L1-107 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-brevane-marine-r-0412-evidence-record.json` | +152 −0 | L1-152 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-brevane-marine-r-0412-evidence-sources.json` | +90 −0 | L1-90 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-brevane-marine-r-0412-evidence-summary.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-brevane-marine-r-0412-evidence-trace.json` | +77 −0 | L1-77 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-brevane-marine-r-0412-modules-business-profile.json` | +79 −0 | L1-79 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-brevane-marine-r-0412-modules-source-readiness.json` | +68 −0 | L1-68 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-brevane-marine-r-0412-modules.json` | +79 −0 | L1-79 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-brevane-marine-r-0412-overview.json` | +85 −0 | L1-85 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-changes.json` | +54 −0 | L1-54 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-evidence-gaps.json` | +147 −0 | L1-147 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-evidence-record.json` | +152 −0 | L1-152 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-evidence-sources.json` | +109 −0 | L1-109 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-evidence-summary.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-evidence-trace.json` | +77 −0 | L1-77 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-modules-business-profile.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-modules-capital-structure.json` | +103 −0 | L1-103 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-modules-cash-flow-and-liquidity.json` | +100 −0 | L1-100 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-modules-covenants-and-documentation.json` | +100 −0 | L1-100 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-modules-credit-snapshot.json` | +102 −0 | L1-102 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-modules-environmental-social-and-govern.json` | +100 −0 | L1-100 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-modules-financial-performance.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-modules-forecast.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-modules-industry-and-competition.json` | +100 −0 | L1-100 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-modules-management-and-governance.json` | +102 −0 | L1-102 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-modules-peer-comparison.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-modules-rating-outlook.json` | +100 −0 | L1-100 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-modules-recovery.json` | +100 −0 | L1-100 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-modules.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2025-09-30-overview.json` | +150 −0 | L1-150 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-changes-presentation-table.json` | +95 −0 | L1-95 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-changes.json` | +98 −0 | L1-98 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-evidence-gaps.json` | +140 −0 | L1-140 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-evidence-record.json` | +158 −0 | L1-158 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-evidence-sources.json` | +131 −0 | L1-131 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-evidence-summary.json` | +104 −0 | L1-104 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-evidence-trace.json` | +77 −0 | L1-77 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-modules-business-profile.json` | +100 −0 | L1-100 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-modules-capital-structure.json` | +102 −0 | L1-102 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-modules-cash-flow-and-liquidity.json` | +83 −0 | L1-83 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-modules-covenants-and-documentation.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-modules-credit-snapshot.json` | +102 −0 | L1-102 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-modules-environmental-social-and-govern.json` | +100 −0 | L1-100 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-modules-financial-performance.json` | +83 −0 | L1-83 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-modules-forecast.json` | +83 −0 | L1-83 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-modules-industry-and-competition.json` | +100 −0 | L1-100 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-modules-management-and-governance.json` | +102 −0 | L1-102 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-modules-peer-comparison.json` | +100 −0 | L1-100 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-modules-rating-outlook.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-modules-recovery.json` | +83 −0 | L1-83 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-modules.json` | +100 −0 | L1-100 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-03-31-overview.json` | +161 −0 | L1-161 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-06-30-changes.json` | +47 −0 | L1-47 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-06-30-modules.json` | +47 −0 | L1-47 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-06-30-overview.json` | +47 −0 | L1-47 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-changes-presentation-table.json` | +130 −0 | L1-130 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-changes.json` | +155 −0 | L1-155 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-evidence-gaps.json` | +205 −0 | L1-205 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-evidence-record.json` | +275 −0 | L1-275 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-evidence-sources.json` | +168 −0 | L1-168 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-evidence-summary.json` | +104 −0 | L1-104 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-evidence-trace.json` | +557 −0 | L1-557 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-modules-business-profile.json` | +226 −0 | L1-226 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-modules-capital-structure.json` | +522 −0 | L1-522 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-modules-cash-flow-and-liquidity.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-modules-covenants-and-documentation.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-modules-credit-snapshot.json` | +102 −0 | L1-102 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-modules-environmental-social-and-govern.json` | +100 −0 | L1-100 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-modules-financial-performance.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-modules-forecast.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-modules-industry-and-competition.json` | +100 −0 | L1-100 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-modules-management-and-governance.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-modules-peer-comparison.json` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-modules-rating-outlook.json` | +102 −0 | L1-102 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-modules-recovery.json` | +85 −0 | L1-85 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-modules.json` | +226 −0 | L1-226 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-2026-09-30-overview.json` | +264 −0 | L1-264 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-halden-aerostructures-history.json` | +96 −0 | L1-96 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/library-home.json` | +105 −0 | L1-105 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/model-runs.json` | +27 −0 | L1-27 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/model-transdigm-2025-06-30-analysis.json` | +253 −0 | L1-253 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/model-transdigm-2025-06-30-forecast.json` | +387 −0 | L1-387 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/model-transdigm-2025-06-30-front.json` | +167 −0 | L1-167 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/model-transdigm-2025-06-30-limitations.json` | +138 −0 | L1-138 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/model-transdigm-2025-06-30-portfolio-fit.json` | +249 −0 | L1-249 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/model-transdigm-2025-06-30-statements-case-downside-case.json` | +706 −0 | L1-706 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/before/static/model-transdigm-2025-06-30-statements.json` | +706 −0 | L1-706 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/capture-markers.test.mjs` | +289 −0 | L1-289 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/capture.mjs` | +1340 −0 | L1-1340 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/compare-after.json` | +8546 −0 | L1-8546 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/compare-after.md` | +366 −0 | L1-366 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/compare-before.json` | +6441 −0 | L1-6441 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/compare-before.md` | +123 −0 | L1-123 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/compare-diff.md` | +581 −0 | L1-581 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/compare-selftest.mjs` | +233 −0 | L1-233 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/compare.mjs` | +2871 −0 | L1-2871 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/connected-readback.json` | +2121 −0 | L1-2121 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/PRELIMINARY-base-blank-offline.json` | +15 −0 | L1-15 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/PRELIMINARY-base-build.log` | +50 −0 | L1-50 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/PRELIMINARY-base-capture.log` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/PRELIMINARY-base-offline.json` | +49 −0 | L1-49 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/PRELIMINARY-compare-selftest.log` | +29 −0 | L1-29 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/PRELIMINARY-offline-after.log` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/PRELIMINARY-offline-before.log` | +211 −0 | L1-211 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/PRELIMINARY-preparation.md` | +56 −0 | L1-56 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/PRELIMINARY-reviewed-guard-tests.log` | +11 −0 | L1-11 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/baseline-sha256.json` | +129 −0 | L1-129 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/capture-markers-contract.json` | +321 −0 | L1-321 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/final-bb94/compare-after.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/final-bb94/compare-diff.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/final-bb94/compare-selftest.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/final-bb94/compare-selftest.log` | +29 −0 | L1-29 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/final-bb94/connected/connected.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/final-bb94/connected/connected.log` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/final-bb94/connected/index.json` | +45 −0 | L1-45 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/final-bb94/connected/offline-blank-connected.json` | +15 −0 | L1-15 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/final-bb94/connected/offline-connected.json` | +168 −0 | L1-168 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/final-bb94/static/index.json` | +254 −0 | L1-254 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/final-bb94/static/offline-blank-static.json` | +15 −0 | L1-15 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/final-bb94/static/offline-static.json` | +824 −0 | L1-824 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/final-bb94/static/static.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/final-bb94/static/static.log` | +239 −0 | L1-239 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/guard-return/boundary-lint.log` | +0 −0 | — |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/guard-return/build.log` | +50 −0 | L1-50 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/guard-return/comparator-selftest.log` | +29 −0 | L1-29 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/guard-return/environment-setup-quality.log` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/guard-return/format.log` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/guard-return/green.log` | +13 −0 | L1-13 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/guard-return/immutable-after.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/guard-return/immutable-before.json` | +128 −0 | L1-128 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/guard-return/lint.log` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/guard-return/node-scripts-before-build.log` | +107 −0 | L1-107 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/guard-return/node-scripts.log` | +85 −0 | L1-85 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/guard-return/packager-inclusion.log` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/guard-return/quality.log` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/guard-return/red-final.log` | +142 −0 | L1-142 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/guard-return/red.log` | +143 −0 | L1-143 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/guard-return/typecheck.log` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/proof-local-consequences/boundary-lint.log` | +0 −0 | — |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/proof-local-consequences/format.log` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/proof-local-consequences/green.log` | +17 −0 | L1-17 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/proof-local-consequences/immutable-check.log` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/proof-local-consequences/lint.log` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/proof-local-consequences/native-observed-before.log` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/proof-local-consequences/node-scripts.log` | +85 −0 | L1-85 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/proof-local-consequences/quality.log` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/proof-local-consequences/red.log` | +79 −0 | L1-79 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/diagnostics/proof-local-consequences/typecheck.log` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/exact-new-items.json` | +4528 −0 | L1-4528 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/guard-return.md` | +100 −0 | L1-100 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/guard-return.test.mjs` | +304 −0 | L1-304 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/inventory.json` | +360 −0 | L1-360 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/missing-marker-capture.md` | +130 −0 | L1-130 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/proof-local-consequences.md` | +82 −0 | L1-82 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/proof-local-consequences.test.mjs` | +201 −0 | L1-201 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/static-readback.json` | +3733 −0 | L1-3733 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fidelity/verified-artifact-hashes.json` | +39 −0 | L1-39 |
| added | `docs/audit/2026-11-16-final/output/5-repair/fixture-followups-test-first.txt` | +62 −0 | L1-62 |
| added | `docs/audit/2026-11-16-final/output/5-repair/issued-record-fixture.md` | +59 −0 | L1-59 |
| added | `docs/audit/2026-11-16-final/output/5-repair/lead-connected-integration.md` | +730 −0 | L1-730 |
| added | `docs/audit/2026-11-16-final/output/5-repair/lead-review-group1-preliminary.md` | +382 −0 | L1-382 |
| added | `docs/audit/2026-11-16-final/output/5-repair/lead-review-group2-preliminary.md` | +73 −0 | L1-73 |
| added | `docs/audit/2026-11-16-final/output/5-repair/lead-review-repair1-lease.md` | +44 −0 | L1-44 |
| added | `docs/audit/2026-11-16-final/output/5-repair/lead-small-review-fixes.md` | +109 −0 | L1-109 |
| added | `docs/audit/2026-11-16-final/output/5-repair/matrices/amendments.md` | +344 −0 | L1-344 |
| added | `docs/audit/2026-11-16-final/output/5-repair/matrices/content-matrix.csv` | +348 −0 | L1-348 |
| added | `docs/audit/2026-11-16-final/output/5-repair/matrices/control-matrix.csv` | +65 −0 | L1-65 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/R4-001-source-pages.mjs` | +33 −0 | L1-33 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/R4-005-unusual-units.actual.json` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/R4-005-unusual-units.mjs` | +33 −0 | L1-33 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/R4-011/green.log` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/R4-011/quality.log` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/R4-011/red.log` | +92 −0 | L1-92 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/R4-012-forecast-callers-before.log` | +287 −0 | L1-287 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/R4-012-last-boundary-probe.mjs` | +57 −0 | L1-57 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/R4-012-last-return.log` | +156 −0 | L1-156 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/R4-012-round2-probe.mjs` | +41 −0 | L1-41 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/R4-012-round2.log` | +96 −0 | L1-96 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/R4-012-shared-reference-before.log` | +1265 −0 | L1-1265 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/charts-shared-browser.mjs` | +49 −0 | L1-49 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/contract-doc-scope-green.log` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/contract-doc-scope-red.log` | +13 −0 | L1-13 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/contract-doc-scope.mjs` | +66 −0 | L1-66 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/fidelity-capture-review-controls.mjs` | +72 −0 | L1-72 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/actual-scheduler-metadata.json` | +984 −0 | L1-984 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/chrome-record-diagnostic.json` | +129 −0 | L1-129 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/format-green.txt` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/format.txt` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/frontend-green.txt` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/frontend-unknown-red.txt` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/frontend.txt` | +50 −0 | L1-50 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/green-first.txt` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/http-green.txt` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/lint.txt` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/msedge-record-diagnostic.json` | +129 −0 | L1-129 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/python-green.txt` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/quality-first.txt` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/quality-green.txt` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/quality-own.txt` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/red.txt` | +29 −0 | L1-29 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/r4-015/typecheck.txt` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/reference-last-lead-boundary.json` | +159 −0 | L1-159 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/reference-last-lead-boundary.log` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/reference-predicate-review-probe.log` | +9 −0 | L1-9 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/reference-predicate-review-probe.mjs` | +41 −0 | L1-41 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/reference-round2-boundary-probe.mjs` | +57 −0 | L1-57 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/reference-round2-boundary.json` | +159 −0 | L1-159 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/review-draft-native.json` | +89 −0 | L1-89 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/review-draft-native.mjs` | +87 −0 | L1-87 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/review-small-history.json` | +72 −0 | L1-72 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/runtime-real-synthetic-review.before.log` | +11 −0 | L1-11 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/small-review-history.mjs` | +152 −0 | L1-152 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/small-review-loading.mjs` | +115 −0 | L1-115 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/t18-adversarial-final-chrome.json` | +155 −0 | L1-155 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/t18-adversarial-final-edge.json` | +155 −0 | L1-155 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/t18-adversarial-portable-before-chrome.json` | +155 −0 | L1-155 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/t18-adversarial-portable-before.json` | +64 −0 | L1-64 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/t18-adversarial-portable.mjs` | +76 −0 | L1-76 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/t18-primary-portable-after.json` | +329 −0 | L1-329 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/t18-primary-portable-before.json` | +276 −0 | L1-276 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/t18-primary-portable.mjs` | +68 −0 | L1-68 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/t22-adversarial-before-chrome.json` | +220 −0 | L1-220 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/t22-adversarial-fixture.json` | +132 −0 | L1-132 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/t22-adversarial-portable.mjs` | +23 −0 | L1-23 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/t22-adversarial-probe.json` | +173 −0 | L1-173 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/t22-confidence-trace.cjs` | +51 −0 | L1-51 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/t22-primary-fallback-before.json` | +173 −0 | L1-173 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/t22-primary-fixture-before.json` | +132 −0 | L1-132 |
| added | `docs/audit/2026-11-16-final/output/5-repair/probes/ui-review-tails.mjs` | +240 −0 | L1-240 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-R4-016.md` | +41 −0 | L1-41 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/R4-016-chrome-green.log` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/R4-016-edge-green.log` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/R4-016-eslint-green.log` | +0 −0 | — |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/R4-016-format-green.log` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/R4-016-startup-green.log` | +20 −0 | L1-20 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/R4-016-startup-red.log` | +29 −0 | L1-29 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/build-green.log` | +50 −0 | L1-50 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/chrome-blank-offline.json` | +30 −0 | L1-30 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/chrome-offline.json` | +534 −0 | L1-534 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/chrome-record-diagnostic.json` | +129 −0 | L1-129 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/evidence-eslint-green.log` | +0 −0 | — |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/evidence-format-green.log` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/final-eslint-green.log` | +0 −0 | — |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/final-format-green.log` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/final-unit-green.log` | +11 −0 | L1-11 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/format-green.log` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/frozen-chrome-blank-offline.json` | +34 −0 | L1-34 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/frozen-chrome-offline.json` | +482 −0 | L1-482 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/frozen-msedge-blank-offline.json` | +38 −0 | L1-38 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/frozen-msedge-offline.json` | +622 −0 | L1-622 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/guard-missing-red.log` | +25 −0 | L1-25 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/harness-independent-review.md` | +136 −0 | L1-136 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/iteration-1-red.log` | +45 −0 | L1-45 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/iteration-2-red.log` | +49 −0 | L1-49 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/iteration-3-red.log` | +63 −0 | L1-63 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/iteration-4-red.log` | +75 −0 | L1-75 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/iteration-5-red.log` | +49 −0 | L1-49 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/iteration-6-red.log` | +49 −0 | L1-49 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/iteration-7-red.log` | +49 −0 | L1-49 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/iteration-8-red.log` | +51 −0 | L1-51 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/iteration-9-red.log` | +51 −0 | L1-51 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/lint-green.log` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/log-hashes.json` | +229 −0 | L1-229 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/msedge-blank-offline.json` | +34 −0 | L1-34 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/msedge-offline.json` | +634 −0 | L1-634 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/msedge-record-diagnostic.json` | +129 −0 | L1-129 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/network-guard-browser-green.log` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/network-guard-browser.mjs` | +113 −0 | L1-113 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/network-guard-chrome-green.log` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/network-guard-edge-green.log` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/original-red.log` | +52 −0 | L1-52 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/route-only-redirect-red.log` | +37 −0 | L1-37 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/script-tests-green.log` | +85 −0 | L1-85 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/settled-execution-red.log` | +67 −0 | L1-67 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment-evidence/typecheck-green.log` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/5-repair/proof-alignment.md` | +171 −0 | L1-171 |
| added | `docs/audit/2026-11-16-final/output/5-repair/repair-2-completion.md` | +11 −0 | L1-11 |
| added | `docs/audit/2026-11-16-final/output/5-repair/report.md` | +57 −0 | L1-57 |
| added | `docs/audit/2026-11-16-final/output/5-repair/review-group-3.md` | +442 −0 | L1-442 |
| added | `docs/audit/2026-11-16-final/output/5-repair/review.md` | +37 −0 | L1-37 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/R4-015-adversarial-review.md` | +35 −0 | L1-35 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/R4-015-primary-review.md` | +40 −0 | L1-40 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/R4-016-review.md` | +21 −0 | L1-21 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/capture-markers-review.md` | +23 −0 | L1-23 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/contract-doc-scope-review.md` | +35 −0 | L1-35 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/fidelity-capture-review.md` | +127 −0 | L1-127 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/fidelity-guard-final-review.md` | +142 −0 | L1-142 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/final-web-consequences-review.md` | +24 −0 | L1-24 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/lead-connected-start-shell-review.md` | +119 −0 | L1-119 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/lead-evidence-static-library-review.md` | +70 −0 | L1-70 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/proof-alignment-review.md` | +136 −0 | L1-136 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/reference-last-review.md` | +34 −0 | L1-34 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/reference-predicate-review.md` | +49 −0 | L1-49 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/reference-round2-review.md` | +52 −0 | L1-52 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/repair1-lease-final-review.md` | +44 −0 | L1-44 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/report-charts-review.md` | +101 −0 | L1-101 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/runtime-contract-review.md` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/small-draft-ui-review.md` | +121 −0 | L1-121 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/t18-adversarial-review.md` | +54 −0 | L1-54 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/t18-primary-review-eaf0a879.md` | +86 −0 | L1-86 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/t18-primary-review.md` | +55 −0 | L1-55 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/t22-adversarial-review.md` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/t22-primary-review.md` | +39 −0 | L1-39 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/t22-round2-adversarial-review.md` | +29 −0 | L1-29 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/t22-round2-primary-review.md` | +42 −0 | L1-42 |
| added | `docs/audit/2026-11-16-final/output/5-repair/reviews/ui-tail-review.md` | +26 −0 | L1-26 |
| added | `docs/audit/2026-11-16-final/output/5-repair/sendoff-readonly-prep.md` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/5-repair/shots/T19-columns-3-label-after.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/5-repair/shots/T19-debt-stack-after.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/5-repair/shots/T19-static-stack-zero-after.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/5-repair/small-review-evidence/app-signal-green.log` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/5-repair/small-review-evidence/build-green.log` | +50 −0 | L1-50 |
| added | `docs/audit/2026-11-16-final/output/5-repair/small-review-evidence/format-green.log` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/5-repair/small-review-evidence/history-anchor-control.json` | +68 −0 | L1-68 |
| added | `docs/audit/2026-11-16-final/output/5-repair/small-review-evidence/history-green.json` | +72 −0 | L1-72 |
| added | `docs/audit/2026-11-16-final/output/5-repair/small-review-evidence/history-red.json` | +35 −0 | L1-35 |
| added | `docs/audit/2026-11-16-final/output/5-repair/small-review-evidence/lint-green.log` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/5-repair/small-review-evidence/loading-green.json` | +82 −0 | L1-82 |
| added | `docs/audit/2026-11-16-final/output/5-repair/small-review-evidence/quality-green.log` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/5-repair/small-review-evidence/tests-green.log` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/5-repair/small-review-evidence/tests-red.log` | +125 −0 | L1-125 |
| added | `docs/audit/2026-11-16-final/output/5-repair/small-review-evidence/types-green.log` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/5-repair/static-followups-evidence/browser-after.json` | +65 −0 | L1-65 |
| added | `docs/audit/2026-11-16-final/output/5-repair/static-followups-evidence/module-nav-768-after.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/5-repair/static-followups-evidence/module-nav-wide-after.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/5-repair/static-followups-evidence/module-nav-wide-before.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/5-repair/static-followups-evidence/round2-browser-after.json` | +112 −0 | L1-112 |
| added | `docs/audit/2026-11-16-final/output/5-repair/static-followups-evidence/round2-credit-snapshot-after.png` | binary | — |
| added | `docs/audit/2026-11-16-final/output/6-sweep/CONTRACT.md` | +49 −0 | L1-49 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/S6-036.md` | +40 −0 | L1-40 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/SW-01.md` | +48 −0 | L1-48 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/SW-02.md` | +50 −0 | L1-50 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/SW-03.md` | +69 −0 | L1-69 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/SW-D01.md` | +39 −0 | L1-39 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/SW-D05.md` | +76 −0 | L1-76 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/discovery.md` | +85 −0 | L1-85 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/before/render-routes.json` | +132 −0 | L1-132 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/before/render-timing.json` | +310 −0 | L1-310 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/before/render-timing.mjs` | +194 −0 | L1-194 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/before/stage0-tree-metrics.json` | +754 −0 | L1-754 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/before/summary.md` | +148 −0 | L1-148 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/before/test-metrics.json` | +300 −0 | L1-300 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/before/test-metrics.py` | +139 −0 | L1-139 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/before/tree-metrics.json` | +754 −0 | L1-754 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/before/tree-metrics.py` | +124 −0 | L1-124 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/bundle/after-python-jscpd.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/bundle/after-render.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/bundle/after-render.json` | +310 −0 | L1-310 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/bundle/after-tree-metrics.json` | +754 −0 | L1-754 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/bundle/before-duplication.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/bundle/before-python-jscpd.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/bundle/before-render.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/bundle/before-render.json` | +310 −0 | L1-310 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/bundle/before-tree-metrics.json` | +754 −0 | L1-754 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/bundle/before-unused.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/bundle/before-unused.log` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/bundle/duplication.json` | +89 −0 | L1-89 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/frontend/commands.json` | +332 −0 | L1-332 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/frontend/identity-reconciliation.json` | +28 −0 | L1-28 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/frontend/merge.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/frontend/report.md` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/frontend/shard-2.log` | +430 −0 | L1-430 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/frontend/source-after.json` | +702 −0 | L1-702 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/frontend/summary.json` | +134 −0 | L1-134 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/frontend/timings.json` | +14 −0 | L1-14 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/frontend/title-reproduction-audit-final-sweep.log` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/frontend/title-reproduction-audit-final.log` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/python/quality-results.json` | +114 −0 | L1-114 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/python/report.md` | +54 −0 | L1-54 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/python/results.json` | +680 −0 | L1-680 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/test-metrics.json` | +300 −0 | L1-300 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/audit.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/audit.log` | +5 −0 | L1-5 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/build.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/build.log` | +50 −0 | L1-50 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/connected-proof.json` | +161 −0 | L1-161 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/duplication.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/file-gate-retry.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/file-gate-retry.log` | +189 −0 | L1-189 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/file-gate.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/file-proxy-summary.json` | +285 −0 | L1-285 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/format-check.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/format-check.log` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/lint.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/lint.log` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/offline-file-retry.mjs` | +62 −0 | L1-62 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/pin` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/proof-connected.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/proof-connected.log` | +19 −0 | L1-19 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/test-scripts.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/test-scripts.log` | +85 −0 | L1-85 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/typecheck.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/typecheck.log` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/unused.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/integrated/web/unused.log` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/sw-d05/after.json` | +30 −0 | L1-30 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/sw-d05/after.log` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/sw-d05/before.json` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/sw-d05/before.log` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/evidence/sw-d05/paired-history-probe.tsx.txt` | +269 −0 | L1-269 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/measurement-helper-quality.md` | +48 −0 | L1-48 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/measurements.md` | +122 −0 | L1-122 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/register.md` | +36 −0 | L1-36 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/report.md` | +81 −0 | L1-81 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/reviews/S6-036-SW-D01.md` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/reviews/SW-01-SW-03.md` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/reviews/SW-02.md` | +49 −0 | L1-49 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/reviews/SW-D05.md` | +62 −0 | L1-62 |
| added | `docs/audit/2026-11-16-final/output/6-sweep/reviews/measurement-helper-quality.md` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/coordination-sync.json` | +27 −0 | L1-27 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/audit.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/build.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/build.log` | +50 −0 | L1-50 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/connected-proof.json` | +161 −0 | L1-161 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/duplication.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/file-gate.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/file-gate.log` | +189 −0 | L1-189 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/file-proxy-summary.json` | +14 −0 | L1-14 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/format-check.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/lint.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/npm-ci.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/npm-ci.log` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/proof-connected.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/proof-connected.log` | +19 −0 | L1-19 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/source-commit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/test-scripts.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/test-scripts.log` | +85 −0 | L1-85 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/typecheck.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/unused.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/uv-sync.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/checkout/uv-sync.log` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/frontend/commands.json` | +520 −0 | L1-520 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/frontend/identity-reconciliation.json` | +28 −0 | L1-28 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/frontend/merge.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/frontend/merge.log` | +6608 −0 | L1-6608 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/frontend/orchestration.log` | +242 −0 | L1-242 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/frontend/report.md` | +37 −0 | L1-37 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/frontend/shard-8-attempt-2.log` | +223 −0 | L1-223 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/frontend/shard-8.log` | +205 −0 | L1-205 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/frontend/shard8-batch-reconciliation.json` | +77 −0 | L1-77 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/frontend/summary.json` | +172 −0 | L1-172 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/github/repair-branch-weekly.json` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/github/sweep-checks.json` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/github/workflows.json` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/python/quality-results.json` | +82 −0 | L1-82 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/python/report.md` | +48 −0 | L1-48 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/python/results.json` | +680 −0 | L1-680 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/rehearsal/index-delta.json` | +20 −0 | L1-20 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/rehearsal/installed-tools.log` | +52 −0 | L1-52 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/rehearsal/provenance.json` | +45 −0 | L1-45 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/rehearsal/source-archive-paths.json` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/rehearsal/source-baseline.log` | +2 −0 | L1-2 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/archive-proof.json` | +17 −0 | L1-17 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/archive-sha256.json` | +1402 −0 | L1-1402 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/css-causality.json` | +35 −0 | L1-35 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/css-delta.json` | +127 −0 | L1-127 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/dist-comparison.json` | +16 −0 | L1-16 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/extracted-connected-proof.json` | +161 −0 | L1-161 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/extracted-imports.json` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/extracted-node-module.json` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/extracted-npm-ci.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/extracted-npm-ci.log` | +3 −0 | L1-3 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/extracted-proof-connected.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/extracted-proof-connected.log` | +19 −0 | L1-19 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/extracted-static.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/extracted-static.log` | +139 −0 | L1-139 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/extracted-uv-sync.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/extracted-uv-sync.log` | +47 −0 | L1-47 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/extraction-seal.json` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/native-proof-summary.json` | +25 −0 | L1-25 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/package.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/package.log` | +55 −0 | L1-55 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/release/static-proof-summary.json` | +15 −0 | L1-15 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/connected/archive-cases-union.json` | +926 −0 | L1-926 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/connected/archive-parity-summary.json` | +283 −0 | L1-283 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/connected/connected-screen-atlas.tsv` | +404 −0 | L1-404 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/connected/connected-screen-manifest.json` | +31166 −0 | L1-31166 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/connected/connected-screens-report.md` | +77 −0 | L1-77 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/connected/connected-summary.json` | +57 −0 | L1-57 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/connected/connected-url-audit.json` | +198 −0 | L1-198 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/connected/extraction-after-census.json` | +4 −0 | L1-4 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/connected/output.sha256` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/static/capture-inputs.json` | +60 −0 | L1-60 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/static/control-dispositions.json` | +95 −0 | L1-95 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/static/offline-openers-run.log` | +56 −0 | L1-56 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/static/offline-openers-summary.json` | +65 −0 | L1-65 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/static/offline-openers.exit` | +1 −0 | L1 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/static/screens-static-diff.json` | +205226 −0 | L1-205226 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/static/screens-static-diff.tsv` | +1991 −0 | L1-1991 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/static/static-build-urls.json` | +179 −0 | L1-179 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/static/static-proof-summary.json` | +138 −0 | L1-138 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/screens/static/static-report.md` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/security/redacted-scan.json` | +235 −0 | L1-235 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/evidence/security/secret-review.md` | +26 −0 | L1-26 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/gates.md` | +97 −0 | L1-97 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/not-verified-sources.json` | +1830 −0 | L1-1830 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/prompt-dry-run.md` | +57 −0 | L1-57 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/release.md` | +80 −0 | L1-80 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/requirements.md` | +93 −0 | L1-93 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/screens-diff.md` | +109 −0 | L1-109 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/task-index.md` | +53 −0 | L1-53 |
| added | `docs/audit/2026-11-16-final/output/7-send-off/work-pc-known-unverified.md` | +50 −0 | L1-50 |
| added | `docs/audit/2026-11-16-final/output/SUMMARY.md` | +110 −0 | L1-110 |
| added | `docs/audit/2026-11-16-final/output/sessions/journeys/STATUS.md` | +8 −0 | L1-8 |
| added | `docs/audit/2026-11-16-final/output/sessions/lead/RESUME.md` | +679 −0 | L1-679 |
| added | `docs/audit/2026-11-16-final/output/sessions/lead/STATUS.md` | +637 −0 | L1-637 |
| added | `docs/audit/2026-11-16-final/output/sessions/repair-1/STATUS.md` | +26 −0 | L1-26 |
| added | `docs/audit/2026-11-16-final/output/sessions/repair-1/WORKER-NOTES.md` | +130 −0 | L1-130 |
| added | `docs/audit/2026-11-16-final/output/sessions/repair-1/wip/README.md` | +9 −0 | L1-9 |
| added | `docs/audit/2026-11-16-final/output/sessions/repair-1/wip/T01c-withdrawn.patch` | +204 −0 | L1-204 |
| added | `docs/audit/2026-11-16-final/output/sessions/repair-1/wip/T06-withdrawn.patch` | +168 −0 | L1-168 |
| added | `docs/audit/2026-11-16-final/output/sessions/repair-2/STATUS.md` | +73 −0 | L1-73 |
| added | `docs/audit/2026-11-16-final/output/sessions/repair-2/worker-brief.md` | +200 −0 | L1-200 |
| added | `docs/audit/2026-11-16-final/output/sessions/repair-3/ANSWER.md` | +83 −0 | L1-83 |
| added | `docs/audit/2026-11-16-final/output/sessions/repair-3/STATUS.md` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/sessions/repair-3/WORKERS.md` | +97 −0 | L1-97 |
| added | `docs/audit/2026-11-16-final/output/sessions/rubrics/STATUS.md` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-16-final/output/sessions/sections-connected/STATUS.md` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-16-final/output/sessions/sections-static/STATUS.md` | +14 −0 | L1-14 |
| added | `docs/audit/2026-11-16-final/output/sessions/sections-static/worker-notes.md` | +148 −0 | L1-148 |
| added | `docs/audit/2026-11-16-final/output/sessions/sweep/STATUS.md` | +11 −0 | L1-11 |
| added | `docs/audit/2026-11-16-final/sessions/journeys.md` | +32 −0 | L1-32 |
| added | `docs/audit/2026-11-16-final/sessions/repair.md` | +34 −0 | L1-34 |
| added | `docs/audit/2026-11-16-final/sessions/rubrics.md` | +31 −0 | L1-31 |
| added | `docs/audit/2026-11-16-final/sessions/sections-connected.md` | +33 −0 | L1-33 |
| added | `docs/audit/2026-11-16-final/sessions/sections-static.md` | +33 −0 | L1-33 |
| added | `docs/audit/2026-11-16-final/sessions/sweep.md` | +30 −0 | L1-30 |
| added | `docs/audit/2026-11-16-final/stages/0-baseline.md` | +72 −0 | L1-72 |
| added | `docs/audit/2026-11-16-final/stages/1-rubrics.md` | +106 −0 | L1-106 |
| added | `docs/audit/2026-11-16-final/stages/2-section-audit.md` | +78 −0 | L1-78 |
| added | `docs/audit/2026-11-16-final/stages/3-journeys.md` | +56 −0 | L1-56 |
| added | `docs/audit/2026-11-16-final/stages/4-consolidate.md` | +54 −0 | L1-54 |
| added | `docs/audit/2026-11-16-final/stages/5-repair.md` | +67 −0 | L1-67 |
| added | `docs/audit/2026-11-16-final/stages/6-sweep.md` | +98 −0 | L1-98 |
| added | `docs/audit/2026-11-16-final/stages/7-send-off.md` | +68 −0 | L1-68 |
| added | `docs/audit/2026-11-16-final/work-pc-init-prompt.draft.md` | +121 −0 | L1-121 |
| added | `docs/audit/2026-11-27-codex-sweep/output/6-sweep/CONTRACT.md` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-27-codex-sweep/output/6-sweep/measurements.md` | +68 −0 | L1-68 |
| added | `docs/audit/2026-11-27-codex-sweep/output/6-sweep/register.md` | +30 −0 | L1-30 |
| added | `docs/audit/2026-11-27-codex-sweep/output/6-sweep/report.md` | +87 −0 | L1-87 |
| added | `docs/audit/2026-11-27-codex-sweep/output/sessions/sweep/STATUS.md` | +6 −0 | L1-6 |
| added | `docs/audit/2026-11-27-updated-sweep/output/6-sweep/CONTRACT.md` | +7 −0 | L1-7 |
| added | `docs/audit/2026-11-27-updated-sweep/output/6-sweep/evidence/baseline-proof.json` | +153 −0 | L1-153 |
| added | `docs/audit/2026-11-27-updated-sweep/output/6-sweep/evidence/candidate-proof.json` | +153 −0 | L1-153 |
| added | `docs/audit/2026-11-27-updated-sweep/output/6-sweep/measurements.md` | +35 −0 | L1-35 |
| added | `docs/audit/2026-11-27-updated-sweep/output/6-sweep/register.md` | +10 −0 | L1-10 |
| added | `docs/audit/2026-11-27-updated-sweep/output/6-sweep/report.md` | +25 −0 | L1-25 |
| added | `docs/audit/2026-11-27-updated-sweep/output/sessions/sweep/STATUS.md` | +6 −0 | L1-6 |
| added | `docs/design/2026-11-25-signal-source-list-draft.md` | +404 −0 | L1-404 |
| added | `docs/design/component-map.md` | +493 −0 | L1-493 |
| added | `docs/design/component-sources.md` | +32 −0 | L1-32 |
| added | `docs/design/design-system.md` | +675 −0 | L1-675 |
| added | `docs/design/layout/README.md` | +82 −0 | L1-82 |
| added | `docs/design/layout/calendar.md` | +24 −0 | L1-24 |
| added | `docs/design/layout/changes.md` | +29 −0 | L1-29 |
| added | `docs/design/layout/deliverables.md` | +24 −0 | L1-24 |
| added | `docs/design/layout/evidence.md` | +24 −0 | L1-24 |
| added | `docs/design/layout/forecast.md` | +25 −0 | L1-25 |
| added | `docs/design/layout/kit.html` | +121 −0 | L1-121 |
| added | `docs/design/layout/library.md` | +29 −0 | L1-29 |
| added | `docs/design/layout/module-credit-a.md` | +39 −0 | L1-39 |
| added | `docs/design/layout/module-credit-b.md` | +37 −0 | L1-37 |
| added | `docs/design/layout/module-financials.md` | +38 −0 | L1-38 |
| added | `docs/design/layout/module-sources-validation.md` | +39 −0 | L1-39 |
| added | `docs/design/layout/module-structure.md` | +38 −0 | L1-38 |
| added | `docs/design/layout/overview.md` | +29 −0 | L1-29 |
| added | `docs/design/layout/run-activity.md` | +24 −0 | L1-24 |
| added | `docs/design/layout/run-start.md` | +25 −0 | L1-25 |
| added | `docs/design/layout/signal.md` | +24 −0 | L1-24 |
| added | `docs/design/layout/wireframes/calendar.html` | +65 −0 | L1-65 |
| added | `docs/design/layout/wireframes/changes.html` | +91 −0 | L1-91 |
| added | `docs/design/layout/wireframes/deliverables.html` | +41 −0 | L1-41 |
| added | `docs/design/layout/wireframes/evidence.html` | +99 −0 | L1-99 |
| added | `docs/design/layout/wireframes/forecast.html` | +99 −0 | L1-99 |
| added | `docs/design/layout/wireframes/layout.css` | +330 −0 | L1-330 |
| added | `docs/design/layout/wireframes/library.html` | +99 −0 | L1-99 |
| added | `docs/design/layout/wireframes/module-credit-a.html` | +101 −0 | L1-101 |
| added | `docs/design/layout/wireframes/module-credit-b.html` | +101 −0 | L1-101 |
| added | `docs/design/layout/wireframes/module-financials.html` | +107 −0 | L1-107 |
| added | `docs/design/layout/wireframes/module-sources-validation.html` | +93 −0 | L1-93 |
| added | `docs/design/layout/wireframes/module-structure.html` | +85 −0 | L1-85 |
| added | `docs/design/layout/wireframes/overview.html` | +119 −0 | L1-119 |
| added | `docs/design/layout/wireframes/run-activity.html` | +87 −0 | L1-87 |
| added | `docs/design/layout/wireframes/run-start.html` | +53 −0 | L1-53 |
| added | `docs/design/layout/wireframes/signal.html` | +65 −0 | L1-65 |
| added | `docs/design/mocks/library.md` | +171 −0 | L1-171 |
| added | `docs/design/mocks/model.md` | +202 −0 | L1-202 |
| added | `docs/design/mocks/run.md` | +250 −0 | L1-250 |
| added | `docs/design/mocks/signal.md` | +192 −0 | L1-192 |
| added | `docs/design/mocks/states-2.md` | +89 −0 | L1-89 |
| added | `docs/design/mockups/2026-11-24/Forecast.dc.html` | +807 −0 | L1-807 |
| added | `docs/design/mockups/2026-11-24/Module-CP1.dc.html` | +1091 −0 | L1-1091 |
| added | `docs/design/mockups/2026-11-24/Overview.dc.html` | +1058 −0 | L1-1058 |
| added | `docs/design/mockups/colour/README.md` | +57 −0 | L1-57 |
| added | `docs/design/mockups/colour/calendar.html` | +178 −0 | L1-178 |
| added | `docs/design/mockups/colour/changes.html` | +229 −0 | L1-229 |
| added | `docs/design/mockups/colour/deliverables.html` | +100 −0 | L1-100 |
| added | `docs/design/mockups/colour/evidence.html` | +172 −0 | L1-172 |
| added | `docs/design/mockups/colour/forecast.html` | +257 −0 | L1-257 |
| added | `docs/design/mockups/colour/library.html` | +112 −0 | L1-112 |
| added | `docs/design/mockups/colour/module-downside.html` | +268 −0 | L1-268 |
| added | `docs/design/mockups/colour/module-financial-foundation.html` | +278 −0 | L1-278 |
| added | `docs/design/mockups/colour/module-legal-covenants.html` | +252 −0 | L1-252 |
| added | `docs/design/mockups/colour/overview.html` | +275 −0 | L1-275 |
| added | `docs/design/mockups/colour/run-activity.html` | +172 −0 | L1-172 |
| added | `docs/design/mockups/colour/run-start.html` | +233 −0 | L1-233 |
| added | `docs/design/mockups/colour/signal.html` | +167 −0 | L1-167 |
| added | `docs/design/mockups/coverage-analytics.html` | +288 −0 | L1-288 |
| added | `docs/design/mockups/teams-cards-2x.png` | binary | — |
| added | `docs/design/mockups/teams-cards.html` | +166 −0 | L1-166 |
| added | `docs/design/predecessor-behaviour.md` | +73 −0 | L1-73 |
| added | `docs/design/preview/README.md` | +44 −0 | L1-44 |
| added | `docs/design/preview/check-render.cjs` | +283 −0 | L1-283 |
| added | `docs/design/preview/drive-synthetic-run.cjs` | +45 −0 | L1-45 |
| added | `docs/design/preview/screenshot.cjs` | +22 −0 | L1-22 |
| added | `docs/design/react-live-handoff-crosswalk.csv` | +351 −0 | L1-351 |
| added | `docs/design/react-module-coverage.md` | +179 −0 | L1-179 |
| added | `docs/design/react-visualisation-map.md` | +252 −0 | L1-252 |
| added | `docs/design/screen-inventory.md` | +126 −0 | L1-126 |
| added | `docs/design/screen-map.md` | +393 −0 | L1-393 |
| added | `docs/design/states-2.md` | +469 −0 | L1-469 |
| added | `docs/design/teams-cards/README.md` | +63 −0 | L1-63 |
| added | `docs/design/teams-cards/rendered-light-dark-2x.png` | binary | — |
| added | `docs/design/teams-cards/report-ready.json` | +211 −0 | L1-211 |
| added | `docs/design/teams-cards/run-started.json` | +258 −0 | L1-258 |
| added | `docs/design/teams-cards/run-stopped.json` | +261 −0 | L1-261 |
| added | `docs/design/teams-cards/run-summary.json` | +1126 −0 | L1-1126 |
| added | `docs/methodology/portfolio-recommendation.md` | +212 −0 | L1-212 |
| added | `docs/react-workflow.md` | +234 −0 | L1-234 |
| modified | `docs/reuse/selected-methods/CPOS_REGISTER_SCOPE.md` | +37 −7 | L24-29, L36, L40, L48, L52, L60, L64, L68-92 |
| modified | `docs/reuse/selected-methods/manifest.json` | +245 −224 | L5-12, L16, L24, L32, L39, L47, L60, L66, L72, L74, L81, L83, L89, L91, L96, L98, L103, L105, L111, L113, L119, L121, L128, L130, L136, L138, L143, L153, L155, L162, L164, L170, L172, L178, L180, L187, L189, L194, L197, L204, L206, L211, L213, L218, L220, L225, L227, L232, L234, L239, L241, L246, L248, L253, L256, L263, L265, L272, L274, L279, L281, L286, L288, L293, L295, L301, L303, L310, L312, L318, L320, L327, L329, L334, L336, L341, L343, L348, L350, L356, L358, L365, L367, L372, L374, L379, L381, L386, L388, L395, L397, L399, L403, L405, L407, L411, L413, L415, L419, L421, L423, L427, L429, L431, L435, L437, L439, L443, L445, L447, L451, L453, L455, L459, L461, L463, L467, L469, L471, L475, L477, L479, L483, L485, L487, L491, L493, L498, L500, L505, L507, L512, L514, L519, L521, L526, L529-530, L533, L536, L538, L543, L545, L550, L558, L565, L574, L576, L580, L586, L594, L601, L607, L613, L619, L625, L631, L637, L644, L651, L657, L663, L670, L676, L682, L688, L694, L700, L706, L712, L718, L725, L731, L737, L743, L749, L755, L761, L767, L773, L779, L785, L791, L797, L806, L812, L818, L825, L831, L837, L844, L850, L857, L863, L869, L875, L881, L887, L893, L899, L905, L911, L917, L923, L929, L935, L941, L947, L953, L959, L965, L971, L977, L984, L992, L1002, L1011, L1018, L1025, L1033, L1041, L1049, L1059, L1062, L1069, L1080, L1090-1091, L1093, L1100, L1108, L1117-1119, L1211, L1213-1215 |
| modified | `docs/reuse/selected-methods/skills/cp-1-canonical-data-foundation/references/REF_CP-1_STEPS.md` | +2 −2 | L25, L59 |
| modified | `docs/reuse/selected-methods/skills/cp-1d-earnings-quality/SKILL.md` | +2 −1 | L165-166 |
| added | `docs/reuse/selected-methods/skills/cp-1d-earnings-quality/scripts/add_back_ids.py` | +54 −0 | L1-54 |
| modified | `docs/reuse/selected-methods/skills/cp-2a-downside-pathway/references/CP-2A_STRESS_DESIGN_CPOS.md` | +1 −1 | L31 |
| modified | `docs/reuse/selected-methods/skills/cp-2d-liquidity-cash-flow-bridge/SKILL.md` | +1 −0 | L29 |
| modified | `docs/rulings/2026-11-04-live-module-tests.md` | +1 −1 | L19 |
| modified | `docs/rulings/2026-11-05-live-loop-tests.md` | +1 −1 | L18 |
| modified | `docs/rulings/2026-11-11-cpdr-web-search-live-test.md` | +1 −1 | L16 |
| modified | `docs/rulings/2026-11-11-reader-and-issuer-report.md` | +47 −0 | L353-354, L372-416 |
| modified | `docs/rulings/2026-11-11-reader-format-live-test.md` | +1 −1 | L16 |
| modified | `docs/rulings/2026-11-11-run-start-submit.md` | +12 −1 | L6, L47-48, L53-61 |
| modified | `docs/rulings/2026-11-12-credit-snapshot-claude-rerun.md` | +1 −1 | L17 |
| modified | `docs/rulings/2026-11-12-module-changes-proof-runs-claude.md` | +3 −3 | L18-19, L21 |
| modified | `docs/rulings/2026-11-12-module-changes-proof-runs.md` | +3 −3 | L18, L20, L22 |
| modified | `docs/rulings/2026-11-13-appendix-and-routing-scope.md` | +3 −0 | L35-37 |
| modified | `docs/rulings/2026-11-13-cpdr-web-lookup.md` | +72 −1 | L71, L76-142, L343-346 |
| added | `docs/rulings/2026-11-16-earnings-update-cp1a.md` | +59 −0 | L1-59 |
| added | `docs/rulings/2026-11-16-reporting-currency-from-sources.md` | +87 −0 | L1-87 |
| added | `docs/rulings/2026-11-16-tdg-subset-copilot-sol.md` | +28 −0 | L1-28 |
| added | `docs/rulings/2026-11-16-teams-run-cards.md` | +48 −0 | L1-48 |
| added | `docs/rulings/2026-11-18-parallel-modules.md` | +82 −0 | L1-82 |
| added | `docs/rulings/2026-11-24-coverage-page.md` | +74 −0 | L1-74 |
| added | `docs/rulings/2026-11-25-deliverables-and-recommendations.md` | +301 −0 | L1-301 |
| added | `docs/rulings/2026-11-25-instruction-length-trial-cp4.md` | +76 −0 | L1-76 |
| added | `docs/rulings/2026-11-25-instruction-length-trial-pilot.md` | +80 −0 | L1-80 |
| added | `docs/rulings/2026-11-25-layer-1-in-all-assessment-pathways.md` | +258 −0 | L1-258 |
| added | `docs/rulings/2026-11-25-registration-passcodes.md` | +48 −0 | L1-48 |
| added | `docs/rulings/2026-11-25-session-orchestration.md` | +48 −0 | L1-48 |
| added | `docs/rulings/2026-11-25-signal-ai-pass.md` | +86 −0 | L1-86 |
| added | `docs/rulings/2026-11-25-signal-fetches-in-app-process.md` | +48 −0 | L1-48 |
| added | `docs/rulings/2026-11-25-tdg-all-modules-copilot-sol.md` | +29 −0 | L1-29 |
| added | `docs/rulings/2026-11-26-coverage-analytics.md` | +160 −0 | L1-160 |
| added | `docs/rulings/2026-11-26-custom-routing.md` | +68 −0 | L1-68 |
| added | `docs/rulings/2026-11-26-money-unit-symbols.md` | +37 −0 | L1-37 |
| added | `docs/rulings/2026-11-26-sign-in-msal-pin.md` | +11 −0 | L1-11 |
| added | `docs/rulings/2026-11-27-colour-signal-build.md` | +46 −0 | L1-46 |
| added | `docs/rulings/2026-11-27-layout-pass.md` | +25 −0 | L1-25 |
| added | `docs/rulings/2026-11-28-fallow-in-ci.md` | +32 −0 | L1-32 |
| added | `docs/rulings/2026-11-28-institutional-voice-and-prose-checks.md` | +26 −0 | L1-26 |
| added | `docs/rulings/2026-11-28-offline-local-work-pc-signal.md` | +22 −0 | L1-22 |
| added | `docs/rulings/2026-11-28-retire-static-signal-mount.md` | +24 −0 | L1-24 |
| added | `docs/rulings/2026-11-29-cpdr-host-web-search-and-pdf.md` | +56 −0 | L1-56 |
| added | `docs/rulings/2026-11-29-work-pc-pdf-stack.md` | +41 −0 | L1-41 |
| added | `docs/rulings/2026-11-30-cp8-history.md` | +9 −0 | L1-9 |
| added | `docs/rulings/2026-11-30-public-filings-at-run-start.md` | +57 −0 | L1-57 |
| added | `docs/rulings/2026-11-30-redo-review.md` | +251 −0 | L1-251 |
| added | `docs/superpowers/gpt-pilot-launch.md` | +53 −0 | L1-53 |
| added | `docs/superpowers/gpt-pilot-policy.json` | +12 −0 | L1-12 |
| added | `docs/superpowers/openchamber-metered-optin.md` | +60 −0 | L1-60 |
| modified | `docs/superpowers/plans/2026-11-12-module-output-review-changes.md` | +1 −1 | L22 |
| added | `docs/superpowers/plans/2026-11-15-credit-os2-react-report-deployment.md` | +92 −0 | L1-92 |
| added | `docs/superpowers/plans/2026-11-16-connected-reader-high-gaps.md` | +647 −0 | L1-647 |
| added | `docs/superpowers/plans/2026-11-16-start-run-review-and-rows.md` | +721 −0 | L1-721 |
| added | `docs/superpowers/plans/2026-11-24-frontend-redesign.md` | +202 −0 | L1-202 |
| added | `docs/superpowers/plans/2026-11-24-issuer-front-page-and-report-exports.md` | +46 −0 | L1-46 |
| added | `docs/superpowers/plans/2026-11-25-redesign-follow-on.md` | +68 −0 | L1-68 |
| added | `docs/superpowers/plans/2026-11-25-signal-one-process.md` | +78 −0 | L1-78 |
| added | `docs/superpowers/plans/2026-11-26-coverage-analytics.md` | +323 −0 | L1-323 |
| added | `docs/superpowers/plans/2026-11-26-sign-in-and-accounts.md` | +250 −0 | L1-250 |
| added | `docs/superpowers/plans/2026-11-27-dev-coordinator-candidate.md` | +11 −0 | L1-11 |
| added | `docs/superpowers/plans/2026-11-27-dev-coordinator.md` | +148 −0 | L1-148 |
| added | `docs/superpowers/plans/2026-11-27-outstanding-work.md` | +31 −0 | L1-31 |
| added | `docs/superpowers/plans/2026-11-29-weaker-modules-upgrade.md` | +258 −0 | L1-258 |
| added | `docs/superpowers/plans/2026-11-30-redo-redesign.md` | +175 −0 | L1-175 |
| modified | `docs/superpowers/specs/2026-11-13-signal-design.md` | +16 −0 | L3-10, L92-99 |
| added | `docs/superpowers/specs/2026-11-24-issuer-front-page-and-report-exports.md` | +64 −0 | L1-64 |
| added | `docs/superpowers/specs/2026-11-24-redesign-s1-overview.md` | +276 −0 | L1-276 |
| added | `docs/superpowers/specs/2026-11-24-redesign-s10-run.md` | +224 −0 | L1-224 |
| added | `docs/superpowers/specs/2026-11-24-redesign-s2-module-frame.md` | +363 −0 | L1-363 |
| added | `docs/superpowers/specs/2026-11-24-redesign-s3-leads-a.md` | +282 −0 | L1-282 |
| added | `docs/superpowers/specs/2026-11-24-redesign-s4-leads-b.md` | +342 −0 | L1-342 |
| added | `docs/superpowers/specs/2026-11-24-redesign-s5-forecast.md` | +402 −0 | L1-402 |
| added | `docs/superpowers/specs/2026-11-24-redesign-s6-changes-calendar.md` | +149 −0 | L1-149 |
| added | `docs/superpowers/specs/2026-11-24-redesign-s7-evidence.md` | +359 −0 | L1-359 |
| added | `docs/superpowers/specs/2026-11-24-redesign-s8-library-coverage.md` | +183 −0 | L1-183 |
| added | `docs/superpowers/specs/2026-11-24-redesign-s9-start-run.md` | +420 −0 | L1-420 |
| added | `docs/superpowers/specs/2026-11-24-s3-removed-derived.md` | +64 −0 | L1-64 |
| added | `docs/superpowers/specs/2026-11-25-chart-periods.md` | +124 −0 | L1-124 |
| added | `docs/superpowers/specs/2026-11-25-credit-snapshot-mockup.html` | +165 −0 | L1-165 |
| added | `docs/superpowers/specs/2026-11-25-deliverables-credit-snapshot.md` | +269 −0 | L1-269 |
| added | `docs/superpowers/specs/2026-11-25-signal-issuers-filings-market.md` | +365 −0 | L1-365 |
| added | `docs/superpowers/specs/2026-11-25-signal-one-process.md` | +175 −0 | L1-175 |
| added | `docs/superpowers/specs/2026-11-26-coverage-analytics.md` | +326 −0 | L1-326 |
| added | `docs/superpowers/specs/2026-11-26-sign-in-and-accounts.md` | +251 −0 | L1-251 |
| added | `docs/superpowers/specs/2026-11-27-dev-coordinator.md` | +180 −0 | L1-180 |
| added | `docs/superpowers/specs/2026-11-29-weaker-modules-upgrade.md` | +166 −0 | L1-166 |
| added | `docs/superpowers/specs/2026-11-30-public-filings-at-run-start.md` | +124 −0 | L1-124 |
| added | `docs/superpowers/specs/2026-11-30-redo-redesign.md` | +428 −0 | L1-428 |
| modified | `docs/sweeps/2026-11-13-optimisation-review/findings.json` | +58 −58 | L12, L24, L36, L48, L60, L72, L84, L96, L120, L132, L144, L156, L168, L180, L192, L204, L216, L228, L240, L252, L264, L276, L288, L300, L312, L324, L336, L348, L360, L372, L384, L396, L408, L420, L432, L444, L456, L468, L480, L492, L504, L516, L528, L540, L552, L609, L651, L749, L791, L891, L895, L903, L915, L919, L923, L927, L931, L935 |
| modified | `docs/sweeps/2026-11-13-optimisation-review/frontend-changes-needed.md` | +1 −1 | L100 |
| added | `docs/sweeps/2026-11-25-instruction-length/REPORT.md` | +630 −0 | L1-630 |
| added | `docs/sweeps/2026-11-25-instruction-length/baseline-deep_credit_assessment.json` | +262 −0 | L1-262 |
| added | `docs/sweeps/2026-11-25-instruction-length/baseline-lite_credit_assessment.json` | +119 −0 | L1-119 |
| added | `docs/sweeps/2026-11-25-instruction-length/offline-opus-high/offline-CP-3.json` | +73 −0 | L1-73 |
| added | `docs/sweeps/2026-11-25-instruction-length/offline-opus-high/offline-CP-4.json` | +67 −0 | L1-67 |
| added | `docs/sweeps/2026-11-25-instruction-length/offline-opus-high/offline-CP-5.json` | +67 −0 | L1-67 |
| added | `docs/sweeps/2026-11-25-instruction-length/offline-opus-high/offline-CP-6.json` | +67 −0 | L1-67 |
| added | `docs/sweeps/2026-11-25-instruction-length/offline/offline-CP-3.json` | +72 −0 | L1-72 |
| added | `docs/sweeps/2026-11-25-instruction-length/offline/offline-CP-4.json` | +66 −0 | L1-66 |
| added | `docs/sweeps/2026-11-25-instruction-length/offline/offline-CP-5.json` | +66 −0 | L1-66 |
| added | `docs/sweeps/2026-11-25-instruction-length/offline/offline-CP-6.json` | +66 −0 | L1-66 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-A-1/calls.jsonl` | +4 −0 | L1-4 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-A-1/events.jsonl` | +4 −0 | L1-4 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-A-1/handoff.md` | +458 −0 | L1-458 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-A-1/trial-summary.json` | +31 −0 | L1-31 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-A-1/write-1.draft.md` | +458 −0 | L1-458 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-A-1/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-B-1/calls.jsonl` | +15 −0 | L1-15 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-B-1/events.jsonl` | +15 −0 | L1-15 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-B-1/handoff.md` | +388 −0 | L1-388 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-B-1/trial-summary.json` | +31 −0 | L1-31 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-B-1/write-1.draft.md` | +388 −0 | L1-388 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-B-1/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-C-1/calls.jsonl` | +16 −0 | L1-16 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-C-1/events.jsonl` | +17 −0 | L1-17 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-C-1/handoff.md` | +457 −0 | L1-457 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-C-1/trial-summary.json` | +34 −0 | L1-34 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-C-1/write-1.draft.md` | +457 −0 | L1-457 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-C-1/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-C-1/write-2.draft.md` | +457 −0 | L1-457 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-3-C-1/write-2.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-A-1/calls.jsonl` | +32 −0 | L1-32 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-A-1/events.jsonl` | +32 −0 | L1-32 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-A-1/trial-summary.json` | +29 −0 | L1-29 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-A-2/calls.jsonl` | +46 −0 | L1-46 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-A-2/events.jsonl` | +47 −0 | L1-47 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-A-2/handoff.md` | +653 −0 | L1-653 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-A-2/trial-summary.json` | +41 −0 | L1-41 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-A-2/write-1.draft.md` | +653 −0 | L1-653 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-A-2/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-A-2/write-2.draft.md` | +653 −0 | L1-653 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-A-2/write-2.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-B-1/calls.jsonl` | +32 −0 | L1-32 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-B-1/events.jsonl` | +33 −0 | L1-33 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-B-1/trial-summary.json` | +38 −0 | L1-38 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-B-1/write-1.draft.md` | +606 −0 | L1-606 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-B-1/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-C-1/calls.jsonl` | +32 −0 | L1-32 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-C-1/events.jsonl` | +32 −0 | L1-32 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-C-1/trial-summary.json` | +29 −0 | L1-29 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-C-2/calls.jsonl` | +44 −0 | L1-44 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-C-2/events.jsonl` | +45 −0 | L1-45 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-C-2/handoff.md` | +709 −0 | L1-709 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-C-2/trial-summary.json` | +44 −0 | L1-44 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-C-2/write-1.draft.md` | +709 −0 | L1-709 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-C-2/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-C-2/write-2.draft.md` | +709 −0 | L1-709 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-4-C-2/write-2.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-A-1/calls.jsonl` | +11 −0 | L1-11 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-A-1/events.jsonl` | +11 −0 | L1-11 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-A-1/handoff.md` | +249 −0 | L1-249 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-A-1/trial-summary.json` | +31 −0 | L1-31 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-A-1/write-1.draft.md` | +249 −0 | L1-249 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-A-1/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-B-1/calls.jsonl` | +16 −0 | L1-16 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-B-1/events.jsonl` | +17 −0 | L1-17 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-B-1/trial-summary.json` | +35 −0 | L1-35 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-B-1/write-1.draft.md` | +265 −0 | L1-265 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-B-1/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-C-1/calls.jsonl` | +19 −0 | L1-19 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-C-1/events.jsonl` | +20 −0 | L1-20 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-C-1/handoff.md` | +261 −0 | L1-261 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-C-1/trial-summary.json` | +34 −0 | L1-34 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-C-1/write-1.draft.md` | +261 −0 | L1-261 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-C-1/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-C-1/write-2.draft.md` | +261 −0 | L1-261 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-5-C-1/write-2.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-A-1/calls.jsonl` | +6 −0 | L1-6 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-A-1/events.jsonl` | +6 −0 | L1-6 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-A-1/handoff.md` | +333 −0 | L1-333 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-A-1/trial-summary.json` | +31 −0 | L1-31 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-A-1/write-1.draft.md` | +333 −0 | L1-333 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-A-1/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-B-1/calls.jsonl` | +6 −0 | L1-6 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-B-1/events.jsonl` | +6 −0 | L1-6 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-B-1/handoff.md` | +406 −0 | L1-406 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-B-1/trial-summary.json` | +31 −0 | L1-31 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-B-1/write-1.draft.md` | +406 −0 | L1-406 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-B-1/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-C-1/calls.jsonl` | +6 −0 | L1-6 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-C-1/events.jsonl` | +7 −0 | L1-7 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-C-1/handoff.md` | +447 −0 | L1-447 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-C-1/trial-summary.json` | +34 −0 | L1-34 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-C-1/write-1.draft.md` | +447 −0 | L1-447 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-C-1/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-C-1/write-2.draft.md` | +447 −0 | L1-447 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/CP-6-C-1/write-2.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/reading/CP-3.scores.json` | +297 −0 | L1-297 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/reading/CP-4.scores.json` | +192 −0 | L1-192 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/reading/CP-5.scores.json` | +52 −0 | L1-52 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/reading/CP-6.scores.json` | +312 −0 | L1-312 |
| added | `docs/sweeps/2026-11-25-instruction-length/pilot/reading/blind-key.json` | +12 −0 | L1-12 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-1/calls.jsonl` | +40 −0 | L1-40 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-1/events.jsonl` | +40 −0 | L1-40 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-1/handoff.md` | +655 −0 | L1-655 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-1/trial-summary.json` | +31 −0 | L1-31 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-1/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-2/calls.jsonl` | +50 −0 | L1-50 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-2/events.jsonl` | +50 −0 | L1-50 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-2/handoff.md` | +703 −0 | L1-703 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-2/trial-summary.json` | +31 −0 | L1-31 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-2/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-3/calls.jsonl` | +33 −0 | L1-33 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-3/events.jsonl` | +33 −0 | L1-33 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-3/handoff.md` | +661 −0 | L1-661 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-3/trial-summary.json` | +31 −0 | L1-31 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-3/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-4/calls.jsonl` | +36 −0 | L1-36 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-4/events.jsonl` | +36 −0 | L1-36 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-4/handoff.md` | +617 −0 | L1-617 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-4/trial-summary.json` | +31 −0 | L1-31 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-4/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-5/calls.jsonl` | +35 −0 | L1-35 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-5/events.jsonl` | +35 −0 | L1-35 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-5/handoff.md` | +637 −0 | L1-637 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-5/trial-summary.json` | +31 −0 | L1-31 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-A-5/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-1/calls.jsonl` | +7 −0 | L1-7 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-1/events.jsonl` | +7 −0 | L1-7 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-1/trial-summary.json` | +29 −0 | L1-29 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-2/calls.jsonl` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-2/events.jsonl` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-2/trial-summary.json` | +29 −0 | L1-29 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-3/calls.jsonl` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-3/events.jsonl` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-3/trial-summary.json` | +29 −0 | L1-29 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-4/calls.jsonl` | +37 −0 | L1-37 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-4/events.jsonl` | +37 −0 | L1-37 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-4/handoff.md` | +698 −0 | L1-698 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-4/trial-summary.json` | +31 −0 | L1-31 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-4/write-1.draft.md` | +698 −0 | L1-698 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-4/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-5/calls.jsonl` | +40 −0 | L1-40 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-5/events.jsonl` | +40 −0 | L1-40 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-5/handoff.md` | +689 −0 | L1-689 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-5/trial-summary.json` | +31 −0 | L1-31 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-5/write-1.draft.md` | +689 −0 | L1-689 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-5/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-6/calls.jsonl` | +37 −0 | L1-37 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-6/events.jsonl` | +38 −0 | L1-38 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-6/handoff.md` | +655 −0 | L1-655 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-6/trial-summary.json` | +35 −0 | L1-35 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-6/write-1.draft.md` | +655 −0 | L1-655 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-6/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-6/write-2.draft.md` | +655 −0 | L1-655 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-B-6/write-2.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-1/calls.jsonl` | +6 −0 | L1-6 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-1/events.jsonl` | +6 −0 | L1-6 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-1/trial-summary.json` | +29 −0 | L1-29 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-10/calls.jsonl` | +38 −0 | L1-38 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-10/events.jsonl` | +39 −0 | L1-39 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-10/handoff.md` | +633 −0 | L1-633 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-10/trial-summary.json` | +35 −0 | L1-35 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-10/write-1.draft.md` | +625 −0 | L1-625 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-10/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-10/write-2.draft.md` | +633 −0 | L1-633 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-10/write-2.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-2/calls.jsonl` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-2/events.jsonl` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-2/trial-summary.json` | +29 −0 | L1-29 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-3/calls.jsonl` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-3/events.jsonl` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-3/trial-summary.json` | +29 −0 | L1-29 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-4/calls.jsonl` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-4/events.jsonl` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-4/trial-summary.json` | +29 −0 | L1-29 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-5/calls.jsonl` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-5/events.jsonl` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-5/trial-summary.json` | +29 −0 | L1-29 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-6/calls.jsonl` | +26 −0 | L1-26 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-6/events.jsonl` | +28 −0 | L1-28 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-6/handoff.md` | +671 −0 | L1-671 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-6/trial-summary.json` | +35 −0 | L1-35 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-6/write-1.draft.md` | +669 −0 | L1-669 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-6/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-6/write-2.draft.md` | +671 −0 | L1-671 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-6/write-2.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-7/calls.jsonl` | +28 −0 | L1-28 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-7/events.jsonl` | +29 −0 | L1-29 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-7/handoff.md` | +703 −0 | L1-703 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-7/trial-summary.json` | +36 −0 | L1-36 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-7/write-1.draft.md` | +701 −0 | L1-701 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-7/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-7/write-2.draft.md` | +703 −0 | L1-703 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-7/write-2.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-8/calls.jsonl` | +52 −0 | L1-52 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-8/events.jsonl` | +53 −0 | L1-53 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-8/handoff.md` | +777 −0 | L1-777 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-8/trial-summary.json` | +34 −0 | L1-34 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-8/write-1.draft.md` | +777 −0 | L1-777 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-8/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-8/write-2.draft.md` | +777 −0 | L1-777 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-8/write-2.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-9/calls.jsonl` | +35 −0 | L1-35 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-9/events.jsonl` | +35 −0 | L1-35 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-9/handoff.md` | +701 −0 | L1-701 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-9/trial-summary.json` | +31 −0 | L1-31 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-9/write-1.draft.md` | +701 −0 | L1-701 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-C-9/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-1/calls.jsonl` | +30 −0 | L1-30 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-1/events.jsonl` | +30 −0 | L1-30 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-1/handoff.md` | +613 −0 | L1-613 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-1/reader-calls.jsonl` | +6 −0 | L1-6 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-1/reader/d496141dex101.htm.jsonl.notes.md` | +22 −0 | L1-22 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-1/reader/d739389dex101.htm.jsonl.notes.md` | +77 −0 | L1-77 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-1/reader/d826058dex41.htm.jsonl.notes.md` | +0 −0 | — |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-1/reader/d833756dex101.htm.jsonl.notes.md` | +56 −0 | L1-56 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-1/reader/d887611dex101.htm.jsonl.notes.md` | +82 −0 | L1-82 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-1/reader/d887611dex41.htm.jsonl.notes.md` | +0 −0 | — |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-1/trial-summary.json` | +33 −0 | L1-33 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-1/write-1.draft.md` | +613 −0 | L1-613 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-1/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-2/calls.jsonl` | +32 −0 | L1-32 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-2/events.jsonl` | +32 −0 | L1-32 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-2/handoff.md` | +596 −0 | L1-596 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-2/reader-calls.jsonl` | +6 −0 | L1-6 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-2/reader/d496141dex101.htm.jsonl.notes.md` | +99 −0 | L1-99 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-2/reader/d739389dex101.htm.jsonl.notes.md` | +117 −0 | L1-117 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-2/reader/d826058dex41.htm.jsonl.notes.md` | +65 −0 | L1-65 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-2/reader/d833756dex101.htm.jsonl.notes.md` | +94 −0 | L1-94 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-2/reader/d887611dex101.htm.jsonl.notes.md` | +77 −0 | L1-77 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-2/reader/d887611dex41.htm.jsonl.notes.md` | +73 −0 | L1-73 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-2/trial-summary.json` | +33 −0 | L1-33 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-2/write-1.draft.md` | +596 −0 | L1-596 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-2/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-3/calls.jsonl` | +35 −0 | L1-35 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-3/events.jsonl` | +35 −0 | L1-35 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-3/handoff.md` | +636 −0 | L1-636 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-3/reader-calls.jsonl` | +6 −0 | L1-6 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-3/reader/d496141dex101.htm.jsonl.notes.md` | +210 −0 | L1-210 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-3/reader/d739389dex101.htm.jsonl.notes.md` | +151 −0 | L1-151 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-3/reader/d826058dex41.htm.jsonl.notes.md` | +166 −0 | L1-166 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-3/reader/d833756dex101.htm.jsonl.notes.md` | +86 −0 | L1-86 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-3/reader/d887611dex101.htm.jsonl.notes.md` | +76 −0 | L1-76 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-3/reader/d887611dex41.htm.jsonl.notes.md` | +76 −0 | L1-76 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-3/trial-summary.json` | +33 −0 | L1-33 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-3/write-1.draft.md` | +636 −0 | L1-636 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-3/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-4/calls.jsonl` | +49 −0 | L1-49 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-4/events.jsonl` | +50 −0 | L1-50 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-4/handoff.md` | +647 −0 | L1-647 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-4/reader-calls.jsonl` | +6 −0 | L1-6 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-4/reader/d496141dex101.htm.jsonl.notes.md` | +141 −0 | L1-141 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-4/reader/d739389dex101.htm.jsonl.notes.md` | +123 −0 | L1-123 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-4/reader/d826058dex41.htm.jsonl.notes.md` | +84 −0 | L1-84 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-4/reader/d833756dex101.htm.jsonl.notes.md` | +106 −0 | L1-106 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-4/reader/d887611dex101.htm.jsonl.notes.md` | +69 −0 | L1-69 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-4/reader/d887611dex41.htm.jsonl.notes.md` | +88 −0 | L1-88 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-4/trial-summary.json` | +37 −0 | L1-37 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-4/write-1.draft.md` | +647 −0 | L1-647 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-4/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-4/write-2.draft.md` | +647 −0 | L1-647 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-4/write-2.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-5/calls.jsonl` | +38 −0 | L1-38 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-5/events.jsonl` | +38 −0 | L1-38 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-5/handoff.md` | +668 −0 | L1-668 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-5/reader-calls.jsonl` | +6 −0 | L1-6 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-5/reader/d496141dex101.htm.jsonl.notes.md` | +144 −0 | L1-144 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-5/reader/d739389dex101.htm.jsonl.notes.md` | +55 −0 | L1-55 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-5/reader/d826058dex41.htm.jsonl.notes.md` | +76 −0 | L1-76 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-5/reader/d833756dex101.htm.jsonl.notes.md` | +74 −0 | L1-74 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-5/reader/d887611dex101.htm.jsonl.notes.md` | +43 −0 | L1-43 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-5/reader/d887611dex41.htm.jsonl.notes.md` | +68 −0 | L1-68 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-5/trial-summary.json` | +33 −0 | L1-33 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-5/write-1.draft.md` | +668 −0 | L1-668 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-5/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-6/calls.jsonl` | +35 −0 | L1-35 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-6/events.jsonl` | +35 −0 | L1-35 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-6/handoff.md` | +655 −0 | L1-655 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-6/reader-calls.jsonl` | +6 −0 | L1-6 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-6/reader/d496141dex101.htm.jsonl.notes.md` | +92 −0 | L1-92 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-6/reader/d739389dex101.htm.jsonl.notes.md` | +149 −0 | L1-149 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-6/reader/d826058dex41.htm.jsonl.notes.md` | +107 −0 | L1-107 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-6/reader/d833756dex101.htm.jsonl.notes.md` | +91 −0 | L1-91 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-6/reader/d887611dex101.htm.jsonl.notes.md` | +75 −0 | L1-75 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-6/reader/d887611dex41.htm.jsonl.notes.md` | +80 −0 | L1-80 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-6/trial-summary.json` | +33 −0 | L1-33 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-6/write-1.draft.md` | +655 −0 | L1-655 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/CP-4-D-6/write-1.review.json` | +1 −0 | L1 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/reading/CP-4.R1.scores.json` | +2177 −0 | L1-2177 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/reading/CP-4.R2.scores.json` | +2177 −0 | L1-2177 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/reading/CP-4.R3.scores.json` | +400 −0 | L1-400 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/reading/CP-4.R4.scores.json` | +1867 −0 | L1-1867 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/reading/CP-4.R5.scores.json` | +2172 −0 | L1-2172 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/reading/CP-4.R6.scores.json` | +464 −0 | L1-464 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/reading/CP-4.reader1.scores.json` | +1567 −0 | L1-1567 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/reading/CP-4.reader2.scores.json` | +332 −0 | L1-332 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/reading/blind-key.json` | +22 −0 | L1-22 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/reading/reader-plan.json` | +36 −0 | L1-36 |
| added | `docs/sweeps/2026-11-25-instruction-length/trial-cp4/reading/summary.json` | +487 −0 | L1-487 |
| added | `docs/sweeps/final-audit-sweep/CONTRACT.md` | +56 −0 | L1-56 |
| added | `docs/sweeps/final-audit-sweep/FINDINGS-SCHEMA.md` | +36 −0 | L1-36 |
| added | `docs/sweeps/final-audit-sweep/README.md` | +35 −0 | L1-35 |
| added | `docs/sweeps/final-audit-sweep/SWARM-PROMPT.md` | +25 −0 | L1-25 |
| added | `docs/sweeps/final-audit-sweep/goal.txt` | +21 −0 | L1-21 |
| added | `docs/sweeps/final-audit-sweep/runs/2026-11-30/knowledge.md` | +17 −0 | L1-17 |
| added | `docs/sweeps/final-audit-sweep/runs/2026-11-30/measurements.md` | +40 −0 | L1-40 |
| added | `docs/sweeps/final-audit-sweep/runs/2026-11-30/progress.md` | +10 −0 | L1-10 |
| added | `docs/sweeps/final-audit-sweep/runs/2026-11-30/register.md` | +16 −0 | L1-16 |
| added | `docs/sweeps/final-audit-sweep/runs/2026-11-30/report.md` | +19 −0 | L1-19 |
| added | `docs/sweeps/final-audit-sweep/stages/0-baseline.md` | +28 −0 | L1-28 |
| added | `docs/sweeps/final-audit-sweep/stages/1-discover-refactor.md` | +25 −0 | L1-25 |
| added | `docs/sweeps/final-audit-sweep/stages/2-refactor-launch.md` | +24 −0 | L1-24 |
| added | `docs/sweeps/final-audit-sweep/stages/3-rebaseline-discover-perf.md` | +27 −0 | L1-27 |
| added | `docs/sweeps/final-audit-sweep/stages/4-optimize-launch.md` | +25 −0 | L1-25 |
| added | `docs/sweeps/final-audit-sweep/stages/5-premerge-sendoff.md` | +28 −0 | L1-28 |
| deleted | `docs/templates/context-form.html` | +0 −3012 | — |

### proof

| Status | File | +/- | Where |
|---|---|---|---|
| added | `proof/__init__.py` | +9 −0 | L1-9 |
| added | `proof/admission.py` | +73 −0 | L1-73 |
| added | `proof/handoffs/CP-0.md` | +82 −0 | L1-82 |
| added | `proof/handoffs/CP-1.md` | +181 −0 | L1-181 |
| added | `proof/handoffs/CP-1A.md` | +185 −0 | L1-185 |
| added | `proof/handoffs/CP-1B.md` | +81 −0 | L1-81 |
| added | `proof/handoffs/CP-1C.md` | +55 −0 | L1-55 |
| added | `proof/handoffs/CP-1D.md` | +72 −0 | L1-72 |
| added | `proof/handoffs/CP-2.md` | +112 −0 | L1-112 |
| added | `proof/handoffs/CP-2A.md` | +157 −0 | L1-157 |
| added | `proof/handoffs/CP-2D.md` | +70 −0 | L1-70 |
| added | `proof/handoffs/CP-2E.md` | +175 −0 | L1-175 |
| added | `proof/handoffs/CP-2G.md` | +94 −0 | L1-94 |
| added | `proof/handoffs/CP-3.md` | +176 −0 | L1-176 |
| added | `proof/handoffs/CP-3C.md` | +134 −0 | L1-134 |
| added | `proof/handoffs/CP-4-structural.md` | +161 −0 | L1-161 |
| added | `proof/handoffs/CP-4.md` | +273 −0 | L1-273 |
| added | `proof/handoffs/CP-5.md` | +94 −0 | L1-94 |
| added | `proof/handoffs/CP-6.md` | +119 −0 | L1-119 |
| added | `proof/handoffs/CP-DR.md` | +97 −0 | L1-97 |
| added | `proof/launcher.py` | +197 −0 | L1-197 |
| added | `proof/northbridge-credit-agreement.txt` | +7 −0 | L1-7 |
| added | `proof/northbridge-filing.txt` | +1 −0 | L1 |
| added | `proof/northbridge-portfolio.xlsx` | binary | — |
| added | `proof/serve.py` | +43 −0 | L1-43 |
| added | `proof/test_launcher.py` | +468 −0 | L1-468 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| added | `react_frontend/__init__.py` | +944 −0 | L1-944 |
| added | `react_frontend/__main__.py` | +88 −0 | L1-88 |
| added | `react_frontend/admission.py` | +121 −0 | L1-121 |
| added | `react_frontend/artifacts.py` | +94 −0 | L1-94 |
| added | `react_frontend/auth_gate.py` | +123 −0 | L1-123 |
| added | `react_frontend/auth_routes.py` | +652 −0 | L1-652 |
| added | `react_frontend/coverage.py` | +458 −0 | L1-458 |
| added | `react_frontend/deliverables.py` | +287 −0 | L1-287 |
| added | `react_frontend/library_cards.py` | +302 −0 | L1-302 |
| added | `react_frontend/portfolio.py` | +259 −0 | L1-259 |
| added | `react_frontend/preview.py` | +284 −0 | L1-284 |
| added | `react_frontend/run_activity.py` | +527 −0 | L1-527 |
| added | `react_frontend/run_metadata.py` | +420 −0 | L1-420 |
| added | `react_frontend/signal_host.py` | +286 −0 | L1-286 |
| added | `react_frontend/sources.py` | +513 −0 | L1-513 |

### reviews

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `reviews/2026-11-12-module-output-adversarial/earlier-run-tdg-reader-format-001.md` | +18 −18 | L9, L28, L408, L542, L1140, L1194, L1226, L1550, L1730, L1744, L1934, L2194, L2264, L2534, L2668, L3296, L3884, L4322 |
| modified | `reviews/2026-11-12-module-output-adversarial/latest-run-tdg-proof-snapshot-opus-002.md` | +54 −54 | L20, L174, L296, L320, L356, L436, L552, L566, L584, L653, L664, L672, L676, L748, L1100, L1146, L1208, L1244, L1372, L1642, L1712, L1928, L2184, L2196, L2200, L2310, L2596, L2742, L2892, L3124, L3262, L3280, L3412, L3448, L3746, L3884, L3892, L4152, L4168, L4184, L4192, L4340, L4350, L4636, L4710, L5274, L5516, L5645, L5832, L5838, L5860, L6000, L6442, L6504 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_vii/assets/app.css` | +1 −0 | L255 |
| modified | `src/deploy_vii/assets/app.js` | +5 −3 | L160, L369-370, L564, L595 |
| modified | `src/deploy_vii/assets/tokens.css` | +3 −3 | L11, L17, L19 |
| modified | `src/deploy_vii/balance_movement.py` | +25 −6 | L3, L7-27, L47, L61-62 |
| modified | `src/deploy_vii/bindings/__init__.py` | +9 −6 | L17, L79-81, L88-90, L93-94 |
| modified | `src/deploy_vii/business_context.py` | +1 −1 | L1724 |
| modified | `src/deploy_vii/canonical_kpis.py` | +2 −1 | L210-211 |
| modified | `src/deploy_vii/canonical_tables.py` | +3 −3 | L416, L434, L875 |
| modified | `src/deploy_vii/cash_bridge.py` | +7 −1 | L93-99 |
| modified | `src/deploy_vii/charts.py` | +124 −53 | L15-16, L57-59, L124-125, L202-280, L346-348, removed after L353, L360, L399-401, L417, L426-427, L455, L457, L518-519, L568, removed after L582, removed after L589, L591, L628-630, L644-645, removed after L683, removed after L691, L693, L801, L804, L806, L814, L857, L859, L864-873 |
| modified | `src/deploy_vii/context.py` | +17 −12 | L1, L3-4, L58, L79-83, L97-98, L306, L377, L417, L444, L454, L575 |
| added | `src/deploy_vii/context_cites.py` | +233 −0 | L1-233 |
| modified | `src/deploy_vii/contracts.py` | +93 −12 | L8, L46-47, L57-59, L61-67, removed after L68, L88-96, L98-99, L107-113, L119-122, L124-126, L133-136, L139-184, L213-217 |
| modified | `src/deploy_vii/cp3_relative_value.py` | +48 −128 | L74-96, L466-469, removed after L501, removed after L502, removed after L543, L658-664, removed after L668, removed after L684, L686-687, L692, L696, L698, L702, L740, L786, L817, L1081-1085 |
| modified | `src/deploy_vii/cp4_legal.py` | +76 −28 | L69, L282-285, L291-295, L314, L540-543, L545, L549, L554, L558-563, L583-589, L592, L595-608, L613-615, L623-638, L672-675, L680-681, L683, L686-689 |
| modified | `src/deploy_vii/display.py` | +10 −0 | L37-46 |
| modified | `src/deploy_vii/execution.py` | +17 −3 | L434-442, L447-449, L451-454, L456 |
| modified | `src/deploy_vii/facility_fx.py` | +33 −15 | L10, L44-58, L65, L82, L106-107, L111, L119, L144-145, L147, L150, L154, L184-186, L190-192 |
| modified | `src/deploy_vii/financial_adapter.py` | +46 −19 | L12-17, L22, L29, L52-62, L68, L76-90, L101, L113-115, L140, L155, L250, L253-255, L260 |
| modified | `src/deploy_vii/financial_contracts.py` | +2 −1 | L136-137 |
| modified | `src/deploy_vii/financial_reconciliation.py` | +103 −23 | L34, L209-228, L230-235, L237-242, L297-301, L327, L329-342, L347-348, L365-366, L406, L612-613, L618-619, L645-650, L653-662, L690, L736, L748-767, L790, L795-796 |
| modified | `src/deploy_vii/financial_series.py` | +489 −188 | L4-10, L16-20, L26-27, L30-31, L41-48, L59-62, L69-70, L74-89, L102-136, L145, L172-197, removed after L198, L207-208, L211-212, L215, L219, L240-242, L245-252, L254-265, removed after L266, L282-361, removed after L362, L364-375, L378-398, L401-447, L451-459, L479-480, L496-616, L620-634, L636-652, L659-660, L662, L666-682, L724-728, L741-743 |
| added | `src/deploy_vii/inputs/csv_text.py` | +21 −0 | L1-21 |
| modified | `src/deploy_vii/inputs/portfolio_export.py` | +951 −140 | L2-3, L29-33, L38, L41, L56-58, L60-83, L124, L131, L134-135, L168, L199, L247-252, L271-317, L319-380, L389-392, L396-398, L401-402, L417-495, L497-503, L506-522, L524-536, L541, removed after L543, L547, L552-553, L555, L557, L560-562, L564-565, L569-577, L638-642, L663-705, L707-710, L712, L715-719, L722-723, L725, L754, L766-768, L793-807, L811-812, L816-825, L827-849, L851, L859-863, L873-884, L886-932, L936-938, L940, L943-944, L965-973, L977-983, L986, L991-1081, L1086, L1095-1099, L1104-1117, L1119-1121, L1124, L1126-1135, L1144-1146, L1149, L1163-1167, L1238-1255, L1279-1280, L1283, L1359-1369, L1381-1384, L1386-1387, L1389, L1393-1394, L1400-1403, L1574, L1580-1584, L1600, L1617, L1626, L1628-1629, L1632, L1636-1643, L1645-1650, L1677-1692, L1704-1726, L1908, L1910-1914, L2002-2006, L2008, L2012, L2141-2163, L2168-2174, L2176-2180, L2240-2253, L2274, L2418, L2502-2503, L2527-2539, L2544-2545, L2547, L2555-2557, L2827, L2837-2838, L2872, L2993-3000, L3127, L3151, L3157, L3159, L3199, L3210, L3215-3223, L3226-3234, L3288-3290, L3304-3312, L3314-3316, L3318-3344, L3368, L3382-3383, L3391-3392, L3423-3424, L3483, L3521-3522, L3524-3529, L3541, L3549-3553, L3563-3574, L3595-3598, L3610 |
| modified | `src/deploy_vii/inputs/rv_quotes.py` | +8 −0 | L299-301, L314-318 |
| modified | `src/deploy_vii/liquidity_series.py` | +13 −7 | L18, L32, L37, L145-147, L154, L184, L187-188, L200, L210-211 |
| added | `src/deploy_vii/markdown_comments.py` | +24 −0 | L1-24 |
| modified | `src/deploy_vii/methodology.json` | +5 −1 | L199-200, L578-580 |
| modified | `src/deploy_vii/methods/cp4.md` | +3 −1 | L108-110 |
| modified | `src/deploy_vii/methods/cp8.md` | +4 −4 | L69-70, L80, L125 |
| modified | `src/deploy_vii/model/history.py` | +43 −19 | L202-203, L207, L239-248, L253-258, L304, L324-325, L329-336, L402, L404-411, L501, L504, L521, L574 |
| modified | `src/deploy_vii/model/registers.py` | +4 −2 | L19, L72, L89, L102 |
| modified | `src/deploy_vii/model/statements.py` | +6 −4 | L189, L205-207, L228, L247 |
| modified | `src/deploy_vii/model_readiness.py` | +105 −75 | L3, L9, L13, L22-23, removed after L43, L95-97, L102, L114-115, L117, L125, L133, L136, L146, L157-185, L195-197, L200-201, L216-223, L225, L227, L235-279 |
| added | `src/deploy_vii/pdf_text.py` | +501 −0 | L1-501 |
| added | `src/deploy_vii/period_order.py` | +281 −0 | L1-281 |
| modified | `src/deploy_vii/period_reconciliation.py` | +59 −9 | L42, L338-354, L393-398, L400, L404-408, L477-502, L534, L539-540 |
| modified | `src/deploy_vii/preparation.py` | +76 −9 | L13, L17, L24, L27-33, L211-218, L225-260, L264-265, L268-270, L281, L285-286, L311-323, L582 |
| modified | `src/deploy_vii/prose.py` | +24 −8 | L74-76, L78, L102, L346-354, L356-357, L377-380, L394-397 |
| modified | `src/deploy_vii/quotes.py` | +10 −0 | L121-130 |
| modified | `src/deploy_vii/registry.py` | +17 −0 | L50-66 |
| modified | `src/deploy_vii/report_view.py` | +321 −155 | L17, L502-539, L544-546, L557-559, L577-579, L589-591, L597, L692-712, L724, L730, L1023, L1499-1516, L1525, L1812-1816, L1875-1877, L2069-2174, L2184, L2191-2195, L2278, L2313, L2357-2365, L2382, L2393-2395, L2764, L2823-2825, L2875-2888, L2893, L2904, L2906, L2908, L2910-2916, L2918-2919, L2923, L2928-2931, L2933-2934, L2937-2938, L2943-2952, L2971-2972, L2990-2994, L3064, L3083-3091, L3096, L3098, L3102, L3106, removed after L3120, removed after L3127, L3131, L3157-3159, L3163-3171, L3176, L3183, L3233-3235, L3279, L3324 |
| modified | `src/deploy_vii/restructuring_series.py` | +16 −10 | L20, L28, L77-78, L81-85, L112-115, L171-172, L182 |
| modified | `src/deploy_vii/statement_extract.py` | +90 −44 | L55-58, L66-83, L105-107, L366, L368-369, L378, L464-485, L522-552, L557, L596, removed after L599, removed after L649, L652, L656-660 |
| modified | `src/deploy_vii/statement_history.py` | +27 −5 | L121-126, L133-142, L157-161, L164, L167-171 |
| added | `src/deploy_workflow/accounts/__init__.py` | +1 −0 | L1 |
| added | `src/deploy_workflow/accounts/__main__.py` | +7 −0 | L1-7 |
| added | `src/deploy_workflow/accounts/analyst_names.py` | +40 −0 | L1-40 |
| added | `src/deploy_workflow/accounts/cli.py` | +211 −0 | L1-211 |
| added | `src/deploy_workflow/accounts/entra.py` | +126 −0 | L1-126 |
| added | `src/deploy_workflow/accounts/passcodes.py` | +132 −0 | L1-132 |
| added | `src/deploy_workflow/accounts/pending_flows.py` | +77 −0 | L1-77 |
| added | `src/deploy_workflow/accounts/registration.py` | +152 −0 | L1-152 |
| added | `src/deploy_workflow/accounts/sessions.py` | +84 −0 | L1-84 |
| added | `src/deploy_workflow/accounts/store.py` | +724 −0 | L1-724 |
| added | `src/deploy_workflow/calc_checks.py` | +632 −0 | L1-632 |
| modified | `src/deploy_workflow/changes.py` | +484 −166 | L6-21, L75, removed after L77, L79, L81-82, L84, L88-102, L104, L115, L124, L131-134, L163-167, L169-188, L202-209, L226-276, L282-283, L285-286, L291-387, L390, L402-407, L409-417, L419-429, L431, L434, L436-438, L440-454, L493-494, L508, L575-577, L615-618, L634, L638-652, L654-658, L671-673, L685, removed after L706, L715-719, L840-841, L860-863, L865, L876, L1002, L1026-1160, L1162, L1170-1174, L1182-1198, L1214-1215 |
| modified | `src/deploy_workflow/changes_check.py` | +119 −39 | L74, L112-113, L119-123, L126-159, L181-184, L187-189, L191-192, L199-200, L203, L222, L232, L237-263, L266-269, L271-278, L283-284, removed after L287, L454, L456, L458, L467, L477, L583, L946-947, L1010, L1117-1121, L1135, L1139, L1148-1150, L1161, L1185-1186 |
| added | `src/deploy_workflow/changes_publication.py` | +156 −0 | L1-156 |
| modified | `src/deploy_workflow/context_cites.py` | +30 −219 | L1, L3-5, L8-33 |
| added | `src/deploy_workflow/cp2_scorecard.py` | +322 −0 | L1-322 |
| added | `src/deploy_workflow/credit_os/__init__.py` | +1 −0 | L1 |
| renamed | `apps/issuer-library/credit_os/cashflow.py` → `src/deploy_workflow/credit_os/cashflow.py` | +54 −35 | L8, L13-14, L19, L23, L73-74, L83-85, L121, L126, L135-137, removed after L392, L1033-1041, L1054-1055, L1108-1109, L1462, L1464-1467, L1470-1473, L1630, L1680, L1684, L1735-1748 |
| renamed | `apps/issuer-library/credit_os/catalog.json` → `src/deploy_workflow/credit_os/catalog.json` | +0 −0 | — |
| renamed | `apps/issuer-library/credit_os/evidence.py` → `src/deploy_workflow/credit_os/evidence.py` | +29 −6 | removed after L5, L12-13, L18, L42, L132, L203-204, L338-357, L406, L416 |
| renamed | `apps/issuer-library/credit_os/handoff_fields.py` → `src/deploy_workflow/credit_os/handoff_fields.py` | +144 −20 | L11-12, L24-27, L134-142, L160-172, L185, L273-274, L279-282, L284-286, L290, L295, L299-392, L418-423, L427, L430, L433-434 |
| renamed | `apps/issuer-library/credit_os/source.py` → `src/deploy_workflow/credit_os/source.py` | +56 −10 | L7, L9-10, L16, L103-116, L118-120, L129-130, L168-169, L220, L222-223, L259-262, L282, L284, L289-304, L306-309, L312-313 |
| renamed | `apps/issuer-library/credit_os/store.py` → `src/deploy_workflow/credit_os/store.py` | +231 −37 | L19-21, removed after L138, L182, L200, L226-227, L232, L234, L251, L258-259, L492, L602, L615, L622-624, L630-636, L721-732, L735-752, L795-875, L880-881, L884-903, L912, L915-916, L918-922, L990, L1042, L1095-1097, L1099, L1101-1109, removed after L1111, L1349, L1452, L1470-1482, L1718-1750, L1779-1780 |
| modified | `src/deploy_workflow/credit_os_catalogue.py` | +224 −61 | L4, L14, L16-17, L21-22, L35, L37-38, L50-51, L74-78, L81-82, L86-90, L104, L111-169, L173-237, L240-241, L248, L251, L254-259, removed after L264, L270-286, L310-312, L314-316, L318, L335-338, L340, L344-345, L351, L353, L361-362, L381-383, L428-430, L454-458, L480-493, L504-505, L509, L513, L519, L530, removed after L557 |
| modified | `src/deploy_workflow/credit_os_chips.py` | +189 −33 | L18-19, L38-42, L60-61, L91-103, L160, L176-177, L183, L188, L223-224, L241-242, L248-253, L294, L402-404, L406-408, L413-418, L515-516, L569-587, L596, L610-612, L614, L631-632, L638, L685-718, L722-724, L726, L736-738, L762-768, L787-833, L835-836, L848, L851-862 |
| added | `src/deploy_workflow/credit_snapshot.py` | +2815 −0 | L1-2815 |
| added | `src/deploy_workflow/credit_snapshot_formulas.py` | +1348 −0 | L1-1348 |
| added | `src/deploy_workflow/credit_snapshot_workbook.py` | +3222 −0 | L1-3222 |
| added | `src/deploy_workflow/derived.py` | +111 −0 | L1-111 |
| modified | `src/deploy_workflow/docx_text.py` | +90 −14 | L4-9, L16, L18, L20, L23-24, L27, L31-53, L62-64, L70-71, L73-83, L87-104, L108-109, L112-117, L122-128, L134-139 |
| modified | `src/deploy_workflow/financial_workflow.py` | +7 −5 | L589-590, L1607-1608, L1699-1701 |
| added | `src/deploy_workflow/handoff_contract.py` | +77 −0 | L1-77 |
| modified | `src/deploy_workflow/handoff_delivery.py` | +90 −27 | L42, L45-46, L218-262, L267-276, L280-281, L283-287, L290, L343-344, L354, L358-361, L387-390, L407-410, L503, L534, L569, L588, L595, L604, L638, L647, L663 |
| modified | `src/deploy_workflow/http_base.py` | +227 −85 | L1-2, L4, L8-13, L15-16, L19-21, L23, L32, L60, L75-87, L116-129, L134-136, L139, L145-148, L150, L152-153, L156-159, L161-163, removed after L164, L175, L178-180, L182, removed after L207, L209, L212, L218-226, L229-243, L246-253, L256-322, L346-351, L358, L364-367, L373-379, removed after L397, L408-410, L414, L417-422, L434-435, L439, L442-454, L489-493, L508, L513, L530-537 |
| modified | `src/deploy_workflow/inbox/activity.py` | +36 −24 | L18-19, L22-25, L35, L40-59, L62-63, L65, L67-68, L130, L132-133, L145 |
| modified | `src/deploy_workflow/inbox/layout.py` | +1 −1 | L9 |
| added | `src/deploy_workflow/inbox/plain_reason.py` | +76 −0 | L1-76 |
| modified | `src/deploy_workflow/inbox/runs.py` | +203 −38 | L11-13, L21-24, L29, L35-46, L48, L77, L81-101, L134, L150, L152, L164-200, L206-211, L213-219, L227-232, L236-264, L306, L311-323, L329-365, L367-369, L376-378, L380, L387, L418-419, L462-465, L474-476, L478-481 |
| modified | `src/deploy_workflow/inbox/scheduler.py` | +547 −72 | L25, L27, L30, L32-37, L39, L43-47, L65, L80-81, L89, L105-131, L144, L150-166, L174-180, L199-201, L203, L271, L284-293, L295-319, L321-325, L327-328, L331-632, L642, L645-650, L657, L659-667, L670, L672, L680-687, L690-701, L703, L705-720, removed after L723, L726-727, L732-735, L746, L754, L756, L758, L760-761, L763-768, L806, L821-823, L837-841, L848-850, L860-862, L889-892, L949-950, L962, L986-990, L992-994, L998-1015, L1018-1019, L1022, L1025-1026 |
| modified | `src/deploy_workflow/inbox/startup.py` | +25 −43 | L1, removed after L15, removed after L21, removed after L23, L26-35, L37-39, L46-47, L50-51, removed after L57, L100-101, L107, L109, L111, L119-120, removed after L124, removed after L174 |
| added | `src/deploy_workflow/inbox/teams.py` | +821 −0 | L1-821 |
| added | `src/deploy_workflow/inbox/teams_brand.py` | +330 −0 | L1-330 |
| modified | `src/deploy_workflow/inline_xbrl.py` | +51 −27 | L9, L16, L77-102, L107, L118, L121, L123, L132, L143-150, L156, L162, removed after L190, L192, L197, L200-205 |
| modified | `src/deploy_workflow/library_index.py` | +201 −29 | L16-17, L19, L29, L37, L43-45, L75, L192-201, L219-220, L236-240, L260, L277, L296-324, L326-327, L339, L344, L347-350, L357-359, L364, L366, L374-376, L452-454, L457-458, L462-466, L468, L486-487, L501, L503, L511-597, L609-610, L616, L618-622, L624, L634, L645-649, L655-661, L691, L712-714 |
| modified | `src/deploy_workflow/markdown_delivery.py` | +140 −64 | L33-34, L46, L63, L69, L94-100, L110-122, L125-128, L196, L203, L269-271, L292-295, L302-305, L335-336, L344, L346, L368-370, L557, L560-568, L572, L574-576, L578-594, L664-699, L781-783, L806-808, L959-962, L966, L975, L984, L1099, L1118, removed after L1243, L1252-1253, L1275-1276, L1278, L1280-1281, L1283-1284 |
| modified | `src/deploy_workflow/method_scripts.py` | +109 −29 | L177, L179-180, L202-204, L209-211, L217, L223-235, L239, L244, L247, L255, L305-308, L311-312, L314-318, L785, L836-856, L898-903, L905, L909, L916-917, L975-983, L992-994, L998-1006, L1026, L1054, L1056-1057, L1060, L1101, L1103, L1133-1136, L1139, L1142-1145, L1168, L1173 |
| modified | `src/deploy_workflow/method_scripts_completeness.py` | +170 −53 | L24-28, L32-33, L50-55, L61-65, L67, L83-86, L91, L93-94, L148, L150-151, L153, L157-161, L166-174, L178, L200-206, L211, L215, L222-226, L230, L232-238, L244, L248, L260-264, L266-269, L273-277, L284-288, L298-338, L343, L357-362, L367, L373-374, L376, L381, L385-413 |
| modified | `src/deploy_workflow/method_scripts_cp1.py` | +4 −2 | L356-357, L403-404 |
| modified | `src/deploy_workflow/method_scripts_cp1b.py` | +66 −20 | L68-80, L150, L241, L253-260, L342-351, L356-365, L395, L423-427, L431-446, L450 |
| modified | `src/deploy_workflow/method_scripts_cp1c.py` | +1341 −254 | L4-7, L10, L13, L15, removed after L20, removed after L24, removed after L25, removed after L26, L40, removed after L60, L65-66, L76-80, L83-130, removed after L132, L134-136, L139-148, L151-164, removed after L177, removed after L188, removed after L198, L215-221, L223-225, L227-233, L235, L238-239, L244-264, removed after L268, L271-272, L277, L300-307, L309-315, L320-323, L326-328, removed after L330, L335, removed after L336, L343, removed after L344, removed after L347, removed after L352, L361, removed after L366, removed after L368, L382-383, L388-389, L395-406, L409-412, L414-416, L418-419, L422-423, L425-426, L429-440, L444, L448, L454-463, L465-479, L482-500, L510, L512-513, L518, L520-522, L524-532, L537-538, L541-578, L581-584, L586-590, L592-601, L603-611, L617-621, removed after L622, L625, L627, L629-630, L632, L634-641, L643-655, L657-668, L670-1618, L1620, L1622-1639 |
| added | `src/deploy_workflow/method_scripts_cp1d.py` | +207 −0 | L1-207 |
| modified | `src/deploy_workflow/method_scripts_cp2e.py` | +2 −1 | L62-63 |
| modified | `src/deploy_workflow/method_scripts_cp2g.py` | +26 −5 | L72-76, L78-79, L88-89, L200-215, L224 |
| modified | `src/deploy_workflow/method_scripts_cp2h.py` | +42 −5 | L80, L83-90, L150-164, L174, L292-306, L309, L314 |
| modified | `src/deploy_workflow/method_scripts_cp3.py` | +614 −20 | L59, L82-160, L184-190, L201-205, L261-262, L272, L277-281, L286, L306, L337-389, L399-400, L403, L464-478, L482-484, L486, L489-497, L501, L513-927, L931-932, L946-950, L969-973 |
| modified | `src/deploy_workflow/method_scripts_cp3_ev.py` | +522 −30 | L35, L41, L56-78, L80-97, L163-257, L259-265, L267-292, L295-312, L314-316, L323-327, L330-363, L367-371, L378-657, L663-664, L666, L674-676 |
| added | `src/deploy_workflow/method_scripts_cp3d.py` | +2122 −0 | L1-2122 |
| modified | `src/deploy_workflow/method_scripts_cp4c.py` | +38 −9 | L51, L64, L139-160, L168, L175, L177, L304-305, L308, L326, L395-401 |
| added | `src/deploy_workflow/method_specs.py` | +131 −0 | L1-131 |
| modified | `src/deploy_workflow/model/adapter.py` | +4 −2 | L359, L361, L374-375 |
| modified | `src/deploy_workflow/model/budget.py` | +115 −26 | L8-9, L15-22, L45, L74, L78-81, L170-179, L194, L291-294, L296-297, L299-309, L311, L326-327, L329, L361-363, L483-493, L502-517, L523-556, L576, L627-628 |
| modified | `src/deploy_workflow/model/configs.py` | +9 −0 | L52-54, L58-63 |
| modified | `src/deploy_workflow/model/copilot.py` | +31 −22 | L47-48, L51-52, removed after L53, L59-62, L88-91, L232-240, L243-251, L263 |
| modified | `src/deploy_workflow/model/copilot_adapter.py` | +642 −96 | L19, L21, L35, L37, L39, L43, L47, L49, L69, L118-119, L152, L201, L242-248, L302-306, L328, L337, L384-409, L411, L414-549, L627, L638, L640-641, L650, L653, L656-657, L662, L681-695, L734-745, L776-803, removed after L831, L835-846, L854-858, L861-863, L874-878, L885-923, L936-1007, L1013-1016, L1025-1032, L1034-1042, L1048-1056, L1061-1062, L1066, L1068-1069, L1071-1073, L1160-1171, L1174, L1183-1184, L1186, L1188-1191, L1197-1267, L1275-1287, L1303-1307, L1312-1313, L1321-1324, L1328-1330, L1333, L1336, L1398, L1401-1411, L1413-1424, L1470-1477, L1491-1500, L1513-1564 |
| modified | `src/deploy_workflow/model/handoff.py` | +1378 −241 | L16, L18, L20-24, L32, L34, L39, L46-47, L51-53, L55, L57-59, L62-65, removed after L67, L79, L91-94, L104, L115, L122-124, removed after L130, L135-137, L139-148, L160-168, L178-186, L193-194, L201, L317-324, L345-357, L373-394, L473-548, L581-588, L605-680, L694, L699-711, L715-731, L733, L736-737, L748-798, L808, L842-848, L906-908, L912, L914-915, L940, L945-949, L951-959, L967-969, L972, L998-1004, L1020-1054, L1058-1059, L1065-1145, L1150-1151, L1157-1159, L1164-1165, L1174-1181, L1184, L1186-1188, L1190-1193, L1233-1236, L1255-1256, L1285-1286, L1355-1393, L1395, L1399-1400, L1402, L1628-1792, L1806-1954, L1956-1973, L1987, removed after L1988, L1993, L2004-2007, L2009, L2017-2018, L2035-2039, removed after L2041, removed after L2043, L2046-2074, L2079-2217, L2244, L2247-2305, L2311-2315, L2317-2403, L2410-2411, L2413-2419, L2421-2429, L2431-2432, L2443-2444, L2464, L2474-2477, L2505-2506, L2509-2516, removed after L2517, L2719-2786, L2790, L2794-2797, L2800, L2812-2813, L2832, L2848-2849, L2851, L2853, L2856, L2947-2952 |
| added | `src/deploy_workflow/model/handoff_transport.py` | +107 −0 | L1-107 |
| modified | `src/deploy_workflow/model/loop.py` | +1 −71 | L38, removed after L50, removed after L174, removed after L964 |
| added | `src/deploy_workflow/model/loop_helpers.py` | +80 −0 | L1-80 |
| modified | `src/deploy_workflow/model/pricing.py` | +105 −20 | L46, L167-191, L204-208, L243-300, L321-329, removed after L343, L348-354 |
| modified | `src/deploy_workflow/model/providers.py` | +26 −5 | L27, L465-467, L472-475, L1140-1153, L1175, L1206-1208 |
| modified | `src/deploy_workflow/model/redact.py` | +33 −10 | L15, L26, L30-31, L33, L41-46, L48-49, L51, L94-110, L113, L130 |
| modified | `src/deploy_workflow/model/reply_classes.py` | +3 −0 | L15-17 |
| modified | `src/deploy_workflow/model/run_lock.py` | +1 −0 | L30 |
| modified | `src/deploy_workflow/model/transport.py` | +7 −3 | L38-42, L173, L199 |
| modified | `src/deploy_workflow/model/turn.py` | +8 −1 | L32, L34-35, L48, L50-51, L59-60 |
| modified | `src/deploy_workflow/model_handoff_delivery.py` | +114 −86 | L32, L36, L38, L41, L45, L62, removed after L187, L192, L196, L356-358, L512, L618, L727-731, L832, L839-840, L849-851, L858, L871-872, L878, L901, L1055-1133, L1139, L1141-1142, L1173, L1327, L1338 |
| modified | `src/deploy_workflow/owners/cp1c.py` | +5 −1 | L98-100, L516-517 |
| modified | `src/deploy_workflow/owners/cp2e.py` | +17 −108 | L35, L56, removed after L627, L811, L1306-1311, L1474-1481 |
| modified | `src/deploy_workflow/owners/cp2g.py` | +38 −7 | L56, L398-404, L429-430, L548-551, L569-578, L906-908, L1150-1159, L1170 |
| modified | `src/deploy_workflow/owners/cp2h.py` | +11 −8 | L857, L1281-1285, L1287-1291 |
| modified | `src/deploy_workflow/owners/cp3d.py` | +14 −6 | L41, L1432-1436, L1696, L1747, L1900, L1902, L1904, L1964, L1966, L1968 |
| modified | `src/deploy_workflow/owners/cp4c.py` | +12 −4 | L88, L942-946, L958-963 |
| modified | `src/deploy_workflow/owners/cpos.py` | +836 −214 | L16, L21, L23, L25-28, L30, L43, L54, L56-62, L73-74, L83-84, L92-101, L130-133, L137-143, L195-201, L203-206, removed after L218, L246-251, removed after L255, L398-901, L933-934, L953-954, L956-959, L969-970, removed after L1025, L1054, L1056-1069, L1077-1094, L1199-1200, L1218-1240, L1250-1254, L1258-1259, L1264-1268, L1299-1300, L1306, L1312-1321, L1330-1435, removed after L1448, L1452-1453, L1457-1459, L1484-1492, L1494-1495, L1497-1529, L1532-1533, L1535-1555, L1687-1688 |
| modified | `src/deploy_workflow/owners/cpos_cp1_check.py` | +141 −169 | L31, L33-56, L58-63, removed after L66, L72-74, removed after L82, removed after L102, removed after L179, L302-303, L355, L359-374, removed after L385, L437-455, L631-635, L747, L776-777, removed after L780, L1141-1142, L1273-1330, L1368 |
| added | `src/deploy_workflow/owners/cpos_cp1_statements.py` | +161 −0 | L1-161 |
| added | `src/deploy_workflow/owners/cpos_custom.py` | +184 −0 | L1-184 |
| modified | `src/deploy_workflow/owners/cpos_forecast.py` | +316 −36 | L24, L26, L28-29, L31, L35-36, L38, L44-46, L61-62, L245, L327-334, L336-337, L350-351, L365-371, L374-378, L409-412, L418, L547-702, L729-734, L736, L758-761, removed after L774, L800-898, L902-903, L1035, L1121, L1126, L1133, L1150 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +1357 −269 | L14, removed after L16, L24, L29, L40, L44, L47-48, L62-63, L72-75, L85-97, removed after L107, L111, L114-115, L123, L128, L130-137, L139-141, L145-146, L158, L161-166, L174-175, L180-181, removed after L187, L200-201, L208-209, L228, L234, L241, L249, L252-267, L281-282, L287-288, L319, L327, L337, L342, L346-353, L357-359, L361-362, L364, L366-378, removed after L379, L425-449, L479-485, L492-509, L511-515, L534-539, L541, L576, L596, L617-619, L625, L633-814, L816-821, L823-834, L854, L859-861, L864-872, L907-911, L920, L926-930, L933-936, L939, L941-942, L987-989, L992-995, L998, L1001-1002, L1030, L1035-1067, L1069-1076, L1078-1085, L1087-1094, L1096-1102, L1131-1153, L1160-1170, L1179-1180, L1187-1189, L1198-1210, L1219-1220, L1226-1227, L1236-1237, L1240, L1254-1257, L1289-1290, L1297, L1320-1321, L1329-1330, L1361-1362, L1376-1416, L1428-1455, L1482-1498, L1505, L1510-1515, L1531-1541, L1545-1549, L1551, L1559-1566, L1569-1660, L1664, L1667, L1673-1680, L1684, L1686-1690, L1692-1694, removed after L1700, L1712-1713, L1734-1737, L1746, L1753, L1755, L1760-1769, L1771-1774, L1786-1787, L1790-1797, L1806-1808, L1811-1814, L1818, L1821-1825, L1836-1871, L1879, L1884, L1899-1902, L1905, L1909, L1918-1932, L1934, L1936-1947, L1962-1963, L1988-1994, L1996-2012, L2037-2057, L2064, L2075, L2116, L2118-2120, L2126-2157, L2186-2222, L2250, L2258-2266, L2381-2479, L2499, L2501-2502, L2509, L2511-2518, L2520, L2525-2582, L2587-2591, L2595, L2637-2640, L2642-2656, L2670, L2676, L2681, L2686, L2692, removed after L2693, L2757-2761, L2763-2768, L2778-2779, L2789-2794, L2807-2814, L2823-2858, L2860-2863, L2889, L2900-2935, L2943-2947, L2967-2971, L3005-3006, removed after L3017, L3021-3022 |
| modified | `src/deploy_workflow/owners/cpos_launch_methods.py` | +322 −6 | L5-9, L16-18, L22, L174-180, L183, L185-188, L191-491 |
| modified | `src/deploy_workflow/owners/cpos_launch_prompts.py` | +235 −45 | L6, L12-13, L15, L18, L27-28, L46-55, L57-64, L66-68, L75-79, L117, L135-138, L140-146, L152-162, L176-177, removed after L187, L189-198, L319-322, L331-338, L345-352, L355-356, L360-371, L424-432, L449-459, L477-480, L521-522, L542, L558, L560, L591-592, L649-657, L726-727, L793-803, L814-822, L837-844, L847-899, L916-925 |
| modified | `src/deploy_workflow/owners/cpos_launch_review.py` | +34 −0 | L83-115, L143 |
| modified | `src/deploy_workflow/owners/cpos_launch_tables.py` | +297 −45 | L11, L16-21, L25, L30-39, L48, L102, L106-108, L145-152, L160, L163, L165-169, L182-183, L188-193, L266-411, L416-425, L432, L485, L492-495, L507-508, L528-530, L563, L566, L578, L580, L708-712, L726, L982-983, L1041-1085, L1331-1334, L1336, L1338-1345, L1493-1498, L1517, L1519-1520, L1523, L1526-1527, L1541-1542 |
| modified | `src/deploy_workflow/owners/cpos_periods.py` | +79 −10 | L15-24, L62, L92-124, L126-129, L132, L491, L948-950, L1005-1024, L1026, L1037-1040, L1045 |
| added | `src/deploy_workflow/owners/cpos_reader.py` | +215 −0 | L1-215 |
| added | `src/deploy_workflow/owners/cpos_reader_run.py` | +308 −0 | L1-308 |
| added | `src/deploy_workflow/owners/page_unit.py` | +182 −0 | L1-182 |
| modified | `src/deploy_workflow/pdf_headers.py` | +54 −23 | L101-145, L179-180, L188, L192, L197, L273-274, L304, L311 |
| modified | `src/deploy_workflow/portfolio_workbook.py` | +74 −18 | L19, L21, L26-27, L37-39, L86-127, L130-131, L135-139, L151-160, L162-163, L165-166, L211, L213-214, L227 |
| added | `src/deploy_workflow/pptx_text.py` | +851 −0 | L1-851 |
| modified | `src/deploy_workflow/prompts/fence.py` | +52 −14 | L59-78, L82-103, L110-113, L115, L120-123, L151, removed after L155 |
| added | `src/deploy_workflow/prompts/texts/REF_CP-1E_STEPS.md` | +37 −0 | L1-37 |
| added | `src/deploy_workflow/prompts/texts/REF_CP-4D_STEPS.md` | +37 −0 | L1-37 |
| modified | `src/deploy_workflow/prose_checks.py` | +673 −55 | L92-101, L108, L484, L755-758, L760, L762, L767-770, L774, L787-791, L848-886, L910, L922-924, L960-963, L967-979, L1010-1022, L1050-1051, L1073-1075, L1085, L1107-1147, L1155, L1157, L1159-1175, L1181-1184, L1186, L1189-1192, L1195-1206, L1208-1389, L1391-1416, L1420-1547, L1549-1550, L1553-1556, removed after L1561, L1570-1574, L1677, L1682, L1706-1715, L1721, L1725, L1746-1780, L1789, L1799-1876, L1879-1880, L1884-1887, L1895-1898 |
| added | `src/deploy_workflow/public_origin.py` | +207 −0 | L1-207 |
| modified | `src/deploy_workflow/reader_summary.py` | +19 −4 | L17-23, L25, L28, L31-40 |
| added | `src/deploy_workflow/recommendation.py` | +800 −0 | L1-800 |
| added | `src/deploy_workflow/reference_fetch.py` | +425 −0 | L1-425 |
| added | `src/deploy_workflow/reference_portfolios.py` | +1702 −0 | L1-1702 |
| modified | `src/deploy_workflow/research/intake.py` | +3 −0 | L258-260 |
| added | `src/deploy_workflow/research/pdf_extract.py` | +392 −0 | L1-392 |
| added | `src/deploy_workflow/research/plan.py` | +565 −0 | L1-565 |
| modified | `src/deploy_workflow/research/web_allowlist.json` | +4 −0 | L115-118 |
| added | `src/deploy_workflow/research/web_denylist.json` | +133 −0 | L1-133 |
| modified | `src/deploy_workflow/research/webfetch.py` | +227 −15 | L142-145, L251-264, L290-296, L298, L336-374, L418, L457-458, L544-545, L582, L587, L605, L614-624, L636-778 |
| modified | `src/deploy_workflow/research/weblookup.py` | +883 −84 | L26-27, L33, L35-36, L42-45, L59, L63, L70, L76, L78, L108-110, L142, L154-162, L187-189, L202-206, L221-238, L244-254, L256-259, L284-351, L353, L355, L357-359, L387, L400-405, L520-526, L548-561, L567-584, L586-589, L620-625, L718, L764, L766-798, L814, L817, L820, L835-836, L839-850, L854-856, L858-860, L862, L893-894, L922, L931-932, L940-950, L970-973, L977-978, L993, L995, L1035-1038, L1040-1042, L1047-1051, L1127-1174, L1202-1383, L1489-1512, L1561-1562, L1576-1602, L1604-1608, L1660-1669, L1675-1677, L1686-1688, L1815-1879, L1889, L1895, L1899, L1901-1902, L1904-1906, L1913-1916, L1918-1939, L1942-1943, L1945-1946, L1948-1954, L1960, L1964-1965, L1974-1976, L1991, L2168-2189, L2194, L2202-2203, removed after L2204, L2206, L2219-2220, L2227-2362, L2368-2369, L2377-2379, L2385 |
| added | `src/deploy_workflow/research/websearch.py` | +267 −0 | L1-267 |
| modified | `src/deploy_workflow/run_events.py` | +65 −2 | L9, L11-12, L15, L21-80, L95 |
| modified | `src/deploy_workflow/run_expectations.py` | +254 −60 | L17, L20, L73-84, L95-108, L129-137, L161-162, L167-170, L184-199, L202, L204-205, L209-212, L226-232, L239-240, L253-266, L276-277, L465, L474-475, L477, L480-487, L496-498, L525, L538-540, L552, removed after L557, L563-565, L575-576, L585, L595, L604, L606-610, L620-621, L631-632, L640, L645-646, L654-658, L672, L695-696, L709, L716-717, L751, L824-830, L835-935, L943, L954, L961 |
| deleted | `src/deploy_workflow/run_start/__main__.py` | +0 −7 | — |
| modified | `src/deploy_workflow/run_start/prior.py` | +19 −6 | L27-34, L103-107, L110-113, L115, L118 |
| added | `src/deploy_workflow/run_start/public_sources.py` | +786 −0 | L1-786 |
| added | `src/deploy_workflow/run_start/reference_portfolio.py` | +415 −0 | L1-415 |
| modified | `src/deploy_workflow/run_start/service.py` | +453 −126 | L1, L6-8, removed after L31, L49-63, L80-89, L93-100, L102-164, L170-172, L180, L189, L197, L199, L201-207, L219, L228-234, L238, L240, L255-256, L258-288, L293-297, L299-302, L310-312, L315-318, L349, L356-360, L363-365, L368-379, L391-395, L397-398, L401-404, L408-411, L418-419, L427-432, L445, L449-500, L503-509, L517-518, L521-522, L524-528, L544-546, L548, L552-554, L559-610, L615, L621, L626-690, L692-695, L700, L702-703, L709-719, L722-723, L727-732, L734-737, L739, removed after L750, L767-768, L779-784, L786, L790 |
| added | `src/deploy_workflow/run_start/standing_portfolios.py` | +340 −0 | L1-340 |
| modified | `src/deploy_workflow/run_start/submissions.py` | +2073 −83 | L20, L23-40, L42, L45, L47-55, L57, removed after L58, L60-62, L66, L69-73, L79-81, L90, L93-95, L100, L102, L105-106, L125-160, L167-237, L242, L244-245, L262-266, L271-272, removed after L275, L293-311, L317-322, L357-358, L361-368, L387-411, L428-429, L435-449, L460-462, L468, L513-529, L539, L551, L608, L695, L697-701, L747-800, L803-810, L814-819, L844-869, L874-880, L886-891, L912-976, L978, L991-992, L994-995, L1009-1015, L1018, L1023, L1025, L1027, L1072, L1075, L1077-1149, L1155, L1161-1194, L1197-1199, L1203-1210, L1214-1215, L1220, L1223-1225, L1237-1248, L1251, L1260-1402, removed after L1404, L1415, L1421-1425, L1443-1445, L1451, L1462-1467, L1469, L1480-1483, L1485, L1488, L1495-1508, L1511-1512, L1518-1536, L1538-1539, L1554-2820 |
| added | `src/deploy_workflow/sector_rv_refresh.py` | +1048 −0 | L1-1048 |
| added | `src/deploy_workflow/signal/ai_call.py` | +326 −0 | L1-326 |
| added | `src/deploy_workflow/signal/ai_digest.py` | +259 −0 | L1-259 |
| added | `src/deploy_workflow/signal/ai_gate.py` | +433 −0 | L1-433 |
| added | `src/deploy_workflow/signal/ai_labels.py` | +284 −0 | L1-284 |
| added | `src/deploy_workflow/signal/ai_ledger.py` | +516 −0 | L1-516 |
| added | `src/deploy_workflow/signal/ai_pass.py` | +292 −0 | L1-292 |
| added | `src/deploy_workflow/signal/ai_price.py` | +36 −0 | L1-36 |
| added | `src/deploy_workflow/signal/ai_run.py` | +135 −0 | L1-135 |
| added | `src/deploy_workflow/signal/ai_tags.py` | +71 −0 | L1-71 |
| added | `src/deploy_workflow/signal/ai_tries.py` | +120 −0 | L1-120 |
| added | `src/deploy_workflow/signal/ai_view.py` | +253 −0 | L1-253 |
| added | `src/deploy_workflow/signal/api_admin.py` | +135 −0 | L1-135 |
| added | `src/deploy_workflow/signal/api_groups.py` | +184 −0 | L1-184 |
| added | `src/deploy_workflow/signal/api_issuers.py` | +106 −0 | L1-106 |
| added | `src/deploy_workflow/signal/api_logos.py` | +41 −0 | L1-41 |
| added | `src/deploy_workflow/signal/api_settings.py` | +281 −0 | L1-281 |
| modified | `src/deploy_workflow/signal/cli.py` | +152 −46 | L1-4, L9, L13-14, L17-31, removed after L32, removed after L34, removed after L35, L41, L45-46, removed after L61, L69, L71, L84-86, L90-94, L98-132, L183-243, L247, L252-253, L255-261, L264-268, removed after L272, L274-275, L277, L280-282 |
| added | `src/deploy_workflow/signal/cli_ai.py` | +131 −0 | L1-131 |
| added | `src/deploy_workflow/signal/cli_clean.py` | +105 −0 | L1-105 |
| added | `src/deploy_workflow/signal/cli_issuers.py` | +240 −0 | L1-240 |
| added | `src/deploy_workflow/signal/cli_logos.py` | +55 −0 | L1-55 |
| added | `src/deploy_workflow/signal/digests.py` | +1328 −0 | L1-1328 |
| added | `src/deploy_workflow/signal/digestview.py` | +525 −0 | L1-525 |
| modified | `src/deploy_workflow/signal/feeds.py` | +155 −13 | L4-7, L11, L14, L21-24, L27, L48-52, L64-65, L76-77, L81-91, L114-169, L171-173, L175-184, L186, L205-207, L210, L231-239, L248, L252-285, L303-308 |
| modified | `src/deploy_workflow/signal/feedview.py` | +356 −33 | L1-7, L18-26, L47-66, L88-100, L103, L143, L157-159, L161, L166-167, L169, L173-178, L182-188, L201-204, L206-208, L210, L212-234, L237, L248-250, L261, L275, L289, L292, L298-530, L532-544 |
| modified | `src/deploy_workflow/signal/fetch.py` | +232 −50 | L26-36, L43, L45, L72, L74, L94-123, L135, L147-156, L160-165, L172-176, L181, L185, L194, L198, L200-201, L206, L211-217, L220, L252-261, L282, L284-285, L288-289, L295-296, L305-306, L319-328, L346, L356-389, removed after L390, L393, L395-397, L400, L410-485, L489, L495-496, L499, removed after L500, L510 |
| added | `src/deploy_workflow/signal/filings.py` | +176 −0 | L1-176 |
| added | `src/deploy_workflow/signal/group_view.py` | +931 −0 | L1-931 |
| added | `src/deploy_workflow/signal/groups.py` | +324 −0 | L1-324 |
| modified | `src/deploy_workflow/signal/identity.py` | +11 −38 | L1, removed after L4, removed after L6, L8, removed after L9, removed after L10, L43-45, L47-52 |
| modified | `src/deploy_workflow/signal/ingest.py` | +238 −45 | L1-7, L13-14, L16-18, L21-22, L24-25, L27, L30, L43-65, L67-72, L87-113, L118, L121-122, L125-129, L133-237, L239-243, L245-246, L252-253, L255-256, L258, L272, L286-313, L317-319, L322, L325-329, L334 |
| added | `src/deploy_workflow/signal/issuer_view.py` | +107 −0 | L1-107 |
| added | `src/deploy_workflow/signal/issuers.py` | +488 −0 | L1-488 |
| added | `src/deploy_workflow/signal/logos.py` | +404 −0 | L1-404 |
| added | `src/deploy_workflow/signal/market.py` | +764 −0 | L1-764 |
| added | `src/deploy_workflow/signal/notif.py` | +72 −0 | L1-72 |
| added | `src/deploy_workflow/signal/routing.py` | +84 −0 | L1-84 |
| added | `src/deploy_workflow/signal/schedule.py` | +167 −0 | L1-167 |
| modified | `src/deploy_workflow/signal/service.py` | +231 −291 | L1-37, removed after L45, removed after L48, removed after L49, removed after L50, removed after L51, L54-71, L73-78, L80, L84, removed after L85, L87-89, L93-109, L112-118, L121-141, L145, L149-155, removed after L163, removed after L169, L182-185, L252-253, L258-279, L281-288, L290-315, removed after L316, L318, L326-330, removed after L333, L345-372, L374-388, L390 |
| added | `src/deploy_workflow/signal/snapshot.py` | +763 −0 | L1-763 |
| modified | `src/deploy_workflow/signal/store.py` | +982 −35 | L1, L5-8, L10-11, L13-15, L20-21, L23, L27, L29-31, L39-46, L143-539, L541-552, L554-563, L579-581, L598-599, L601-813, L821-822, L847-848, L856, L890-956, L959-994, L998-1013, L1015, L1019-1032, L1038-1056, L1061-1090, L1099-1185, L1208, L1234-1252, L1257-1260, L1263, L1269-1271, L1306-1307, L1309, L1318, L1325-1330, L1335-1337, L1339-1342 |
| added | `src/deploy_workflow/signal/texts.py` | +112 −0 | L1-112 |
| added | `src/deploy_workflow/signal/threadrank.py` | +52 −0 | L1-52 |
| added | `src/deploy_workflow/signal/threads.py` | +573 −0 | L1-573 |
| modified | `src/deploy_workflow/signal/topics.py` | +158 −38 | L1-5, L11, L15-27, L30-32, L35-41, L48-49, L52-56, L70-75, L93-98, L100-112, L126-127, L139-175, L179-181, L183-185, L188-205, L214, L234-247, L249, L252-253, L257-272 |
| deleted | `src/deploy_workflow/signal/web/index.html` | +0 −109 | — |
| deleted | `src/deploy_workflow/signal/web/render.js` | +0 −202 | — |
| deleted | `src/deploy_workflow/signal/web/render.test.cjs` | +0 −126 | — |
| deleted | `src/deploy_workflow/signal/web/signal.css` | +0 −188 | — |
| deleted | `src/deploy_workflow/signal/web/signal.js` | +0 −458 | — |
| modified | `src/deploy_workflow/statement_compose.py` | +214 −130 | L53, L708-716, L803-852, removed after L853, L855-874, L876-903, L905-924, L928-929, L932-934, L940-945, L952-968, L971, L977, L979-980, L985, L987, L991-1041, L1044 |
| modified | `src/deploy_workflow/statement_lines.py` | +4 −3 | L41, L44-46 |
| added | `src/deploy_workflow/update_library.py` | +762 −0 | L1-762 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/auth_provider.py` | +511 −0 | L1-511 |
| deleted | `tests/browser_cdp_common.cjs` | +0 −46 | — |
| deleted | `tests/browser_cdp_measure.cjs` | +0 −49 | — |
| added | `tests/browser_helper.py` | +46 −0 | L1-46 |
| deleted | `tests/browser_probe_bridge.js` | +0 −23 | — |
| deleted | `tests/browser_probe_chip_overlap.js` | +0 −19 | — |
| deleted | `tests/browser_probe_chrome.js` | +0 −32 | — |
| deleted | `tests/browser_probe_content_padding.js` | +0 −8 | — |
| deleted | `tests/browser_probe_edges.js` | +0 −25 | — |
| deleted | `tests/browser_probe_field_card.js` | +0 −13 | — |
| deleted | `tests/browser_probe_fits.js` | +0 −17 | — |
| deleted | `tests/browser_probe_forecast_cases.js` | +0 −24 | — |
| deleted | `tests/browser_probe_gaps.js` | +0 −26 | — |
| deleted | `tests/browser_probe_header_scope.js` | +0 −28 | — |
| deleted | `tests/browser_probe_index.js` | +0 −25 | — |
| deleted | `tests/browser_probe_inspector.js` | +0 −28 | — |
| deleted | `tests/browser_probe_maps.js` | +0 −23 | — |
| deleted | `tests/browser_probe_module_page.js` | +0 −58 | — |
| deleted | `tests/browser_probe_module_report.js` | +0 −43 | — |
| deleted | `tests/browser_probe_narrow_tables.js` | +0 −22 | — |
| deleted | `tests/browser_probe_overview.js` | +0 −19 | — |
| deleted | `tests/browser_probe_overview_layout.js` | +0 −63 | — |
| deleted | `tests/browser_probe_overview_style.js` | +0 −9 | — |
| deleted | `tests/browser_probe_run_activity.js` | +0 −26 | — |
| deleted | `tests/browser_probe_sections.js` | +0 −32 | — |
| deleted | `tests/browser_probe_start_run.js` | +0 −26 | — |
| deleted | `tests/browser_probe_structure.js` | +0 −17 | — |
| deleted | `tests/browser_signal_driver.cjs` | +0 −113 | — |
| added | `tests/conftest.py` | +143 −0 | L1-143 |
| added | `tests/credit_snapshot_case.py` | +539 −0 | L1-539 |
| modified | `tests/fixtures/canned_provider_launcher.py` | +16 −6 | L10, L18-19, L108-112, L116, L131-136, L138 |
| modified | `tests/fixtures/changes-seam/rows.json` | +1 −1 | L2 |
| added | `tests/fixtures/cp1-instruction-pr/answer-key.json` | +179 −0 | L1-179 |
| added | `tests/fixtures/cp1-instruction-pr/baseline-readings.json` | +785 −0 | L1-785 |
| added | `tests/fixtures/cp1-instruction-pr/make_baseline.py` | +40 −0 | L1-40 |
| added | `tests/fixtures/credit-screening/CP-L10.md` | +266 −0 | L1-266 |
| added | `tests/fixtures/credit_snapshot/SYNTHETIC-rv-worksheet.csv` | +9 −0 | L1-9 |
| added | `tests/fixtures/credit_snapshot/expected_cells.json` | +5287 −0 | L1-5287 |
| added | `tests/fixtures/credit_snapshot/expected_cells_no_scorecard.json` | +2791 −0 | L1-2791 |
| added | `tests/fixtures/credit_snapshot/expected_cells_tdg_cp1.json` | +3718 −0 | L1-3718 |
| added | `tests/fixtures/credit_snapshot/expected_workings.md` | +125 −0 | L1-125 |
| added | `tests/fixtures/credit_snapshot/handoffs/CP-1-without-fx.md` | +89 −0 | L1-89 |
| added | `tests/fixtures/credit_snapshot/handoffs/CP-1.md` | +90 −0 | L1-90 |
| added | `tests/fixtures/credit_snapshot/handoffs/CP-1A.md` | +39 −0 | L1-39 |
| added | `tests/fixtures/credit_snapshot/handoffs/CP-1B.md` | +22 −0 | L1-22 |
| added | `tests/fixtures/credit_snapshot/handoffs/CP-1C.md` | +13 −0 | L1-13 |
| added | `tests/fixtures/credit_snapshot/handoffs/CP-1D.md` | +23 −0 | L1-23 |
| added | `tests/fixtures/credit_snapshot/handoffs/CP-2.md` | +58 −0 | L1-58 |
| added | `tests/fixtures/credit_snapshot/handoffs/CP-DR-none.md` | +23 −0 | L1-23 |
| added | `tests/fixtures/credit_snapshot/handoffs/CP-DR.md` | +12 −0 | L1-12 |
| modified | `tests/fixtures/fake_launcher.py` | +3 −10 | L16-17, removed after L32, L34, removed after L37 |
| added | `tests/fixtures/final-audit-register-baseline.zip` | binary | — |
| added | `tests/fixtures/live_2026_11_25/CP-0-sources-replay-tdg.md` | +15 −0 | L1-15 |
| added | `tests/fixtures/live_2026_11_25/CP-1-replay-tdg.md` | +581 −0 | L1-581 |
| added | `tests/fixtures/live_2026_11_25/CP-2-strengths-replay-tdg.md` | +6 −0 | L1-6 |
| added | `tests/fixtures/live_2026_11_25/CP-2G-replay-tdg.md` | +302 −0 | L1-302 |
| added | `tests/fixtures/period-order-cases.json` | +227 −0 | L1-227 |
| modified | `tests/fixtures/run-expectations/outcome-key.json` | +3 −34 | L374-375, L378 |
| added | `tests/fixtures/sec-edgar/README.md` | +13 −0 | L1-13 |
| added | `tests/fixtures/sec-edgar/czr-0001590895-26-000011-index.DERIVED.htm` | +231 −0 | L1-231 |
| added | `tests/fixtures/sec-edgar/czr-0001590895-26-000032-index.htm` | +216 −0 | L1-216 |
| added | `tests/fixtures/sec-edgar/czr-submissions.json` | +1 −0 | L1 |
| modified | `tests/inbox_fixtures.py` | +10 −11 | L25, L37, L42-44, L48, L56, L60, L104, L135 |
| modified | `tests/known-failures.txt` | +1 −2 | L4 |
| modified | `tests/library_fixtures.py` | +88 −18 | L7-8, L19-26, L28-29, L37, L102-124, L137, L139, L155, L177-186, L189-190, L421-457 |
| modified | `tests/model/test_adapter.py` | +5 −0 | L368-372 |
| modified | `tests/model/test_budget.py` | +21 −0 | L475-495 |
| modified | `tests/model/test_copilot_adapter.py` | +1076 −9 | L11, L13-14, L17, L19, L204-206, L220-225, L260, L809, L820-823, L826, L834-859, L863-885, L1326, L1328-1329, L1598-2600 |
| modified | `tests/model/test_gate.py` | +17 −6 | L259-260, L264, L268-281 |
| modified | `tests/model/test_live_limits.py` | +9 −5 | L65, L67-73, L75 |
| modified | `tests/model/test_pricing.py` | +195 −11 | L27, L88, L97, L99-100, L104, L166, L175-234, L437-446, L456-573 |
| modified | `tests/model/test_providers.py` | +8 −2 | L255, L257, L259-260, L262-264, L1608 |
| modified | `tests/model/test_redact.py` | +32 −0 | L94-97, L108-115, L397-416 |
| modified | `tests/model/test_turn.py` | +7 −1 | L39, L47, L49-50, L128, L130-131 |
| added | `tests/public_filings_fixtures.py` | +327 −0 | L1-327 |
| added | `tests/signal_ai_fakes.py` | +178 −0 | L1-178 |
| added | `tests/signal_app.py` | +153 −0 | L1-153 |
| added | `tests/signal_guard.py` | +42 −0 | L1-42 |
| added | `tests/signal_reader_check.py` | +129 −0 | L1-129 |
| added | `tests/test_account_disable_and_preparation_policy.py` | +105 −0 | L1-105 |
| added | `tests/test_accounts_analyst_name.py` | +245 −0 | L1-245 |
| added | `tests/test_accounts_cli.py` | +450 −0 | L1-450 |
| added | `tests/test_accounts_logs.py` | +112 −0 | L1-112 |
| added | `tests/test_accounts_passcodes.py` | +426 −0 | L1-426 |
| added | `tests/test_accounts_registration.py` | +241 −0 | L1-241 |
| added | `tests/test_accounts_registration_empty_claims.py` | +72 −0 | L1-72 |
| added | `tests/test_accounts_sessions.py` | +163 −0 | L1-163 |
| added | `tests/test_accounts_store.py` | +871 −0 | L1-871 |
| added | `tests/test_approved_summary_limits.py` | +100 −0 | L1-100 |
| added | `tests/test_auth_admin_accounts.py` | +603 −0 | L1-603 |
| added | `tests/test_auth_admin_signal.py` | +423 −0 | L1-423 |
| added | `tests/test_auth_analyst_name.py` | +301 −0 | L1-301 |
| added | `tests/test_auth_batch.py` | +246 −0 | L1-246 |
| added | `tests/test_auth_deny_by_default.py` | +804 −0 | L1-804 |
| added | `tests/test_auth_gate.py` | +568 −0 | L1-568 |
| added | `tests/test_auth_local_user.py` | +116 −0 | L1-116 |
| added | `tests/test_auth_logs.py` | +218 −0 | L1-218 |
| added | `tests/test_auth_msal.py` | +382 −0 | L1-382 |
| added | `tests/test_auth_pending_flows.py` | +137 −0 | L1-137 |
| added | `tests/test_auth_routes.py` | +830 −0 | L1-830 |
| added | `tests/test_auth_run_start.py` | +423 −0 | L1-423 |
| added | `tests/test_auth_scheduler_actor.py` | +275 −0 | L1-275 |
| added | `tests/test_auth_signal_identity.py` | +148 −0 | L1-148 |
| added | `tests/test_auth_signal_migration.py` | +1291 −0 | L1-1291 |
| added | `tests/test_auth_startup.py` | +363 −0 | L1-363 |
| added | `tests/test_balance_movement_quantity.py` | +134 −0 | L1-134 |
| added | `tests/test_bindings_effective_pathway.py` | +70 −0 | L1-70 |
| modified | `tests/test_brand_tokens.py` | +4 −4 | L21-22, L30, L35 |
| added | `tests/test_budget_marker_atomic.py` | +54 −0 | L1-54 |
| added | `tests/test_calc_checks.py` | +451 −0 | L1-451 |
| added | `tests/test_cash_bridge.py` | +125 −0 | L1-125 |
| modified | `tests/test_changes.py` | +410 −34 | L17, L44, L68, L91, L94, L97, L112, L116, L201-208, L223, L239-405, L466, L541-559, L561-647, L649-651, L682-688, L827, L1035, L2357-2359, L2363-2364, L2371-2372, L3284-3323, L4823-4882 |
| added | `tests/test_changes_history.py` | +406 −0 | L1-406 |
| added | `tests/test_changes_reading.py` | +426 −0 | L1-426 |
| added | `tests/test_chart_period_delivery.py` | +477 −0 | L1-477 |
| added | `tests/test_chart_series_review.py` | +548 −0 | L1-548 |
| added | `tests/test_charts.py` | +90 −0 | L1-90 |
| added | `tests/test_citation_chips_and_fidelity.py` | +271 −0 | L1-271 |
| added | `tests/test_confidence_trace_projection.py` | +195 −0 | L1-195 |
| added | `tests/test_context_cites.py` | +134 −0 | L1-134 |
| deleted | `tests/test_context_form.py` | +0 −465 | — |
| modified | `tests/test_context_module_options.py` | +23 −0 | L38-60 |
| added | `tests/test_copilot_credits_status.py` | +58 −0 | L1-58 |
| added | `tests/test_cp1_bridge_readers.py` | +61 −0 | L1-61 |
| added | `tests/test_cp1_instruction_pr.py` | +408 −0 | L1-408 |
| added | `tests/test_cp1c_outlier.py` | +33 −0 | L1-33 |
| added | `tests/test_cp2_scorecard.py` | +920 −0 | L1-920 |
| added | `tests/test_cp3_ev_metric_unit.py` | +40 −0 | L1-40 |
| added | `tests/test_cp4_legal_threshold.py` | +668 −0 | L1-668 |
| added | `tests/test_cp4c_page_unit.py` | +275 −0 | L1-275 |
| added | `tests/test_cpdr_open_fetch_pdf.py` | +1048 −0 | L1-1048 |
| added | `tests/test_cpdr_peer_pack_valuation.py` | +785 −0 | L1-785 |
| added | `tests/test_cpdr_two_pass.py` | +2275 −0 | L1-2275 |
| added | `tests/test_cpdr_websearch.py` | +1352 −0 | L1-1352 |
| modified | `tests/test_cpos_cp1_check.py` | +98 −4 | L44-95, L1140-1169, L1510, L1512-1514, L1549-1560 |
| added | `tests/test_cpos_cp1_check_review.py` | +86 −0 | L1-86 |
| modified | `tests/test_cpos_facilities.py` | +261 −2 | L203-204, L480-482, L561-816 |
| added | `tests/test_cpos_first_exchange_hold.py` | +113 −0 | L1-113 |
| added | `tests/test_cpos_forecast_debt_repayment_limit.py` | +65 −0 | L1-65 |
| added | `tests/test_cpos_forecast_review.py` | +159 −0 | L1-159 |
| added | `tests/test_cpos_forecast_withholding_on_acceptance.py` | +101 −0 | L1-101 |
| modified | `tests/test_cpos_launch.py` | +2535 −565 | L35, L38-39, removed after L40, L86-87, L91-94, L96-97, L99, L112-116, L124-126, L131-132, L134-135, L137-139, L153-157, L162-166, L171-174, L180-182, L190, L193-195, L255-261, L478-482, L666-699, L703, L707-721, L723-740, L747-753, L755-756, L772-775, L794, L798-800, L814-849, L851-852, L855-901, L950-955, L962-963, L1153-1156, L1175-1176, L1178-1181, L1263-1287, L1289, L1306-1308, L1310-1311, L1319, L1321-1322, L1329, L1331, L1342, L1344, L1365, L1377, L1509-1511, L1525, L1633, L1638-1640, L1643, L1665-1668, L1685-1686, L1688-1689, L1738, L1766-1825, L1827-1839, L1869, L1873-1881, L1884-1887, L2072-2080, L2083, L2085, L2091, L2096, L2104, L2115-2343, L2349, L2388-2397, L2399-2406, L2408-2410, L2851, L3344-3537, L3574, L3627-3628, L3633-3634, L3723-3745, L3747-3770, L3775, L3780-3784, L3787-3789, L3926, L3930-3931, L3935-3937, L3941, L3947-3967, L4056-4096, removed after L4229, L4269-4274, L4306-4323, L4513-4516, L4530-4533, L4630, L4633-4636, L4810, L4861-4863, L4870-4881, L4887, L4917-4919, L5077-5079, L5149-5150, L5152, L5176-5178, L5212, L5241, L5342, L5395-5396, L5405, L5418, L5461, L5519, L5563-5565, L5580, L5586, L5607-5609, L5624, L5637-5645, L5647, L5650, L5657, L5660-5661, removed after L5675, L5771, L5833, L5899, L5940-5942, L6012-6013, L6034-6110, L6169-6171, L6426, L6431-6432, L6890-6893, L6985, L6988, L6990, L7032-7035, L7041-7046, L7068-7114, L7233-7234, L7258, L7262-7265, L7287, L7297, L7303, L7311-7313, L7327, L7334-7336, L7351-7355, L7358, L7495, L8124, L8237-8238, L8241-8242, L8259, L8291-8305, L8309-8310, removed after L8311, L8313-8318, L8324-8329, L8438-8441, L8448-8449, L8451-8452, L8454-8462, L8464-8470, L8473-8479, L8481-8488, L8490-8492, removed after L8493, L8495-8497, L8499-8508, L8510-8516, L8518-8520, L8523-8551, removed after L8700, L8754-8761, L8799, L8878-8880, L8883-8886, L8894-8896, L8904-8906, L8909-8912, L8917-8926, L8948, L9070, L9283-9309, L9312-9372, L9378-9388, L9391-9399, L9409-9459, L9662, L9780-9789, L9815-9816, L9863-9864, L9981-9985, L10000, L10032, L10102, L10340-11265 |
| added | `tests/test_cpos_launch_review.py` | +109 −0 | L1-109 |
| added | `tests/test_cpos_launch_tables.py` | +47 −0 | L1-47 |
| added | `tests/test_cpos_parallel.py` | +2756 −0 | L1-2756 |
| modified | `tests/test_cpos_periods.py` | +44 −11 | L436, L694-695, L719, L727-744, L816-818, L1315-1320, L1438-1443, L1445, L1533-1538 |
| added | `tests/test_cpos_reader.py` | +267 −0 | L1-267 |
| added | `tests/test_cpos_reader_run.py` | +365 −0 | L1-365 |
| added | `tests/test_cpos_reader_run_pages.py` | +81 −0 | L1-81 |
| modified | `tests/test_cpos_register_scope.py` | +250 −54 | L28, L31-32, L34, L37-38, L41-42, L46, L49-56, L59-71, L73-75, L142-143, L177, L179, L182, L227, L229, L231, L234, L251-264, L272, L294-304, L320-322, L332-339, L363, L366-367, L377-379, L391-393, L395-396, L407, L452-454, L465, L467, L469-472, L474, L478, L480-508, removed after L509, L574-595, L620-621, L625-655, L800, L811, L813-816, L830-887 |
| modified | `tests/test_cpos_scale.py` | +312 −4 | L573, L575, L583-599, L606-639, L813, L820, L1143-1399 |
| modified | `tests/test_credit_os_catalogue.py` | +526 −7 | L6, L9-11, L14-15, removed after L18, L20-21, L128-130, L184, L191-203, L216-225, L227, L237, L247-265, L272, L285-333, L371-384, L430, L484-888 |
| modified | `tests/test_credit_os_chips.py` | +170 −3 | L26-27, removed after L42, L499, L1020-1186 |
| modified | `tests/test_credit_os_store.py` | +679 −26 | L13, L357-358, L398-441, L1537, L1556-1558, L1620-1623, L1627-1631, L1636-1638, L1642, L1647, L1658-1659, L1704-1706, L1717, L1721-1725, L2117-2124, L2420-2421, removed after L2422, L2428-3020 |
| added | `tests/test_credit_screening_method.py` | +345 −0 | L1-345 |
| added | `tests/test_credit_screening_pathway.py` | +527 −0 | L1-527 |
| added | `tests/test_credit_snapshot.py` | +2976 −0 | L1-2976 |
| added | `tests/test_credit_snapshot_fidelity.py` | +1539 −0 | L1-1539 |
| added | `tests/test_credit_snapshot_formulas.py` | +1476 −0 | L1-1476 |
| added | `tests/test_credit_snapshot_reading.py` | +111 −0 | L1-111 |
| added | `tests/test_credit_snapshot_workbook.py` | +1969 −0 | L1-1969 |
| added | `tests/test_credit_snapshot_workbook_captions.py` | +52 −0 | L1-52 |
| added | `tests/test_credit_snapshot_workbook_cells.py` | +334 −0 | L1-334 |
| added | `tests/test_credit_snapshot_workbook_units.py` | +376 −0 | L1-376 |
| added | `tests/test_custom_estimate.py` | +741 −0 | L1-741 |
| added | `tests/test_custom_pathway.py` | +217 −0 | L1-217 |
| added | `tests/test_custom_phases.py` | +254 −0 | L1-254 |
| added | `tests/test_custom_selection_web.py` | +193 −0 | L1-193 |
| added | `tests/test_delivery_reader_wording.py` | +87 −0 | L1-87 |
| added | `tests/test_deploy_vii_batch_low.py` | +197 −0 | L1-197 |
| added | `tests/test_deploy_vii_context.py` | +26 −0 | L1-26 |
| added | `tests/test_dev_claude_activity.py` | +113 −0 | L1-113 |
| added | `tests/test_dev_dashboard.py` | +189 −0 | L1-189 |
| added | `tests/test_dev_dispatch.py` | +465 −0 | L1-465 |
| added | `tests/test_dev_ledger.py` | +456 −0 | L1-456 |
| added | `tests/test_dev_meter.py` | +409 −0 | L1-409 |
| added | `tests/test_dev_meter_gateway.py` | +737 −0 | L1-737 |
| added | `tests/test_dev_observe.py` | +637 −0 | L1-637 |
| added | `tests/test_dev_route.py` | +368 −0 | L1-368 |
| modified | `tests/test_docx_text.py` | +75 −0 | L8, L94-167 |
| modified | `tests/test_downside_follows_forward_model.py` | +123 −29 | L12, removed after L15, L19-20, L74-78, L80, L83, L90-93, L95, L98, L105-163, L184-185, L188, L190, L192-233, L390-391 |
| added | `tests/test_execution_bounded_issues.py` | +124 −0 | L1-124 |
| added | `tests/test_facility_fx_undated.py` | +232 −0 | L1-232 |
| added | `tests/test_final_audit_tools.py` | +227 −0 | L1-227 |
| added | `tests/test_financial_adapter_pf.py` | +86 −0 | L1-86 |
| added | `tests/test_financial_reconciliation_pf.py` | +470 −0 | L1-470 |
| added | `tests/test_financial_series.py` | +1775 −0 | L1-1775 |
| modified | `tests/test_financial_workflow.py` | +208 −8 | L8, L1143, L1257, removed after L1263, removed after L1272, L1274, L1276-1344, L1350, L1368, L1408, L1428, L1495, L1572-1591, L1625, L1705-1813 |
| added | `tests/test_gemini_hooks.py` | +352 −0 | L1-352 |
| added | `tests/test_gitleaks_tracked.py` | +94 −0 | L1-94 |
| added | `tests/test_handoff_comment_sheets_errors.py` | +106 −0 | L1-106 |
| added | `tests/test_handoff_dispatch_logging.py` | +25 −0 | L1-25 |
| added | `tests/test_handoff_list_sources_latest.py` | +62 −0 | L1-62 |
| modified | `tests/test_handoff_loop.py` | +100 −82 | L5, L17, L82-120, removed after L1200, removed after L1541, L1737-1795 |
| added | `tests/test_handoff_read_cap.py` | +193 −0 | L1-193 |
| added | `tests/test_handoff_transport.py` | +470 −0 | L1-470 |
| added | `tests/test_handoff_workbook_pages.py` | +125 −0 | L1-125 |
| added | `tests/test_hosted_signal_log.py` | +34 −0 | L1-34 |
| modified | `tests/test_http_base.py` | +417 −106 | L3-6, L11, L14, removed after L26, L33, L35, removed after L38, removed after L60, L62-63, L93-95, L121-193, L199, removed after L354, L449, L451-455, L464-501, L516, removed after L533, L537-547, L549-552, L554, L557-558, L560-569, L571-582, removed after L639, L646-657, L661, removed after L665, L668-678, L687-907 |
| added | `tests/test_http_base_logging.py` | +83 −0 | L1-83 |
| modified | `tests/test_inbox_activity.py` | +70 −1 | L77-134, L185, L521-531 |
| modified | `tests/test_inbox_runs.py` | +75 −14 | L24, L29, L33, L46-48, L101, L148-161, L288-297, L299-308, L321, L517-523, L548, L567-591 |
| added | `tests/test_inbox_runs_record_types.py` | +141 −0 | L1-141 |
| modified | `tests/test_inbox_scheduler.py` | +337 −52 | L10, L23-24, L51, L137, L234-239, L338-341, L343, L361, L373-394, L458-459, removed after L466, L478, L492-498, L543-544, L546-547, L549, L559-564, L566-692, L695-704, L707, L951, L987-988, L1558-1693 |
| added | `tests/test_inbox_scheduler_record_files.py` | +35 −0 | L1-35 |
| added | `tests/test_inbox_teams.py` | +937 −0 | L1-937 |
| added | `tests/test_instruction_metrics.py` | +58 −0 | L1-58 |
| added | `tests/test_instruction_trial.py` | +162 −0 | L1-162 |
| modified | `tests/test_issuer_library_packaging.py` | +92 −94 | L39, L50-55, L59-60, removed after L62, removed after L63, L116, L171, removed after L174, L176-178, L180-183, L186-187, removed after L189, L191-193, L197-198, L200, L203, L209-216, L218-229, L231-248, L294, removed after L297, L302-305, L307, L309-316, L322-334 |
| deleted | `tests/test_library_changes_browser.py` | +0 −371 | — |
| deleted | `tests/test_library_full_assessment_browser.py` | +0 −102 | — |
| modified | `tests/test_library_index.py` | +196 −8 | L10, L12, L23, L25, L28, L421, removed after L423, removed after L425, L442, L452, L461, L471, L475-660 |
| added | `tests/test_library_nonfinite_run_files.py` | +69 −0 | L1-69 |
| deleted | `tests/test_library_page_browser.py` | +0 −2952 | — |
| added | `tests/test_library_publication_round_three.py` | +137 −0 | L1-137 |
| deleted | `tests/test_library_reader_refs.py` | +0 −238 | — |
| added | `tests/test_library_tooling_review.py` | +165 −0 | L1-165 |
| added | `tests/test_library_unreadable_workflow.py` | +64 −0 | L1-64 |
| added | `tests/test_loop_helpers_bad_arguments.py` | +38 −0 | L1-38 |
| added | `tests/test_markdown_delivery_literal.py` | +278 −0 | L1-278 |
| modified | `tests/test_method_scripts.py` | +86 −0 | L452-514, L2309-2331 |
| added | `tests/test_method_scripts_checks.py` | +236 −0 | L1-236 |
| added | `tests/test_method_scripts_completeness_columns.py` | +127 −0 | L1-127 |
| added | `tests/test_method_scripts_cp1c.py` | +1395 −0 | L1-1395 |
| added | `tests/test_method_scripts_cp1d.py` | +595 −0 | L1-595 |
| added | `tests/test_method_scripts_cp2_triggers.py` | +231 −0 | L1-231 |
| added | `tests/test_method_scripts_cp3d.py` | +1299 −0 | L1-1299 |
| added | `tests/test_method_scripts_ev_copy.py` | +446 −0 | L1-446 |
| added | `tests/test_method_scripts_recovery.py` | +958 −0 | L1-958 |
| added | `tests/test_method_scripts_replay.py` | +46 −0 | L1-46 |
| modified | `tests/test_method_scripts_rest.py` | +35 −10 | L73, L76, L155-156, L168-182, L217-222, L224-226, L989-992, L1063-1065 |
| modified | `tests/test_methodology_selection.py` | +5 −1 | L18, L63-66 |
| added | `tests/test_model_handoff_delivery_readers.py` | +137 −0 | L1-137 |
| modified | `tests/test_model_shell_browser.py` | +151 −1 | L17, L29, L31-32, L204-350 |
| added | `tests/test_ocr_benchmark.py` | +1808 −0 | L1-1808 |
| added | `tests/test_office_proxy_origin.py` | +611 −0 | L1-611 |
| added | `tests/test_openchamber_entry.py` | +39 −0 | L1-39 |
| added | `tests/test_owner_display_precision.py` | +243 −0 | L1-243 |
| added | `tests/test_package_react_windows.py` | +281 −0 | L1-281 |
| modified | `tests/test_pathway_tiers.py` | +139 −40 | L1-3, L36-43, L45-46, L48-49, L68, L70-72, L75-79, L88-97, L100-107, L110-124, L164-197, removed after L205, L229-231, L233, L260-265, L294, L309-311, L332-333, L348-350, L365-381, L385, L388-389, L422-425, L447, L449, L469, L471, L473 |
| added | `tests/test_pdf_fast_detect.py` | +409 −0 | L1-409 |
| added | `tests/test_pdf_headers_and_compose.py` | +112 −0 | L1-112 |
| added | `tests/test_pdf_reading_order_fallback.py` | +40 −0 | L1-40 |
| added | `tests/test_pdf_text.py` | +1110 −0 | L1-1110 |
| added | `tests/test_period_order.py` | +201 −0 | L1-201 |
| added | `tests/test_period_reconciliation_pf.py` | +149 −0 | L1-149 |
| modified | `tests/test_portfolio_export.py` | +1148 −0 | L12, L14-15, L20, L23, L26, L30, L1304-2444 |
| added | `tests/test_portfolio_export_review.py` | +448 −0 | L1-448 |
| modified | `tests/test_portfolio_workbook.py` | +35 −0 | L591-625 |
| added | `tests/test_pptx_text.py` | +1362 −0 | L1-1362 |
| added | `tests/test_pricing_bytes_per_token.py` | +21 −0 | L1-21 |
| added | `tests/test_prompts_fence_edges.py` | +142 −0 | L1-142 |
| added | `tests/test_prose_charts_review.py` | +192 −0 | L1-192 |
| modified | `tests/test_prose_checks.py` | +425 −2 | L5, L8-9, L14-15, L19, L399, L401, L404, L445-449, L563-609, L885, L897-902, L1133-1489 |
| added | `tests/test_providers_usage_merge.py` | +58 −0 | L1-58 |
| added | `tests/test_publication_reuse.py` | +298 −0 | L1-298 |
| modified | `tests/test_quality_gate.py` | +353 −8 | L3, L139-143, L146-147, L153-157, L159, L189-201, L212-250, L252-259, L270-548 |
| added | `tests/test_react_admission.py` | +185 −0 | L1-185 |
| added | `tests/test_react_coverage.py` | +831 −0 | L1-831 |
| added | `tests/test_react_frontend.py` | +1545 −0 | L1-1545 |
| added | `tests/test_react_frontend_coverage_unreadable.py` | +28 −0 | L1-28 |
| added | `tests/test_react_frontend_failure_logging.py` | +140 −0 | L1-140 |
| added | `tests/test_react_frontend_run_activity_modules.py` | +46 −0 | L1-46 |
| added | `tests/test_react_frontend_run_metadata_events.py` | +40 −0 | L1-40 |
| added | `tests/test_react_frontend_signal.py` | +1415 −0 | L1-1415 |
| added | `tests/test_react_frontend_sources_logging.py` | +96 −0 | L1-96 |
| added | `tests/test_react_library_cards.py` | +340 −0 | L1-340 |
| added | `tests/test_react_performance.py` | +463 −0 | L1-463 |
| added | `tests/test_react_portfolio.py` | +237 −0 | L1-237 |
| added | `tests/test_react_preview.py` | +299 −0 | L1-299 |
| added | `tests/test_react_publication.py` | +410 −0 | L1-410 |
| added | `tests/test_react_run_activity.py` | +281 −0 | L1-281 |
| added | `tests/test_react_run_reason_sentences.py` | +25 −0 | L1-25 |
| added | `tests/test_react_runtime_identity.py` | +285 −0 | L1-285 |
| added | `tests/test_react_runtime_metadata.py` | +403 −0 | L1-403 |
| added | `tests/test_react_sources.py` | +570 −0 | L1-570 |
| added | `tests/test_recommendation.py` | +2190 −0 | L1-2190 |
| added | `tests/test_recommendation_qualifiers.py` | +138 −0 | L1-138 |
| added | `tests/test_redact_escapes.py` | +50 −0 | L1-50 |
| added | `tests/test_reference_fetch.py` | +816 −0 | L1-816 |
| added | `tests/test_reference_portfolios.py` | +1723 −0 | L1-1723 |
| added | `tests/test_reference_portfolios_reading.py` | +390 −0 | L1-390 |
| added | `tests/test_repo_rules.py` | +350 −0 | L1-350 |
| added | `tests/test_report_passport_kind.py` | +150 −0 | L1-150 |
| added | `tests/test_report_view_effective_pathway.py` | +26 −0 | L1-26 |
| added | `tests/test_report_view_review.py` | +228 −0 | L1-228 |
| added | `tests/test_reporting_currency_proof.py` | +548 −0 | L1-548 |
| added | `tests/test_research_intake_empty_items.py` | +58 −0 | L1-58 |
| added | `tests/test_research_weblookup_review.py` | +416 −0 | L1-416 |
| added | `tests/test_run_expectations_documents.py` | +148 −0 | L1-148 |
| added | `tests/test_run_expectations_words.py` | +175 −0 | L1-175 |
| added | `tests/test_run_fault_resume.py` | +2117 −0 | L1-2117 |
| added | `tests/test_run_start_custom.py` | +463 −0 | L1-463 |
| deleted | `tests/test_run_start_page.py` | +0 −3838 | — |
| modified | `tests/test_run_start_prior.py` | +49 −0 | L143-191 |
| added | `tests/test_run_start_public_desk.py` | +43 −0 | L1-43 |
| added | `tests/test_run_start_public_fetch.py` | +361 −0 | L1-361 |
| added | `tests/test_run_start_public_origins.py` | +196 −0 | L1-196 |
| added | `tests/test_run_start_public_sources.py` | +282 −0 | L1-282 |
| added | `tests/test_run_start_reference_portfolio.py` | +576 −0 | L1-576 |
| modified | `tests/test_run_start_scheduler.py` | +168 −11 | L19, L24, L46, L68, L77, L134-137, L332-335, L338-339, L357-362, L373-394, L424-425, L447-485, removed after L749, L752-753, L757-760, L808-885 |
| modified | `tests/test_run_start_service.py` | +173 −186 | L54, L75-78, L123-125, L127, L147, L177-197, L217, L229, L245, L271, L275-276, L279, L281, L287, L321-325, L327, L331, L333-337, L445-446, L469-470, L472-479, L482-484, L488-491, L493, L496-504, L506, L508, L516-518, L521-522, L531-536, L661-662, L677, L684-690, L769, L771-773, L784-786, L794-796, L823, L825-833, L1014-1015, L1018-1051, L1054-1066 |
| added | `tests/test_run_start_standing_portfolios.py` | +786 −0 | L1-786 |
| modified | `tests/test_run_start_submissions.py` | +842 −34 | removed after L10, L13, L21, removed after L39, L59, L255-273, L345, L347, L349-361, L390, L440, removed after L443, L455, L485-487, L567-581, L1189-1190, L1192-1194, L1197, L1200-1203, L1596-2369 |
| added | `tests/test_run_start_submissions_walk_errors.py` | +76 −0 | L1-76 |
| added | `tests/test_rv_quotes.py` | +50 −0 | L1-50 |
| added | `tests/test_sector_rv_refresh.py` | +1297 −0 | L1-1297 |
| added | `tests/test_signal_ai_adapter.py` | +370 −0 | L1-370 |
| added | `tests/test_signal_ai_call_busy.py` | +245 −0 | L1-245 |
| added | `tests/test_signal_ai_cli.py` | +152 −0 | L1-152 |
| added | `tests/test_signal_ai_digest.py` | +307 −0 | L1-307 |
| added | `tests/test_signal_ai_gate.py` | +316 −0 | L1-316 |
| added | `tests/test_signal_ai_guard.py` | +376 −0 | L1-376 |
| added | `tests/test_signal_ai_homes.py` | +337 −0 | L1-337 |
| added | `tests/test_signal_ai_issues.py` | +177 −0 | L1-177 |
| added | `tests/test_signal_ai_labels.py` | +278 −0 | L1-278 |
| added | `tests/test_signal_ai_ledger.py` | +465 −0 | L1-465 |
| added | `tests/test_signal_ai_limits.py` | +334 −0 | L1-334 |
| added | `tests/test_signal_ai_names.py` | +420 −0 | L1-420 |
| added | `tests/test_signal_ai_pass.py` | +265 −0 | L1-265 |
| added | `tests/test_signal_ai_recover.py` | +178 −0 | L1-178 |
| added | `tests/test_signal_ai_ruling.py` | +268 −0 | L1-268 |
| added | `tests/test_signal_ai_service.py` | +185 −0 | L1-185 |
| added | `tests/test_signal_ai_snapshot.py` | +497 −0 | L1-497 |
| added | `tests/test_signal_ai_tries.py` | +357 −0 | L1-357 |
| added | `tests/test_signal_answer.py` | +243 −0 | L1-243 |
| added | `tests/test_signal_asof.py` | +49 −0 | L1-49 |
| modified | `tests/test_signal_cli.py` | +252 −17 | L11, L68-79, L180-182, L185, removed after L189, L234-468 |
| added | `tests/test_signal_deletes.py` | +176 −0 | L1-176 |
| added | `tests/test_signal_digest.py` | +1131 −0 | L1-1131 |
| added | `tests/test_signal_digest_claim_ownership.py` | +304 −0 | L1-304 |
| added | `tests/test_signal_digest_faults.py` | +195 −0 | L1-195 |
| added | `tests/test_signal_digest_reservation_race.py` | +259 −0 | L1-259 |
| added | `tests/test_signal_digest_snapshot.py` | +371 −0 | L1-371 |
| added | `tests/test_signal_digests_claim_faults.py` | +442 −0 | L1-442 |
| added | `tests/test_signal_digests_group_scope.py` | +89 −0 | L1-89 |
| added | `tests/test_signal_edges.py` | +109 −0 | L1-109 |
| modified | `tests/test_signal_feeds.py` | +86 −0 | L157-242 |
| added | `tests/test_signal_feeds_prolog.py` | +83 −0 | L1-83 |
| modified | `tests/test_signal_feedview.py` | +259 −0 | L1, L198-455 |
| modified | `tests/test_signal_fetch.py` | +115 −5 | removed after L183, L185-186, L405, L407-419, L697-795 |
| added | `tests/test_signal_filings.py` | +467 −0 | L1-467 |
| added | `tests/test_signal_filings_untitled_form.py` | +21 −0 | L1-21 |
| added | `tests/test_signal_formats.py` | +448 −0 | L1-448 |
| added | `tests/test_signal_group_api.py` | +447 −0 | L1-447 |
| added | `tests/test_signal_group_bounds.py` | +1054 −0 | L1-1054 |
| added | `tests/test_signal_group_snapshot.py` | +762 −0 | L1-762 |
| added | `tests/test_signal_groups.py` | +221 −0 | L1-221 |
| modified | `tests/test_signal_identity.py` | +35 −63 | L1, L5, L11-27, L30-40, L43-45, removed after L68, L75, removed after L76, L81, removed after L86 |
| added | `tests/test_signal_import.py` | +152 −0 | L1-152 |
| modified | `tests/test_signal_ingest.py` | +241 −3 | L4-5, L180-402, L404-419 |
| added | `tests/test_signal_issuer_api.py` | +250 −0 | L1-250 |
| added | `tests/test_signal_issuer_cli.py` | +181 −0 | L1-181 |
| added | `tests/test_signal_issuers.py` | +541 −0 | L1-541 |
| added | `tests/test_signal_kinds.py` | +349 −0 | L1-349 |
| added | `tests/test_signal_logos.py` | +600 −0 | L1-600 |
| added | `tests/test_signal_market.py` | +639 −0 | L1-639 |
| added | `tests/test_signal_netguard.py` | +90 −0 | L1-90 |
| added | `tests/test_signal_notif.py` | +62 −0 | L1-62 |
| deleted | `tests/test_signal_page_browser.py` | +0 −794 | — |
| added | `tests/test_signal_properties.py` | +48 −0 | L1-48 |
| added | `tests/test_signal_schedule.py` | +297 −0 | L1-297 |
| modified | `tests/test_signal_service.py` | +164 −240 | L1-2, L4-6, removed after L21, L26-28, L32, removed after L33, L36, removed after L39, L45-46, L52-53, L76-79, L105, L108-117, removed after L118, L121-185, removed after L186, L188-189, L191-192, L194-200, L203, L205-207, L221, removed after L223, L226-232, L246, L328, L338, L342, L348-349, L355-360, L364, L366, L368, L375, L384, L388, removed after L401, L406, L408-410, L415, L423, L431, L435, L438-439, L445, L452-453, L462-465, L468-471, L474, L479-481, L483, L487, L498-499 |
| added | `tests/test_signal_service_logo_error.py` | +42 −0 | L1-42 |
| added | `tests/test_signal_settings.py` | +1028 −0 | L1-1028 |
| added | `tests/test_signal_snapshot.py` | +961 −0 | L1-961 |
| added | `tests/test_signal_source_limits.py` | +314 −0 | L1-314 |
| modified | `tests/test_signal_store.py` | +203 −30 | L6, L11-12, L16, L18, removed after L22, L36-43, L46-51, removed after L96, removed after L105, L127, L133, L135-137, L144, L146-147, L151-155, L158, L262-431 |
| added | `tests/test_signal_thread_flags.py` | +126 −0 | L1-126 |
| added | `tests/test_signal_thread_rank.py` | +103 −0 | L1-103 |
| added | `tests/test_signal_threads.py` | +733 −0 | L1-733 |
| modified | `tests/test_signal_topics.py` | +59 −10 | L9, L11, L15, L17, L20-21, L30, L111-117, L122-126, L154-155, L211-248 |
| added | `tests/test_source_text_extraction.py` | +230 −0 | L1-230 |
| added | `tests/test_sparse_model_inputs.py` | +241 −0 | L1-241 |
| added | `tests/test_start_forecast_pathways.py` | +67 −0 | L1-67 |
| added | `tests/test_statement_extract_labels.py` | +177 −0 | L1-177 |
| added | `tests/test_statement_history_undated.py` | +151 −0 | L1-151 |
| added | `tests/test_statement_lines.py` | +45 −0 | L1-45 |
| added | `tests/test_stress_test.py` | +207 −0 | L1-207 |
| added | `tests/test_transport_connect_not_sent.py` | +93 −0 | L1-93 |
| modified | `tests/test_update_library.py` | +457 −13 | L3, L7-8, L14-22, removed after L24, L26, L74, removed after L84, L139-143, L176-187, L196, L206-225, L233, removed after L317, L320, L571-576, L584-666, L964-1277 |
| modified | `tests/test_web_lookup_tools.py` | +40 −19 | L96, L218-232, L1173, L1175-1180, L1194-1210 |
| modified | `tests/test_web_search_scope.py` | +10 −0 | L193-202 |
| modified | `tests/test_weblookup.py` | +190 −3 | L9, L11, L16, L662, L983-984, L1002-1009, L1017-1161, L1299-1329 |
| modified | `tests/test_work_pc_delta.py` | +189 −0 | L366-554 |

### tools

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tools/cp1_check_proof.py` | +50 −27 | removed after L19, L24-26, L45-60, L62-91, L102 |
| added | `tools/dev_claude_activity.py` | +167 −0 | L1-167 |
| added | `tools/dev_dashboard.py` | +509 −0 | L1-509 |
| added | `tools/dev_dashboard/dashboard.css` | +92 −0 | L1-92 |
| added | `tools/dev_dashboard/dashboard.js` | +55 −0 | L1-55 |
| added | `tools/dev_dispatch.py` | +807 −0 | L1-807 |
| added | `tools/dev_ledger.py` | +982 −0 | L1-982 |
| added | `tools/dev_meter.py` | +428 −0 | L1-428 |
| added | `tools/dev_meter_gateway.py` | +458 −0 | L1-458 |
| added | `tools/dev_observe.py` | +1087 −0 | L1-1087 |
| added | `tools/dev_route.py` | +776 −0 | L1-776 |
| added | `tools/gitleaks_pr_history.sh` | +18 −0 | L1-18 |
| added | `tools/gitleaks_tracked.sh` | +57 −0 | L1-57 |
| added | `tools/instruction_metrics.py` | +126 −0 | L1-126 |
| added | `tools/instruction_trial.py` | +459 −0 | L1-459 |
| added | `tools/ocr_benchmark.py` | +1160 −0 | L1-1160 |
| added | `tools/ocr_benchmark_compare.py` | +1067 −0 | L1-1067 |
| added | `tools/ocr_benchmark_converters.py` | +892 −0 | L1-892 |
| added | `tools/openchamber_entry.py` | +59 −0 | L1-59 |
| added | `tools/package_react_windows.py` | +215 −0 | L1-215 |
| modified | `tools/quality_gate.py` | +203 −43 | L37, L68-75, L88-97, L107-123, L131-133, L138-169, L174-180, L198-199, L201-206, L237-241, L244, L247-256, L302-304, L311-318, L321-333, L341-343, L345, L376-377, L381-386, L388-392, L395, L399-417, L420-427, L432-434, L440, L501-512, L515-519, removed after L520, L522-528, L532-535 |
| added | `tools/stress_test.py` | +1761 −0 | L1-1761 |
| modified | `tools/synthetic_portfolio_exports.py` | +16 −0 | L428-443 |
| added | `tools/synthetic_reference_portfolios.py` | +343 −0 | L1-343 |
| added | `tools/teams_brand_images.mjs` | +218 −0 | L1-218 |
| added | `tools/teams_brand_images.test.mjs` | +30 −0 | L1-30 |
| modified | `tools/work_pc_delta.py` | +117 −16 | L35, L58-59, L269-284, L330-342, L347, removed after L349, L368-440, L448-452, L455-456, L560-563 |

### trial

| Status | File | +/- | Where |
|---|---|---|---|
| added | `trial/arms/C/CP-3.md` | +527 −0 | L1-527 |
| added | `trial/arms/C/CP-4.md` | +789 −0 | L1-789 |
| added | `trial/arms/C/CP-5.md` | +599 −0 | L1-599 |
| added | `trial/arms/C/CP-6.md` | +715 −0 | L1-715 |
| added | `trial/reading/CP-3.evidence.json` | +308 −0 | L1-308 |
| added | `trial/reading/CP-3.md` | +33 −0 | L1-33 |
| added | `trial/reading/CP-4.evidence.json` | +374 −0 | L1-374 |
| added | `trial/reading/CP-4.md` | +35 −0 | L1-35 |
| added | `trial/reading/CP-5.evidence.json` | +386 −0 | L1-386 |
| added | `trial/reading/CP-5.md` | +35 −0 | L1-35 |
| added | `trial/reading/CP-6.evidence.json` | +374 −0 | L1-374 |
| added | `trial/reading/CP-6.md` | +33 −0 | L1-33 |
| added | `trial/reading/README.md` | +81 −0 | L1-81 |
| added | `trial/reading/v2/CP-3.evidence.json` | +416 −0 | L1-416 |
| added | `trial/reading/v2/CP-3.md` | +74 −0 | L1-74 |
| added | `trial/reading/v2/CP-4.evidence.json` | +488 −0 | L1-488 |
| added | `trial/reading/v2/CP-4.md` | +92 −0 | L1-92 |
| added | `trial/reading/v2/CP-5.evidence.json` | +602 −0 | L1-602 |
| added | `trial/reading/v2/CP-5.md` | +59 −0 | L1-59 |
| added | `trial/reading/v2/CP-6.evidence.json` | +494 −0 | L1-494 |
| added | `trial/reading/v2/CP-6.md` | +73 −0 | L1-73 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| added | `web/.fallowrc.json` | +15 −0 | L1-15 |
| added | `web/.gitattributes` | +3 −0 | L1-3 |
| added | `web/.prettierignore` | +5 −0 | L1-5 |
| added | `web/.prettierrc.json` | +4 −0 | L1-4 |
| added | `web/connected.html` | +17 −0 | L1-17 |
| added | `web/eslint.config.mjs` | +29 −0 | L1-29 |
| added | `web/fixtures/library.json` | +12752 −0 | L1-12752 |
| added | `web/fixtures/model.json` | +2234 −0 | L1-2234 |
| added | `web/fixtures/run.json` | +1281 −0 | L1-1281 |
| added | `web/fixtures/signal-live.json` | +564 −0 | L1-564 |
| added | `web/index.html` | +20 −0 | L1-20 |
| added | `web/knip.json` | +12 −0 | L1-12 |
| added | `web/package-lock.json` | +8974 −0 | L1-8974 |
| added | `web/package.json` | +61 −0 | L1-61 |
| added | `web/public/THIRD-PARTY-NOTICES.md` | +110 −0 | L1-110 |
| added | `web/public/data.js` | +1 −0 | L1 |
| added | `web/public/fonts/Geist-Medium.woff2` | binary | — |
| added | `web/public/fonts/Geist-Regular.woff2` | binary | — |
| added | `web/public/fonts/Geist-SemiBold.woff2` | binary | — |
| added | `web/public/fonts/GeistMono-Medium.woff2` | binary | — |
| added | `web/public/fonts/GeistMono-Regular.woff2` | binary | — |
| added | `web/public/fonts/OFL-Geist.txt` | +93 −0 | L1-93 |
| added | `web/public/fonts/OFL-GeistMono.txt` | +93 −0 | L1-93 |
| renamed | `apps/issuer-library/credit_os/web/fonts/OFL.txt` → `web/public/fonts/OFL-SchibstedGrotesk.txt` | +1 −1 | L1 |
| added | `web/public/fonts/SchibstedGrotesk-Bold.woff2` | binary | — |
| added | `web/public/fonts/SchibstedGrotesk-SemiBold.woff2` | binary | — |
| added | `web/public/sign-in.html` | +269 −0 | L1-269 |
| added | `web/public/symbol.svg` | +3 −0 | L1-3 |
| added | `web/scripts/assets.mjs` | +65 −0 | L1-65 |
| added | `web/scripts/assets.test.mjs` | +95 −0 | L1-95 |
| added | `web/scripts/build.mjs` | +32 −0 | L1-32 |
| added | `web/scripts/classes.mjs` | +194 −0 | L1-194 |
| added | `web/scripts/classes.test.mjs` | +156 −0 | L1-156 |
| added | `web/scripts/connected-proof-modules.test.mjs` | +201 −0 | L1-201 |
| added | `web/scripts/connected-proof-network.test.mjs` | +175 −0 | L1-175 |
| added | `web/scripts/connected-proof.mjs` | +2081 −0 | L1-2081 |
| added | `web/scripts/dev-dashboard-proof.mjs` | +230 −0 | L1-230 |
| added | `web/scripts/duplication.mjs` | +22 −0 | L1-22 |
| added | `web/scripts/file-check.mjs` | +27 −0 | L1-27 |
| added | `web/scripts/fixture-data.mjs` | +80 −0 | L1-80 |
| added | `web/scripts/fixture-data.test.mjs` | +123 −0 | L1-123 |
| added | `web/scripts/inline-assets.test.mjs` | +51 −0 | L1-51 |
| added | `web/scripts/kit-chrome.mjs` | +253 −0 | L1-253 |
| added | `web/scripts/kit-chrome.test.mjs` | +129 −0 | L1-129 |
| added | `web/scripts/no-browser.test.mjs` | +109 −0 | L1-109 |
| added | `web/scripts/offline-network.mjs` | +122 −0 | L1-122 |
| added | `web/scripts/open-from-disk.mjs` | +233 −0 | L1-233 |
| added | `web/scripts/policy.test.mjs` | +16 −0 | L1-16 |
| added | `web/scripts/reporting-currency-pages.mjs` | +39 −0 | L1-39 |
| added | `web/scripts/route-paths.d.mts` | +9 −0 | L1-9 |
| added | `web/scripts/route-paths.mjs` | +114 −0 | L1-114 |
| added | `web/scripts/route-visits.mjs` | +127 −0 | L1-127 |
| added | `web/scripts/route-visits.test.mjs` | +204 −0 | L1-204 |
| added | `web/scripts/source-provenance.mjs` | +166 −0 | L1-166 |
| added | `web/scripts/source-provenance.test.mjs` | +129 −0 | L1-129 |
| added | `web/src/App.auditRoutes.test.tsx` | +45 −0 | L1-45 |
| added | `web/src/App.designReference.test.tsx` | +120 −0 | L1-120 |
| added | `web/src/App.reviewTailTitles.test.tsx` | +63 −0 | L1-63 |
| added | `web/src/App.routeChange.test.tsx` | +197 −0 | L1-197 |
| added | `web/src/App.test.tsx` | +277 −0 | L1-277 |
| added | `web/src/App.tsx` | +232 −0 | L1-232 |
| added | `web/src/ConnectedLoadBoundary.test.tsx` | +29 −0 | L1-29 |
| added | `web/src/ConnectedLoadBoundary.tsx` | +37 −0 | L1-37 |
| added | `web/src/clean-sheet/AdminConsole.tsx` | +293 −0 | L1-293 |
| added | `web/src/clean-sheet/CleanShell.test.tsx` | +488 −0 | L1-488 |
| added | `web/src/clean-sheet/CleanShell.tsx` | +255 −0 | L1-255 |
| added | `web/src/clean-sheet/CommandPalette.tsx` | +258 −0 | L1-258 |
| added | `web/src/clean-sheet/LandingPage.tsx` | +206 −0 | L1-206 |
| added | `web/src/clean-sheet/Limitations.test.tsx` | +147 −0 | L1-147 |
| added | `web/src/clean-sheet/Limitations.tsx` | +166 −0 | L1-166 |
| added | `web/src/clean-sheet/NotificationsDrawer.tsx` | +319 −0 | L1-319 |
| added | `web/src/clean-sheet/OpsPages.test.tsx` | +285 −0 | L1-285 |
| added | `web/src/clean-sheet/RecoveryStates.tsx` | +145 −0 | L1-145 |
| added | `web/src/clean-sheet/opsData.ts` | +113 −0 | L1-113 |
| added | `web/src/components/alert/Alert.test.tsx` | +65 −0 | L1-65 |
| added | `web/src/components/alert/Alert.tsx` | +99 −0 | L1-99 |
| added | `web/src/components/application/empty-state/empty-state.test.tsx` | +20 −0 | L1-20 |
| added | `web/src/components/application/empty-state/empty-state.tsx` | +80 −0 | L1-80 |
| added | `web/src/components/application/file-upload/file-upload-base.test.tsx` | +202 −0 | L1-202 |
| added | `web/src/components/application/file-upload/file-upload-base.tsx` | +425 −0 | L1-425 |
| added | `web/src/components/application/loading-indicator/loading-indicator.test.tsx` | +25 −0 | L1-25 |
| added | `web/src/components/application/loading-indicator/loading-indicator.tsx` | +38 −0 | L1-38 |
| added | `web/src/components/application/modals/modal.tsx` | +59 −0 | L1-59 |
| added | `web/src/components/application/slideout-menus/slideout-menu.test.tsx` | +37 −0 | L1-37 |
| added | `web/src/components/application/slideout-menus/slideout-menu.tsx` | +211 −0 | L1-211 |
| added | `web/src/components/application/table/table.missing.test.tsx` | +28 −0 | L1-28 |
| added | `web/src/components/application/table/table.tsx` | +231 −0 | L1-231 |
| added | `web/src/components/application/tabs/tabs.test.tsx` | +51 −0 | L1-51 |
| added | `web/src/components/application/tabs/tabs.tsx` | +180 −0 | L1-180 |
| added | `web/src/components/base/badges/badge-types.ts` | +3 −0 | L1-3 |
| added | `web/src/components/base/badges/badges.tsx` | +85 −0 | L1-85 |
| added | `web/src/components/base/button-group/button-group.tsx` | +122 −0 | L1-122 |
| added | `web/src/components/base/buttons/button-utility.tsx` | +49 −0 | L1-49 |
| added | `web/src/components/base/buttons/button.test.tsx` | +196 −0 | L1-196 |
| added | `web/src/components/base/buttons/button.tsx` | +275 −0 | L1-275 |
| added | `web/src/components/base/buttons/close-button.tsx` | +47 −0 | L1-47 |
| added | `web/src/components/base/input/hint-text.tsx` | +49 −0 | L1-49 |
| added | `web/src/components/base/input/input.tsx` | +109 −0 | L1-109 |
| added | `web/src/components/base/input/label.tsx` | +49 −0 | L1-49 |
| added | `web/src/components/base/progress-indicators/progress-indicators.tsx` | +45 −0 | L1-45 |
| added | `web/src/components/base/select/popover.tsx` | +29 −0 | L1-29 |
| added | `web/src/components/base/select/select-item.tsx` | +100 −0 | L1-100 |
| added | `web/src/components/base/select/select-shared.tsx` | +32 −0 | L1-32 |
| added | `web/src/components/base/select/select.test.tsx` | +34 −0 | L1-34 |
| added | `web/src/components/base/select/select.tsx` | +178 −0 | L1-178 |
| added | `web/src/components/base/tooltip/tooltip.focusScroll.test.tsx` | +70 −0 | L1-70 |
| added | `web/src/components/base/tooltip/tooltip.test.tsx` | +34 −0 | L1-34 |
| added | `web/src/components/base/tooltip/tooltip.tsx` | +153 −0 | L1-153 |
| added | `web/src/components/card/Card.tsx` | +26 −0 | L1-26 |
| added | `web/src/components/card/cards.test.tsx` | +188 −0 | L1-188 |
| added | `web/src/components/chart/BarCanvas.tsx` | +80 −0 | L1-80 |
| added | `web/src/components/chart/BulletChart.test.tsx` | +95 −0 | L1-95 |
| added | `web/src/components/chart/BulletChart.tsx` | +125 −0 | L1-125 |
| added | `web/src/components/chart/ChartFrame.cleanup.test.tsx` | +16 −0 | L1-16 |
| added | `web/src/components/chart/ChartFrame.test.tsx` | +129 −0 | L1-129 |
| added | `web/src/components/chart/ChartFrame.tsx` | +91 −0 | L1-91 |
| added | `web/src/components/chart/ChartPrintContext.ts` | +9 −0 | L1-9 |
| added | `web/src/components/chart/ChartTable.basis.test.tsx` | +67 −0 | L1-67 |
| added | `web/src/components/chart/ChartTable.scrollCue.test.tsx` | +22 −0 | L1-22 |
| added | `web/src/components/chart/ChartTable.test.tsx` | +157 −0 | L1-157 |
| added | `web/src/components/chart/ChartTable.tsx` | +174 −0 | L1-174 |
| added | `web/src/components/chart/ChartWithTable.tsx` | +45 −0 | L1-45 |
| added | `web/src/components/chart/ColumnsChart.check.test.tsx` | +191 −0 | L1-191 |
| added | `web/src/components/chart/ColumnsChart.fixtures.ts` | +98 −0 | L1-98 |
| added | `web/src/components/chart/ColumnsChart.label.test.tsx` | +62 −0 | L1-62 |
| added | `web/src/components/chart/ColumnsChart.test.tsx` | +255 −0 | L1-255 |
| added | `web/src/components/chart/ColumnsChart.tsx` | +340 −0 | L1-340 |
| added | `web/src/components/chart/ComparisonChart.test.tsx` | +278 −0 | L1-278 |
| added | `web/src/components/chart/ComparisonChart.tsx` | +203 −0 | L1-203 |
| added | `web/src/components/chart/DumbbellChart.test.tsx` | +90 −0 | L1-90 |
| added | `web/src/components/chart/DumbbellChart.tsx` | +139 −0 | L1-139 |
| added | `web/src/components/chart/LimitsChart.test.tsx` | +355 −0 | L1-355 |
| added | `web/src/components/chart/LimitsChart.tsx` | +298 −0 | L1-298 |
| added | `web/src/components/chart/PairTile.test.tsx` | +32 −0 | L1-32 |
| added | `web/src/components/chart/PairTile.tsx` | +28 −0 | L1-28 |
| added | `web/src/components/chart/PathChart.frame.test.tsx` | +30 −0 | L1-30 |
| added | `web/src/components/chart/PathChart.test.tsx` | +420 −0 | L1-420 |
| added | `web/src/components/chart/PathChart.tsx` | +470 −0 | L1-470 |
| added | `web/src/components/chart/RangeStripChart.test.tsx` | +320 −0 | L1-320 |
| added | `web/src/components/chart/RangeStripChart.tsx` | +209 −0 | L1-209 |
| added | `web/src/components/chart/RowChart.tsx` | +134 −0 | L1-134 |
| added | `web/src/components/chart/RowCharts.helpers.ts` | +32 −0 | L1-32 |
| added | `web/src/components/chart/ScatterPlot.test.tsx` | +171 −0 | L1-171 |
| added | `web/src/components/chart/ScatterPlot.tsx` | +299 −0 | L1-299 |
| added | `web/src/components/chart/SeriesLine.tsx` | +124 −0 | L1-124 |
| added | `web/src/components/chart/StackChart.test.tsx` | +207 −0 | L1-207 |
| added | `web/src/components/chart/StackChart.tsx` | +243 −0 | L1-243 |
| added | `web/src/components/chart/StackChart.zero.test.tsx` | +125 −0 | L1-125 |
| added | `web/src/components/chart/TrendChart.detail.test.tsx` | +81 −0 | L1-81 |
| added | `web/src/components/chart/TrendChart.test.tsx` | +306 −0 | L1-306 |
| added | `web/src/components/chart/TrendChart.tsx` | +258 −0 | L1-258 |
| added | `web/src/components/chart/WaterfallChart.test.tsx` | +396 −0 | L1-396 |
| added | `web/src/components/chart/WaterfallChart.tsx` | +273 −0 | L1-273 |
| added | `web/src/components/chart/WrappedAxis.test.tsx` | +115 −0 | L1-115 |
| added | `web/src/components/chart/endHeading.test.tsx` | +212 −0 | L1-212 |
| added | `web/src/components/chart/marks.tsx` | +62 −0 | L1-62 |
| added | `web/src/components/chart/periodOrder.charts.test.tsx` | +137 −0 | L1-137 |
| added | `web/src/components/chart/series.test.ts` | +98 −0 | L1-98 |
| added | `web/src/components/chart/series.ts` | +59 −0 | L1-59 |
| added | `web/src/components/chart/seriesData.test.ts` | +39 −0 | L1-39 |
| added | `web/src/components/chart/seriesData.ts` | +69 −0 | L1-69 |
| added | `web/src/components/foundations/dot-icon.tsx` | +9 −0 | L1-9 |
| added | `web/src/components/foundations/featured-icon/featured-icon.tsx` | +70 −0 | L1-70 |
| added | `web/src/components/gap/Blocked.tsx` | +10 −0 | L1-10 |
| added | `web/src/components/gap/GapPanel.tsx` | +17 −0 | L1-17 |
| added | `web/src/components/gap/Missing.tsx` | +8 −0 | L1-8 |
| added | `web/src/components/gap/Skeleton.tsx` | +16 −0 | L1-16 |
| added | `web/src/components/gap/Withheld.tsx` | +16 −0 | L1-16 |
| added | `web/src/components/gap/gap.test.tsx` | +130 −0 | L1-130 |
| added | `web/src/components/kit/BarCell.test.tsx` | +52 −0 | L1-52 |
| added | `web/src/components/kit/BarCell.tsx` | +80 −0 | L1-80 |
| added | `web/src/components/kit/Chip.test.tsx` | +57 −0 | L1-57 |
| added | `web/src/components/kit/Chip.tsx` | +106 −0 | L1-106 |
| added | `web/src/components/kit/Segmented.tsx` | +83 −0 | L1-83 |
| added | `web/src/components/kit/StatsStrip.tsx` | +70 −0 | L1-70 |
| added | `web/src/components/kit/kit.test.tsx` | +132 −0 | L1-132 |
| added | `web/src/components/metric/MetricCard.tsx` | +111 −0 | L1-111 |
| added | `web/src/components/metric/finalAudit.test.tsx` | +88 −0 | L1-88 |
| added | `web/src/components/path/plain.test.ts` | +34 −0 | L1-34 |
| added | `web/src/components/path/plain.ts` | +17 −0 | L1-17 |
| added | `web/src/components/pipeline/Pipeline.test.tsx` | +410 −0 | L1-410 |
| added | `web/src/components/pipeline/Pipeline.tsx` | +500 −0 | L1-500 |
| added | `web/src/components/pipeline/index.ts` | +2 −0 | L1-2 |
| added | `web/src/components/pipeline/pipeline.css` | +39 −0 | L1-39 |
| added | `web/src/components/status/StatusBadge.test.tsx` | +112 −0 | L1-112 |
| added | `web/src/components/status/StatusBadge.tsx` | +88 −0 | L1-88 |
| added | `web/src/components/status/sets.test.ts` | +123 −0 | L1-123 |
| added | `web/src/components/status/sets.ts` | +111 −0 | L1-111 |
| added | `web/src/components/status/shapes.test.tsx` | +21 −0 | L1-21 |
| added | `web/src/components/status/shapes.tsx` | +84 −0 | L1-84 |
| added | `web/src/components/steps/ProgressSteps.tsx` | +64 −0 | L1-64 |
| added | `web/src/components/timeline/Timeline.action.test.tsx` | +55 −0 | L1-55 |
| added | `web/src/components/timeline/Timeline.tsx` | +72 −0 | L1-72 |
| added | `web/src/connected-main.test.tsx` | +100 −0 | L1-100 |
| added | `web/src/connected-main.tsx` | +63 −0 | L1-63 |
| added | `web/src/data.test.ts` | +55 −0 | L1-55 |
| added | `web/src/data.ts` | +48 −0 | L1-48 |
| added | `web/src/index.css` | +27 −0 | L1-27 |
| added | `web/src/main.tsx` | +14 −0 | L1-14 |
| added | `web/src/motion.test.ts` | +17 −0 | L1-17 |
| added | `web/src/pages/Kit.test.tsx` | +202 −0 | L1-202 |
| added | `web/src/pages/Kit.tsx` | +458 −0 | L1-458 |
| added | `web/src/pages/Kit7b.test.tsx` | +166 −0 | L1-166 |
| added | `web/src/pages/Kit7c.test.tsx` | +155 −0 | L1-155 |
| added | `web/src/pages/Kit7c.tsx` | +55 −0 | L1-55 |
| added | `web/src/pages/Kit7d.test.tsx` | +177 −0 | L1-177 |
| added | `web/src/pages/Kit7d.tsx` | +109 −0 | L1-109 |
| added | `web/src/pages/Kit7e.test.tsx` | +204 −0 | L1-204 |
| added | `web/src/pages/Kit7e.tsx` | +140 −0 | L1-140 |
| added | `web/src/pages/Kit7f.test.tsx` | +224 −0 | L1-224 |
| added | `web/src/pages/Kit7f.tsx` | +66 −0 | L1-66 |
| added | `web/src/pages/Kit7g.test.tsx` | +23 −0 | L1-23 |
| added | `web/src/pages/Kit7g.tsx` | +22 −0 | L1-22 |
| added | `web/src/pages/connected/AccountControl.test.tsx` | +194 −0 | L1-194 |
| added | `web/src/pages/connected/AccountControl.tsx` | +229 −0 | L1-229 |
| added | `web/src/pages/connected/AccountSettings.test.tsx` | +146 −0 | L1-146 |
| added | `web/src/pages/connected/AccountSettings.tsx` | +189 −0 | L1-189 |
| added | `web/src/pages/connected/ConnectedApp.auth.test.tsx` | +77 −0 | L1-77 |
| added | `web/src/pages/connected/ConnectedApp.loading.test.tsx` | +24 −0 | L1-24 |
| added | `web/src/pages/connected/ConnectedApp.preload.test.tsx` | +105 −0 | L1-105 |
| added | `web/src/pages/connected/ConnectedApp.signal.test.tsx` | +118 −0 | L1-118 |
| added | `web/src/pages/connected/ConnectedApp.test.tsx` | +5045 −0 | L1-5045 |
| added | `web/src/pages/connected/ConnectedApp.tsx` | +380 −0 | L1-380 |
| added | `web/src/pages/connected/Coverage.detail.test.tsx` | +99 −0 | L1-99 |
| added | `web/src/pages/connected/Coverage.s21-1-4.test.tsx` | +55 −0 | L1-55 |
| added | `web/src/pages/connected/Coverage.test.tsx` | +849 −0 | L1-849 |
| added | `web/src/pages/connected/Coverage.tsx` | +1016 −0 | L1-1016 |
| added | `web/src/pages/connected/HeadlineFigures.signal.test.tsx` | +200 −0 | L1-200 |
| added | `web/src/pages/connected/HeadlineFigures.trace.test.tsx` | +424 −0 | L1-424 |
| added | `web/src/pages/connected/HeadlineFigures.tsx` | +249 −0 | L1-249 |
| added | `web/src/pages/connected/HelpPage.test.tsx` | +42 −0 | L1-42 |
| added | `web/src/pages/connected/HelpPage.tsx` | +105 −0 | L1-105 |
| added | `web/src/pages/connected/LibraryIndex.colour.test.tsx` | +195 −0 | L1-195 |
| added | `web/src/pages/connected/LibraryIndex.metricTrace.test.tsx` | +250 −0 | L1-250 |
| added | `web/src/pages/connected/LibraryIndex.specialistCache.test.tsx` | +144 −0 | L1-144 |
| added | `web/src/pages/connected/LibraryIndex.specialistFailure.test.tsx` | +114 −0 | L1-114 |
| added | `web/src/pages/connected/LibraryIndex.tsx` | +555 −0 | L1-555 |
| added | `web/src/pages/connected/PublishedTable.limitation.test.tsx` | +43 −0 | L1-43 |
| added | `web/src/pages/connected/PublishedTable.recordEmpty.test.tsx` | +19 −0 | L1-19 |
| added | `web/src/pages/connected/ReportContent.codedHeadings.test.ts` | +55 −0 | L1-55 |
| added | `web/src/pages/connected/ReportContent.codes.test.tsx` | +41 −0 | L1-41 |
| added | `web/src/pages/connected/ReportContent.drawingTitle.test.ts` | +21 −0 | L1-21 |
| added | `web/src/pages/connected/ReportContent.drawings.test.tsx` | +156 −0 | L1-156 |
| added | `web/src/pages/connected/ReportContent.findings.test.tsx` | +136 −0 | L1-136 |
| added | `web/src/pages/connected/ReportContent.listBasis.test.ts` | +65 −0 | L1-65 |
| added | `web/src/pages/connected/ReportContent.pathwayNames.test.tsx` | +42 −0 | L1-42 |
| added | `web/src/pages/connected/ReportContent.records.test.tsx` | +517 −0 | L1-517 |
| added | `web/src/pages/connected/ReportContent.subtitle.test.ts` | +27 −0 | L1-27 |
| added | `web/src/pages/connected/ReportContent.tsx` | +1471 −0 | L1-1471 |
| added | `web/src/pages/connected/ReportLibrary.custom.test.tsx` | +219 −0 | L1-219 |
| added | `web/src/pages/connected/ReportLibrary.decisions.test.tsx` | +318 −0 | L1-318 |
| added | `web/src/pages/connected/ReportLibrary.design.test.tsx` | +685 −0 | L1-685 |
| added | `web/src/pages/connected/ReportLibrary.frame.test.tsx` | +360 −0 | L1-360 |
| added | `web/src/pages/connected/ReportLibrary.identity.test.tsx` | +619 −0 | L1-619 |
| added | `web/src/pages/connected/ReportLibrary.overview.test.tsx` | +322 −0 | L1-322 |
| added | `web/src/pages/connected/ReportLibrary.place.test.tsx` | +305 −0 | L1-305 |
| added | `web/src/pages/connected/ReportLibrary.tsx` | +1104 −0 | L1-1104 |
| added | `web/src/pages/connected/ReportLibrary.wayfinding.test.tsx` | +326 −0 | L1-326 |
| added | `web/src/pages/connected/RunActivity.tsx` | +331 −0 | L1-331 |
| added | `web/src/pages/connected/RunProgress.tsx` | +610 −0 | L1-610 |
| added | `web/src/pages/connected/RunReadOnly.tsx` | +28 −0 | L1-28 |
| added | `web/src/pages/connected/RuntimeMetadata.test.tsx` | +181 −0 | L1-181 |
| added | `web/src/pages/connected/StartRun.history.test.tsx` | +129 −0 | L1-129 |
| added | `web/src/pages/connected/StartRun.tsx` | +1687 −0 | L1-1687 |
| added | `web/src/pages/connected/Workspace.tsx` | +146 −0 | L1-146 |
| added | `web/src/pages/connected/account.ts` | +46 −0 | L1-46 |
| added | `web/src/pages/connected/ahead.ts` | +22 −0 | L1-22 |
| added | `web/src/pages/connected/api.finalAudit.test.ts` | +55 −0 | L1-55 |
| added | `web/src/pages/connected/api.test.ts` | +173 −0 | L1-173 |
| added | `web/src/pages/connected/api.ts` | +827 −0 | L1-827 |
| added | `web/src/pages/connected/coverage/Controls.tsx` | +54 −0 | L1-54 |
| added | `web/src/pages/connected/coverage/Find.s21-2-3.test.tsx` | +42 −0 | L1-42 |
| added | `web/src/pages/connected/coverage/Find.tsx` | +174 −0 | L1-174 |
| added | `web/src/pages/connected/coverage/Headroom.test.tsx` | +285 −0 | L1-285 |
| added | `web/src/pages/connected/coverage/Headroom.tsx` | +398 −0 | L1-398 |
| added | `web/src/pages/connected/coverage/IssuerDetail.tsx` | +104 −0 | L1-104 |
| added | `web/src/pages/connected/coverage/LeftOut.test.tsx` | +44 −0 | L1-44 |
| added | `web/src/pages/connected/coverage/LeftOut.tsx` | +29 −0 | L1-29 |
| added | `web/src/pages/connected/coverage/Market.test.tsx` | +171 −0 | L1-171 |
| added | `web/src/pages/connected/coverage/Market.tsx` | +130 −0 | L1-130 |
| added | `web/src/pages/connected/coverage/Matrix.tsx` | +292 −0 | L1-292 |
| added | `web/src/pages/connected/coverage/Monitor.test.tsx` | +566 −0 | L1-566 |
| added | `web/src/pages/connected/coverage/Monitor.tsx` | +601 −0 | L1-601 |
| added | `web/src/pages/connected/coverage/MonitorDetails.tsx` | +178 −0 | L1-178 |
| added | `web/src/pages/connected/coverage/PatternHistory.tsx` | +604 −0 | L1-604 |
| added | `web/src/pages/connected/coverage/Patterns.test.tsx` | +490 −0 | L1-490 |
| added | `web/src/pages/connected/coverage/Patterns.tsx` | +680 −0 | L1-680 |
| added | `web/src/pages/connected/coverage/PortfolioCommandCenter.tsx` | +862 −0 | L1-862 |
| added | `web/src/pages/connected/coverage/Rank.tsx` | +166 −0 | L1-166 |
| added | `web/src/pages/connected/coverage/Refinancing.test.tsx` | +354 −0 | L1-354 |
| added | `web/src/pages/connected/coverage/Refinancing.tsx` | +536 −0 | L1-536 |
| added | `web/src/pages/connected/coverage/RunStates.tsx` | +58 −0 | L1-58 |
| added | `web/src/pages/connected/coverage/RvBookAndPortfolio.test.tsx` | +631 −0 | L1-631 |
| added | `web/src/pages/connected/coverage/RvBookHub.tsx` | +593 −0 | L1-593 |
| added | `web/src/pages/connected/coverage/StateMark.tsx` | +95 −0 | L1-95 |
| added | `web/src/pages/connected/coverage/Trend.heading.test.tsx` | +51 −0 | L1-51 |
| added | `web/src/pages/connected/coverage/Trend.s21-2-1.test.tsx` | +54 −0 | L1-54 |
| added | `web/src/pages/connected/coverage/Trend.test.tsx` | +718 −0 | L1-718 |
| added | `web/src/pages/connected/coverage/Trend.tsx` | +681 −0 | L1-681 |
| added | `web/src/pages/connected/coverage/ZeroAxisBar.tsx` | +67 −0 | L1-67 |
| added | `web/src/pages/connected/coverage/boundUnit.test.ts` | +88 −0 | L1-88 |
| added | `web/src/pages/connected/coverage/boundUnit.ts` | +54 −0 | L1-54 |
| added | `web/src/pages/connected/coverage/cleanSheetParts.tsx` | +85 −0 | L1-85 |
| added | `web/src/pages/connected/coverage/cohort.test.ts` | +250 −0 | L1-250 |
| added | `web/src/pages/connected/coverage/cohort.ts` | +153 −0 | L1-153 |
| added | `web/src/pages/connected/coverage/coverageMath.cases.json` | +254 −0 | L1-254 |
| added | `web/src/pages/connected/coverage/coverageMath.test.ts` | +100 −0 | L1-100 |
| added | `web/src/pages/connected/coverage/coverageMath.ts` | +126 −0 | L1-126 |
| added | `web/src/pages/connected/coverage/creditScreening.names.test.tsx` | +135 −0 | L1-135 |
| added | `web/src/pages/connected/coverage/decisionModules.test.tsx` | +148 −0 | L1-148 |
| added | `web/src/pages/connected/coverage/direction.test.ts` | +62 −0 | L1-62 |
| added | `web/src/pages/connected/coverage/direction.ts` | +47 −0 | L1-47 |
| added | `web/src/pages/connected/coverage/monitorMath.ts` | +72 −0 | L1-72 |
| added | `web/src/pages/connected/coverage/portfolioCsv.ts` | +399 −0 | L1-399 |
| added | `web/src/pages/connected/coverage/portfolioMath.test.ts` | +547 −0 | L1-547 |
| added | `web/src/pages/connected/coverage/portfolioMath.ts` | +505 −0 | L1-505 |
| added | `web/src/pages/connected/coverage/review.test.tsx` | +46 −0 | L1-46 |
| added | `web/src/pages/connected/coverage/sameLabelUnits.test.tsx` | +56 −0 | L1-56 |
| added | `web/src/pages/connected/coverage/shared.tsx` | +72 −0 | L1-72 |
| added | `web/src/pages/connected/coverage/trendLayout.test.ts` | +294 −0 | L1-294 |
| added | `web/src/pages/connected/coverage/trendLayout.ts` | +244 −0 | L1-244 |
| added | `web/src/pages/connected/coverage/useNarrow.ts` | +21 −0 | L1-21 |
| added | `web/src/pages/connected/coverage/views.test.tsx` | +548 −0 | L1-548 |
| added | `web/src/pages/connected/coverageData.s21-1-3.test.ts` | +57 −0 | L1-57 |
| added | `web/src/pages/connected/coverageData.search.test.ts` | +78 −0 | L1-78 |
| added | `web/src/pages/connected/coverageData.test.ts` | +511 −0 | L1-511 |
| added | `web/src/pages/connected/coverageData.ts` | +443 −0 | L1-443 |
| added | `web/src/pages/connected/creditScreening.pathway.test.ts` | +32 −0 | L1-32 |
| added | `web/src/pages/connected/export/ReportExportPreview.test.tsx` | +509 −0 | L1-509 |
| added | `web/src/pages/connected/export/ReportExportPreview.tsx` | +283 −0 | L1-283 |
| added | `web/src/pages/connected/export/printTable.test.ts` | +267 −0 | L1-267 |
| added | `web/src/pages/connected/export/printTable.ts` | +80 −0 | L1-80 |
| added | `web/src/pages/connected/export/purposeReport.basisFailed.test.tsx` | +163 −0 | L1-163 |
| added | `web/src/pages/connected/export/purposeReport.test.tsx` | +1955 −0 | L1-1955 |
| added | `web/src/pages/connected/export/purposeReport.tsx` | +1459 −0 | L1-1459 |
| added | `web/src/pages/connected/export/purposeReport.withheld.test.tsx` | +288 −0 | L1-288 |
| added | `web/src/pages/connected/export/reportExport.css` | +413 −0 | L1-413 |
| added | `web/src/pages/connected/export/reportExport.tsx` | +201 −0 | L1-201 |
| added | `web/src/pages/connected/issuerEntry.test.ts` | +240 −0 | L1-240 |
| added | `web/src/pages/connected/issuerEntry.ts` | +171 −0 | L1-171 |
| added | `web/src/pages/connected/layout.test.ts` | +11 −0 | L1-11 |
| added | `web/src/pages/connected/layout.tsx` | +40 −0 | L1-40 |
| added | `web/src/pages/connected/libraryRows/CreditView.tsx` | +337 −0 | L1-337 |
| added | `web/src/pages/connected/libraryRows/FigureMark.test.tsx` | +300 −0 | L1-300 |
| added | `web/src/pages/connected/libraryRows/FigureMark.tsx` | +162 −0 | L1-162 |
| added | `web/src/pages/connected/libraryRows/IssuerRow.nextEventQualifier.test.tsx` | +136 −0 | L1-136 |
| added | `web/src/pages/connected/libraryRows/IssuerRow.s21-2-2.test.tsx` | +59 −0 | L1-59 |
| added | `web/src/pages/connected/libraryRows/IssuerRow.test.tsx` | +845 −0 | L1-845 |
| added | `web/src/pages/connected/libraryRows/IssuerRow.tsx` | +630 −0 | L1-630 |
| added | `web/src/pages/connected/libraryRows/figureTrace.tsx` | +158 −0 | L1-158 |
| added | `web/src/pages/connected/libraryRows/group.test.ts` | +241 −0 | L1-241 |
| added | `web/src/pages/connected/libraryRows/group.ts` | +196 −0 | L1-196 |
| added | `web/src/pages/connected/libraryRows/nextEvent.test.ts` | +138 −0 | L1-138 |
| added | `web/src/pages/connected/libraryRows/nextEvent.ts` | +101 −0 | L1-101 |
| added | `web/src/pages/connected/libraryRows/rowSnapshot.ts` | +44 −0 | L1-44 |
| added | `web/src/pages/connected/libraryStates.test.tsx` | +251 −0 | L1-251 |
| added | `web/src/pages/connected/linkStyle.test.ts` | +45 −0 | L1-45 |
| added | `web/src/pages/connected/moduleCodes.cases.json` | +91 −0 | L1-91 |
| added | `web/src/pages/connected/moduleCodes.test.ts` | +14 −0 | L1-14 |
| added | `web/src/pages/connected/moneyUnits.cases.json` | +77 −0 | L1-77 |
| added | `web/src/pages/connected/moneyUnits.test.ts` | +18 −0 | L1-18 |
| added | `web/src/pages/connected/moneyUnits.ts` | +75 −0 | L1-75 |
| added | `web/src/pages/connected/profile-refresh.test.tsx` | +93 −0 | L1-93 |
| added | `web/src/pages/connected/publishedReport.periodTokens.test.ts` | +123 −0 | L1-123 |
| added | `web/src/pages/connected/publishedReport.reference-last.test.tsx` | +124 −0 | L1-124 |
| added | `web/src/pages/connected/publishedReport.reference-regression.test.ts` | +186 −0 | L1-186 |
| added | `web/src/pages/connected/publishedReport.reference-round2.test.tsx` | +134 −0 | L1-134 |
| added | `web/src/pages/connected/publishedReport.reference.test.tsx` | +111 −0 | L1-111 |
| added | `web/src/pages/connected/publishedReport.test.ts` | +620 −0 | L1-620 |
| added | `web/src/pages/connected/publishedReport.ts` | +927 −0 | L1-927 |
| added | `web/src/pages/connected/readerText.creditScreening.test.ts` | +15 −0 | L1-15 |
| added | `web/src/pages/connected/readerText.lowercase.test.ts` | +57 −0 | L1-57 |
| added | `web/src/pages/connected/report.auditFollowups.test.tsx` | +427 −0 | L1-427 |
| added | `web/src/pages/connected/report/ArtifactDownloads.states.test.tsx` | +70 −0 | L1-70 |
| added | `web/src/pages/connected/report/ArtifactDownloads.tsx` | +75 −0 | L1-75 |
| added | `web/src/pages/connected/report/BreakPoints.test.tsx` | +391 −0 | L1-391 |
| added | `web/src/pages/connected/report/BreakPoints.tsx` | +400 −0 | L1-400 |
| added | `web/src/pages/connected/report/Calendar.auditFollowups.test.tsx` | +113 −0 | L1-113 |
| added | `web/src/pages/connected/report/Calendar.axis.test.tsx` | +323 −0 | L1-323 |
| added | `web/src/pages/connected/report/Calendar.bad-date.test.tsx` | +99 −0 | L1-99 |
| added | `web/src/pages/connected/report/Calendar.content.test.tsx` | +194 −0 | L1-194 |
| added | `web/src/pages/connected/report/Calendar.dense.test.tsx` | +210 −0 | L1-210 |
| added | `web/src/pages/connected/report/Calendar.layout.test.tsx` | +350 −0 | L1-350 |
| added | `web/src/pages/connected/report/Calendar.phone.test.tsx` | +192 −0 | L1-192 |
| added | `web/src/pages/connected/report/Calendar.reader-text.test.tsx` | +24 −0 | L1-24 |
| added | `web/src/pages/connected/report/Calendar.round1.test.tsx` | +53 −0 | L1-53 |
| added | `web/src/pages/connected/report/Calendar.test.tsx` | +272 −0 | L1-272 |
| added | `web/src/pages/connected/report/Calendar.tsx` | +607 −0 | L1-607 |
| added | `web/src/pages/connected/report/Calendar.unplaced-rows.test.tsx` | +183 −0 | L1-183 |
| added | `web/src/pages/connected/report/Changes.colour.test.tsx` | +168 −0 | L1-168 |
| added | `web/src/pages/connected/report/Changes.lead.test.tsx` | +69 −0 | L1-69 |
| added | `web/src/pages/connected/report/Changes.round1.test.tsx` | +47 −0 | L1-47 |
| added | `web/src/pages/connected/report/Changes.round2.test.tsx` | +93 −0 | L1-93 |
| added | `web/src/pages/connected/report/Changes.round3.test.tsx` | +168 −0 | L1-168 |
| added | `web/src/pages/connected/report/Changes.test.tsx` | +1415 −0 | L1-1415 |
| added | `web/src/pages/connected/report/Changes.tsx` | +661 −0 | L1-661 |
| added | `web/src/pages/connected/report/CheckingRecord.tsx` | +80 −0 | L1-80 |
| added | `web/src/pages/connected/report/CompanyProfile.test.tsx` | +178 −0 | L1-178 |
| added | `web/src/pages/connected/report/CompanyProfile.tsx` | +77 −0 | L1-77 |
| added | `web/src/pages/connected/report/Confidence.recovery.test.tsx` | +278 −0 | L1-278 |
| added | `web/src/pages/connected/report/Confidence.tsx` | +59 −0 | L1-59 |
| added | `web/src/pages/connected/report/CreditScreening.pages.test.tsx` | +300 −0 | L1-300 |
| added | `web/src/pages/connected/report/CreditScreening.trace.test.tsx` | +32 −0 | L1-32 |
| added | `web/src/pages/connected/report/Downside.test.tsx` | +584 −0 | L1-584 |
| added | `web/src/pages/connected/report/Downside.tsx` | +644 −0 | L1-644 |
| added | `web/src/pages/connected/report/Evidence.contracts.test.tsx` | +169 −0 | L1-169 |
| added | `web/src/pages/connected/report/Evidence.finalAudit.test.tsx` | +385 −0 | L1-385 |
| added | `web/src/pages/connected/report/Evidence.handoff-title.test.tsx` | +122 −0 | L1-122 |
| added | `web/src/pages/connected/report/Evidence.redesign.test.tsx` | +198 −0 | L1-198 |
| added | `web/src/pages/connected/report/Evidence.revert.test.tsx` | +59 −0 | L1-59 |
| added | `web/src/pages/connected/report/Evidence.round1.test.tsx` | +61 −0 | L1-61 |
| added | `web/src/pages/connected/report/Evidence.round2.test.tsx` | +120 −0 | L1-120 |
| added | `web/src/pages/connected/report/Evidence.t21-fix1.test.tsx` | +121 −0 | L1-121 |
| added | `web/src/pages/connected/report/Evidence.t21.test.tsx` | +245 −0 | L1-245 |
| added | `web/src/pages/connected/report/Evidence.test.tsx` | +511 −0 | L1-511 |
| added | `web/src/pages/connected/report/Evidence.tsx` | +933 −0 | L1-933 |
| added | `web/src/pages/connected/report/EvidenceGaps.severity.test.tsx` | +135 −0 | L1-135 |
| added | `web/src/pages/connected/report/EvidenceGaps.test.tsx` | +269 −0 | L1-269 |
| added | `web/src/pages/connected/report/EvidenceGaps.tsx` | +470 −0 | L1-470 |
| added | `web/src/pages/connected/report/EvidenceHandoffs.test.tsx` | +43 −0 | L1-43 |
| added | `web/src/pages/connected/report/EvidenceHandoffs.tsx` | +120 −0 | L1-120 |
| added | `web/src/pages/connected/report/EvidenceSearch.test.tsx` | +271 −0 | L1-271 |
| added | `web/src/pages/connected/report/EvidenceSearch.tsx` | +139 −0 | L1-139 |
| added | `web/src/pages/connected/report/EvidenceSources.colour.test.tsx` | +145 −0 | L1-145 |
| added | `web/src/pages/connected/report/EvidenceSources.test.tsx` | +615 −0 | L1-615 |
| added | `web/src/pages/connected/report/EvidenceSources.tsx` | +649 −0 | L1-649 |
| added | `web/src/pages/connected/report/Forecast.basis.test.tsx` | +228 −0 | L1-228 |
| added | `web/src/pages/connected/report/Forecast.basisCites.test.tsx` | +68 −0 | L1-68 |
| added | `web/src/pages/connected/report/Forecast.bridgeDigits.test.tsx` | +88 −0 | L1-88 |
| added | `web/src/pages/connected/report/Forecast.cases.test.tsx` | +340 −0 | L1-340 |
| added | `web/src/pages/connected/report/Forecast.layout.test.tsx` | +210 −0 | L1-210 |
| added | `web/src/pages/connected/report/Forecast.periods.test.tsx` | +316 −0 | L1-316 |
| added | `web/src/pages/connected/report/Forecast.reader-text.test.tsx` | +213 −0 | L1-213 |
| added | `web/src/pages/connected/report/Forecast.recovery.test.tsx` | +965 −0 | L1-965 |
| added | `web/src/pages/connected/report/Forecast.test.tsx` | +323 −0 | L1-323 |
| added | `web/src/pages/connected/report/Forecast.tsx` | +600 −0 | L1-600 |
| added | `web/src/pages/connected/report/ForecastAssumptions.notes.test.tsx` | +32 −0 | L1-32 |
| added | `web/src/pages/connected/report/ForecastAssumptions.test.tsx` | +370 −0 | L1-370 |
| added | `web/src/pages/connected/report/ForecastAssumptions.tsx` | +354 −0 | L1-354 |
| added | `web/src/pages/connected/report/ForecastBreaks.fixture.tsx` | +160 −0 | L1-160 |
| added | `web/src/pages/connected/report/ForecastBreaks.real.test.tsx` | +128 −0 | L1-128 |
| added | `web/src/pages/connected/report/ForecastBreaks.round1.test.tsx` | +47 −0 | L1-47 |
| added | `web/src/pages/connected/report/ForecastBreaks.round2.test.tsx` | +24 −0 | L1-24 |
| added | `web/src/pages/connected/report/ForecastBreaks.round3.test.tsx` | +20 −0 | L1-20 |
| added | `web/src/pages/connected/report/ForecastBreaks.round5.test.tsx` | +76 −0 | L1-76 |
| added | `web/src/pages/connected/report/ForecastBreaks.test.tsx` | +693 −0 | L1-693 |
| added | `web/src/pages/connected/report/ForecastBreaks.tsx` | +949 −0 | L1-949 |
| added | `web/src/pages/connected/report/ForecastCash.round1.test.tsx` | +48 −0 | L1-48 |
| added | `web/src/pages/connected/report/ForecastCash.test.tsx` | +368 −0 | L1-368 |
| added | `web/src/pages/connected/report/ForecastCash.tsx` | +451 −0 | L1-451 |
| added | `web/src/pages/connected/report/ForecastGaps.tsx` | +28 −0 | L1-28 |
| added | `web/src/pages/connected/report/ForecastHeader.round1.test.tsx` | +128 −0 | L1-128 |
| added | `web/src/pages/connected/report/ForecastHeader.round2.test.tsx` | +43 −0 | L1-43 |
| added | `web/src/pages/connected/report/ForecastHeader.round3.test.tsx` | +75 −0 | L1-75 |
| added | `web/src/pages/connected/report/ForecastHeader.round4.test.tsx` | +57 −0 | L1-57 |
| added | `web/src/pages/connected/report/ForecastHeader.test.tsx` | +421 −0 | L1-421 |
| added | `web/src/pages/connected/report/ForecastHeader.tsx` | +572 −0 | L1-572 |
| added | `web/src/pages/connected/report/ForecastRecord.test.tsx` | +101 −0 | L1-101 |
| added | `web/src/pages/connected/report/ForecastRecord.tsx` | +621 −0 | L1-621 |
| added | `web/src/pages/connected/report/ForecastScopeTile.test.tsx` | +136 −0 | L1-136 |
| added | `web/src/pages/connected/report/ForecastScopeTile.tsx` | +287 −0 | L1-287 |
| added | `web/src/pages/connected/report/History.test.tsx` | +279 −0 | L1-279 |
| added | `web/src/pages/connected/report/History.tsx` | +287 −0 | L1-287 |
| added | `web/src/pages/connected/report/IdentityBand.tsx` | +144 −0 | L1-144 |
| added | `web/src/pages/connected/report/IssuerFrontPage.tsx` | +639 −0 | L1-639 |
| added | `web/src/pages/connected/report/MacroSensitivity.retained.test.tsx` | +178 −0 | L1-178 |
| added | `web/src/pages/connected/report/MacroSensitivity.round1.test.tsx` | +136 −0 | L1-136 |
| added | `web/src/pages/connected/report/MacroSensitivity.test.tsx` | +252 −0 | L1-252 |
| added | `web/src/pages/connected/report/MacroSensitivity.tsx` | +706 −0 | L1-706 |
| added | `web/src/pages/connected/report/MetricGrid.tsx` | +55 −0 | L1-55 |
| added | `web/src/pages/connected/report/ModuleFigures.tsx` | +254 −0 | L1-254 |
| added | `web/src/pages/connected/report/ModuleFrame.gapReasons.test.tsx` | +22 −0 | L1-22 |
| added | `web/src/pages/connected/report/ModuleFrame.round1.test.tsx` | +191 −0 | L1-191 |
| added | `web/src/pages/connected/report/ModuleFrame.round2.test.tsx` | +157 −0 | L1-157 |
| added | `web/src/pages/connected/report/ModuleFrame.test.tsx` | +25 −0 | L1-25 |
| added | `web/src/pages/connected/report/ModuleFrame.tsx` | +908 −0 | L1-908 |
| added | `web/src/pages/connected/report/ModuleOutcomeTable.test.tsx` | +140 −0 | L1-140 |
| added | `web/src/pages/connected/report/ModuleOutcomeTable.tsx` | +119 −0 | L1-119 |
| added | `web/src/pages/connected/report/ModuleProse.tsx` | +206 −0 | L1-206 |
| added | `web/src/pages/connected/report/ModuleRecords.round1.test.tsx` | +144 −0 | L1-144 |
| added | `web/src/pages/connected/report/ModuleRecords.round3.test.tsx` | +59 −0 | L1-59 |
| added | `web/src/pages/connected/report/ModuleRecords.scorecard.test.tsx` | +233 −0 | L1-233 |
| added | `web/src/pages/connected/report/ModuleRecords.test.tsx` | +778 −0 | L1-778 |
| added | `web/src/pages/connected/report/ModuleRecords.tsx` | +595 −0 | L1-595 |
| added | `web/src/pages/connected/report/ModuleStats.test.tsx` | +76 −0 | L1-76 |
| added | `web/src/pages/connected/report/ModuleStats.tsx` | +191 −0 | L1-191 |
| added | `web/src/pages/connected/report/ModuleTable.tsx` | +325 −0 | L1-325 |
| added | `web/src/pages/connected/report/Modules.currency.test.tsx` | +36 −0 | L1-36 |
| added | `web/src/pages/connected/report/Modules.frame.test.tsx` | +283 −0 | L1-283 |
| added | `web/src/pages/connected/report/Modules.navigator.test.tsx` | +104 −0 | L1-104 |
| added | `web/src/pages/connected/report/Modules.order.test.tsx` | +303 −0 | L1-303 |
| added | `web/src/pages/connected/report/Modules.pathwayNames.test.tsx` | +54 −0 | L1-54 |
| added | `web/src/pages/connected/report/Modules.review.test.tsx` | +724 −0 | L1-724 |
| added | `web/src/pages/connected/report/Modules.signal.test.tsx` | +174 −0 | L1-174 |
| added | `web/src/pages/connected/report/Modules.test.tsx` | +700 −0 | L1-700 |
| added | `web/src/pages/connected/report/Modules.tsx` | +379 −0 | L1-379 |
| added | `web/src/pages/connected/report/PortfolioBasis.test.tsx` | +156 −0 | L1-156 |
| added | `web/src/pages/connected/report/PortfolioBasis.tsx` | +83 −0 | L1-83 |
| added | `web/src/pages/connected/report/PublishedTrace.citations.test.tsx` | +227 −0 | L1-227 |
| added | `web/src/pages/connected/report/PublishedTrace.hidden.test.tsx` | +55 −0 | L1-55 |
| added | `web/src/pages/connected/report/PublishedTrace.tsx` | +253 −0 | L1-253 |
| added | `web/src/pages/connected/report/Record.capMeter.test.tsx` | +67 −0 | L1-67 |
| added | `web/src/pages/connected/report/Record.finalAudit.test.tsx` | +218 −0 | L1-218 |
| added | `web/src/pages/connected/report/Record.test.tsx` | +176 −0 | L1-176 |
| added | `web/src/pages/connected/report/Record.tsx` | +518 −0 | L1-518 |
| added | `web/src/pages/connected/report/RunCharts.round1.test.tsx` | +64 −0 | L1-64 |
| added | `web/src/pages/connected/report/RunCharts.test.tsx` | +295 −0 | L1-295 |
| added | `web/src/pages/connected/report/RunCharts.tsx` | +336 −0 | L1-336 |
| added | `web/src/pages/connected/report/ScriptChecks.test.tsx` | +416 −0 | L1-416 |
| added | `web/src/pages/connected/report/ScriptChecks.tsx` | +164 −0 | L1-164 |
| added | `web/src/pages/connected/report/Securities.test.tsx` | +390 −0 | L1-390 |
| added | `web/src/pages/connected/report/Securities.tsx` | +573 −0 | L1-573 |
| added | `web/src/pages/connected/report/ToneMark.tsx` | +16 −0 | L1-16 |
| added | `web/src/pages/connected/report/TraceSplit.test.tsx` | +142 −0 | L1-142 |
| added | `web/src/pages/connected/report/TraceSplit.tsx` | +128 −0 | L1-128 |
| added | `web/src/pages/connected/report/YearChange.tsx` | +40 −0 | L1-40 |
| added | `web/src/pages/connected/report/calculations.ts` | +119 −0 | L1-119 |
| added | `web/src/pages/connected/report/caseRationale.ts` | +31 −0 | L1-31 |
| added | `web/src/pages/connected/report/changes/Dumbbell.tsx` | +98 −0 | L1-98 |
| added | `web/src/pages/connected/report/changes/LedgerLists.tsx` | +53 −0 | L1-53 |
| added | `web/src/pages/connected/report/changes/MaturityPair.tsx` | +318 −0 | L1-318 |
| added | `web/src/pages/connected/report/changes/MeasureList.test.tsx` | +106 −0 | L1-106 |
| added | `web/src/pages/connected/report/changes/MeasureList.tsx` | +248 −0 | L1-248 |
| added | `web/src/pages/connected/report/changes/ModuleMatrix.tsx` | +210 −0 | L1-210 |
| added | `web/src/pages/connected/report/changes/PassageTile.tsx` | +132 −0 | L1-132 |
| added | `web/src/pages/connected/report/changes/Registers.tsx` | +241 −0 | L1-241 |
| added | `web/src/pages/connected/report/changes/model.round1.test.ts` | +77 −0 | L1-77 |
| added | `web/src/pages/connected/report/changes/model.test.ts` | +743 −0 | L1-743 |
| added | `web/src/pages/connected/report/changes/model.ts` | +571 −0 | L1-571 |
| added | `web/src/pages/connected/report/changes/pieces.round1.test.tsx` | +28 −0 | L1-28 |
| added | `web/src/pages/connected/report/changes/pieces.test.tsx` | +398 −0 | L1-398 |
| added | `web/src/pages/connected/report/comparisonTrace.test.ts` | +15 −0 | L1-15 |
| added | `web/src/pages/connected/report/comparisonTrace.ts` | +95 −0 | L1-95 |
| added | `web/src/pages/connected/report/evidenceDrawn.ts` | +30 −0 | L1-30 |
| added | `web/src/pages/connected/report/evidenceKit.tsx` | +42 −0 | L1-42 |
| added | `web/src/pages/connected/report/evidenceLabels.ts` | +11 −0 | L1-11 |
| added | `web/src/pages/connected/report/evidenceSearchModel.round1.test.ts` | +76 −0 | L1-76 |
| added | `web/src/pages/connected/report/evidenceSearchModel.round2.test.ts` | +35 −0 | L1-35 |
| added | `web/src/pages/connected/report/evidenceSearchModel.test.ts` | +160 −0 | L1-160 |
| added | `web/src/pages/connected/report/evidenceSearchModel.ts` | +109 −0 | L1-109 |
| added | `web/src/pages/connected/report/forecastBasis.test.ts` | +72 −0 | L1-72 |
| added | `web/src/pages/connected/report/forecastData.periods.test.ts` | +237 −0 | L1-237 |
| added | `web/src/pages/connected/report/forecastData.revert.test.ts` | +17 −0 | L1-17 |
| added | `web/src/pages/connected/report/forecastData.round1.test.ts` | +89 −0 | L1-89 |
| added | `web/src/pages/connected/report/forecastData.round2.test.ts` | +76 −0 | L1-76 |
| added | `web/src/pages/connected/report/forecastData.round3.test.ts` | +66 −0 | L1-66 |
| added | `web/src/pages/connected/report/forecastData.test.ts` | +549 −0 | L1-549 |
| added | `web/src/pages/connected/report/forecastData.ts` | +673 −0 | L1-673 |
| added | `web/src/pages/connected/report/forecastDrivers.empty.test.ts` | +46 −0 | L1-46 |
| added | `web/src/pages/connected/report/forecastDrivers.test.ts` | +256 −0 | L1-256 |
| added | `web/src/pages/connected/report/forecastDrivers.ts` | +218 −0 | L1-218 |
| added | `web/src/pages/connected/report/frontPage.round1.test.ts` | +149 −0 | L1-149 |
| added | `web/src/pages/connected/report/frontPage.test.tsx` | +831 −0 | L1-831 |
| added | `web/src/pages/connected/report/frontPage.ts` | +1040 −0 | L1-1040 |
| added | `web/src/pages/connected/report/gapLine.ts` | +18 −0 | L1-18 |
| added | `web/src/pages/connected/report/leads/blocked.test.tsx` | +48 −0 | L1-48 |
| added | `web/src/pages/connected/report/leads/bridge.test.tsx` | +104 −0 | L1-104 |
| added | `web/src/pages/connected/report/leads/bridge.tsx` | +221 −0 | L1-221 |
| added | `web/src/pages/connected/report/leads/bullet.test.tsx` | +254 −0 | L1-254 |
| added | `web/src/pages/connected/report/leads/bullet.tsx` | +251 −0 | L1-251 |
| added | `web/src/pages/connected/report/leads/committee.fidelity.test.tsx` | +36 −0 | L1-36 |
| added | `web/src/pages/connected/report/leads/committee.test.tsx` | +450 −0 | L1-450 |
| added | `web/src/pages/connected/report/leads/committee.tsx` | +343 −0 | L1-343 |
| added | `web/src/pages/connected/report/leads/committeeData.ts` | +153 −0 | L1-153 |
| added | `web/src/pages/connected/report/leads/cp1a.test.tsx` | +276 −0 | L1-276 |
| added | `web/src/pages/connected/report/leads/cp1a.tsx` | +156 −0 | L1-156 |
| added | `web/src/pages/connected/report/leads/cp2.fidelity.test.tsx` | +41 −0 | L1-41 |
| added | `web/src/pages/connected/report/leads/cp2.test.tsx` | +521 −0 | L1-521 |
| added | `web/src/pages/connected/report/leads/cp2.tsx` | +523 −0 | L1-523 |
| added | `web/src/pages/connected/report/leads/cp2Real.test.tsx` | +135 −0 | L1-135 |
| added | `web/src/pages/connected/report/leads/cp2a.test.tsx` | +169 −0 | L1-169 |
| added | `web/src/pages/connected/report/leads/cp2a.tsx` | +76 −0 | L1-76 |
| added | `web/src/pages/connected/report/leads/cp2aReal.test.tsx` | +171 −0 | L1-171 |
| added | `web/src/pages/connected/report/leads/cp2d.test.tsx` | +307 −0 | L1-307 |
| added | `web/src/pages/connected/report/leads/cp2d.tsx` | +113 −0 | L1-113 |
| added | `web/src/pages/connected/report/leads/cp2e.test.tsx` | +518 −0 | L1-518 |
| added | `web/src/pages/connected/report/leads/cp2e.tsx` | +387 −0 | L1-387 |
| added | `web/src/pages/connected/report/leads/cp2g.test.tsx` | +484 −0 | L1-484 |
| added | `web/src/pages/connected/report/leads/cp2g.tsx` | +633 −0 | L1-633 |
| added | `web/src/pages/connected/report/leads/cp2h.test.tsx` | +394 −0 | L1-394 |
| added | `web/src/pages/connected/report/leads/cp2h.tsx` | +323 −0 | L1-323 |
| added | `web/src/pages/connected/report/leads/cp2hReal.test.tsx` | +74 −0 | L1-74 |
| added | `web/src/pages/connected/report/leads/cp3.test.tsx` | +278 −0 | L1-278 |
| added | `web/src/pages/connected/report/leads/cp3.tsx` | +63 −0 | L1-63 |
| added | `web/src/pages/connected/report/leads/cp3c.test.tsx` | +348 −0 | L1-348 |
| added | `web/src/pages/connected/report/leads/cp3c.tsx` | +445 −0 | L1-445 |
| added | `web/src/pages/connected/report/leads/cp3cReal.test.tsx` | +20 −0 | L1-20 |
| added | `web/src/pages/connected/report/leads/cp3d.fidelity.test.tsx` | +92 −0 | L1-92 |
| added | `web/src/pages/connected/report/leads/cp3d.test.tsx` | +279 −0 | L1-279 |
| added | `web/src/pages/connected/report/leads/cp3d.tsx` | +436 −0 | L1-436 |
| added | `web/src/pages/connected/report/leads/cp3dReal.test.tsx` | +48 −0 | L1-48 |
| added | `web/src/pages/connected/report/leads/cp4.test.tsx` | +391 −0 | L1-391 |
| added | `web/src/pages/connected/report/leads/cp4.tsx` | +241 −0 | L1-241 |
| added | `web/src/pages/connected/report/leads/cp4Real.test.tsx` | +91 −0 | L1-91 |
| added | `web/src/pages/connected/report/leads/cp4c.fidelity.test.tsx` | +85 −0 | L1-85 |
| added | `web/src/pages/connected/report/leads/cp4c.test.tsx` | +432 −0 | L1-432 |
| added | `web/src/pages/connected/report/leads/cp4c.tsx` | +410 −0 | L1-410 |
| added | `web/src/pages/connected/report/leads/cp4cReal.test.tsx` | +54 −0 | L1-54 |
| added | `web/src/pages/connected/report/leads/cpdr.test.tsx` | +118 −0 | L1-118 |
| added | `web/src/pages/connected/report/leads/cpdr.tsx` | +38 −0 | L1-38 |
| added | `web/src/pages/connected/report/leads/credit.tsx` | +21 −0 | L1-21 |
| added | `web/src/pages/connected/report/leads/currencyReplay.test.tsx` | +97 −0 | L1-97 |
| added | `web/src/pages/connected/report/leads/decision.tsx` | +9 −0 | L1-9 |
| added | `web/src/pages/connected/report/leads/draws.test.tsx` | +163 −0 | L1-163 |
| added | `web/src/pages/connected/report/leads/draws.ts` | +7 −0 | L1-7 |
| added | `web/src/pages/connected/report/leads/earningsDelta.test.tsx` | +1574 −0 | L1-1574 |
| added | `web/src/pages/connected/report/leads/earningsDelta.tsx` | +452 −0 | L1-452 |
| added | `web/src/pages/connected/report/leads/earningsDeltaData.fidelity.test.ts` | +61 −0 | L1-61 |
| added | `web/src/pages/connected/report/leads/earningsDeltaData.ts` | +714 −0 | L1-714 |
| added | `web/src/pages/connected/report/leads/earningsQuality.fidelity.test.tsx` | +357 −0 | L1-357 |
| added | `web/src/pages/connected/report/leads/earningsQuality.test.tsx` | +722 −0 | L1-722 |
| added | `web/src/pages/connected/report/leads/earningsQuality.tsx` | +335 −0 | L1-335 |
| added | `web/src/pages/connected/report/leads/earningsQualityData.ts` | +655 −0 | L1-655 |
| added | `web/src/pages/connected/report/leads/earningsQualityReal.test.tsx` | +528 −0 | L1-528 |
| added | `web/src/pages/connected/report/leads/financials.tsx` | +23 −0 | L1-23 |
| added | `web/src/pages/connected/report/leads/fixtures/build_fixtures.py` | +57 −0 | L1-57 |
| added | `web/src/pages/connected/report/leads/fixtures/cp0_synthetic.json` | +327 −0 | L1-327 |
| added | `web/src/pages/connected/report/leads/fixtures/cp1_tdg_fy2024.json` | +4497 −0 | L1-4497 |
| added | `web/src/pages/connected/report/leads/fixtures/cp1b_tdg_fy2024.json` | +429 −0 | L1-429 |
| added | `web/src/pages/connected/report/leads/fixtures/cp2_tdg_replay.md` | +318 −0 | L1-318 |
| added | `web/src/pages/connected/report/leads/fixtures/cp2e_tdg_replay.md` | +335 −0 | L1-335 |
| added | `web/src/pages/connected/report/leads/fixtures/cp2h_tdg_replay.md` | +221 −0 | L1-221 |
| added | `web/src/pages/connected/report/leads/fixtures/cp3c_tdg_replay.md` | +377 −0 | L1-377 |
| added | `web/src/pages/connected/report/leads/fixtures/cp3d_tdg_replay.md` | +204 −0 | L1-204 |
| added | `web/src/pages/connected/report/leads/fixtures/cp4c_tdg_replay.md` | +235 −0 | L1-235 |
| added | `web/src/pages/connected/report/leads/fixtures/cp5_synthetic.json` | +273 −0 | L1-273 |
| added | `web/src/pages/connected/report/leads/fixtures/cp5_tdg_replay.md` | +234 −0 | L1-234 |
| added | `web/src/pages/connected/report/leads/fixtures/cp6_synthetic.json` | +442 −0 | L1-442 |
| added | `web/src/pages/connected/report/leads/fixtures/cp6_tdg_replay.md` | +397 −0 | L1-397 |
| added | `web/src/pages/connected/report/leads/fixtures/credit_screening_cpl10.json` | +1771 −0 | L1-1771 |
| added | `web/src/pages/connected/report/leads/fixtures/distressed_cp1.json` | +4345 −0 | L1-4345 |
| added | `web/src/pages/connected/report/leads/fixtures/earnings_update_cp1_draft1.json` | +4448 −0 | L1-4448 |
| added | `web/src/pages/connected/report/leads/fixtures/load.ts` | +57 −0 | L1-57 |
| added | `web/src/pages/connected/report/leads/fixtures/mutations.ts` | +219 −0 | L1-219 |
| added | `web/src/pages/connected/report/leads/fixtures/relative_value_cp1.json` | +4494 −0 | L1-4494 |
| added | `web/src/pages/connected/report/leads/foundation/CashLadder.fidelity.test.tsx` | +72 −0 | L1-72 |
| added | `web/src/pages/connected/report/leads/foundation/CashLadder.test.tsx` | +742 −0 | L1-742 |
| added | `web/src/pages/connected/report/leads/foundation/CashLadder.tsx` | +151 −0 | L1-151 |
| added | `web/src/pages/connected/report/leads/foundation/DebtStack.test.tsx` | +279 −0 | L1-279 |
| added | `web/src/pages/connected/report/leads/foundation/DebtStack.tsx` | +231 −0 | L1-231 |
| added | `web/src/pages/connected/report/leads/foundation/EarningsDebt.test.tsx` | +765 −0 | L1-765 |
| added | `web/src/pages/connected/report/leads/foundation/EarningsDebt.tsx` | +632 −0 | L1-632 |
| added | `web/src/pages/connected/report/leads/foundation/EbitdaBridge.test.tsx` | +293 −0 | L1-293 |
| added | `web/src/pages/connected/report/leads/foundation/EbitdaBridge.tsx` | +78 −0 | L1-78 |
| added | `web/src/pages/connected/report/leads/foundation/Foundation.comparison.fidelity.test.tsx` | +496 −0 | L1-496 |
| added | `web/src/pages/connected/report/leads/foundation/Foundation.test.tsx` | +411 −0 | L1-411 |
| added | `web/src/pages/connected/report/leads/foundation/Foundation.tsx` | +103 −0 | L1-103 |
| added | `web/src/pages/connected/report/leads/foundation/InterestCover.fidelity.test.tsx` | +238 −0 | L1-238 |
| added | `web/src/pages/connected/report/leads/foundation/InterestCover.test.tsx` | +352 −0 | L1-352 |
| added | `web/src/pages/connected/report/leads/foundation/InterestCover.tsx` | +227 −0 | L1-227 |
| added | `web/src/pages/connected/report/leads/foundation/Maturity.test.tsx` | +498 −0 | L1-498 |
| added | `web/src/pages/connected/report/leads/foundation/Maturity.tsx` | +354 −0 | L1-354 |
| added | `web/src/pages/connected/report/leads/foundation/NetDebt.fidelity.test.tsx` | +89 −0 | L1-89 |
| added | `web/src/pages/connected/report/leads/foundation/NetDebt.test.tsx` | +662 −0 | L1-662 |
| added | `web/src/pages/connected/report/leads/foundation/NetDebt.tsx` | +538 −0 | L1-538 |
| added | `web/src/pages/connected/report/leads/foundation/Periods.test.tsx` | +323 −0 | L1-323 |
| added | `web/src/pages/connected/report/leads/foundation/Periods.tsx` | +407 −0 | L1-407 |
| added | `web/src/pages/connected/report/leads/foundation/Segments.fidelity.test.tsx` | +66 −0 | L1-66 |
| added | `web/src/pages/connected/report/leads/foundation/Segments.test.tsx` | +633 −0 | L1-633 |
| added | `web/src/pages/connected/report/leads/foundation/Segments.tsx` | +511 −0 | L1-511 |
| added | `web/src/pages/connected/report/leads/foundation/addBackId.answerkey.test.ts` | +96 −0 | L1-96 |
| added | `web/src/pages/connected/report/leads/foundation/amountTone.matrix.test.ts` | +40 −0 | L1-40 |
| added | `web/src/pages/connected/report/leads/foundation/amountTone.test.ts` | +13 −0 | L1-13 |
| added | `web/src/pages/connected/report/leads/foundation/amountTone.ts` | +61 −0 | L1-61 |
| added | `web/src/pages/connected/report/leads/foundation/bridgeGeometry.ts` | +88 −0 | L1-88 |
| added | `web/src/pages/connected/report/leads/foundation/coverGeometry.ts` | +259 −0 | L1-259 |
| added | `web/src/pages/connected/report/leads/foundation/cp1_replay_tdg.json` | +4788 −0 | L1-4788 |
| added | `web/src/pages/connected/report/leads/foundation/debtStackGeometry.ts` | +197 −0 | L1-197 |
| added | `web/src/pages/connected/report/leads/foundation/earningsDebtGeometry.ts` | +588 −0 | L1-588 |
| added | `web/src/pages/connected/report/leads/foundation/foundationData.test.ts` | +1641 −0 | L1-1641 |
| added | `web/src/pages/connected/report/leads/foundation/foundationData.ts` | +1671 −0 | L1-1671 |
| added | `web/src/pages/connected/report/leads/foundation/ladderGeometry.ts` | +245 −0 | L1-245 |
| added | `web/src/pages/connected/report/leads/foundation/maturityGeometry.ts` | +158 −0 | L1-158 |
| added | `web/src/pages/connected/report/leads/foundation/netDebtGeometry.ts` | +473 −0 | L1-473 |
| added | `web/src/pages/connected/report/leads/foundation/periodsData.ts` | +284 −0 | L1-284 |
| added | `web/src/pages/connected/report/leads/foundation/realLabels.test.ts` | +126 −0 | L1-126 |
| added | `web/src/pages/connected/report/leads/foundation/segmentsGeometry.ts` | +220 −0 | L1-220 |
| added | `web/src/pages/connected/report/leads/index.test.ts` | +7 −0 | L1-7 |
| added | `web/src/pages/connected/report/leads/index.ts` | +12 −0 | L1-12 |
| added | `web/src/pages/connected/report/leads/kit/LeadFrame.test.tsx` | +182 −0 | L1-182 |
| added | `web/src/pages/connected/report/leads/kit/LeadFrame.tsx` | +374 −0 | L1-374 |
| added | `web/src/pages/connected/report/leads/kit/UnreadFigures.fidelity.test.tsx` | +178 −0 | L1-178 |
| added | `web/src/pages/connected/report/leads/kit/UnreadFigures.test.tsx` | +147 −0 | L1-147 |
| added | `web/src/pages/connected/report/leads/kit/UnreadFigures.tsx` | +203 −0 | L1-203 |
| added | `web/src/pages/connected/report/leads/kit/changes.test.ts` | +116 −0 | L1-116 |
| added | `web/src/pages/connected/report/leads/kit/changes.ts` | +147 −0 | L1-147 |
| added | `web/src/pages/connected/report/leads/kit/marks/Bullet.tsx` | +277 −0 | L1-277 |
| added | `web/src/pages/connected/report/leads/kit/marks/Dumbbell.tsx` | +492 −0 | L1-492 |
| added | `web/src/pages/connected/report/leads/kit/marks/GapSlot.tsx` | +141 −0 | L1-141 |
| added | `web/src/pages/connected/report/leads/kit/marks/Legend.test.tsx` | +47 −0 | L1-47 |
| added | `web/src/pages/connected/report/leads/kit/marks/Legend.tsx` | +227 −0 | L1-227 |
| added | `web/src/pages/connected/report/leads/kit/marks/Waterfall.tsx` | +823 −0 | L1-823 |
| added | `web/src/pages/connected/report/leads/kit/marks/axis.ts` | +123 −0 | L1-123 |
| added | `web/src/pages/connected/report/leads/kit/marks/axisDumbbell.fidelity.test.tsx` | +66 −0 | L1-66 |
| added | `web/src/pages/connected/report/leads/kit/marks/index.ts` | +191 −0 | L1-191 |
| added | `web/src/pages/connected/report/leads/kit/marks/marks.test.tsx` | +735 −0 | L1-735 |
| added | `web/src/pages/connected/report/leads/kit/marks/parts.tsx` | +255 −0 | L1-255 |
| added | `web/src/pages/connected/report/leads/kit/marks/round3.test.tsx` | +354 −0 | L1-354 |
| added | `web/src/pages/connected/report/leads/kit/marks/text.ts` | +55 −0 | L1-55 |
| added | `web/src/pages/connected/report/leads/kit/marks/waterfallExtensions.test.tsx` | +301 −0 | L1-301 |
| added | `web/src/pages/connected/report/leads/kit/numbers.test.ts` | +92 −0 | L1-92 |
| added | `web/src/pages/connected/report/leads/kit/numbers.ts` | +87 −0 | L1-87 |
| added | `web/src/pages/connected/report/leads/kit/reader.test.ts` | +165 −0 | L1-165 |
| added | `web/src/pages/connected/report/leads/kit/reader.ts` | +87 −0 | L1-87 |
| added | `web/src/pages/connected/report/leads/kit/tables.test.ts` | +425 −0 | L1-425 |
| added | `web/src/pages/connected/report/leads/kit/tables.ts` | +221 −0 | L1-221 |
| added | `web/src/pages/connected/report/leads/kit/useWidth.ts` | +54 −0 | L1-54 |
| added | `web/src/pages/connected/report/leads/lanes.test.tsx` | +58 −0 | L1-58 |
| added | `web/src/pages/connected/report/leads/lead.fixture.ts` | +91 −0 | L1-91 |
| added | `web/src/pages/connected/report/leads/markdown.fixture.ts` | +102 −0 | L1-102 |
| added | `web/src/pages/connected/report/leads/modelLead.test.tsx` | +450 −0 | L1-450 |
| added | `web/src/pages/connected/report/leads/modelLead.tsx` | +374 −0 | L1-374 |
| added | `web/src/pages/connected/report/leads/noHandoffWords.test.tsx` | +94 −0 | L1-94 |
| added | `web/src/pages/connected/report/leads/parts.map-fidelity.test.tsx` | +138 −0 | L1-138 |
| added | `web/src/pages/connected/report/leads/parts.test.tsx` | +855 −0 | L1-855 |
| added | `web/src/pages/connected/report/leads/parts.tsx` | +1224 −0 | L1-1224 |
| added | `web/src/pages/connected/report/leads/peerBenchmark.test.tsx` | +564 −0 | L1-564 |
| added | `web/src/pages/connected/report/leads/peerBenchmark.tsx` | +435 −0 | L1-435 |
| added | `web/src/pages/connected/report/leads/peerBenchmarkData.ts` | +281 −0 | L1-281 |
| added | `web/src/pages/connected/report/leads/proof.fixture.ts` | +71 −0 | L1-71 |
| added | `web/src/pages/connected/report/leads/read.test.ts` | +436 −0 | L1-436 |
| added | `web/src/pages/connected/report/leads/read.ts` | +473 −0 | L1-473 |
| added | `web/src/pages/connected/report/leads/registry.test.ts` | +17 −0 | L1-17 |
| added | `web/src/pages/connected/report/leads/shortSnapshot.fidelity.test.tsx` | +183 −0 | L1-183 |
| added | `web/src/pages/connected/report/leads/shortSnapshot.screens.test.tsx` | +268 −0 | L1-268 |
| added | `web/src/pages/connected/report/leads/shortSnapshot.test.tsx` | +542 −0 | L1-542 |
| added | `web/src/pages/connected/report/leads/shortSnapshot.tsx` | +278 −0 | L1-278 |
| added | `web/src/pages/connected/report/leads/shortSnapshotData.ts` | +402 −0 | L1-402 |
| added | `web/src/pages/connected/report/leads/sourceReadiness.fidelity.test.tsx` | +75 −0 | L1-75 |
| added | `web/src/pages/connected/report/leads/sourceReadiness.test.tsx` | +467 −0 | L1-467 |
| added | `web/src/pages/connected/report/leads/sourceReadiness.tsx` | +233 −0 | L1-233 |
| added | `web/src/pages/connected/report/leads/sourceReadinessData.ts` | +188 −0 | L1-188 |
| added | `web/src/pages/connected/report/leads/structure.tsx` | +15 −0 | L1-15 |
| added | `web/src/pages/connected/report/leads/types.ts` | +25 −0 | L1-25 |
| added | `web/src/pages/connected/report/leads/validation.fidelity.test.tsx` | +56 −0 | L1-56 |
| added | `web/src/pages/connected/report/leads/validation.test.tsx` | +746 −0 | L1-746 |
| added | `web/src/pages/connected/report/leads/validation.tsx` | +445 −0 | L1-445 |
| added | `web/src/pages/connected/report/leads/validationData.ts` | +438 −0 | L1-438 |
| added | `web/src/pages/connected/report/leads/written.test.tsx` | +46 −0 | L1-46 |
| added | `web/src/pages/connected/report/leads/written.tsx` | +216 −0 | L1-216 |
| added | `web/src/pages/connected/report/moduleFrameModel.test.ts` | +58 −0 | L1-58 |
| added | `web/src/pages/connected/report/moduleFrameModel.ts` | +315 −0 | L1-315 |
| added | `web/src/pages/connected/report/moduleRecords.realKeys.test.ts` | +60 −0 | L1-60 |
| added | `web/src/pages/connected/report/moduleRecordsModel.revert.test.ts` | +62 −0 | L1-62 |
| added | `web/src/pages/connected/report/moduleRecordsModel.round1.test.ts` | +90 −0 | L1-90 |
| added | `web/src/pages/connected/report/moduleRecordsModel.round2.test.ts` | +28 −0 | L1-28 |
| added | `web/src/pages/connected/report/moduleRecordsModel.round3.test.ts` | +64 −0 | L1-64 |
| added | `web/src/pages/connected/report/moduleRecordsModel.test.ts` | +1048 −0 | L1-1048 |
| added | `web/src/pages/connected/report/moduleRecordsModel.ts` | +704 −0 | L1-704 |
| added | `web/src/pages/connected/report/overview/CallRow.tsx` | +706 −0 | L1-706 |
| added | `web/src/pages/connected/report/overview/DatesRow.round1.test.tsx` | +45 −0 | L1-45 |
| added | `web/src/pages/connected/report/overview/DatesRow.tsx` | +332 −0 | L1-332 |
| added | `web/src/pages/connected/report/overview/FigureRow.round1.test.tsx` | +132 −0 | L1-132 |
| added | `web/src/pages/connected/report/overview/FigureRow.tsx` | +606 −0 | L1-606 |
| added | `web/src/pages/connected/report/overview/JudgementRow.tsx` | +233 −0 | L1-233 |
| added | `web/src/pages/connected/report/overview/LimitsRow.tsx` | +238 −0 | L1-238 |
| added | `web/src/pages/connected/report/overview/PipelineRow.layout.test.tsx` | +159 −0 | L1-159 |
| added | `web/src/pages/connected/report/overview/PipelineRow.tsx` | +200 −0 | L1-200 |
| added | `web/src/pages/connected/report/overview/StressRow.round1.test.tsx` | +80 −0 | L1-80 |
| added | `web/src/pages/connected/report/overview/StressRow.test.tsx` | +977 −0 | L1-977 |
| added | `web/src/pages/connected/report/overview/StressRow.tsx` | +878 −0 | L1-878 |
| added | `web/src/pages/connected/report/overview/StructureRow.test.tsx` | +549 −0 | L1-549 |
| added | `web/src/pages/connected/report/overview/StructureRow.tsx` | +526 −0 | L1-526 |
| added | `web/src/pages/connected/report/overview/Tile.tsx` | +182 −0 | L1-182 |
| added | `web/src/pages/connected/report/overview/callRow.problem.test.tsx` | +31 −0 | L1-31 |
| added | `web/src/pages/connected/report/overview/callRow.review.test.tsx` | +475 −0 | L1-475 |
| added | `web/src/pages/connected/report/overview/callRow.specialist.test.tsx` | +79 −0 | L1-79 |
| added | `web/src/pages/connected/report/overview/callRows.test.tsx` | +532 −0 | L1-532 |
| added | `web/src/pages/connected/report/overview/category.test.ts` | +14 −0 | L1-14 |
| added | `web/src/pages/connected/report/overview/category.ts` | +10 −0 | L1-10 |
| added | `web/src/pages/connected/report/overview/chartText.ts` | +54 −0 | L1-54 |
| added | `web/src/pages/connected/report/overview/compat.test.tsx` | +147 −0 | L1-147 |
| added | `web/src/pages/connected/report/overview/decision.ts` | +76 −0 | L1-76 |
| added | `web/src/pages/connected/report/overview/downsideLayout.ts` | +117 −0 | L1-117 |
| added | `web/src/pages/connected/report/overview/figureData.test.tsx` | +79 −0 | L1-79 |
| added | `web/src/pages/connected/report/overview/figureData.ts` | +112 −0 | L1-112 |
| added | `web/src/pages/connected/report/overview/figureParts.tsx` | +137 −0 | L1-137 |
| added | `web/src/pages/connected/report/overview/figureRow.test.tsx` | +859 −0 | L1-859 |
| added | `web/src/pages/connected/report/overview/figureTile.tsx` | +39 −0 | L1-39 |
| added | `web/src/pages/connected/report/overview/judgementRow.test.tsx` | +196 −0 | L1-196 |
| added | `web/src/pages/connected/report/overview/lowerRows.test.tsx` | +496 −0 | L1-496 |
| added | `web/src/pages/connected/report/overview/markLayout.ts` | +199 −0 | L1-199 |
| added | `web/src/pages/connected/report/overview/marks.round1.test.tsx` | +37 −0 | L1-37 |
| added | `web/src/pages/connected/report/overview/marks.tsx` | +520 −0 | L1-520 |
| added | `web/src/pages/connected/report/overview/marksScale.test.tsx` | +128 −0 | L1-128 |
| added | `web/src/pages/connected/report/overview/notes.test.tsx` | +50 −0 | L1-50 |
| added | `web/src/pages/connected/report/overview/notes.tsx` | +189 −0 | L1-189 |
| added | `web/src/pages/connected/report/overview/pathLayout.test.ts` | +45 −0 | L1-45 |
| added | `web/src/pages/connected/report/overview/pathLayout.ts` | +70 −0 | L1-70 |
| added | `web/src/pages/connected/report/overview/read.test.ts` | +174 −0 | L1-174 |
| added | `web/src/pages/connected/report/overview/read.ts` | +374 −0 | L1-374 |
| added | `web/src/pages/connected/report/overview/reason.test.tsx` | +93 −0 | L1-93 |
| added | `web/src/pages/connected/report/overview/reason.tsx` | +103 −0 | L1-103 |
| added | `web/src/pages/connected/report/overview/resize.fixture.ts` | +29 −0 | L1-29 |
| added | `web/src/pages/connected/report/overview/rows.fixture.ts` | +45 −0 | L1-45 |
| added | `web/src/pages/connected/report/overview/rowsDesign.test.tsx` | +429 −0 | L1-429 |
| added | `web/src/pages/connected/report/overview/stressData.cases.test.ts` | +49 −0 | L1-49 |
| added | `web/src/pages/connected/report/overview/stressData.periods.test.ts` | +90 −0 | L1-90 |
| added | `web/src/pages/connected/report/overview/stressData.real.test.ts` | +95 −0 | L1-95 |
| added | `web/src/pages/connected/report/overview/stressData.revert.test.ts` | +61 −0 | L1-61 |
| added | `web/src/pages/connected/report/overview/stressData.round1.test.ts` | +109 −0 | L1-109 |
| added | `web/src/pages/connected/report/overview/stressData.round3.test.ts` | +70 −0 | L1-70 |
| added | `web/src/pages/connected/report/overview/stressData.ts` | +472 −0 | L1-472 |
| added | `web/src/pages/connected/report/overview/structureData.round1.test.ts` | +23 −0 | L1-23 |
| added | `web/src/pages/connected/report/overview/structureData.test.ts` | +61 −0 | L1-61 |
| added | `web/src/pages/connected/report/overview/structureData.ts` | +203 −0 | L1-203 |
| added | `web/src/pages/connected/report/overview/svgScale.test.tsx` | +29 −0 | L1-29 |
| added | `web/src/pages/connected/report/overview/svgScale.ts` | +28 −0 | L1-28 |
| added | `web/src/pages/connected/report/overview/svgText.fixture.ts` | +97 −0 | L1-97 |
| added | `web/src/pages/connected/report/overview/tile.test.tsx` | +71 −0 | L1-71 |
| added | `web/src/pages/connected/report/overview/traceLine.ts` | +15 −0 | L1-15 |
| added | `web/src/pages/connected/report/overview/useFrameWidth.ts` | +23 −0 | L1-23 |
| added | `web/src/pages/connected/report/scriptCheckParts.round1.test.tsx` | +35 −0 | L1-35 |
| added | `web/src/pages/connected/report/scriptCheckParts.tsx` | +197 −0 | L1-197 |
| added | `web/src/pages/connected/report/stageNumber.test.ts` | +11 −0 | L1-11 |
| added | `web/src/pages/connected/report/stageNumber.ts` | +17 −0 | L1-17 |
| added | `web/src/pages/connected/report/stages.ts` | +25 −0 | L1-25 |
| added | `web/src/pages/connected/report/traceCitations.ts` | +28 −0 | L1-28 |
| added | `web/src/pages/connected/report/unitDrawers.test.tsx` | +115 −0 | L1-115 |
| added | `web/src/pages/connected/report/unitSites.test.tsx` | +123 −0 | L1-123 |
| added | `web/src/pages/connected/reportView.earnings.test.tsx` | +111 −0 | L1-111 |
| added | `web/src/pages/connected/reportView.headline.test.ts` | +307 −0 | L1-307 |
| added | `web/src/pages/connected/reportView.test.ts` | +1410 −0 | L1-1410 |
| added | `web/src/pages/connected/reportView.ts` | +623 −0 | L1-623 |
| added | `web/src/pages/connected/richText.s21-1-5.test.tsx` | +36 −0 | L1-36 |
| added | `web/src/pages/connected/richText.tsx` | +28 −0 | L1-28 |
| added | `web/src/pages/connected/runActivity.states.test.tsx` | +244 −0 | L1-244 |
| added | `web/src/pages/connected/runActivityParts.tsx` | +253 −0 | L1-253 |
| added | `web/src/pages/connected/runFigures.finalAudit.test.ts` | +76 −0 | L1-76 |
| added | `web/src/pages/connected/runFigures.test.ts` | +136 −0 | L1-136 |
| added | `web/src/pages/connected/runFigures.ts` | +286 −0 | L1-286 |
| added | `web/src/pages/connected/runFigures.unknownKind.test.ts` | +34 −0 | L1-34 |
| added | `web/src/pages/connected/runLayout.test.tsx` | +814 −0 | L1-814 |
| added | `web/src/pages/connected/runMeter.test.tsx` | +107 −0 | L1-107 |
| added | `web/src/pages/connected/runMeter.tsx` | +136 −0 | L1-136 |
| added | `web/src/pages/connected/runNames.creditScreening.test.tsx` | +54 −0 | L1-54 |
| added | `web/src/pages/connected/runProgressParts.tsx` | +697 −0 | L1-697 |
| added | `web/src/pages/connected/runReasons.test.tsx` | +102 −0 | L1-102 |
| added | `web/src/pages/connected/runResume.test.tsx` | +816 −0 | L1-816 |
| added | `web/src/pages/connected/runStates.test.tsx` | +460 −0 | L1-460 |
| added | `web/src/pages/connected/shellFinalAudit.test.tsx` | +358 −0 | L1-358 |
| added | `web/src/pages/connected/signal.cases.json` | +63 −0 | L1-63 |
| added | `web/src/pages/connected/signal.test.ts` | +34 −0 | L1-34 |
| added | `web/src/pages/connected/signal.ts` | +88 −0 | L1-88 |
| added | `web/src/pages/connected/sourceFiles.test.ts` | +65 −0 | L1-65 |
| added | `web/src/pages/connected/sourceFiles.ts` | +86 −0 | L1-86 |
| added | `web/src/pages/connected/start/AssumptionFields.tsx` | +95 −0 | L1-95 |
| added | `web/src/pages/connected/start/ComparisonPortfolio.test.tsx` | +183 −0 | L1-183 |
| added | `web/src/pages/connected/start/ComparisonPortfolio.tsx` | +172 −0 | L1-172 |
| added | `web/src/pages/connected/start/ContextStep.test.tsx` | +305 −0 | L1-305 |
| added | `web/src/pages/connected/start/ContextStep.tsx` | +520 −0 | L1-520 |
| added | `web/src/pages/connected/start/CustomEstimate.test.tsx` | +22 −0 | L1-22 |
| added | `web/src/pages/connected/start/CustomEstimate.tsx` | +155 −0 | L1-155 |
| added | `web/src/pages/connected/start/CustomPicker.tsx` | +186 −0 | L1-186 |
| added | `web/src/pages/connected/start/CustomRun.test.tsx` | +554 −0 | L1-554 |
| added | `web/src/pages/connected/start/DocumentsStep.test.tsx` | +386 −0 | L1-386 |
| added | `web/src/pages/connected/start/DocumentsStep.tsx` | +623 −0 | L1-623 |
| added | `web/src/pages/connected/start/IntakePanels.tsx` | +409 −0 | L1-409 |
| added | `web/src/pages/connected/start/ModuleOptionsFields.tsx` | +64 −0 | L1-64 |
| added | `web/src/pages/connected/start/PublicFilings.review.test.tsx` | +91 −0 | L1-91 |
| added | `web/src/pages/connected/start/PublicFilings.state.test.tsx` | +127 −0 | L1-127 |
| added | `web/src/pages/connected/start/PublicFilings.test.tsx` | +191 −0 | L1-191 |
| added | `web/src/pages/connected/start/PublicFilings.tsx` | +426 −0 | L1-426 |
| added | `web/src/pages/connected/start/PurposeStep.capBars.test.tsx` | +29 −0 | L1-29 |
| added | `web/src/pages/connected/start/PurposeStep.creditScreening.test.tsx` | +32 −0 | L1-32 |
| added | `web/src/pages/connected/start/PurposeStep.test.tsx` | +32 −0 | L1-32 |
| added | `web/src/pages/connected/start/PurposeStep.tsx` | +143 −0 | L1-143 |
| added | `web/src/pages/connected/start/ReadinessRail.test.tsx` | +161 −0 | L1-161 |
| added | `web/src/pages/connected/start/ReadinessRail.tsx` | +145 −0 | L1-145 |
| added | `web/src/pages/connected/start/ReviewSheet.finalAudit.test.tsx` | +191 −0 | L1-191 |
| added | `web/src/pages/connected/start/ReviewSheet.hostSearch.test.tsx` | +176 −0 | L1-176 |
| added | `web/src/pages/connected/start/ReviewSheet.test.tsx` | +226 −0 | L1-226 |
| added | `web/src/pages/connected/start/ReviewSheet.tsx` | +928 −0 | L1-928 |
| added | `web/src/pages/connected/start/ReviewStep.test.tsx` | +269 −0 | L1-269 |
| added | `web/src/pages/connected/start/ReviewStep.tsx` | +351 −0 | L1-351 |
| added | `web/src/pages/connected/start/RowEditor.test.tsx` | +265 −0 | L1-265 |
| added | `web/src/pages/connected/start/RowEditor.tsx` | +493 −0 | L1-493 |
| added | `web/src/pages/connected/start/SectorRvBanner.test.tsx` | +33 −0 | L1-33 |
| added | `web/src/pages/connected/start/SectorRvBanner.tsx` | +62 −0 | L1-62 |
| added | `web/src/pages/connected/start/StagePipeline.test.tsx` | +45 −0 | L1-45 |
| added | `web/src/pages/connected/start/StagePipeline.tsx` | +238 −0 | L1-238 |
| added | `web/src/pages/connected/start/StandingPortfolios.test.tsx` | +467 −0 | L1-467 |
| added | `web/src/pages/connected/start/StandingPortfolios.tsx` | +114 −0 | L1-114 |
| added | `web/src/pages/connected/start/StartRun.auth.test.tsx` | +453 −0 | L1-453 |
| added | `web/src/pages/connected/start/StartRun.basicAdvanced.test.tsx` | +334 −0 | L1-334 |
| added | `web/src/pages/connected/start/StartRun.carry.test.tsx` | +138 −0 | L1-138 |
| added | `web/src/pages/connected/start/StartRun.discard.test.tsx` | +729 −0 | L1-729 |
| added | `web/src/pages/connected/start/StartRun.finalAudit.test.tsx` | +680 −0 | L1-680 |
| added | `web/src/pages/connected/start/StartRun.publicFilings.review.test.tsx` | +240 −0 | L1-240 |
| added | `web/src/pages/connected/start/StartRun.publicFilings.test.tsx` | +135 −0 | L1-135 |
| added | `web/src/pages/connected/start/ValuationFields.tsx` | +158 −0 | L1-158 |
| added | `web/src/pages/connected/start/analystName.test.ts` | +27 −0 | L1-27 |
| added | `web/src/pages/connected/start/analystName.ts` | +9 −0 | L1-9 |
| added | `web/src/pages/connected/start/assumptions.ts` | +214 −0 | L1-214 |
| added | `web/src/pages/connected/start/attachmentNames.test.tsx` | +74 −0 | L1-74 |
| added | `web/src/pages/connected/start/carry.sent.test.tsx` | +235 −0 | L1-235 |
| added | `web/src/pages/connected/start/connectedTesting.ts` | +100 −0 | L1-100 |
| added | `web/src/pages/connected/start/contextSummary.test.ts` | +354 −0 | L1-354 |
| added | `web/src/pages/connected/start/contextSummary.ts` | +333 −0 | L1-333 |
| added | `web/src/pages/connected/start/creditScreening.names.test.ts` | +41 −0 | L1-41 |
| added | `web/src/pages/connected/start/customFixtures.ts` | +97 −0 | L1-97 |
| added | `web/src/pages/connected/start/customSelection.cases.json` | +1153 −0 | L1-1153 |
| added | `web/src/pages/connected/start/customSelection.data.json` | +288 −0 | L1-288 |
| added | `web/src/pages/connected/start/customSelection.test.ts` | +354 −0 | L1-354 |
| added | `web/src/pages/connected/start/customSelection.ts` | +322 −0 | L1-322 |
| added | `web/src/pages/connected/start/documentFamilies.test.ts` | +75 −0 | L1-75 |
| added | `web/src/pages/connected/start/documentFamilies.ts` | +73 −0 | L1-73 |
| added | `web/src/pages/connected/start/everythingSent.test.tsx` | +158 −0 | L1-158 |
| added | `web/src/pages/connected/start/fields.tsx` | +246 −0 | L1-246 |
| added | `web/src/pages/connected/start/focus.test.ts` | +59 −0 | L1-59 |
| added | `web/src/pages/connected/start/focus.ts` | +62 −0 | L1-62 |
| added | `web/src/pages/connected/start/goldenFixtures.ts` | +181 −0 | L1-181 |
| added | `web/src/pages/connected/start/intake.test.ts` | +75 −0 | L1-75 |
| added | `web/src/pages/connected/start/intake.ts` | +775 −0 | L1-775 |
| added | `web/src/pages/connected/start/intakeHooks.ts` | +123 −0 | L1-123 |
| added | `web/src/pages/connected/start/invalidControls.test.tsx` | +210 −0 | L1-210 |
| added | `web/src/pages/connected/start/limitWords.ts` | +22 −0 | L1-22 |
| added | `web/src/pages/connected/start/limits.leaveOut.test.ts` | +37 −0 | L1-37 |
| added | `web/src/pages/connected/start/limits.test.ts` | +205 −0 | L1-205 |
| added | `web/src/pages/connected/start/limits.ts` | +164 −0 | L1-164 |
| added | `web/src/pages/connected/start/loading.test.tsx` | +27 −0 | L1-27 |
| added | `web/src/pages/connected/start/moduleReadiness.test.ts` | +125 −0 | L1-125 |
| added | `web/src/pages/connected/start/moduleReadiness.ts` | +96 −0 | L1-96 |
| added | `web/src/pages/connected/start/pathways.ts` | +18 −0 | L1-18 |
| added | `web/src/pages/connected/start/plain.creditScreening.test.ts` | +14 −0 | L1-14 |
| added | `web/src/pages/connected/start/plain.finalAudit.test.ts` | +16 −0 | L1-16 |
| added | `web/src/pages/connected/start/plain.test.ts` | +727 −0 | L1-727 |
| added | `web/src/pages/connected/start/plain.ts` | +731 −0 | L1-731 |
| added | `web/src/pages/connected/start/publicFilingsModel.hook.test.ts` | +183 −0 | L1-183 |
| added | `web/src/pages/connected/start/publicFilingsModel.test.ts` | +226 −0 | L1-226 |
| added | `web/src/pages/connected/start/publicFilingsModel.ts` | +438 −0 | L1-438 |
| added | `web/src/pages/connected/start/publicFilingsTesting.tsx` | +159 −0 | L1-159 |
| added | `web/src/pages/connected/start/referencePortfolio.ts` | +150 −0 | L1-150 |
| added | `web/src/pages/connected/start/requests.comparison.test.tsx` | +276 −0 | L1-276 |
| added | `web/src/pages/connected/start/requests.golden.paths.test.tsx` | +636 −0 | L1-636 |
| added | `web/src/pages/connected/start/requests.golden.test.tsx` | +383 −0 | L1-383 |
| added | `web/src/pages/connected/start/requests.golden/carried-from-earlier.golden` | +56 −0 | L1-56 |
| added | `web/src/pages/connected/start/requests.golden/carried-with-left-out.golden` | +56 −0 | L1-56 |
| added | `web/src/pages/connected/start/requests.golden/custom-portfolio-fit.golden` | +55 −0 | L1-55 |
| added | `web/src/pages/connected/start/requests.golden/deep-advanced-live.golden` | +62 −0 | L1-62 |
| added | `web/src/pages/connected/start/requests.golden/different-issuer.golden` | +71 −0 | L1-71 |
| added | `web/src/pages/connected/start/requests.golden/earnings-update.golden` | +70 −0 | L1-70 |
| added | `web/src/pages/connected/start/requests.golden/expired-at-reading.golden` | +66 −0 | L1-66 |
| added | `web/src/pages/connected/start/requests.golden/expired-at-submit.golden` | +92 −0 | L1-92 |
| added | `web/src/pages/connected/start/requests.golden/expired-at-summary.golden` | +83 −0 | L1-83 |
| added | `web/src/pages/connected/start/requests.golden/id-refused-at-submit.golden` | +85 −0 | L1-85 |
| added | `web/src/pages/connected/start/requests.golden/id-refused-at-summary.golden` | +76 −0 | L1-76 |
| added | `web/src/pages/connected/start/requests.golden/leave-out-put-back.golden` | +89 −0 | L1-89 |
| added | `web/src/pages/connected/start/requests.golden/northbridge-synthetic.golden` | +69 −0 | L1-69 |
| added | `web/src/pages/connected/start/requests.golden/prior-unreadable.golden` | +59 −0 | L1-59 |
| added | `web/src/pages/connected/start/requests.golden/prior-with-error.golden` | +55 −0 | L1-55 |
| added | `web/src/pages/connected/start/requests.golden/reading-refuses-file.golden` | +74 −0 | L1-74 |
| added | `web/src/pages/connected/start/requests.golden/refusal-names-cutoff.golden` | +72 −0 | L1-72 |
| added | `web/src/pages/connected/start/requests.golden/rejected-documents.golden` | +73 −0 | L1-73 |
| added | `web/src/pages/connected/start/requests.golden/submit-retry.golden` | +64 −0 | L1-64 |
| added | `web/src/pages/connected/start/requests.golden/typed-id-and-class.golden` | +55 −0 | L1-55 |
| added | `web/src/pages/connected/start/requests.golden/upload-fails-midway.golden` | +69 −0 | L1-69 |
| added | `web/src/pages/connected/start/reviewInputs.ts` | +246 −0 | L1-246 |
| added | `web/src/pages/connected/start/rows.test.ts` | +14 −0 | L1-14 |
| added | `web/src/pages/connected/start/rows.ts` | +379 −0 | L1-379 |
| added | `web/src/pages/connected/start/segmentChoice.test.tsx` | +156 −0 | L1-156 |
| added | `web/src/pages/connected/start/standingPortfolios.ensure.test.tsx` | +146 −0 | L1-146 |
| added | `web/src/pages/connected/start/standingPortfoliosModel.ts` | +221 −0 | L1-221 |
| added | `web/src/pages/connected/start/testControls.ts` | +62 −0 | L1-62 |
| added | `web/src/pages/connected/start/valuation.test.ts` | +79 −0 | L1-79 |
| added | `web/src/pages/connected/start/valuation.ts` | +230 −0 | L1-230 |
| added | `web/src/pages/connected/startAction.ts` | +22 −0 | L1-22 |
| added | `web/src/pages/connected/useResource.test.ts` | +221 −0 | L1-221 |
| added | `web/src/pages/connected/useResource.ts` | +77 −0 | L1-77 |
| added | `web/src/pages/connected/visuals/ChartQualifications.test.tsx` | +74 −0 | L1-74 |
| added | `web/src/pages/connected/visuals/ChartQualifications.tsx` | +40 −0 | L1-40 |
| added | `web/src/pages/connected/visuals/EdgeMap.tsx` | +216 −0 | L1-216 |
| added | `web/src/pages/connected/visuals/EventAxis.tsx` | +785 −0 | L1-785 |
| added | `web/src/pages/connected/visuals/EventLane.fixture.ts` | +213 −0 | L1-213 |
| added | `web/src/pages/connected/visuals/EventLane.test.tsx` | +345 −0 | L1-345 |
| added | `web/src/pages/connected/visuals/EventLane.tsx` | +544 −0 | L1-544 |
| added | `web/src/pages/connected/visuals/ForecastGrid.test.tsx` | +199 −0 | L1-199 |
| added | `web/src/pages/connected/visuals/ForecastGrid.tsx` | +501 −0 | L1-501 |
| added | `web/src/pages/connected/visuals/ForecastPath.reasons.test.tsx` | +242 −0 | L1-242 |
| added | `web/src/pages/connected/visuals/ForecastPath.test.tsx` | +700 −0 | L1-700 |
| added | `web/src/pages/connected/visuals/ForecastPath.tsx` | +1408 −0 | L1-1408 |
| added | `web/src/pages/connected/visuals/ForecastStatement.test.tsx` | +882 −0 | L1-882 |
| added | `web/src/pages/connected/visuals/ForecastStatement.tsx` | +528 −0 | L1-528 |
| added | `web/src/pages/connected/visuals/ForecastTable.reader-text.test.tsx` | +69 −0 | L1-69 |
| added | `web/src/pages/connected/visuals/ForecastTable.reasons.test.tsx` | +42 −0 | L1-42 |
| added | `web/src/pages/connected/visuals/ForecastTable.test.tsx` | +286 −0 | L1-286 |
| added | `web/src/pages/connected/visuals/ForecastTable.tsx` | +494 −0 | L1-494 |
| added | `web/src/pages/connected/visuals/LegacyForecast.axes.test.tsx` | +136 −0 | L1-136 |
| added | `web/src/pages/connected/visuals/LegacyForecast.finalAuditUnits.test.tsx` | +32 −0 | L1-32 |
| added | `web/src/pages/connected/visuals/LegacyForecast.periods.test.tsx` | +137 −0 | L1-137 |
| added | `web/src/pages/connected/visuals/LegacyForecast.reader-text.test.tsx` | +66 −0 | L1-66 |
| added | `web/src/pages/connected/visuals/LegacyForecast.reasons.test.tsx` | +44 −0 | L1-44 |
| added | `web/src/pages/connected/visuals/LegacyForecast.test.tsx` | +812 −0 | L1-812 |
| added | `web/src/pages/connected/visuals/LegacyForecast.tsx` | +1121 −0 | L1-1121 |
| added | `web/src/pages/connected/visuals/LegacyVisuals.basisFailed.test.tsx` | +59 −0 | L1-59 |
| added | `web/src/pages/connected/visuals/LegacyVisuals.test.tsx` | +678 −0 | L1-678 |
| added | `web/src/pages/connected/visuals/LegacyVisuals.values.test.tsx` | +235 −0 | L1-235 |
| added | `web/src/pages/connected/visuals/PortfolioLimits.test.tsx` | +87 −0 | L1-87 |
| added | `web/src/pages/connected/visuals/PortfolioLimits.tsx` | +117 −0 | L1-117 |
| added | `web/src/pages/connected/visuals/chartTableUnits.test.tsx` | +71 −0 | L1-71 |
| added | `web/src/pages/connected/visuals/charts.commaScope.test.tsx` | +163 −0 | L1-163 |
| added | `web/src/pages/connected/visuals/charts.decimalColumn.test.tsx` | +186 −0 | L1-186 |
| added | `web/src/pages/connected/visuals/charts.periodOrder.test.tsx` | +82 −0 | L1-82 |
| added | `web/src/pages/connected/visuals/charts.recoveryUnit.test.tsx` | +49 −0 | L1-49 |
| added | `web/src/pages/connected/visuals/charts.stackComma.test.tsx` | +81 −0 | L1-81 |
| added | `web/src/pages/connected/visuals/charts.tsx` | +597 −0 | L1-597 |
| added | `web/src/pages/connected/visuals/charts.waterfallExact.test.ts` | +43 −0 | L1-43 |
| added | `web/src/pages/connected/visuals/drawnQualifications.citations.test.ts` | +128 −0 | L1-128 |
| added | `web/src/pages/connected/visuals/drawnQualifications.test.ts` | +40 −0 | L1-40 |
| added | `web/src/pages/connected/visuals/drawnQualifications.ts` | +164 −0 | L1-164 |
| added | `web/src/pages/connected/visuals/finalAudit.test.tsx` | +147 −0 | L1-147 |
| added | `web/src/pages/connected/visuals/index.tsx` | +252 −0 | L1-252 |
| added | `web/src/pages/connected/visuals/scenarioPeriods.test.ts` | +214 −0 | L1-214 |
| added | `web/src/pages/connected/visuals/scenarioPeriods.ts` | +313 −0 | L1-313 |
| added | `web/src/pages/connected/visuals/signal/Sparkline.test.tsx` | +134 −0 | L1-134 |
| added | `web/src/pages/connected/visuals/signal/Sparkline.tsx` | +254 −0 | L1-254 |
| added | `web/src/pages/connected/visuals/signal/scales.test.ts` | +63 −0 | L1-63 |
| added | `web/src/pages/connected/visuals/signal/scales.ts` | +66 −0 | L1-66 |
| added | `web/src/pages/connected/visuals/useForecastWidth.test.tsx` | +64 −0 | L1-64 |
| added | `web/src/pages/connected/visuals/useForecastWidth.ts` | +20 −0 | L1-20 |
| added | `web/src/pages/connected/visuals/visualData.amount.test.ts` | +158 −0 | L1-158 |
| added | `web/src/pages/connected/visuals/visualData.chartTable.test.ts` | +115 −0 | L1-115 |
| added | `web/src/pages/connected/visuals/visualData.moduleCode.test.ts` | +31 −0 | L1-31 |
| added | `web/src/pages/connected/visuals/visualData.test.ts` | +94 −0 | L1-94 |
| added | `web/src/pages/connected/visuals/visualData.ts` | +267 −0 | L1-267 |
| added | `web/src/pages/library/Changes.test.tsx` | +444 −0 | L1-444 |
| added | `web/src/pages/library/Changes.tsx` | +173 −0 | L1-173 |
| added | `web/src/pages/library/Evidence.heldModule.test.tsx` | +173 −0 | L1-173 |
| added | `web/src/pages/library/Evidence.reviewTails.test.tsx` | +87 −0 | L1-87 |
| added | `web/src/pages/library/Evidence.test.tsx` | +483 −0 | L1-483 |
| added | `web/src/pages/library/Evidence.tsx` | +173 −0 | L1-173 |
| added | `web/src/pages/library/EvidenceAddress.test.tsx` | +124 −0 | L1-124 |
| added | `web/src/pages/library/EvidenceGaps.test.tsx` | +407 −0 | L1-407 |
| added | `web/src/pages/library/EvidenceGaps.tsx` | +180 −0 | L1-180 |
| added | `web/src/pages/library/EvidenceJump.test.tsx` | +298 −0 | L1-298 |
| added | `web/src/pages/library/EvidenceRecord.moduleFilter.test.tsx` | +176 −0 | L1-176 |
| added | `web/src/pages/library/EvidenceRecord.test.tsx` | +289 −0 | L1-289 |
| added | `web/src/pages/library/EvidenceRecord.tsx` | +262 −0 | L1-262 |
| added | `web/src/pages/library/EvidenceSources.tsx` | +71 −0 | L1-71 |
| added | `web/src/pages/library/EvidenceSummary.tsx` | +84 −0 | L1-84 |
| added | `web/src/pages/library/EvidenceTrace.test.tsx` | +375 −0 | L1-375 |
| added | `web/src/pages/library/EvidenceTrace.tsx` | +228 −0 | L1-228 |
| added | `web/src/pages/library/FinalAudit.test.tsx` | +145 −0 | L1-145 |
| added | `web/src/pages/library/History.runs.test.tsx` | +117 −0 | L1-117 |
| added | `web/src/pages/library/History.test.tsx` | +245 −0 | L1-245 |
| added | `web/src/pages/library/History.tsx` | +96 −0 | L1-96 |
| added | `web/src/pages/library/Home.clearFocus.test.tsx` | +67 −0 | L1-67 |
| added | `web/src/pages/library/Home.startRun.test.tsx` | +89 −0 | L1-89 |
| added | `web/src/pages/library/Home.test.tsx` | +618 −0 | L1-618 |
| added | `web/src/pages/library/Home.tsx` | +251 −0 | L1-251 |
| added | `web/src/pages/library/Module.limitationsOrder.test.tsx` | +94 −0 | L1-94 |
| added | `web/src/pages/library/Module.search.test.tsx` | +114 −0 | L1-114 |
| added | `web/src/pages/library/Module.test.tsx` | +1715 −0 | L1-1715 |
| added | `web/src/pages/library/Module.tsx` | +275 −0 | L1-275 |
| added | `web/src/pages/library/ModuleItems.test.tsx` | +37 −0 | L1-37 |
| added | `web/src/pages/library/Overview.dateTrace.test.tsx` | +73 −0 | L1-73 |
| added | `web/src/pages/library/Overview.qualifier.test.tsx` | +48 −0 | L1-48 |
| added | `web/src/pages/library/Overview.test.tsx` | +685 −0 | L1-685 |
| added | `web/src/pages/library/Overview.tsx` | +108 −0 | L1-108 |
| added | `web/src/pages/library/RunFrame.test.tsx` | +469 −0 | L1-469 |
| added | `web/src/pages/library/fixtureAgreement.test.ts` | +368 −0 | L1-368 |
| added | `web/src/pages/library/fixtureFinalAudit.test.tsx` | +220 −0 | L1-220 |
| added | `web/src/pages/library/headingLevel.test.tsx` | +51 −0 | L1-51 |
| added | `web/src/pages/library/parts/BottomLine.tsx` | +57 −0 | L1-57 |
| added | `web/src/pages/library/parts/CellValue.tsx` | +42 −0 | L1-42 |
| added | `web/src/pages/library/parts/ChangeCard.missingTrace.test.tsx` | +68 −0 | L1-68 |
| added | `web/src/pages/library/parts/ChangeCard.tsx` | +70 −0 | L1-70 |
| added | `web/src/pages/library/parts/ChangeViewNote.tsx` | +30 −0 | L1-30 |
| added | `web/src/pages/library/parts/ChangesTable.columns.test.tsx` | +131 −0 | L1-131 |
| added | `web/src/pages/library/parts/ChangesTable.tsx` | +57 −0 | L1-57 |
| added | `web/src/pages/library/parts/ChartTableBlock.tsx` | +44 −0 | L1-44 |
| added | `web/src/pages/library/parts/CopyToast.test.tsx` | +39 −0 | L1-39 |
| added | `web/src/pages/library/parts/CopyToast.tsx` | +92 −0 | L1-92 |
| added | `web/src/pages/library/parts/DerivationTree.tsx` | +92 −0 | L1-92 |
| added | `web/src/pages/library/parts/DirectionMark.tsx` | +11 −0 | L1-11 |
| added | `web/src/pages/library/parts/DownloadButton.tsx` | +49 −0 | L1-49 |
| added | `web/src/pages/library/parts/EdgesBlock.tsx` | +33 −0 | L1-33 |
| added | `web/src/pages/library/parts/EvidenceFrame.tsx` | +77 −0 | L1-77 |
| added | `web/src/pages/library/parts/FactsBlock.tsx` | +51 −0 | L1-51 |
| added | `web/src/pages/library/parts/FilterBar.test.tsx` | +30 −0 | L1-30 |
| added | `web/src/pages/library/parts/FilterBar.tsx` | +118 −0 | L1-118 |
| added | `web/src/pages/library/parts/Findings.tsx` | +33 −0 | L1-33 |
| added | `web/src/pages/library/parts/GapBlock.tsx` | +13 −0 | L1-13 |
| added | `web/src/pages/library/parts/GapText.tsx` | +15 −0 | L1-15 |
| added | `web/src/pages/library/parts/InlineCell.tsx` | +17 −0 | L1-17 |
| added | `web/src/pages/library/parts/IssuerCard.tsx` | +75 −0 | L1-75 |
| added | `web/src/pages/library/parts/IssuerList.tsx` | +218 −0 | L1-218 |
| added | `web/src/pages/library/parts/JumpMenu.tsx` | +198 −0 | L1-198 |
| added | `web/src/pages/library/parts/LibraryPage.absent.test.tsx` | +71 −0 | L1-71 |
| added | `web/src/pages/library/parts/LibraryPage.tsx` | +70 −0 | L1-70 |
| added | `web/src/pages/library/parts/Limitations.narrow.test.tsx` | +69 −0 | L1-69 |
| added | `web/src/pages/library/parts/Limitations.tsx` | +87 −0 | L1-87 |
| added | `web/src/pages/library/parts/MatrixBlock.rowTraces.test.tsx` | +101 −0 | L1-101 |
| added | `web/src/pages/library/parts/MatrixBlock.tsx` | +35 −0 | L1-35 |
| added | `web/src/pages/library/parts/Measure.tsx` | +39 −0 | L1-39 |
| added | `web/src/pages/library/parts/MeasuresBlock.tsx` | +16 −0 | L1-16 |
| added | `web/src/pages/library/parts/MetricTile.traced.test.tsx` | +35 −0 | L1-35 |
| added | `web/src/pages/library/parts/MetricTile.tsx` | +39 −0 | L1-39 |
| added | `web/src/pages/library/parts/MetricTile.yearChange.test.tsx` | +55 −0 | L1-55 |
| added | `web/src/pages/library/parts/MetricsBlock.tsx` | +16 −0 | L1-16 |
| added | `web/src/pages/library/parts/ModuleFilter.clearFocus.test.tsx` | +61 −0 | L1-61 |
| added | `web/src/pages/library/parts/ModuleFilter.tsx` | +70 −0 | L1-70 |
| added | `web/src/pages/library/parts/ModuleItems.tsx` | +82 −0 | L1-82 |
| added | `web/src/pages/library/parts/ModuleNav.compact.test.tsx` | +199 −0 | L1-199 |
| added | `web/src/pages/library/parts/ModuleNav.tsx` | +598 −0 | L1-598 |
| added | `web/src/pages/library/parts/NotHeld.tsx` | +44 −0 | L1-44 |
| added | `web/src/pages/library/parts/PageTitle.tsx` | +21 −0 | L1-21 |
| added | `web/src/pages/library/parts/QuestionsBlock.tsx` | +59 −0 | L1-59 |
| added | `web/src/pages/library/parts/Readers.tsx` | +32 −0 | L1-32 |
| added | `web/src/pages/library/parts/Records.tsx` | +109 −0 | L1-109 |
| added | `web/src/pages/library/parts/RegisterPage.tsx` | +59 −0 | L1-59 |
| added | `web/src/pages/library/parts/RegisterTable.tsx` | +180 −0 | L1-180 |
| added | `web/src/pages/library/parts/ResponsiveReading.test.tsx` | +27 −0 | L1-27 |
| added | `web/src/pages/library/parts/RunContext.ts` | +10 −0 | L1-10 |
| added | `web/src/pages/library/parts/RunFeed.tsx` | +81 −0 | L1-81 |
| added | `web/src/pages/library/parts/RunFrame.evidenceSwitch.test.tsx` | +47 −0 | L1-47 |
| added | `web/src/pages/library/parts/RunFrame.forecastReason.test.tsx` | +50 −0 | L1-50 |
| added | `web/src/pages/library/parts/RunFrame.tsx` | +377 −0 | L1-377 |
| added | `web/src/pages/library/parts/Section.tsx` | +68 −0 | L1-68 |
| added | `web/src/pages/library/parts/Snippet.tsx` | +48 −0 | L1-48 |
| added | `web/src/pages/library/parts/SourceFileRow.tsx` | +50 −0 | L1-50 |
| added | `web/src/pages/library/parts/SourcesSwitch.tsx` | +49 −0 | L1-49 |
| added | `web/src/pages/library/parts/StageNav.test.tsx` | +267 −0 | L1-267 |
| added | `web/src/pages/library/parts/StatementBlock.missing.test.tsx` | +114 −0 | L1-114 |
| added | `web/src/pages/library/parts/StatementBlock.tsx` | +99 −0 | L1-99 |
| added | `web/src/pages/library/parts/StatusBlock.tsx` | +87 −0 | L1-87 |
| added | `web/src/pages/library/parts/TableCard.tsx` | +78 −0 | L1-78 |
| added | `web/src/pages/library/parts/TraceCitations.ts` | +19 −0 | L1-19 |
| added | `web/src/pages/library/parts/TraceControl.missing.test.tsx` | +98 −0 | L1-98 |
| added | `web/src/pages/library/parts/TraceControl.tsx` | +92 −0 | L1-92 |
| added | `web/src/pages/library/parts/TraceDrawer.citations.test.tsx` | +140 −0 | L1-140 |
| added | `web/src/pages/library/parts/TraceDrawer.tsx` | +94 −0 | L1-94 |
| added | `web/src/pages/library/parts/TraceParts.test.tsx` | +170 −0 | L1-170 |
| added | `web/src/pages/library/parts/TraceParts.tsx` | +224 −0 | L1-224 |
| added | `web/src/pages/library/parts/TraceReadable.test.tsx` | +86 −0 | L1-86 |
| added | `web/src/pages/library/parts/WatchBlock.tsx` | +81 −0 | L1-81 |
| added | `web/src/pages/library/parts/chartCell.ts` | +18 −0 | L1-18 |
| added | `web/src/pages/library/parts/chartTableStyle.ts` | +50 −0 | L1-50 |
| added | `web/src/pages/library/parts/heading.ts` | +8 −0 | L1-8 |
| added | `web/src/pages/library/parts/links.ts` | +47 −0 | L1-47 |
| added | `web/src/pages/library/parts/recordNav.test.ts` | +37 −0 | L1-37 |
| added | `web/src/pages/library/parts/recordNav.ts` | +30 −0 | L1-30 |
| added | `web/src/pages/library/read.dateTrace.test.ts` | +86 −0 | L1-86 |
| added | `web/src/pages/library/read.finalAudit.test.ts` | +66 −0 | L1-66 |
| added | `web/src/pages/library/read.test.ts` | +2207 −0 | L1-2207 |
| added | `web/src/pages/library/read.ts` | +2247 −0 | L1-2247 |
| added | `web/src/pages/library/readEvidence.test.ts` | +749 −0 | L1-749 |
| added | `web/src/pages/library/readJump.test.ts` | +109 −0 | L1-109 |
| added | `web/src/pages/library/readRecord.test.ts` | +222 −0 | L1-222 |
| added | `web/src/pages/library/readWbr.test.ts` | +184 −0 | L1-184 |
| added | `web/src/pages/library/routes.test.tsx` | +132 −0 | L1-132 |
| added | `web/src/pages/library/routes.tsx` | +164 −0 | L1-164 |
| added | `web/src/pages/library/slice.ts` | +692 −0 | L1-692 |
| added | `web/src/pages/model/AnalysisPage.test.tsx` | +470 −0 | L1-470 |
| added | `web/src/pages/model/AnalysisPage.tsx` | +147 −0 | L1-147 |
| added | `web/src/pages/model/ForecastPage.noForecast.test.tsx` | +52 −0 | L1-52 |
| added | `web/src/pages/model/ForecastPage.test.tsx` | +562 −0 | L1-562 |
| added | `web/src/pages/model/ForecastPage.tsx` | +91 −0 | L1-91 |
| added | `web/src/pages/model/FrontPage.test.tsx` | +243 −0 | L1-243 |
| added | `web/src/pages/model/FrontPage.tsx` | +89 −0 | L1-89 |
| added | `web/src/pages/model/LimitationsPage.test.tsx` | +308 −0 | L1-308 |
| added | `web/src/pages/model/LimitationsPage.tsx` | +74 −0 | L1-74 |
| added | `web/src/pages/model/PortfolioFitPage.test.tsx` | +497 −0 | L1-497 |
| added | `web/src/pages/model/PortfolioFitPage.tsx` | +68 −0 | L1-68 |
| added | `web/src/pages/model/RunsIndexPage.designReference.test.tsx` | +69 −0 | L1-69 |
| added | `web/src/pages/model/RunsIndexPage.empty.test.tsx` | +13 −0 | L1-13 |
| added | `web/src/pages/model/RunsIndexPage.plainRow.test.tsx` | +48 −0 | L1-48 |
| added | `web/src/pages/model/RunsIndexPage.test.tsx` | +148 −0 | L1-148 |
| added | `web/src/pages/model/RunsIndexPage.tsx` | +80 −0 | L1-80 |
| added | `web/src/pages/model/StatementsPage.test.tsx` | +540 −0 | L1-540 |
| added | `web/src/pages/model/StatementsPage.tsx` | +57 −0 | L1-57 |
| added | `web/src/pages/model/StatementsSections.test.tsx` | +473 −0 | L1-473 |
| added | `web/src/pages/model/case-choice.test.tsx` | +64 −0 | L1-64 |
| added | `web/src/pages/model/chart-row-traces.test.tsx` | +92 −0 | L1-92 |
| added | `web/src/pages/model/fixtureFinalAudit.test.ts` | +54 −0 | L1-54 |
| added | `web/src/pages/model/one-case.test.tsx` | +125 −0 | L1-125 |
| added | `web/src/pages/model/parts/Banner.tsx` | +28 −0 | L1-28 |
| added | `web/src/pages/model/parts/CaseCards.tsx` | +101 −0 | L1-101 |
| added | `web/src/pages/model/parts/Collapsible.tsx` | +31 −0 | L1-31 |
| added | `web/src/pages/model/parts/DetailsList.tsx` | +25 −0 | L1-25 |
| added | `web/src/pages/model/parts/Item.tsx` | +59 −0 | L1-59 |
| added | `web/src/pages/model/parts/ListPanel.tsx` | +37 −0 | L1-37 |
| added | `web/src/pages/model/parts/MetricTile.tap.test.tsx` | +53 −0 | L1-53 |
| added | `web/src/pages/model/parts/MetricTile.tsx` | +59 −0 | L1-59 |
| added | `web/src/pages/model/parts/ModelShell.designReference.test.tsx` | +80 −0 | L1-80 |
| added | `web/src/pages/model/parts/ModelShell.noForecast.test.tsx` | +115 −0 | L1-115 |
| added | `web/src/pages/model/parts/ModelShell.tsx` | +148 −0 | L1-148 |
| added | `web/src/pages/model/parts/Passage.tsx` | +52 −0 | L1-52 |
| added | `web/src/pages/model/parts/PublishedModel.tsx` | +31 −0 | L1-31 |
| added | `web/src/pages/model/parts/RunPage.plainNotice.test.tsx` | +74 −0 | L1-74 |
| added | `web/src/pages/model/parts/RunPage.test.tsx` | +128 −0 | L1-128 |
| added | `web/src/pages/model/parts/RunPage.tsx` | +82 −0 | L1-82 |
| added | `web/src/pages/model/parts/SectionIndex.tsx` | +51 −0 | L1-51 |
| added | `web/src/pages/model/parts/ShowSources.test.tsx` | +15 −0 | L1-15 |
| added | `web/src/pages/model/parts/ShowSources.tsx` | +59 −0 | L1-59 |
| added | `web/src/pages/model/parts/Stat.tsx` | +35 −0 | L1-35 |
| added | `web/src/pages/model/parts/StatementTable.narrow.test.tsx` | +29 −0 | L1-29 |
| added | `web/src/pages/model/parts/StatementTable.negativePattern.test.tsx` | +20 −0 | L1-20 |
| added | `web/src/pages/model/parts/StatementTable.tap.test.tsx` | +47 −0 | L1-47 |
| added | `web/src/pages/model/parts/StatementTable.tsx` | +340 −0 | L1-340 |
| added | `web/src/pages/model/parts/TraceControl.drawer.test.tsx` | +98 −0 | L1-98 |
| added | `web/src/pages/model/parts/TraceControl.test.tsx` | +42 −0 | L1-42 |
| added | `web/src/pages/model/parts/TraceControl.tsx` | +83 −0 | L1-83 |
| added | `web/src/pages/model/parts/useCaseChoice.ts` | +31 −0 | L1-31 |
| added | `web/src/pages/model/routes.tsx` | +79 −0 | L1-79 |
| added | `web/src/pages/model/runAddress.ts` | +4 −0 | L1-4 |
| added | `web/src/pages/model/sections/AnalysisCharts.tsx` | +68 −0 | L1-68 |
| added | `web/src/pages/model/sections/Bridges.tsx` | +43 −0 | L1-43 |
| added | `web/src/pages/model/sections/CaseComparison.tsx` | +46 −0 | L1-46 |
| added | `web/src/pages/model/sections/ColumnsCard.tsx` | +30 −0 | L1-30 |
| added | `web/src/pages/model/sections/DebtSection.tsx` | +35 −0 | L1-35 |
| added | `web/src/pages/model/sections/ForecastCharts.tsx` | +97 −0 | L1-97 |
| added | `web/src/pages/model/sections/PortfolioCharts.tsx` | +129 −0 | L1-129 |
| added | `web/src/pages/model/sections/RecoverySection.tsx` | +35 −0 | L1-35 |
| added | `web/src/pages/model/sections/shared.tsx` | +80 −0 | L1-80 |
| added | `web/src/pages/model/slice/read-analysis.test.ts` | +313 −0 | L1-313 |
| added | `web/src/pages/model/slice/read-analysis.ts` | +200 −0 | L1-200 |
| added | `web/src/pages/model/slice/read-forecast.test.ts` | +506 −0 | L1-506 |
| added | `web/src/pages/model/slice/read-forecast.ts` | +310 −0 | L1-310 |
| added | `web/src/pages/model/slice/read-portfolio.test.ts` | +438 −0 | L1-438 |
| added | `web/src/pages/model/slice/read-portfolio.ts` | +273 −0 | L1-273 |
| added | `web/src/pages/model/slice/read-sections.test.ts` | +475 −0 | L1-475 |
| added | `web/src/pages/model/slice/read-sections.ts` | +330 −0 | L1-330 |
| added | `web/src/pages/model/slice/read-sections.zero.test.ts` | +22 −0 | L1-22 |
| added | `web/src/pages/model/slice/read.noForecast.test.ts` | +70 −0 | L1-70 |
| added | `web/src/pages/model/slice/read.test.ts` | +800 −0 | L1-800 |
| added | `web/src/pages/model/slice/read.ts` | +395 −0 | L1-395 |
| added | `web/src/pages/model/slice/reader-fidelity.test.ts` | +137 −0 | L1-137 |
| added | `web/src/pages/model/slice/reader-kit.ts` | +246 −0 | L1-246 |
| added | `web/src/pages/model/slice/test-fixture.ts` | +39 −0 | L1-39 |
| added | `web/src/pages/model/slice/types.ts` | +456 −0 | L1-456 |
| added | `web/src/pages/route-match.ts` | +43 −0 | L1-43 |
| added | `web/src/pages/route-table.test.ts` | +187 −0 | L1-187 |
| added | `web/src/pages/route-table.ts` | +89 −0 | L1-89 |
| added | `web/src/pages/run/FinalAudit.test.tsx` | +52 −0 | L1-52 |
| added | `web/src/pages/run/TextLink.tsx` | +33 −0 | L1-33 |
| added | `web/src/pages/run/activity/ActivityEnded.test.tsx` | +180 −0 | L1-180 |
| added | `web/src/pages/run/activity/ActivityMore.test.tsx` | +212 −0 | L1-212 |
| added | `web/src/pages/run/activity/ActivityPage.labelWrap.test.tsx` | +44 −0 | L1-44 |
| added | `web/src/pages/run/activity/ActivityPage.runsIndex.test.tsx` | +186 −0 | L1-186 |
| added | `web/src/pages/run/activity/ActivityPage.test.tsx` | +238 −0 | L1-238 |
| added | `web/src/pages/run/activity/ActivityPage.tsx` | +318 −0 | L1-318 |
| added | `web/src/pages/run/activity/Feed.tsx` | +145 −0 | L1-145 |
| added | `web/src/pages/run/activity/ModuleSteps.tsx` | +170 −0 | L1-170 |
| added | `web/src/pages/run/activity/RunAlert.tsx` | +64 −0 | L1-64 |
| added | `web/src/pages/run/activity/Summary.test.tsx` | +21 −0 | L1-21 |
| added | `web/src/pages/run/activity/Summary.tsx` | +60 −0 | L1-60 |
| added | `web/src/pages/run/activity/activity.css` | +29 −0 | L1-29 |
| added | `web/src/pages/run/reasons.ts` | +3 −0 | L1-3 |
| added | `web/src/pages/run/routes.firstDraft.test.tsx` | +64 −0 | L1-64 |
| added | `web/src/pages/run/routes.tsx` | +88 −0 | L1-88 |
| added | `web/src/pages/run/slice-activity.ts` | +211 −0 | L1-211 |
| added | `web/src/pages/run/slice-read.ts` | +96 −0 | L1-96 |
| added | `web/src/pages/run/slice-start.ts` | +183 −0 | L1-183 |
| added | `web/src/pages/run/slice.test.ts` | +868 −0 | L1-868 |
| added | `web/src/pages/run/slice.ts` | +71 −0 | L1-71 |
| added | `web/src/pages/run/start/Confirm.tsx` | +30 −0 | L1-30 |
| added | `web/src/pages/run/start/Context.tsx` | +35 −0 | L1-35 |
| added | `web/src/pages/run/start/DetailsList.tsx` | +22 −0 | L1-22 |
| added | `web/src/pages/run/start/Documents.test.tsx` | +179 −0 | L1-179 |
| added | `web/src/pages/run/start/Documents.tsx` | +153 −0 | L1-153 |
| added | `web/src/pages/run/start/Purpose.cards.test.tsx` | +131 −0 | L1-131 |
| added | `web/src/pages/run/start/Purpose.focusRing.test.tsx` | +47 −0 | L1-47 |
| added | `web/src/pages/run/start/Purpose.tsx` | +161 −0 | L1-161 |
| added | `web/src/pages/run/start/Readiness.tsx` | +52 −0 | L1-52 |
| added | `web/src/pages/run/start/Start.savedExample.test.tsx` | +60 −0 | L1-60 |
| added | `web/src/pages/run/start/Start.test.tsx` | +241 −0 | L1-241 |
| added | `web/src/pages/run/start/Start.tsx` | +189 −0 | L1-189 |
| added | `web/src/pages/run/start/StartPage.test.tsx` | +294 −0 | L1-294 |
| added | `web/src/pages/run/start/StartPage.tsx` | +131 −0 | L1-131 |
| added | `web/src/pages/run/start/Started.focus.test.tsx` | +63 −0 | L1-63 |
| added | `web/src/pages/run/start/Started.tsx` | +50 −0 | L1-50 |
| added | `web/src/pages/run/start/Stepper.test.tsx` | +47 −0 | L1-47 |
| added | `web/src/pages/run/start/Stepper.tsx` | +112 −0 | L1-112 |
| added | `web/src/pages/run/start/Steps.test.tsx` | +215 −0 | L1-215 |
| added | `web/src/pages/run/test-helpers.tsx` | +33 −0 | L1-33 |
| added | `web/src/pages/signal/ChannelPanel.tsx` | +81 −0 | L1-81 |
| added | `web/src/pages/signal/DigestCard.tsx` | +68 −0 | L1-68 |
| added | `web/src/pages/signal/DigestPage.tsx` | +282 −0 | L1-282 |
| added | `web/src/pages/signal/FeedControls.tsx` | +148 −0 | L1-148 |
| added | `web/src/pages/signal/FeedPage.tsx` | +592 −0 | L1-592 |
| added | `web/src/pages/signal/FeedStates.tsx` | +163 −0 | L1-163 |
| added | `web/src/pages/signal/GroupPage.tsx` | +312 −0 | L1-312 |
| added | `web/src/pages/signal/SettingsPage.tsx` | +309 −0 | L1-309 |
| added | `web/src/pages/signal/ShareDialog.tsx` | +144 −0 | L1-144 |
| added | `web/src/pages/signal/SignalFrame.tsx` | +511 −0 | L1-511 |
| added | `web/src/pages/signal/SignalPage.tsx` | +573 −0 | L1-573 |
| added | `web/src/pages/signal/StoryCard.tsx` | +425 −0 | L1-425 |
| added | `web/src/pages/signal/ThreadPanel.tsx` | +578 −0 | L1-578 |
| added | `web/src/pages/signal/actions.ts` | +69 −0 | L1-69 |
| added | `web/src/pages/signal/ai-cost.test.tsx` | +137 −0 | L1-137 |
| added | `web/src/pages/signal/ai-marks.test.tsx` | +101 −0 | L1-101 |
| added | `web/src/pages/signal/ai-settings-slice.test.ts` | +219 −0 | L1-219 |
| added | `web/src/pages/signal/choices.ts` | +62 −0 | L1-62 |
| added | `web/src/pages/signal/controls.test.tsx` | +418 −0 | L1-418 |
| added | `web/src/pages/signal/counts-slice.test.ts` | +104 −0 | L1-104 |
| added | `web/src/pages/signal/design.test.tsx` | +208 −0 | L1-208 |
| added | `web/src/pages/signal/digest.test.tsx` | +361 −0 | L1-361 |
| added | `web/src/pages/signal/digests-slice.test.ts` | +228 −0 | L1-228 |
| added | `web/src/pages/signal/facts.test.tsx` | +61 −0 | L1-61 |
| added | `web/src/pages/signal/feed.test.tsx` | +229 −0 | L1-229 |
| added | `web/src/pages/signal/feedstates.test.tsx` | +355 −0 | L1-355 |
| added | `web/src/pages/signal/frame.test.tsx` | +351 −0 | L1-351 |
| added | `web/src/pages/signal/group.test.tsx` | +365 −0 | L1-365 |
| added | `web/src/pages/signal/groups-slice.test.ts` | +254 −0 | L1-254 |
| added | `web/src/pages/signal/id-rules.test.ts` | +210 −0 | L1-210 |
| added | `web/src/pages/signal/issuers-slice.test.ts` | +480 −0 | L1-480 |
| added | `web/src/pages/signal/issuers.test.tsx` | +643 −0 | L1-643 |
| added | `web/src/pages/signal/kinds.test.tsx` | +239 −0 | L1-239 |
| added | `web/src/pages/signal/live/SignalLive.test.tsx` | +841 −0 | L1-841 |
| added | `web/src/pages/signal/live/SignalLive.tsx` | +166 −0 | L1-166 |
| added | `web/src/pages/signal/live/admin-settings.test.tsx` | +267 −0 | L1-267 |
| added | `web/src/pages/signal/live/group-settings.test.tsx` | +591 −0 | L1-591 |
| added | `web/src/pages/signal/live/hold.test.ts` | +467 −0 | L1-467 |
| added | `web/src/pages/signal/live/hold.ts` | +146 −0 | L1-146 |
| added | `web/src/pages/signal/live/issuers.test.tsx` | +557 −0 | L1-557 |
| added | `web/src/pages/signal/live/libraryBridge.test.tsx` | +367 −0 | L1-367 |
| added | `web/src/pages/signal/live/libraryBridge.tsx` | +363 −0 | L1-363 |
| added | `web/src/pages/signal/live/logos.test.tsx` | +828 −0 | L1-828 |
| added | `web/src/pages/signal/live/logos.ts` | +143 −0 | L1-143 |
| added | `web/src/pages/signal/live/own-comments.test.tsx` | +375 −0 | L1-375 |
| added | `web/src/pages/signal/live/pending-sources.test.tsx` | +124 −0 | L1-124 |
| added | `web/src/pages/signal/live/place.ts` | +56 −0 | L1-56 |
| added | `web/src/pages/signal/live/review-attach-story.test.tsx` | +50 −0 | L1-50 |
| added | `web/src/pages/signal/live/review-comment-draft.test.tsx` | +103 −0 | L1-103 |
| added | `web/src/pages/signal/live/review-dismissed-form.test.tsx` | +53 −0 | L1-53 |
| added | `web/src/pages/signal/live/review-edit-refresh.test.tsx` | +224 −0 | L1-224 |
| added | `web/src/pages/signal/live/s22-1-1.test.tsx` | +32 −0 | L1-32 |
| added | `web/src/pages/signal/live/s22-1-2.test.tsx` | +32 −0 | L1-32 |
| added | `web/src/pages/signal/live/s22-1-3.test.tsx` | +30 −0 | L1-30 |
| added | `web/src/pages/signal/live/s22-1-4.test.tsx` | +33 −0 | L1-33 |
| added | `web/src/pages/signal/live/sample.test.ts` | +184 −0 | L1-184 |
| added | `web/src/pages/signal/live/screens.test.tsx` | +130 −0 | L1-130 |
| added | `web/src/pages/signal/live/service.ts` | +185 −0 | L1-185 |
| added | `web/src/pages/signal/live/snapshot.format2.sample.json` | +1607 −0 | L1-1607 |
| added | `web/src/pages/signal/live/snapshot.sample.json` | +1113 −0 | L1-1113 |
| added | `web/src/pages/signal/live/staleRead.s22-2-1.test.tsx` | +90 −0 | L1-90 |
| added | `web/src/pages/signal/live/staleRead.s22-2-2.test.tsx` | +46 −0 | L1-46 |
| added | `web/src/pages/signal/live/sweep-digest-tab.test.tsx` | +210 −0 | L1-210 |
| added | `web/src/pages/signal/live/test-helpers.tsx` | +152 −0 | L1-152 |
| added | `web/src/pages/signal/live/useLiveSignal.ts` | +228 −0 | L1-228 |
| added | `web/src/pages/signal/live/writes.test.tsx` | +879 −0 | L1-879 |
| added | `web/src/pages/signal/logo-data.ts` | +35 −0 | L1-35 |
| added | `web/src/pages/signal/logos.test.tsx` | +301 −0 | L1-301 |
| added | `web/src/pages/signal/logos.ts` | +64 −0 | L1-64 |
| added | `web/src/pages/signal/messages.test.tsx` | +229 −0 | L1-229 |
| added | `web/src/pages/signal/name.test.tsx` | +29 −0 | L1-29 |
| added | `web/src/pages/signal/narrow.test.tsx` | +368 −0 | L1-368 |
| added | `web/src/pages/signal/optional-slice.test.ts` | +202 −0 | L1-202 |
| added | `web/src/pages/signal/parts/Announcement.tsx` | +34 −0 | L1-34 |
| added | `web/src/pages/signal/parts/ArchivedBadge.tsx` | +24 −0 | L1-24 |
| added | `web/src/pages/signal/parts/Avatar.tsx` | +61 −0 | L1-61 |
| added | `web/src/pages/signal/parts/AvatarGroup.tsx` | +39 −0 | L1-39 |
| added | `web/src/pages/signal/parts/BadgeGroup.tsx` | +29 −0 | L1-29 |
| added | `web/src/pages/signal/parts/FormDialog.tsx` | +275 −0 | L1-275 |
| added | `web/src/pages/signal/parts/FreshnessBadge.tsx` | +73 −0 | L1-73 |
| added | `web/src/pages/signal/parts/KindDot.tsx` | +66 −0 | L1-66 |
| added | `web/src/pages/signal/parts/MarketTable.tsx` | +212 −0 | L1-212 |
| added | `web/src/pages/signal/parts/MediaObject.tsx` | +32 −0 | L1-32 |
| added | `web/src/pages/signal/parts/Messages.tsx` | +483 −0 | L1-483 |
| added | `web/src/pages/signal/parts/NumberedPanel.tsx` | +40 −0 | L1-40 |
| added | `web/src/pages/signal/parts/OpenSourceButton.tsx` | +29 −0 | L1-29 |
| added | `web/src/pages/signal/parts/PageTitle.tsx` | +22 −0 | L1-22 |
| added | `web/src/pages/signal/parts/Pill.tsx` | +29 −0 | L1-29 |
| added | `web/src/pages/signal/parts/Rating.tsx` | +45 −0 | L1-45 |
| added | `web/src/pages/signal/parts/SourceLogo.tsx` | +41 −0 | L1-41 |
| added | `web/src/pages/signal/parts/StageProgress.tsx` | +42 −0 | L1-42 |
| added | `web/src/pages/signal/parts/Tags.tsx` | +34 −0 | L1-34 |
| added | `web/src/pages/signal/parts/TextArea.tsx` | +67 −0 | L1-67 |
| added | `web/src/pages/signal/parts/Toggle.tsx` | +62 −0 | L1-62 |
| added | `web/src/pages/signal/parts/WeekBars.tsx` | +43 −0 | L1-43 |
| added | `web/src/pages/signal/parts/classes.ts` | +25 −0 | L1-25 |
| added | `web/src/pages/signal/parts/focus.test.tsx` | +169 −0 | L1-169 |
| added | `web/src/pages/signal/parts/focus.ts` | +67 −0 | L1-67 |
| added | `web/src/pages/signal/parts/review-form-lifecycle.test.tsx` | +50 −0 | L1-50 |
| added | `web/src/pages/signal/parts/review-form-pending-fields.test.tsx` | +106 −0 | L1-106 |
| added | `web/src/pages/signal/parts/useWide.test.ts` | +50 −0 | L1-50 |
| added | `web/src/pages/signal/parts/useWide.ts` | +27 −0 | L1-27 |
| added | `web/src/pages/signal/reader-rules.test.ts` | +167 −0 | L1-167 |
| added | `web/src/pages/signal/routes.tsx` | +47 −0 | L1-47 |
| added | `web/src/pages/signal/save-state.test.tsx` | +56 −0 | L1-56 |
| added | `web/src/pages/signal/settings-slice.test.ts` | +173 −0 | L1-173 |
| added | `web/src/pages/signal/settings.test.tsx` | +239 −0 | L1-239 |
| added | `web/src/pages/signal/settings/AccountsSection.tsx` | +426 −0 | L1-426 |
| added | `web/src/pages/signal/settings/AiSection.tsx` | +65 −0 | L1-65 |
| added | `web/src/pages/signal/settings/DigestsSection.tsx` | +296 −0 | L1-296 |
| added | `web/src/pages/signal/settings/GroupsSection.tsx` | +399 −0 | L1-399 |
| added | `web/src/pages/signal/settings/IssuersSection.tsx` | +246 −0 | L1-246 |
| added | `web/src/pages/signal/settings/NotificationsSection.tsx` | +84 −0 | L1-84 |
| added | `web/src/pages/signal/settings/PendingSources.tsx` | +173 −0 | L1-173 |
| added | `web/src/pages/signal/settings/RulesSection.tsx` | +112 −0 | L1-112 |
| added | `web/src/pages/signal/settings/SampleReason.tsx` | +28 −0 | L1-28 |
| added | `web/src/pages/signal/settings/Section.tsx` | +42 −0 | L1-42 |
| added | `web/src/pages/signal/settings/SourcesSection.tsx` | +384 −0 | L1-384 |
| added | `web/src/pages/signal/settings/TopicsSection.tsx` | +208 −0 | L1-208 |
| added | `web/src/pages/signal/settings/accounts.test.tsx` | +273 −0 | L1-273 |
| added | `web/src/pages/signal/share.test.tsx` | +171 −0 | L1-171 |
| added | `web/src/pages/signal/shown.test.tsx` | +172 −0 | L1-172 |
| added | `web/src/pages/signal/signal-colour.test.tsx` | +173 −0 | L1-173 |
| added | `web/src/pages/signal/signal-pips.test.tsx` | +25 −0 | L1-25 |
| added | `web/src/pages/signal/slice.test.ts` | +522 −0 | L1-522 |
| added | `web/src/pages/signal/slice.ts` | +1883 −0 | L1-1883 |
| added | `web/src/pages/signal/sources-slice.test.ts` | +194 −0 | L1-194 |
| added | `web/src/pages/signal/sources.test.tsx` | +241 −0 | L1-241 |
| added | `web/src/pages/signal/states.test.tsx` | +53 −0 | L1-53 |
| added | `web/src/pages/signal/sweep-fixes.test.tsx` | +98 −0 | L1-98 |
| added | `web/src/pages/signal/tab-panels.test.tsx` | +105 −0 | L1-105 |
| added | `web/src/pages/signal/test-helpers.tsx` | +100 −0 | L1-100 |
| added | `web/src/pages/signal/thread.test.tsx` | +459 −0 | L1-459 |
| added | `web/src/pages/signal/threadOrigin.ts` | +5 −0 | L1-5 |
| added | `web/src/pages/signal/threadref-slice.test.ts` | +109 −0 | L1-109 |
| added | `web/src/pages/signal/threads-slice.test.ts` | +248 −0 | L1-248 |
| added | `web/src/pages/signal/topic-ids.test.tsx` | +68 −0 | L1-68 |
| added | `web/src/pages/signal/topics-digests.test.tsx` | +147 −0 | L1-147 |
| added | `web/src/pages/signal/viewer.ts` | +17 −0 | L1-17 |
| added | `web/src/pages/signal/wiring.test.tsx` | +44 −0 | L1-44 |
| added | `web/src/pages/signal/writes.ts` | +114 −0 | L1-114 |
| added | `web/src/pages/source.ts` | +12 −0 | L1-12 |
| added | `web/src/pages/worked-example.test.tsx` | +125 −0 | L1-125 |
| added | `web/src/react-aria-style.test.ts` | +51 −0 | L1-51 |
| added | `web/src/route.test.ts` | +44 −0 | L1-44 |
| added | `web/src/route.ts` | +17 −0 | L1-17 |
| added | `web/src/setup.ts` | +35 −0 | L1-35 |
| added | `web/src/shell/DesignReferenceNote.tsx` | +16 −0 | L1-16 |
| added | `web/src/shell/PageHeader.tsx` | +27 −0 | L1-27 |
| added | `web/src/shell/Shell.finalAudit.test.tsx` | +27 −0 | L1-27 |
| added | `web/src/shell/Shell.kitRail.test.tsx` | +21 −0 | L1-21 |
| added | `web/src/shell/Shell.test.tsx` | +177 −0 | L1-177 |
| added | `web/src/shell/Shell.tsx` | +139 −0 | L1-139 |
| added | `web/src/shell/utilityAreas.ts` | +6 −0 | L1-6 |
| added | `web/src/sign-in-page.test.ts` | +42 −0 | L1-42 |
| added | `web/src/styles/chart-lightness.test.ts` | +27 −0 | L1-27 |
| added | `web/src/styles/clean-sheet-coverage.css` | +158 −0 | L1-158 |
| added | `web/src/styles/clean-sheet-modules.css` | +123 −0 | L1-123 |
| added | `web/src/styles/clean-sheet-ops.css` | +90 −0 | L1-90 |
| added | `web/src/styles/clean-sheet-report.css` | +194 −0 | L1-194 |
| added | `web/src/styles/clean-sheet-signal.css` | +136 −0 | L1-136 |
| added | `web/src/styles/clean-sheet.css` | +356 −0 | L1-356 |
| added | `web/src/styles/project-caption.test.ts` | +49 −0 | L1-49 |
| added | `web/src/styles/theme.css` | +477 −0 | L1-477 |
| added | `web/src/styles/theme.test.ts` | +363 −0 | L1-363 |
| added | `web/src/utils/cx.test.ts` | +11 −0 | L1-11 |
| added | `web/src/utils/cx.ts` | +47 −0 | L1-47 |
| added | `web/src/utils/is-react-component.ts` | +17 −0 | L1-17 |
| added | `web/src/utils/periodOrder.test.ts` | +167 −0 | L1-167 |
| added | `web/src/utils/periodOrder.ts` | +210 −0 | L1-210 |
| added | `web/test-fixtures/signal-scenes.json` | +3921 −0 | L1-3921 |
| added | `web/tsconfig.json` | +21 −0 | L1-21 |
| added | `web/vite.config.ts` | +43 −0 | L1-43 |
| added | `web/vite.connected.config.ts` | +24 −0 | L1-24 |
| added | `web/vitest.config.ts` | +19 −0 | L1-19 |
