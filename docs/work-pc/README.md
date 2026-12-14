# Work-PC change packs

The work PC gets this repository as a source ZIP (no git) and keeps its own adapted
copy. This folder tells it exactly what changed since the version it last adapted, so
it only re-checks those places.

## What is here

| Path | Contents |
|---|---|
| `syncs/<NNN>_<date>_<base>-<head>/CHANGES.md` | Start here. Package/version changes first (`pyproject.toml` requirements and every `uv.lock` version, transitive included), then the PRs merged, then every changed file with its status, `+/−` lines and **`Where`**: the line ranges in the new version to open. |
| `syncs/<NNN>_<date>_<base>-<head>/changes.patch` | The exact unified diff for the same range, for reading hunk by hunk. |
| `syncs/<NNN>_<date>_<base>-<head>/SYNC.json` | `base` and `head` commits of that pack. |
| `manifest.json` | The git blob hash of every file at the newest pack's `head`, that `head`, and `last_pack`, the highest pack number issued so far. |
| `baselines/04e7221.json` | The same for `04e7221`, the version the work PC first adapted (first sync only). |
| `WORK-PC-GO-LIVE-PROMPT.md` | First-time setup: takes the app from a published download to live on the work PC, through five owner approval gates, and releases it to the shared folder. |
| `checklists/PLATFORM.md` | Install, adaptations, sign-in and the copy to the share. |
| `checklists/SIGNAL.md`, `COVERAGE.md`, `REPORT.md`, `LIBRARY.md` | One checklist per surface, each signed by the owner. |
| `../TODO.md` | The open list. Its first table is the items only the work PC can close. |
| `WORK-PC-PROMPT.md` | The change-pack prompt for every later update. |
| `WORK-PC-PDF-OCR.md` | Approved work-PC PDF, OCR, and `.pptx` runtime stack (`pypdfium2==5.15.2` optional extra, `pdftoppm`/`tesseract` numeric validation, optional `pdfplumber` `x_tolerance=1.5`). |
| `WORK-PC-PERFORMANCE.md` | Work-PC performance notes: data stays on the local disk, an owner-approval option to mirror the shared release locally, and remaining HTTP serving improvements. |
| `audit-baseline.json` | Standalone hash baseline for the audit handoff archive. It preserves the existing numbered pack history. |

Packs and the current `manifest.json` are published on `work-pc-packs`, which is `main`
plus the packs. `main`'s own `manifest.json` stops at the last pack the old workflow
committed. Read `head` and `last_pack` in `docs/work-pc/manifest.json` on `main`.
Packs chain: each starts at the `head` of the one before it. Gaps are normal. A number is
issued once and never reused while the pack branch is neither deleted nor rewritten.

## Old packs are removed

Packs dated more than 14 days before today (the date in the folder name, which is the head
commit's own date, against today's date in UTC, so up to a day either way) are left out of
the commit that adds a new pack; the newest pack and the one before it always stay.
So the numbers in `syncs/` can start above `001`, and the removed packs exist only in
git history. Nothing else changes: `check` and `plan` read `manifest.json`, never old packs.

Use missing-packs recovery if the lowest-numbered pack above the adapted `last_pack`
has a `SYNC.json` `base` that is not the adapted manifest's `head`. Folders numbered at or
below the adapted `last_pack` are history, are not new packs and are never applied. Package
and dependency changes come only from comparing the verified old tree, checked against the
adapted manifest, with the new download, never from replaying packs that reappeared.
For a missing-packs recovery, use the old upstream version for the uncovered range:

1. Take `head` from `<copy>/docs/work-pc/manifest.json` (first sync: `04e7221`) and
   download that commit's ZIP from the source repository in the adaptations log.
   The audit handoff uses `https://github.com/EricMG13/credit-os2/archive/<head>.zip`;
   the historical baseline uses `https://github.com/EricMG13/RBOT-HTML/archive/<head>.zip`.
   `check <old download> --manifest <copy>/docs/work-pc/manifest.json` must print
   `identical` (first sync: `--manifest docs/work-pc/baselines/04e7221.json`).
2. Package changes: compare `pyproject.toml` and `uv.lock` in the old and the new download.
3. Merges: the old upstream text of a file is that file in the old download.

With git, use `git diff <adapted-head> <commit>`. Take `<adapted-head>` from the adapted
manifest and `<commit>` from the run summary for the download.

## On the work PC, after downloading

First time: give VS Code Copilot the [go-live prompt](WORK-PC-GO-LIVE-PROMPT.md). It installs and
adapts the app using the work PC's adapted `RBOT-HTML-main` as its guide, proves it offline and
live against the five [checklists](checklists/), stops at five owner approval gates, and copies a
read-only release to the shared folder. One host PC runs the live service; its data stays on
that PC's local disk. The development skills it uses (`confidence-review`, `sweep`, `security-review`
and others) are saved in `.agents/skills/`; it checks what the seat already has, then installs the rest.

The historical 2026-11-16 audit-handoff prompt is kept at
[docs/audit/2026-11-16-final/work-pc-init-prompt.md](../audit/2026-11-16-final/work-pc-init-prompt.md). Do not start from it.

Every later update: give the assistant the prompt in [`WORK-PC-PROMPT.md`](WORK-PC-PROMPT.md).
It backs up the adapted copy and verifies the download as described in [Making a pack](#making-a-pack).
It then runs:

```
python "<DOWNLOAD>/tools/work_pc_delta.py" plan --new "<DOWNLOAD>" --adapted "<copy>"
```

`plan` compares both folders with the manifest of the version the copy was adapted
from (`<copy>/docs/work-pc/manifest.json`) and marks each file:
`copy` (changed upstream only), `delete` (removed upstream only), `merge` (changed
upstream and adapted here) or `keep` (adapted here only). The first sync has no
manifest in the copy yet; pass `--base-manifest docs/work-pc/baselines/04e7221.json`
(the visuals stack, PR #41, the version the work PC first adapted).

After the update, copying this folder into the adapted copy records the sync, so the
next `plan` starts from it. `check` and `plan` need only Python 3.11 or later; no git.

## Making a pack

After each push to `main`, the workflow updates `work-pc-packs` with any new packs.
To run it by hand, open "work-pc pack" in Actions, choose **Run workflow**, select `main`,
and leave `start` empty.

To download a pack, open the latest successful "work-pc pack" run on `main` for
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
Use the extracted repository folder as `<DOWNLOAD>`.
Run `python "<DOWNLOAD>/tools/work_pc_delta.py" check "<DOWNLOAD>"`. Continue only if it
prints `identical`. Otherwise, stop and ask.

A refused run changes nothing. For `no record`, `invalid record` or `unrecorded tip`, the
owner dispatches `start: from-main`. It publishes no pack and no download. The next push to
`main` publishes the next pack if the tree at `main` differs from the published `head`
within pack scope, including changes from earlier pushes. The pack's `base` is main's own
manifest `head`. Use the missing-packs procedure. `refused: anchor`, `refused: anchor changed`,
`refused: anchor below published packs` and every `candidate rejected: …` refusal
(such as `candidate rejected: archive`) are repaired on main by PR.

- **Owner step O4**. Before readers use this download route, create a tag ruleset that restricts
  creation of tags matching the exact pattern `main`. Leave the bypass list empty.

## A large patch is split into numbered parts

A `changes.patch` of 64 MiB or more is split into parts of at most 64 MiB each, named
`changes.patch.1`, `changes.patch.2`, …, plus `changes.patch.json` metadata:

```json
{
  "format": "split",
  "total_length": <exact byte length of the whole patch>,
  "sha256": "<SHA-256 of the whole patch>",
  "parts": [
    { "file": "changes.patch.1", "offset": 0, "length": <bytes>, "sha256": "<SHA-256>" },
    { "file": "changes.patch.2", "offset": 67108864, "length": <bytes>, "sha256": "<SHA-256>" }
  ]
}
```

Every part is listed in `offset` order. Concatenating the parts in that order reproduces
the exact `changes.patch` bytes, including binary data and CRLF. `SYNC.json` records
`"patch": "changes.patch"` for a single file or `"patch": "changes.patch.json"` for a
split pack. A generated file at or over GitHub's 100 MiB limit is refused and the pack is
not published: the previous pack and `manifest.json` are left untouched.

### Reassemble and verify on a Windows work PC (no Git)

In PowerShell, from the pack folder, in filename order:

```powershell
Get-Content changes.patch.1, changes.patch.2, changes.patch.3 -Raw -Encoding Byte |
  Set-Content -Path changes.patch -AsByteStream -NoNewline
(Get-FileHash changes.patch -Algorithm SHA256).Hash.ToLower()   # matches changes.patch.json "sha256"
```

Or in `cmd`, concatenate the parts in index order with `copy /b`:

```bat
copy /b changes.patch.1+changes.patch.2+changes.patch.3 changes.patch
certutil -hashfile changes.patch SHA256
```

Then apply `changes.patch` as usual (`git apply` or a patch tool) and check the folder with
`python tools/work_pc_delta.py check <copy>`.
