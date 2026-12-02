# P13 execute results, round 1 (finder q1exec, lens Execute)

Offline only (existing test fakes, no network, no credentials). Harness scripts were run from the
scratchpad; the only retained probe is `probes/q1exec-blank-question.probe`. Own tests: 558 passed,
2 skipped (Windows job object) with the stated pytest command.

| test id | result | one-line output |
|---|---|---|
| T001-T004 | pass | effective_cutoff min rule, empty = as-of, later cutoff = as-of, 'not-a-date' raises ValueError |
| T020-T023 | pass | refuse_reserved: annual-report ok; EV-7, peers, cp-dr-dossier raise ReservedSourceId; 'ev' ok, 'ev-' refused, '' no crash |
| T011-T013, T014-T016 (partial) | pass | ev-1/ev-2 in order, one-day-late refused, on-cutoff accepted, empty list ok; ../, absolute, symlink and reserved source_id raise or refuse; ids stay contiguous after a refusal |
| T017 | pass | file over MAX_ITEM_BYTES refused, not truncated |
| T029-T033 | not-run | anchors need Head/Module fixtures; not run (own tests cover) |
| T038-T040 | pass | 3 ctx + 2 tailored = 5, ctx first, hash stored; altered file gives BriefInvalid; 0 refused, 1/32 accepted, 33 cut from tail (tailored) |
| T041 | fail (Low) | empty text raises BriefInvalid (tailored) but whitespace-only text is accepted and locked: probe q1exec-blank-question |
| T042 | pass | second lock raises BriefInvalid("already locked"), bytes unchanged; rebuild_brief round trips; malformed bodies give BriefInvalid |
| T043 | not-run | path argument is caller-owned |
| T067-T070 | blocked | coverage percent / "Complete with Gaps" wording is not computed in the owned files (answer_counts gives counts only) |
| T095, T098 | pass | evidence.json sorted by numeric ev id; research_retrieved/research_hashes read back; retrieved_text UTC to the second; invalid record raises EvidenceRecordInvalid |
| T134-T137 | pass | 4-6 questions accepted, 3 and 7 refused, no bear-case refused, require_peers enforced |
| T138 | fail (observation, not a finding) | empty question refused, duplicate id refused; two questions with identical text and different ids are accepted. The oracle (WM-4) states no duplicate-text rule, so code-only and no crash or inconsistency |
| T139 | pass | stray temp file does not disturb load; corrupt plan raises ResearchError |
| T144-T150 | pass | depth gate: unread question, bear-case, read id or "searched, none found" gap, fenced/commented ids not counted, state survives reload |
| T155-T160 | pass | allowlist tier, yahoo family refused, notsec.gov / sec.gov.evil.com / empty / port / IP not allowed, trailing dot ok |
| T165-T168, T170 | pass | reddit.com, accounts.google.com and subdomains refused with no connection; redirect to consent.yahoo.com refused |
| T169 | not-run | malformed denylist file path not exercised |
| T175-T181 | pass | http, :8443, user:pass, space, control chars refused; 2,000 ok / 2,001 refused; 3 redirects ok / 4 refused; hop off allowlist or to http refused; repeat served from retention |
| T186-T189 | pass | 20 non-public address forms (loopback, RFC1918, link-local, CGNAT, v4-mapped, NAT64, 6to4, ULA, documentation, unspecified) refused with no connector call; mixed answer refused; unresolved host refused |
| T190, T191 | not-run | resolver-change and signal reuse covered by own tests |
| T195-T199 | pass | 5,000,000 retained / 5,000,001 refused with nothing retained; 40th page ok, 41st refused |
| T205-T207 | pass | html retained; image/png, zip, octet-stream refused; 2,000,000 chars intact, 2,000,001 cut with visible line |
| T209 | pass | via T381 below (real subprocess) |
| T215-T217 | pass | discovered URL fetched, undiscovered refused, case host exact allowed (a subdomain of a case host is refused, matching tests/test_weblookup.py) |
| T218 | blocked | RunScope does no host validation; the launcher (cpos_launch.py:2859, handoff.py:2021) calls bare_host_problem |
| T219 | pass | retained URL served after a new WebLookup (discovery itself is in-process, by design) |
| T224-T228 | pass | bare_host_problem on 17 inputs |
| T234-T240 | pass | contact carried to sec.gov only, unset/blank/non-ASCII/control refused naming the variable with no connection, 0.19 s waits 0.01 s, 0.2 s no wait, yahoo gets default UA, contact absent from index, is_sec_host spoofs refused |
| T244-T250 | pass | filing list 5/20/21, on-cutoff usable and next day marked, 404/500/malformed one-line, illegal tag and CIK refused before request, repeat served from retention, long fields cut |
| T255-T261 | pass | published, modified later, equal cutoff, next day, none, '2024-13-45' undated, Last-Modified only undated |
| T274, T276, T277 | pass | id web-<12 hex of sha256>; no index gives empty KnownPages; same result on re-read |
| T275 | pass (note) | known_pages raises ResearchError on a damaged index, as its docstring states; the callers (handoff.py:2229, submissions.py:1973) turn it into the one plain issue |
| T283-T290, T294-T299 | pass | handoff checks A1-A11 sampled: usable page ok, unretained id issue, host case/:443/fragment/trailing slash equal, http not equal, userinfo refused, U+2028 one issue, quote 11 ignored / 12 checked, 5" and '24 no crash, deterministic |
| T314-T316, T318 | pass | frame wraps data, '>>>' and '<<<' folded (including fullwidth, small-form and zero-width/NUL splits), repeat identical |
| T323-T327 | pass | provider default, tavily, ' BRAVE ', whitespace default, unknown or control characters Refused |
| T332-T337 | pass | key trimmed, blank/non-ASCII/control/inner space None, one character ok |
| T341-T356 | pass | two hits, unconfigured message with no request, 500/malformed/redirect give Refused without the key, 16th ok / 17th refused, http/javascript/ftp/userinfo/relative hits dropped, repeat counts twice, later-event and undated tags, tavily POST with Bearer header, frame bounded with one closing delimiter |
| T381-T388 | pass | real subprocess: text and page count, deterministic, corrupt refused, 150 pages ok / 151 refused, 5,000,000 bytes ok / 5,000,001 refused, timeout refused, char cap, no pypdf import in the parent |
| T361-T366, T371-T377 | not-run | EFTS and Signal callback: own tests only |
| remaining rows | not-run / N/A | peers (F12-F14), tables, dossier, review pass rows (T056-T062), T077-T091, windows job (T389+) not re-executed beyond the green own tests |

Findings: one Low (`q1exec-blank-question`). Dropped after doubt pass: T138 duplicate text (no oracle
rule, no inconsistency), T275 (documented raise handled by callers), `published: 20240101` integer
accepted by parse_rows (valid ISO 8601 basic date), empty context text raising pydantic
ValidationError instead of BriefInvalid (context reader already requires the text, so unreachable).
