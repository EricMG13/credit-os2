# Metered OpenChamber opt-in and rollback

Development metering is **off by default**. A fresh Credit OS2 session sends no paid
request unless it opts in. This page is the checked-in setup and rollback reference;
it carries no secrets.

## What is metered

An owner-approved run records a `metered_policies` row (model, effort, prices, token
bounds, approved data, admission transport). A metered session reserves each request's
maximum cost inside an active attempt before any upstream byte, settles attributable
usage exactly once, and closes an attempt to new requests before it settles into the
project ledger. Keys stay in the launcher's environment.

## Opt in (launcher session only)

1. The coordinator approves a run and records its metered policy:

   ```
   python tools/dev_ledger.py --db DB metered-policy RUN POLICY.json \
     --shown-policy SHA256 --client openchamber
   ```

   `POLICY.json` must match the frozen fields exactly (see
   `tools/dev_ledger.metered_policy_json`). The model is data-driven: **any OpenAI
   model** can be recorded with its own effort, prices and token bounds; a mismatched
   digest, a missing field, a non-openai provider, or a non-`responses-v1` admission is
   refused. Each run records exactly one approved model, so a model outside that run's
   policy never sends an upstream byte.

2. In the worker launcher's environment only (never in Git, the repo, or the ledger):

   ```
   export CREDIT_OS2_METERED=1
   export CREDIT_OS2_METERED_RUN=<approved-run-id>
   export CREDIT_OS2_METERED_KEY=<launcher-held-upstream-key>
   ```

   The checkout and the worker never receive the key except through the transport call.

3. The worker binds itself to the approved run through `tools/openchamber_entry.py`
   and `tools/dev_meter.py`; usage is reserved and settled against that run only.

## Roll back

```
unset CREDIT_OS2_METERED CREDIT_OS2_METERED_RUN CREDIT_OS2_METERED_KEY
```

With the flag unset the session returns to subscription dispatch; no metered
admission runs. To stop future metered dispatch for a run, pause it in the ledger
(`decision RUN D-…  '{"action":"pause"}'`) or let its deadline elapse.

## Guarantees

- No secret, prompt, response text, or API key is written to the ledger or logs.
- A missing route, model, price, credential, or admission is refused before the
  upstream client is called.
- A connection failure, provider error, or application estimate is never treated as
  proof of zero billed usage: unknown usage keeps its full hold.