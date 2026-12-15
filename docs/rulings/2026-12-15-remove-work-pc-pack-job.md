# Ruling: the work-PC pack job is removed

**Status:** ruled by the owner 2026-12-15: "remove work pc job".
**By:** owner.

- `.github/workflows/work-pc-pack.yml`, its publisher `tools/work_pc_publish.py` and that publisher's tests are removed. No pack is made on a push to `main`, and nothing writes a `work-pc-packs` branch.
- `tools/work_pc_delta.py` stays. A pack is made by hand when the work PC needs an update ([Making a pack](../work-pc/README.md#making-a-pack)).
