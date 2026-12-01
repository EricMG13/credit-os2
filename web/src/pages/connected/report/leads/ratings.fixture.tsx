import type { OutputEntry, PublishedRun, Snapshot } from "../../publishedReport";
import type { buildReportView } from "../../reportView";
import { Modules } from "../Modules";

export function ratingsPage(entry: OutputEntry) {
  const view: ReturnType<typeof buildReportView> = {
    entries: [entry],
    modules: [{ id: "CP-2H", name: "Ratings & triggers", state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  };
  return (
    <Modules
      view={view}
      run={{ folder: "run", issuer: "Issuer", asOf: "2025-04-30" } as PublishedRun}
      snapshot={{ chips: {} } as Snapshot}
    />
  );
}
