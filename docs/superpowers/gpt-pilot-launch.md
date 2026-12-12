# GPT pilot: pinned route and launch command

Model `gpt-6.2-sol`, `medium` effort, Standard `service_tier: default`. Enforced bounds per
request: 64,000 input tokens, 4,000 output tokens. The short-context Standard rates are
$2.00/M fresh input, $0.10/M cache reads, $2.50/M 30-minute cache writes and $10.00/M output.
The gateway pins a 30-minute cache lifetime and reserves
`64_000 * 2.50/M + 4_000 * 10.00/M = 0.200` USD (200 thousandths) before forwarding.
It settles the actual input partition and output at their respective rates, rounded up to
one USD thousandth. Unverified model, tier, or usage keeps the full hold.

## Exact launch command (disposable, synthetic workspace only)

```bash
DB="$(mktemp -d)/dev.sqlite"
WORKSPACE="$(mktemp -d)"
printf 'before\n' > "$WORKSPACE/synthetic.txt"
POLICY=docs/superpowers/gpt-pilot-policy.json
SHOWN="$(shasum -a 256 "$POLICY" | awk '{print $1}')"

python tools/dev_ledger.py --db "$DB" start gpt-pilot spec plan 1000 1
python tools/dev_ledger.py --db "$DB" metered-policy gpt-pilot "$POLICY" \
  --shown-policy "$SHOWN" --client openchamber
python tools/dev_ledger.py --db "$DB" set-budget gpt-pilot 1000 1000      # $1.00 run + project cap
python tools/dev_ledger.py --db "$DB" set-deadline gpt-pilot "$(( $(date +%s) + 900 ))"
python tools/dev_ledger.py --db "$DB" launch gpt-pilot a 1 200 spec plan --role builder   # one attempt

WORKER_TOKEN="$(uuidgen)"   # disposable; the worker presents this to the gateway

# Gateway holds the provider key and validates the worker's disposable credential. The
# worker's OpenAI provider points baseURL at the gateway and uses WORKER_TOKEN as its
# apiKey, so it cannot fall back to a direct provider.
CREDIT_OS2_METERED_DB="$DB" \
CREDIT_OS2_METERED_RUN=gpt-pilot \
CREDIT_OS2_METERED_ATTEMPT=a \
CREDIT_OS2_METERED_KEY="$GATEWAY_LOCAL_KEY" \
CREDIT_OS2_METERED_WORKER_TOKEN="$WORKER_TOKEN" \
CREDIT_OS2_METERED_UPSTREAM="http://127.0.0.1:<synthetic-upstream>/v1" \
CREDIT_OS2_METERED_LOOPBACK=1 \
  python tools/dev_meter_gateway.py --port <gateway-port>
```

The worker runs in `$WORKSPACE` against the gateway only, on the `gpt-6.2-sol`/`medium`
route. The synthetic upstream must return that model, `service_tier: default`, and the
input/output counts and cache partition in its completion. A zero cache partition has
`cached_tokens` and `cache_write_tokens` both set to `0` in `input_tokens_details`.
On timeout or cancellation the worker process is stopped; any request whose usage was
not received stays held in `metered_requests` (`accounted_for=0`) so the attempt cannot spend
headroom it has not proven free. The gateway alone receives `GATEWAY_LOCAL_KEY`; the worker
never sees it.

## Freeze

- Reservation `200` thousandths ($0.200) per request at the 64k/4k bounds, including the
  maximum 30-minute cache-write charge — asserted in
  `tests/test_dev_meter_gateway.py::test_sol_standard_reserves_and_settles_cache_writes`.
- Before repricing the route, verify both the [Standard token rates](https://developers.openai.com/api/docs/pricing)
  and [cache rates](https://developers.openai.com/api/docs/guides/prompt-caching) and update the
  reservation and expected settlements together.
