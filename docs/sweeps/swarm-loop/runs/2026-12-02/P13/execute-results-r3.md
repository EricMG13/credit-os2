# P13 execute results, round 3 (finder q3exec, lens Execute)

Offline only: existing test fakes and in-process constructions, no network, no credentials, no
live provider. Harness scripts ran from the scratchpad and are not retained. Own tests with the
stated pytest command (six files; `test_signal_fetch.py` not re-run): 392 passed, 2 skipped
(Windows job object). Priority this round: anchors, review, steps, tables, dossier, evidence,
plan, websearch, pdf_extract, pdf_windows.

| test id | result | one-line output |
|---|---|---|
| T029, T031, T033 | pass | check_anchors on real Head/Module pairs: settled pair returns the anchor; restricted CP-1 ok; as-of one day off refused as "period mismatch"; repeat call returns an equal Anchor |
| T030 | pass | CP-1 head missing refused as "CP-1 head is missing" (CpDrNotAnchored, names CP-1); slot swap, issuer mismatch, wrong result hash, no CP-0 input and a different CP-0 hash each refused with a named reason. A blocked head cannot be built without an unrun status, so only the missing and swapped forms were run |
| T032 | blocked | Head.result_sha256 is a validated Hash, so an empty hash cannot be constructed; the wrong-hash refusal was run instead |
| T047-T050 | pass | six defaults plus tailored: no issues; tailored id at QUESTION_ID_MAX (138) ok, 139 refused by brief_issues; ids appearing twice or starting ctx- refused; digit or "recommend" in question text named |
| T051 | pass | research_rules: unread page:N and ev line:N listed sorted; after Seen.read holds them the issue is gone; absence with no recorded search flagged, with a search (scoped or None) cleared; non-JSON gives no issues; 60 unread pages list 20 plus a "further" line |
| T056-T062 | pass | submission with two families, contrary and uncertainty gives no issue; same family or identical content flagged; unknown/upper-case ev id gives "Unavailable or changed source"; bad quote named; digit or banned word (any case, stem) flagged; not_found without limitation or searched flagged; repeat run gives identical issues |
| T067-T070 | blocked | coverage percent and "Complete with Gaps" wording are not computed in the owned files (answer_counts gives counts only, assign_readiness gives the ladder); no change from round 1 |
| T071 | pass | assign_readiness of no states is BLOCKED, no ZeroDivisionError; empty submission lists every question as unanswered |
| T077-T079 | pass | six-question brief composes TDR.1 and TDR.3 in brief order plus a total row; missing, extra, duplicate question and empty submission raise TablesInvalid; not_found, partly and cited-contrary shapes compose and the facts build a valid deploy_vii Module (94-130 facts) |
| T080 | pass (code-only) | published is a date in EvidenceItem, so 'Sept 2024' cannot reach compose; manifest parse_rows refuses non-ISO dates |
| T081 | pass | compose run twice on the same inputs gives equal Composed |
| T086-T088, T090 | pass | dossier has questions, evidence, TDR.1-3, rejected section; block id cp-dr-dossier passes the fence; head brief hash mismatch raises DossierMismatch; one trailing LF; render twice equal |
| T089 | pass (note) | a cell text with a pipe or line break raises DossierInvalid, not escaping; the code-only expectation says "escaped" but the owner step (cpdr._fence_issues, O7-R33/O7-R49) turns such text into a step issue before the build, so the whole chain refuses it with a repair request |
| T091 | not-run | rejected-item text in the model prompt is outside the owned files; the dossier shows the rejected reason only through _shown_reason |
| T095-T100 | pass | evidence.json read back by research_retrieved/research_hashes; corrupt, wrong-shape and repeated item_id raise EvidenceRecordInvalid; retrieved must be a real UTC second (invalid calendar time refused); fetches.json invariants held; (round 1 covered the rest) |
| T139, T140, T151 | pass | plan/state written by temp file then os.replace; a stray temp file does not disturb load; corrupt plan raises ResearchError; corrupt depth state fails closed with a logged warning. Concurrent writers share one temp name, but each tracker is per attempt folder in a single loop (handoff.py:2350), so no caller races |
| T328-T337 | pass | provider default/tavily/BRAVE/whitespace/unknown; key trimmed, non-ASCII/control/inner space None (malformed-but-set reported as not set is P13-Q04) |
| T341-T360 | pass | Brave GET and Tavily POST with fakes: two hits, 16th ok/17th refused, redirect on POST refused, bad URL schemes dropped, key redacted from reasons, frame bounded with one closing delimiter, '>>>' and '<<<' in query/title/snippet folded |
| T361-T366 | pass | EFTS: two filings with dates and discovered URLs, empty query refused, unset contact refused, 429/500 one-line, later filing marked "after the cutoff", repeat gives same result (own tests; code read for url forms and 20 cap) |
| T371-T377 | pass | signal_search: absent callback gives "signal_archive_unavailable", later stories dropped, only title/source/published/link/summary drawn, scan stops at 500, repeat identical. T373 callback raising: WebLookup does not catch, the production callback catches sqlite3.Error with a logged warning (documented fail-open, cpos.py:1459) |
| T381-T388 | pass | round 1 real-subprocess run stands; this round only re-read the parent: pre-spawn size/header checks inclusive at cap, result mapping fails closed to pdf_unreadable on missing/invalid output |
| T391, T392 | not-run | needs a native Windows kernel; struct layout and flag values re-read against JOBOBJECT_EXTENDED_LIMIT_INFORMATION and match; CPU and memory flags set before assignment; failure raises OSError which the worker maps to pdf_unreadable (fail closed) |
| T169, T190, T191, T218, T043 | not-run | unchanged from round 1 (caller-owned or covered by own tests) |

Findings: none. No probe written (no `q3exec-*.probe` files).

Dropped after the doubt pass:
- A cited contrary entry's `limitation` is stored on the TDR.3 `contrary` fact but never drawn in the
  dossier (`dossier._limitations` lists gaps and a partly answer's limitation only). No oracle states
  that every fact limitation appears in the dossier text, the docstring ties it to gaps (L1), and the
  fact keeps the text in the head, so this is code-only with no crash or inconsistency.
- ANSWERED with one non-primary citation and an empty `independent_items`: the method reference says
  ANSWERED needs primary evidence, two independent families or an attributed view, but no field marks
  "primary", and T059 expects one primary source to be allowed. The reviewer cannot tell, so it is
  left to the analyst judgement the reference describes.
- Banned-word and figure checks use plain lower-casing and `isdigit`; zero-width-split spellings of
  "recommend" pass review. Code-only, adversarial model output only, no oracle for normalisation.
- `_extract_with_pypdf` writes its result outside the except block, so a lone surrogate in extracted
  text would raise in the worker; the parent still fails closed to pdf_unreadable (no output), and no
  PDF producing one could be built offline.
- Rejected-item reasons with a `|` or `<<<` (would make render_dossier raise): the manifest locator
  and family are checked at parse, URLs are restricted to RFC 3986 characters, fetch reasons name only
  checked hosts, and the html charset reason is limited to `[A-Za-z0-9_.:-]`.
