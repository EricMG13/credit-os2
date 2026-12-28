# Changes for the work PC

From `d5c6aa0e3729` (the version the work PC last adapted) to `643a01d7f6c2` (2026-12-05T11:31:04Z). 30 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `6644e1b51` 2026-12-05 docs(work-pc): change pack for d5c6aa0e3
- `5b58276cf` 2026-12-05 fix(library): audit S1 — sector order, gap notes, filters, keyboard, row cap, Unverified chip (Merge pull request #377 from EricMG13/fix/audit-s1-library)
- `643a01d7f` 2026-12-05 fix(shell): session-ended card and Admin-only drawing (audit T0a) (Merge pull request #373 from EricMG13/fix/audit-t0a-shell)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +2 −1 | L474-475 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_audit_t0_local_401.py` | +61 −0 | L1-61 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/clean-sheet/NotificationsBell.unread.test.tsx` | +1 −0 | L90 |
| modified | `web/src/clean-sheet/OpsPages.test.tsx` | +3 −1 | L284-285, L302 |
| modified | `web/src/clean-sheet/RecoveryStates.tsx` | +28 −7 | L94-101, L120-123, L126-141 |
| added | `web/src/clean-sheet/opsData.audit.test.tsx` | +35 −0 | L1-35 |
| modified | `web/src/clean-sheet/opsData.ts` | +2 −7 | L2, L24 |
| modified | `web/src/pages/connected/ConnectedApp.tsx` | +74 −27 | L1-9, L20, L22, L172, L192-199, L242-243, L254-255, L257, L268, L296-304, L310-312, L317, L324-326, L350-353, L358, L362-369, L437-455 |
| modified | `web/src/pages/connected/LibraryIndex.tsx` | +9 −4 | L136-137, L153-158, L187 |
| modified | `web/src/pages/connected/Workspace.tsx` | +2 −2 | L51, L110 |
| added | `web/src/pages/connected/activity.audit.test.tsx` | +85 −0 | L1-85 |
| added | `web/src/pages/connected/adminGate.audit.test.tsx` | +112 −0 | L1-112 |
| modified | `web/src/pages/connected/api.ts` | +91 −2 | L357-425, L644-665 |
| modified | `web/src/pages/connected/libraryRows/group.test.ts` | +15 −1 | L24, L242-255 |
| modified | `web/src/pages/connected/libraryRows/group.ts` | +12 −4 | L17-18, L57, L145-148, L153-157 |
| modified | `web/src/pages/connected/libraryRows/nextEvent.ts` | +1 −1 | L21 |
| modified | `web/src/pages/connected/libraryTable/LibraryTable.test.tsx` | +3 −2 | L80, L84-85 |
| modified | `web/src/pages/connected/libraryTable/LibraryTable.tsx` | +50 −36 | L39, L64, L201, L204, L328, L339-344, L407, L440-454, L456-478 |
| modified | `web/src/pages/connected/libraryTable/adapter.test.ts` | +1 −1 | L147 |
| modified | `web/src/pages/connected/libraryTable/adapter.ts` | +12 −4 | L115, L118-119, L135-141, L147-148 |
| modified | `web/src/pages/connected/libraryTable/columns.tsx` | +3 −1 | L22, L58, L63 |
| added | `web/src/pages/connected/libraryTable/filters.audit.test.tsx` | +94 −0 | L1-94 |
| modified | `web/src/pages/connected/libraryTable/gridKeys.ts` | +4 −2 | L5-7, L27 |
| added | `web/src/pages/connected/libraryTable/keys.audit.test.tsx` | +111 −0 | L1-111 |
| modified | `web/src/pages/connected/libraryTable/model.ts` | +10 −3 | L72-73, L300-305, L307, L309 |
| added | `web/src/pages/connected/libraryTable/sectorGroups.audit.test.tsx` | +149 −0 | L1-149 |
| added | `web/src/pages/connected/libraryTable/unverified.audit.test.tsx` | +87 −0 | L1-87 |
| modified | `web/src/pages/connected/libraryTable/useRowWindow.ts` | +1 −1 | L19 |
| added | `web/src/pages/connected/session.audit.test.tsx` | +113 −0 | L1-113 |
| modified | `web/src/pages/connected/shellFinalAudit.test.tsx` | +1 −1 | L76 |
