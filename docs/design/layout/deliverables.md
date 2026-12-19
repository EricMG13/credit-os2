# Report · Deliverables

## Purpose and source contract

Let the reader open the run's deliverables: one Credit Snapshot HTML tile (opens the interactive report; the Thesis fields are inside that report) and one print tile per purpose report. File downloads (handoffs, zip, hashes) are in Evidence, not here. `Deliverables` in `web/src/pages/connected/ReportLibrary.tsx` reads the report folder and the report's export options. The tile is a file-selection surface, not a report-content renderer.

## Layout and components

- Keep shared report shell/header/tabs.
- Present tiles with a reader-safe title, caption and one action: the Credit Snapshot tile opens the interactive HTML report in a new tab; each purpose tile opens the browser's print dialog. Tiles only: do not preview or reproduce file contents.
- **Reuse:** report shell, `PageHeader`, `Tabs`, `DeliverableTileBody` and `CreditSnapshotReview` (the proposed-recommendation review line under the Credit Snapshot tile), all in `web/src/pages/connected/ReportLibrary.tsx`. `ArtifactDownloads` (`web/src/pages/connected/report/ArtifactDownloads.tsx`) serves Evidence, not this page.
- **New composition:** the tile grid and its empty state. No content-specific tile is introduced.

At 1280, use a balanced grid of artifact tiles. At 1024, reduce columns while preserving reading order and full labels. Do not allow a filename or title to force horizontal overflow.

## Data, trace and states

Use only the report's export options and the Credit Snapshot availability the run supplies. Keep source paths, hashes and internal identifiers in Evidence; the reader tile uses a safe label. Do not claim a deliverable exists when none is available (the page then says no deliverables are available, with the reason), and do not synthesize a preview.

Draw loading and the no-deliverables state. A failed action reports the failure; do not swallow it. The tile must not expose raw trace payload.

## Offline placeholder wireframe

[Open the standalone deliverables wireframe](wireframes/deliverables.html). This generic layout follows its screen map and contains no source values.
