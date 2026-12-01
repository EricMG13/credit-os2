# GPT pilot: pinned route and launch command

Model `gpt-6.2-sol`, `medium` effort, Standard `service_tier: default`. Enforced bounds per
request: 64,000 input tokens, 4,000 output tokens. Input cost pin `2000` thousandths/M
($2.00/M) and output pin `10000` thousandths/M ($10.00/M) give a conservative per-request
reservation of `64_000 * 2.00/M + 4_000 * 10.00/M = 0.168` USD (168 thousandths), reserved
against the attempt before any upstream byte and settled from attributable `response.completed`
usage.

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
python tools/dev_ledger.py --db "$DB" launch gpt-pilot a 1 168 spec plan   # one attempt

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
route. On timeout or cancellation the worker process is stopped; any request whose usage was
not received stays held in `metered_requests` (`accounted_for=0`) so the attempt cannot spend
headroom it has not proven free. The gateway alone receives `GATEWAY_LOCAL_KEY`; the worker
never sees it.

## Freeze

- Reservation `168` thousandths ($0.168) per request at the 64k/4k bounds — asserted in
  `tests/test_dev_meter_gateway.py::test_pilot_reservation_is_168_thousandths`.
- The per-million Standard pin (`2.00/M` in, `10.00/M` out) is supplied for review; if the
  owner's verified Standard price differs, adjust these two fields only, keeping the
  aggregate reserve at $0.168.
