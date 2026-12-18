# Standing ruling: IQ chat on a live provider

lifts: live-provider-pause
by: user
date: 2026-12-18
configs: copilot-luna-xhigh copilot-sol-medium copilot-sol-high copilot-opus-medium copilot-opus-high

The owner said, in chat on 2026-12-18: "PD-1a-17: lift the provider pause for IQ". The
coordinator ruled (D1460) that the lift covers all five IQ configurations listed above, because
the Admin can pick any of them for an analyst's budget (PD-1a-19). Ruling P17-1 puts the lifting
lines in this file of their own rather than in the IQ chat record, because each pause-lifting
ruling is its own file, dated by its name and pinned in `tests/model/test_gate.py`. The meaning
is unchanged: the same lines, date and configurations.

This answers the owner queue item PD-1a-17 in the IQ chat record
([`2026-12-14-iq-chat.md`](2026-12-14-iq-chat.md), section 8 for the pause and section 10 for the
queue). The plan's entry is PD-1a-17 in
[`docs/superpowers/plans/2026-12-14-iq-slice-1a.md`](../superpowers/plans/2026-12-14-iq-slice-1a.md).

Scope:

- It lifts the live provider pause for IQ's chat on the five configurations listed above, and on
  no other configuration.
- Credentials from the launching environment are still required. `iq/runtime.py::real_client`
  still checks them and this record before it builds anything, and builds nothing if either
  check fails.
- The scripted runtime under `proof/` still builds no provider client.
- Tests never reach a provider.
- This record authorises no paid run of its own and changes no run's cap. Its four header
  lines are not limited to IQ: any launcher that checks a ruling file against a configuration
  (`adapter.check_ruling`) would accept this file for these five configurations. That widens
  nothing today, since the run-start ruling already lifts the same five, and only IQ reads this
  file by default (`iq/runtime.py::IQ_RULING`); scoping the check to its caller is queued.
