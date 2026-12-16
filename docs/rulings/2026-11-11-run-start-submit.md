# Standing ruling: run start page live launches on sol-medium

lifts: live-provider-pause
by: user
date: 2026-11-11
configs: copilot-sol-medium, copilot-sol-high, copilot-opus-medium, copilot-opus-high, copilot-luna-xhigh

The user was asked: "The explicit paid action would become 'Submit after an approved summary',
at the same USD 20 cap", and said: "2. Approved". On the service: "one users CLI will provide for
all other users".

Scope: live launches started by `deploy_workflow.run_start` from a submission whose summary the
analyst approved, USD 20 per run folder, on the configurations listed above (amended below). The provider key comes from the
service's environment only; no credential file is read. Replaces 2026-11-09-inbox-automation.md.

Amendment, 2026-11-12 (user): "within run start lanuncher, set claude GPT mixed effort to default
(balanced). only within advanced, allow switching between Fast (all medium), balanced and High
(all high). but also model selection between Claude opus and GPT Sol".

The original ruling covered sol-medium only. From this amendment a run started from the page uses
GPT Sol (gpt-6.1-sol) or Claude Opus (claude-opus-5-5) at one of three efforts: Fast (every module
medium), Balanced (the default: high on the modules the effort map names, medium on the rest) or
High (every module high). Model and effort can differ from the defaults (GPT Sol, Balanced) only
at the Advanced level. The USD 20 cap per run folder and the Submit-on-an-approved-summary action
are unchanged. Effort map and its evidence: `runs/tdg-mixed-effort-comparison.md`. Web search
(next amendment) is OpenAI's hosted search, so it applies to GPT Sol runs only; a Claude Opus run
does not search the web.

Amendment 2026-11-12 (web search for CP-DR on the run page): asked "Web search for CP-DR on the run
page ... Recommended: amend the ruling to add web search (USD 0.01 a search, up to USD 0.16 held per
call; only public names leave the machine)", the user said "1. approved". The `configs:` line now
also lists `web-search`; the "sol-medium only" in the scope above means the model, and search is
the one added grant. The research module is told to search with public names only; that is an
instruction to the model, not a control, so the queries it actually sent are kept in the run record
and any that carry a supplied file name or a source figure are flagged afterwards
(`search_query_flagged`; detection only). Case-kind rule (owner, 2026-11-12; replaces the controller's interim public-only default, which
was pending this confirmation). Asked about private cases, the owner said: "1. focus primarily
using reputable and relevant sources 2. there are privates cases. work environment permits the use
of these files". Web search is therefore offered when the run's case kind is `public` or
`private`, and is off only for `synthetic` (no real issuer to search for; no search fee held;
the launcher prints "Web:      off: synthetic case"). For a private case the run start page states,
before Submit, that the research module will search the web and that the issuer's name and the
questions it researches go to OpenAI's search. The same answer set the source guidance: CP-DR's
search instruction tells it to rely primarily on reputable, relevant sources and to state a weaker
source as a limitation (`model/handoff.py` `WEB_SEARCH_RULES`).

Amendment 2026-11-16 (PR-manager session's ruling, owner informed): the run start page shows the web-search statement whenever the research module will search, for public and private cases alike.

Amendment 2026-11-15 (caps per pathway): the owner said "restructure the pathways: Deep max $40, Full
$25 and Lite $15" and chose a hard cap per pathway. The USD 20 per run folder above is now the run's
pathway cap: Lite 15, Full 25, Deep 40, the five purpose pathways 20
(`docs/rulings/2026-11-15-pathway-tiers-and-caps.md`). Nothing else in this ruling changes.


Amendment 2026-11-18 (owner, “all routing should be through co-pilot CLI”): all live
model calls use the GitHub Copilot CLI runtime. The named configurations replace the
direct provider options for live use. Advanced adds GPT-6 Luna at Extra high.
The approved per-pathway cap and the analyst's Submit action apply to every model.
CP-DR retains the separately approved public lookup tools. Native Copilot search
for public and private cases is pending deployment qualification of its evidence
retention and spending bound. OpenAI-hosted search is retired for new runs.

Amendment 2026-12-07 (cost display by role, D363, D379): the approved summary shown to an account that is not an Admin states the pathway and the modules and no cost figure. The explicit paid action is still Submit on an approved summary. The pathway's cap, the custom estimate, the per-call hold and the run record's cap are computed, enforced and recorded by the service as before. Admins see every figure.

Amendment 2026-12-16 (no prices or cap figures in the UI for any role; `docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md`, `2026-12-16-coverage/F-5`): supersedes the 2026-12-07 "Admins see every figure" UI clause. No price, monetary spending-cap figure, cost estimate, settled spend, or spending-cap progress bar is shown anywhere in the application UI for any role (including Admin and sign-in-off / local-user sessions). The approved summary states the pathway and modules with no cost figure, and the browser never sends `X-Shown-Cap`; the service binds the pathway or custom cap server-side, and backend cap calculation, enforcement, per-call holds, and audit recording are unchanged.
