# Prompt for the work PC

Paste everything below the line into the work PC's coding assistant. Replace
`<DOWNLOAD>` with the repository folder extracted from the new full source archive
and `<ADAPTED>` with the work PC's working copy.

---

Update my adapted copy of this repository from a published change-pack download. Do not invent changes:
every edit must come from the download or from an adaptation already in my copy.

- `<DOWNLOAD>`: the new, unchanged archive of a published commit. Read only; never edit it.
- `<ADAPTED>`: my working copy, already adapted to this PC. This is what you update.

`<DOWNLOAD>/docs/work-pc/README.md` explains the change packs and the tool used below.
For live Sector RV inputs, follow the [Sector RV setup and acceptance checks](checklists/REPORT.md#sector-rv-on-the-work-pc) when syncing the adapted copy.

## 1. Back up and gather

1. Copy `<ADAPTED>` to `<ADAPTED>-backup-<today's date>` before changing anything.
2. To obtain `<DOWNLOAD>`, open the latest successful "work-pc pack" run on `main` for
   `.github/workflows/work-pc-pack.yml` with event `push` or `workflow_dispatch` whose summary
   says `download: yes`. Open the run from
   <https://github.com/EricMG13/credit-os2/actions/workflows/work-pc-pack.yml>.
   A run saying `download: no` is never a source. A failed run is never a source.
   Never use the `work-pc-packs` branch's ZIP.
   On the run page, open the run's own commit and confirm GitHub shows it on branch `main`.
   A tag named `main` can also appear on the run page. Verify the branch on the commit page.
   Open the summary's commit and confirm GitHub shows it on branch `work-pc-packs`.
   Stop if either check fails. Copy `commit` from the summary and download
   `https://github.com/EricMG13/credit-os2/archive/<commit>.zip`. Confirm the extracted
   `docs/work-pc/manifest.json` `head` equals the summary's `head` before running anything from it.
   Then run `python "<DOWNLOAD>/tools/work_pc_delta.py" check "<DOWNLOAD>"`. Continue only if it
   prints `identical`. Otherwise, stop and ask.
3. Read `head` and `last_pack` from `<ADAPTED>/docs/work-pc/manifest.json`. On the first sync,
   if that file is missing, use the bundled baseline named in step 2. It has no `last_pack` cutoff.
   Before looking for new packs, exclude folders numbered at or below the adapted `last_pack`.
   Gaps are normal. A number is issued once and never reused while the pack branch is neither
   deleted nor rewritten.
4. If the lowest-numbered pack above the adapted `last_pack` has a `SYNC.json` `base` that
   is not the adapted manifest's `head`, folders numbered at or below the adapted `last_pack`
   are history, are not new packs and are never applied. Package and dependency changes come
   only from comparing the verified old tree, checked against the adapted manifest, with the
   new download, never from replaying packs.
   Use the missing-packs procedure in the [README](README.md#old-packs-are-removed): verify
   the old tree there and use it as the full old upstream text for the uncovered range.
   Otherwise, of the download's remaining pack folders, count as new only those missing
   from `<ADAPTED>/docs/work-pc/syncs/`. Read `CHANGES.md` for each new pack.

## 2. Plan

Run:

```
python <DOWNLOAD>/tools/work_pc_delta.py plan --new <DOWNLOAD> --adapted <ADAPTED>
```

If it says `manifest.json not found` (the first sync only), add
`--base-manifest <DOWNLOAD>/docs/work-pc/baselines/04e7221.json`: my copy was adapted
from commit `04e7221` (the visuals stack, PR #41).

Each line is an action for one file:
- `copy`: changed upstream, never adapted here. Take the download's version.
- `delete`: removed upstream, never adapted here. Delete it.
- `merge`: changed upstream and adapted here. Needs step 5.
- `keep`: adapted here (or a file only this PC has), unchanged upstream. Leave it.

## 3. Packages first

If step 1, item 4 calls for missing-packs recovery, compare `pyproject.toml` and `uv.lock`
in the verified old tree with those in `<DOWNLOAD>`. Use only that comparison for the
package and dependency changes.

Otherwise, use the "Packages and versions" tables from the new packs' `CHANGES.md`.
The latest pack wins.

Apply the version changes using this PC's usual package source. If a version cannot be
installed here, stop and tell me which package and version.

## 4. Copy and delete

Apply every `copy` and `delete` line exactly. Before deleting, search `<ADAPTED>` for
imports or references to that file from `keep`/`merge` files. If any exist, list them
in the report instead of deleting.

## 5. Merge

For each `merge` file:
1. In missing-packs recovery, use the file in the verified old tree as the old upstream
   text. Compare it with the file in `<DOWNLOAD>` for the upstream change. Otherwise, find
   the file in the new packs. `CHANGES.md` gives the `Where` lines and `changes.patch`
   gives the exact hunks, oldest pack first. Use the `-` and context lines as the old
   upstream text.
2. Work out this PC's adaptation by comparing `<ADAPTED>` with that old upstream text.
3. Start from the download's version and re-apply that adaptation, keeping the
   adaptation's intent where the upstream code around it moved or changed.
4. If the upstream change makes the adaptation unnecessary, or the two cannot be
   reconciled, keep the download's version and list the file in the report.

## 6. Adapt new code the same way

From the `keep` and `merge` files, list the kinds of adaptation this PC makes (for
example paths, proxy or network settings, package sources, unavailable tools). In
missing-packs recovery, find the changed lines in `copy` files by comparing the verified
old tree with `<DOWNLOAD>`. Otherwise, use the `Where` lines from the new packs. Read
added files in full. Apply the same adaptations wherever the new code needs them.

## 7. Record the sync

Only when steps 3–6 are done, replace `<ADAPTED>/docs/work-pc/` with
`<DOWNLOAD>/docs/work-pc/`. The next sync uses its `manifest.json` as the starting point.

## 8. Verify

1. `python <DOWNLOAD>/tools/work_pc_delta.py check <ADAPTED>` must list only files
   that are `keep`/`merge` in the plan, plus files adapted in step 6. Explain any others.
2. Run this PC's usual fast checks or tests on the changed areas. Do not run anything
   that calls a paid model provider.
3. When the sync changes Coverage's Bloomberg check or the external-PDF worker, run the
   [native Bloomberg check proof](checklists/COVERAGE.md#prove-the-bloomberg-coverage-check-on-windows)
   and the [Windows PDF limit proof](checklists/PLATFORM.md#prove-windows-pdf-resource-limits)
   for the affected features.

## Report

Reply with:
- the packs processed (first and last number), whether you used missing-packs recovery,
  and the counts of copy, delete, merge and keep;
- the package changes applied, or not applied and why;
- each merged file: the adaptation re-applied, or why the download's version was kept;
- the files adapted in step 6 and the adaptation used;
- deletions withheld, and anything that failed in step 8;
- the backup folder's path.
