# IQ slice 5: cloud carrier

This branch carries the slice 5 plan to a local session and will not be merged (owner, 2026-12-16: "run locally not cloud take plans from sub-sessions").

- Plan: `docs/superpowers/plans/2026-12-14-iq-slice-5.md`, revision 1. It is unapproved and has had no plan review. Its answer key (A1 to A15) is a draft.
- Brief that produced it: `plan-brief.md` (copied from `.superpowers/sdd/iq-slice5/`). That is the only brief written. No task brief exists, no writer was dispatched, and no code was written.
- Base: `origin/main` at `a2f974b923971c94be80009493b5caf36841d349`.

## Plan writer's notes, for the plan review

Where the brief was wrong against the code, all read at `a2f974b92`:
1. `instrument_series` returns no read time. Task 4 has to take `observed_at` from `rv_snapshots.read_at`.
2. RV book history is empty on a default install (`retain_history` defaults to 0), so a monitor on it reads "no data".
3. That feed's freshness reflects the last snapshot that changed. An identical re-read updates nothing, `read_at` included.
4. An older date can still be restated until a later dated snapshot exists. S5-D4(b) does not monitor such a restatement, and the plan says so.
5. D637 does not literally cover a client that cannot be launched at all. Whether same-vendor reviews count is for the owner to accept.
6. Tasks 1 to 3 are estimated at about 1,600 lines, against the spec's limit of 800 per PR.
7. The spec's slice 5 input is "Signed sheets", but the brief keys monitors to thesis versions. This awaits slice 2.

Where the plan goes beyond the brief (each can be redirected):
- `last_observed_at`, `freshness_at` and `evaluated_at` added.
- All three evaluation rules run on every call (A14).
- New answer-key rows A13 to A15.
- A `WITNESS` mapping with a guard test.
- `NotOwner` raised by `end_monitor`.
- Eight refusal codes for covers.
- `morning_list` filters by the visible set itself.
- `INSERT OR REPLACE` banned in `iq/alerts.py`.
- Tasks run in sequence: 1, then 2, then 3.

Searches for code to reuse, done from the cloud session:
- This repository: the notifications in `accounts/screens.py`. The pattern is reused, but the store cannot be: it trims at 500.
- Public GitHub: two repository searches ("data feed staleness monitor threshold alert python sqlite" and "\"no data\" alerting threshold freshness python") returned nothing.
- The owner's other repositories were not searched.

Not verified: nothing was built or run. The meanings of D594, D686, D1022, D523, P10, P14 and P16 come only from the spec's words, because their source files are not in the repository. The interfaces of slices 0, 1a and 2 as they will land are not known. No feed has been witnessed live (O-1).
