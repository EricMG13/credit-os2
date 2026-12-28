# Layer-1 forecast inputs and acceptance

by: owner
date: 2026-12-21
status: ruled by the owner

**D-PDF-01.** Forecasts accept `tax_wc_pct_revenue` from −1 to 1, to four decimal places,
in the base and case drivers. A positive share is a net cash outflow, a negative share
is a net cash inflow. Cash from operations deducts the signed amount.

**D-PDF-02.** This amends the layer-1 acceptance rule in
[decision M3](2026-11-11-module-presets-and-changes.md#decisions). When CP-1 receives
the versioned layer-1 forecast instruction, CP-OS checks its `Forecast inputs` block
before accepting the handoff and returns validation issues for repair. CP-1 may decline
by stating all seven drivers with `values` of `[null, null, null]` and a non-blank reason
in `scope_limits`. A layer-1 block carries no shock or scenario overrides.

Retained instructions without the acceptance pin keep the previous acceptance behavior.
If delivery cannot publish the layer-1 forecast, the report still delivers and records why.
