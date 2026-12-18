# Run Credit OS through GitHub Copilot CLI

Every live CP-OS call uses the local GitHub Copilot CLI runtime through the
pinned Copilot SDK. The deployment seat must enable the models and reasoning
efforts it offers. The connected app can browse reports and prepare runs
offline.

| Connected choice | CLI config | Runtime model |
| --- | --- | --- |
| GPT Sol, Fast or Balanced | `copilot-sol-medium` | `gpt-6.1-sol` |
| GPT Sol, High | `copilot-sol-high` | `gpt-6.1-sol` |
| Claude Opus, Fast or Balanced | `copilot-opus-medium` | `claude-opus-5.5` |
| Claude Opus, High | `copilot-opus-high` | `claude-opus-5.5` |
| GPT-6 Luna, Extra high | `copilot-luna-xhigh` | `gpt-6-luna` |

In a run, a reader run and an instruction trial, GPT Sol and GPT-6 Luna sessions
open on the seat's long-context tier where the seat lists one. The hold caps a
request at about 3.1 MB (about 815,000 estimated tokens), or the seat's long
budget where that is smaller. Signal stays on the default tier. Claude Opus stays on its
default tier until Copilot's Opus long-tier rates are in the pricing table.
A session is pinned only when the seat's long
budget is at most 1,050,000 tokens and its listed long-tier prices are no dearer than
the rates the hold is priced at; otherwise it opens on the default tier. On the long tier, modules read sources until
a request is 991,808 bytes short of that cap: about 2.1 MB (about 557,000 estimated tokens) when
the seat's long budget is 815,000 tokens or more, less on a smaller budget, and never less than
the default tier's 1.1 MB. On the default tier reads stop at half of what the session's
guard admits, at most 1.1 MB (about 271,000 bytes for GPT Sol's 272,000 tokens). The rest is room for drafts and repairs; above 272,000 tokens calls
may bill at long-context rates. Each
prompt is checked against the tier's limit before it is sent. Copilot may bill
the long tier at long-context rates.

Balanced applies high on the selected modules in CP-OS's effort map. The
seat must advertise medium and high for that choice.

## Set up the deployment seat

Enable Copilot CLI and the desired models in the enterprise's Copilot policy.
Use the approved pinned SDK and local runtime. From the checkout:

```bash
uv sync --locked
uv run python -m copilot download-runtime
```

Set `COPILOT_CLI_PATH` to the installed runtime executable. Provide
`COPILOT_GITHUB_TOKEN` in the launching environment, or explicitly set
`COPILOT_USE_GH_LOGIN=1` and use the active `gh` account. A supplied Copilot
token takes priority. The run records the authentication mode.

To start the connected app with the choices the deployment seat advertises:

```bash
uv run --locked python -m react_frontend --root /path/to/workflow-folder --copilot-preflight
```

Preflight lists model capabilities. It creates no inference session and sends
no issuer material. If verification fails, the app can still open and prepare
runs. The runtime checks the selected model and effort again at dispatch.

## Launch and review

For a prepared run use the chosen model configuration and the pathway cap:

```bash
uv run python -m deploy_workflow.owners.cpos_launch --context ... --sources ... \
  --config copilot-luna-xhigh --cap 25 --out runs/example
```

Ordinary host runs (`--config host`) default to two modules at once. Non-host
runs, including Copilot, default to one under the D1046 hold pending a live paid
Copilot trial. Set `--parallel-modules N` to override the default. Without the
flag, `CREDIT_OS_PARALLEL_MODULES=N` in the launching environment overrides it.
Both accept `N` from 1 to 4, and the run start service passes no flag. At an
effective width above one, CP-OS starts a module when its dependencies are
accepted and a slot is free. It uses plan order to choose among ready modules.
On a concurrent host relaunch, eligible answer rechecks take priority and existing
unanswered requests reserve slots ahead of fresh work. See the
[host-mode ruling, P6](rulings/2026-12-16-host-mode-parallel.md#rules),
[C3](rulings/2026-12-16-host-mode-parallel.md#clarifications-of-the-spec) and the
[D1046 amendment](rulings/2026-12-14-start-when-ready.md#amendment-2026-12-15--rem-d4--d1046-hold).

Plans with retained handoffs and legacy per-module hybrid plans run serially
at any configured width. Host plans with CP-5 hybrid audits also run serially.
A host launch with a configured width above one still prints a `Parallel:`
readiness line. See [P4a](rulings/2026-12-16-host-mode-parallel.md#rules).

D653 leaves hybrid checks off by default. If a pathway enables layer-hybrid
checks, each layer-end handoff quality check in an eligible non-host plan
(`CP-5QL1`–`CP-5QL4`) takes one slot once its layer's handoffs are accepted.
Other ready modules can start while the check runs if a slot is free. Final
CP-5 waits for every check. See the [D653 layer-end amendment](rulings/2026-12-12-qa-root-cause.md#amendment-2026-12-16--layer-end-handoff-quality-checks).

A module is accepted when its own checks pass, not in plan order. Its check reads
its upstream chain only, so unrelated modules may state the same limitation. The
cost bound checked before overlapping is gone; caps and per-call holds are
unchanged, and a call that would pass the cap only because another call is open
waits for it. After a plain failure nothing new starts; modules already running
finish and are accepted, so repair is only the failed module. An interrupt, an
observer stop, a budget stop (a call that stopped the ledger: an unknown charge
or an overrun) or a Signal authority revocation halts every module in flight at
its next call, earlier modules in the plan included. Each
module checks its own admitted set before every call, before it reads the halt,
so a revoked module fails with the revocation; after a revocation the purge
checks every module that started, not only accepted ones, and nothing more is
accepted. The reported failure is a
revocation first, then the module whose call stopped the ledger, then the plain
failure earliest in plan order. CP-8 runs last and alone. A cap that is too
small can end with fewer modules accepted.

A halt refuses a call before it is sent: before its hold, again after the hold,
and just before the adapter is called, releasing the hold. A halted module whose
call was refused keeps its request and no answer, so after the repair the
relaunch stops with `cpos_interrupted: response not retained for <module>`:
repair it the same way as the failed module (a changed instruction gives it a new
request) or start a new run folder. Nothing is sent or charged twice. A call
already with the provider is not cut off: it settles and its answer is kept for
the relaunch, which reuses it without a call. If that answer needs another call,
the module is halted there and is stranded too. Under an observer stop that
answer can also be accepted in this launch, but is not announced; after a
budget stop it is accepted in this launch if complete; after a revocation it is
not accepted. The module that made the call that stopped the ledger keeps no
answer and is stranded the same way.

The adapter serves every call from one loop thread and gives each module its own
runtime client and session. A completed module's session can remain open while
its context is being compacted or its runtime is shutting down in the background.

Arithmetic, not a measurement, on the Copilot Sol hold of USD 7.17 per call:

| Cap (USD) | Calls the cap holds at once | Two modules' calls together while settled spend is at or below (USD) |
| --- | --- | --- |
| 10 | 1 | never |
| 20 | 2 | 5.66 |
| 30 | 4 | 15.66 |
| 50 | 6 | 35.66 |

The table holds for the Copilot Sol hold only; a Claude hold grows with the size
of the input.

More than one module at a time has not been run against a live provider. Not
checked: several sessions of one run on one seat, the seat's rate limits, the
Windows runtime, and a call that waits under the cap for another module's open
hold. A session left idle while its call waits under the cap may have its handler
dropped by the runtime, which ends as an unknown charge and stops the run. The first such run
is a separately authorized paid run. Until then, `--parallel-modules 1` runs one
module at a time as before; its check still reads only the module's upstream
chain.

A part-finished host-mode folder from before this change may be refused on
relaunch with `cpos_feedback_changed`, or an earlier answer once sent back only
for a repeated limitation may be accepted and the modules that read the later
answer asked again, quietly and at no cost. Finish such runs before the change,
or use a new run folder.

When the module limit is not 1, Ctrl-C halts every module in flight at its next
call and waits for their workers to end; a call already out settles and its
answer is kept for the relaunch, but nothing more is accepted in this launch. A
second Ctrl-C ends that wait. A paid Copilot launch still runs its bounded
adapter shutdown. An outstanding call can settle during shutdown or leave an open
hold. On relaunch, CP-OS reads the saved reservation and settlement records and
stops on any open hold or unanswered request.

Add `--live --ruling docs/rulings/<file>.md` only for a separately authorized
paid CLI run. The ruling must name the configuration. In the connected app,
Submit on the approved summary authorizes the run at the pathway cap the service binds
and records (no cap is displayed).

Finish or stop pre-cutover direct-provider jobs before upgrading. Review
any pending legacy approval again before starting a run on Copilot.
Historical recordings remain readable with their original model and provider.

## Search and charging

CP-DR can use the approved public lookup tools when the launcher offers them.
Native Copilot web search is unavailable pending deployment proof of the
search query and source records, usage accounting, and a spending bound for
automatic follow-up calls. The SDK's session limit is a soft limit.

Copilot charges are settled from runtime usage. Credit OS reserves for the
runtime's possible output, including reasoning. The adapter disables background
compaction and autonomous continuations, and checks the session context against
limits returned by the seat. Check the intended seat,
reported usage, and the Windows runtime under separate paid authorization.
