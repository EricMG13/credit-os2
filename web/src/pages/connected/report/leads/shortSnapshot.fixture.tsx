import { render } from "@testing-library/react";
import { moduleName } from "../../api";
import type { OutputEntry, Snapshot } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { Modules } from "../Modules";
import { PublishedTraceProvider } from "../PublishedTrace";
import { leadProps } from "./fixtures/load";

export const SNAPSHOT_SHA = "a".repeat(64);

function SnapshotPage({
  entry: source,
  pathway = "custom",
}: {
  entry: OutputEntry;
  pathway?: string;
}) {
  const entry = { ...source, output: { ...source.output, sha256: SNAPSHOT_SHA } };
  const run = { ...leadProps(entry).run, pathway };
  const snapshot = { chips: {} } as Snapshot;
  const view: ReportView = {
    entries: [entry],
    modules: [
      {
        id: "CP-L10",
        name: moduleName("CP-L10", pathway),
        state: "Delivered",
        outputs: [entry],
      },
    ],
    catalogue: undefined,
    lead: undefined,
    models: [],
  };
  return (
    <PublishedTraceProvider
      snapshot={snapshot}
      folder={run.folder}
      pathway={pathway}
      entries={view.entries}
      route="modules"
    >
      <Modules snapshot={snapshot} view={view} run={run} module="CP-L10" />
    </PublishedTraceProvider>
  );
}

export const renderSnapshotPage = (entry: OutputEntry, pathway?: string) =>
  render(<SnapshotPage entry={entry} pathway={pathway} />);
