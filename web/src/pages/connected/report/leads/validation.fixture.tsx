import { Fragment } from "react";
import { render } from "@testing-library/react";
import type { OutputEntry, Snapshot } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { Modules } from "../Modules";
import { PublishedTraceProvider } from "../PublishedTrace";
import { leadProps } from "./fixtures/load";
import { leadFor } from "./index";

export function renderValidationSlots(entry: OutputEntry) {
  const lead = leadProps(entry);
  return render(
    <>
      {leadFor("CP-5")
        ?.slots?.slice(0, 2)
        .map((slot) => (
          <Fragment key={slot.id}>{slot.read(lead)?.content}</Fragment>
        ))}
    </>,
  );
}

export function renderValidationPage(entry: OutputEntry) {
  const { run } = leadProps(entry);
  const snapshot = { chips: {} } as Snapshot;
  const view: ReportView = {
    entries: [entry],
    modules: [{ id: "CP-5", name: "Evidence validation", state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  };
  return render(
    <PublishedTraceProvider
      snapshot={snapshot}
      folder={run.folder}
      entries={view.entries}
      route="modules"
    >
      <Modules snapshot={snapshot} view={view} run={run} module="CP-5" />
    </PublishedTraceProvider>,
  );
}
