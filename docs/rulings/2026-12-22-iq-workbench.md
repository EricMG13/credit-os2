# Ruling: IQ Coding-Agent Workbench (Option 1)

**Status:** Owner decisions D-IQ-17 through D-IQ-26 (2026-12-22).
**Date:** 2026-12-22. **Repo:** `EricMG13/credit-os2`.
**Base:** `origin/iq/all` at `b58b86c99b3335c2fd6e4ee88fd9336ffe5dd3ef`.

This record carries no live-provider pause-lifting header lines and authorizes no paid provider call or merge to `main`. Under D-IQ-12, PR #978 stays open, in draft and unmerged off `main` until the owner explicitly authorizes the merge.

## 1. Owner decisions

| ID | Decision |
| :--- | :--- |
| D-IQ-17 | Hold draft PR #978 on `origin/iq/all` and execute the Option 1 IQ Coding-Agent Workbench wave (W0–W6). |
| D-IQ-18 | Amend the [plain chat rule](../superpowers/specs/2026-12-14-iq.md#13-plain-chat-rule). Plain chat requires no issuer and forces no workflow stepper or plan, evidence, view-first, publish or run-draft card. It may show a collapsible session sidebar with `+ New chat` and Memory and IQ Admin links, P12 watchlist-first starter prompts, a bottom-docked composer with `/` and `@` triggers and attachments before the first turn, safe structured answers, a host-recorded tool-call timeline and owner-only Copy. Section 3 authorizes the listed test and proof updates. The exact `AdminRead` response keys and `build_deep_link` URL shape are preserved. |
| D-IQ-19 | Install additive SQLite family `iq2workbench` v1 through `install.ensure`, with backup `iq.db.before-iq2workbench-1`. It adds `session_titles`, `session_context_state`, append-only `turn_inputs`, append-only paired `tool_events` and `queue_pause`. The frozen `chat_schema` v1 and `DDL_SHA256` are preserved. |
| D-IQ-20a | Enable memory creation via `POST /memory`. Select bounded, label-eligible memory on every turn using read-only `select_in_tx` and record the selected revisions in `turn_inputs`, with provenance committed in the same transaction only after `Sent`. |
| D-IQ-20b | Enable queued plain-text and `@`-topic turns through `iq/queue.py`, with off-loop admission after a completed turn commits. Use durable `queue_pause` and explicit `POST /queue/resume`. `POST /messages` during an answer still returns `409 answer_running` (D1200). |
| D-IQ-20c | Wire `POST /sessions/<id>/fork` behind `gates.enabled("fork")` and enforce `forks.is_offered` across session-bound routes. Keep `gates.ON == frozenset()` and `SG3_WITNESSED == False`. Fork, `sandbox`, `web_search`, `outside_mcp` and Signal tools stay off. |
| D-IQ-21 | Add real skill instructions in `skill_prompts.py` and apply the D529 answer-first voice in `SYSTEM`. Use the server predicate `is_direct_send_eligible(skill)` for direct sends with `skillIds`. It requires an available read or plan skill with no evidence check or view-first points. The exact eligible set is `set-up-issuer`, `frame-question` and `check-evidence`, with one skill and at most one topic per direct skill turn. On Send or Enter, multiple skills, `whats-changed`, view-first skills, `draft-run` or multiple topics with a skill route to the workflow plan or run draft as applicable. Carry analyst text as supplementary `stepPrompt` and preserve the skill instructions and `pickedSkills` (D695, D1021). |
| D-IQ-22 | Close Astra finding N-07 (D-IQ-16) as a won't-fix. The owner disposition covers only unreleased `iq/all` development stores created at `abefc2cea` and `09b2ce2c2`, in the recorded 81-minute development window. The intermediate schemas never merged to `main` or shipped. |
| D-IQ-23 | The owner authorizes every merge by PR number, candidate SHA and base SHA, including slice PRs into `iq/all`. The D-IQ-12 hold on #978 applies. |
| D-IQ-24 | Use Codex `gpt-6.2-sol` high at `ultrafast` for implementation. Task review uses three xhigh seats, `gpt-6.2-sol` xhigh, `gemini-4-neon-xhigh` and `claude-opus-5-6` xhigh. |
| D-IQ-25 | Reserve `gpt-6.3-astra` high and `claude-fable-5-2` high for the final whole-branch pre-merge code and security reviews. |
| D-IQ-26 | Audit all React workbench code for performance and optimization with `/react-best-practices`. |

## 2. Architectural guardrails

- Keep IQ spending figures and currency notation out of IQ chrome, tooltips, starter prompts, tool timelines, logs and replies. Preserve issuer and market figures as written in source material (D1218, D1474). [IQ chat ruling](2026-12-14-iq-chat.md#1-decisions)
- Use the same `prepared_bytes` in `Spend.send` and `chat._store_turn` for `413 will_not_fit` and the durable context increment. Count the exact UTF-8 bytes of the model prompt plus `system_delta_bytes`.
- Keep the `AdminRead` payload to exactly `{id, label, state, rev, lastSeq, messages, files, budget}`. Log each non-owner Admin read with its reason (D1019). Default to fail-closed `viewMode="admin-audit"` without copy, retry, fork or interactive citation controls.
- Record `mutation: not run, awaits D1215` in the PR body and ledger for W1b, W2a, W2b and W2c pending the owner's mutation route or disposition.
- Run all tests, gates, builds and browser proofs in GitHub Actions for this wave (D-IQ-02). [No heavy local execution](2026-12-15-nothing-heavy-runs-locally.md)
- Add zero dependencies.

## 3. Compatibility matrix

D-IQ-18 authorizes these changes in the slice that changes the corresponding behavior. The 15 deferred D-IQ-13 files are outside this matrix.

| File and lines | Existing assertion | Authorized change and slice |
| :--- | :--- | :--- |
| `tests/test_iq_chat_http_sessions.py:218, 282` | Exact owner list and detail keys | **W1a:** Add list keys `title`, `preview`, `updatedAt` and `messageCount`, and detail keys `title` and `capabilities`. Keep the exact `AdminRead` keys at line 274. **W1c:** Add `toolEvents` to owner detail. **W2a:** Add `memoryNotice` to owner detail. **W2b:** Add `queued` to owner detail. |
| `tests/test_iq_runner_chain_hooks.py:72, 84, 100`, `tests/test_iq_premerge_hardening.py:65`, `tests/test_iq_chat_v2_http.py:186-217`, `proof/iq_chat_serve.py:424-447, 468` | Scripted matchers expect literal `/earnings-refresh ...`, `/whats-changed ...`, `/doubt-check ...` or `/liquidity ...` prompts | **W1b:** Update the four scripted matchers to recognize the structured `turn_inputs.model_prompt` skill header. Preserve independent answer assertions and clean analyst `messages.body`. |
| `tests/test_iq_1b_http_answer_key.py:334` | `POST /connected/iq/memory` returns `405` | **W2a:** Assert `201` on creation and cover authorization, text and label validation (D-IQ-20a). |
| `web/src/pages/iq/McpServers.answerKey.test.tsx`, `QueryNotices.answerKey.test.tsx`, `DraftsList.answerKey.test.tsx`, `cr6ViewsHardening.test.tsx` | Empty `[]` or `null` on 500 or network errors | **W3b:** Assert `role="alert"` on 500, 403 and network errors. Preserve the silent hide on `409 feature_off` (`iq-proof-1b.mjs:203-204`). |
| `web/src/pages/iq/Composer.answerKey.test.tsx`, `CommandMenus.answerKey.test.tsx`, `AttachFile.answerKey.test.tsx`, `cr6ChatHardening.test.tsx`, `web/scripts/iq-proof-1a.mjs:118-126`, `iq-proof-2-7.mjs:107-156` | Textbox-only composer, synchronous lookup and attachments only after turn one | **W4:** Assert the bottom-docked composer with `Skills`, `Topics` and `Attach file` triggers, 150 ms debounce, mid-sentence triggers and pre-turn-one attachment. Preserve `1a-1`, `1a-8`, `D1200`, IME and `FORBIDDEN` assertions. |
| `web/src/pages/iq/IqChat.answerKey.test.tsx`, `web/scripts/iq-proof-1a.mjs`, `iq-proof-1b.mjs:174-185` | Single-column layout with inline cards | **W5a:** Assert the three-pane workbench (`SessionSidebar`, `WelcomeState`, `InspectorPane`) with the inspector opening for active workflows, queries or drafts so populated proof regions remain immediately visible. Preserve `FORBIDDEN`, zero Copy in `AdminRead` and WCAG AA assertions. |
| `web/src/pages/iq/WorkflowCards.answerKey.test.tsx`, `web/scripts/iq-proof-2-7.mjs:181` | Run Drafts shows `earnings_update` | **W5b:** Assert `Earnings update`. Preserve the `build_deep_link` URL shape and the assertions at `tests/test_iq_chat_v2_http.py:138` and `iq-proof-2-7.mjs:184`. |
| `web/src/pages/iq/Memory.answerKey.test.tsx`, `AdminRead.answerKey.test.tsx` | Snapshots predate the create-memory form and D1019 notices | **W5c:** Add assertions for the memory form and D1019 disclosures. **W5d:** Remove orphaned `IssuerPicker.answerKey.test.tsx` with `IssuerPicker.tsx`. |
