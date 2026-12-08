import { moduleConsumedSections } from "./Modules";
import type { ReportView } from "../reportView";
import { UnusedSectionsView, type AuditScope } from "./EvidenceUnusedView";

export function EvidenceUnusedResolved({
  run,
  entries,
  snapshot,
  view,
  module,
}: Omit<AuditScope, "view"> & { view: ReportView }) {
  return (
    <UnusedSectionsView
      run={run}
      entries={entries}
      module={module}
      consumedFor={(entry, entryIndex) =>
        moduleConsumedSections({ entry, entryIndex, run, snapshot, view })
      }
    />
  );
}
