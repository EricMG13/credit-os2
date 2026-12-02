import { screen } from "@testing-library/react";
import { expect } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { Modules } from "../Modules";

/** For tests only: the module page of one delivered output, as the run's report draws it. */
export function modulePage(entry: OutputEntry, module: string, name: string, asOf = "2025-03-31") {
  const view: ReportView = {
    entries: [entry],
    modules: [{ id: module, name, state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  };
  return (
    <Modules
      view={view}
      run={{ folder: "run", issuer: "Issuer", asOf } as PublishedRun}
      snapshot={{ chips: {} } as Snapshot}
    />
  );
}

/** For tests only: the named cards drawn, in page order, must be the expected ones less `absent`. */
export function expectCardOrder(names: readonly string[], absent: readonly string[] = []) {
  const labels = [
    ...new Set(
      screen
        .getAllByRole("region")
        .map((node) => node.getAttribute("aria-label"))
        .filter((label) => label !== null && names.includes(label)),
    ),
  ];
  expect(labels).toEqual(names.filter((name) => !absent.includes(name))); // G-6
}
