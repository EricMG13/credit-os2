import type { OutputEntry } from "../../publishedReport";
import { Modules } from "../Modules";
import { PublishedTraceProvider } from "../PublishedTrace";
import { leadProps } from "./lead.fixture";

export function securityPage(entry: OutputEntry, asOf = "2025-03-31", withTrace = false) {
  const { snapshot, run, view } = leadProps(entry);
  const page = (
    <Modules
      view={{
        ...view,
        modules: [{ id: "CP-3", name: "Security selection", state: "Delivered", outputs: [entry] }],
      }}
      run={{ ...run, asOf }}
      snapshot={{ ...snapshot, chips: {} }}
    />
  );
  return withTrace ? (
    <PublishedTraceProvider
      snapshot={{ ...snapshot, chips: {} }}
      folder={run.folder}
      entries={[entry]}
      route="modules"
    >
      {page}
    </PublishedTraceProvider>
  ) : (
    page
  );
}
