// SYNTHETIC publication builders for the purpose report tests.
import { render } from "@testing-library/react";
import type { PublishedRun, Section, Snapshot, Table } from "../publishedReport";
import { reportExports, type ExportId } from "./reportExport";

export const folder = "verified-fixture";
export const date = "2025-11-30";

export function text(heading: string, value: string, line = 10): Section {
  return {
    heading,
    level: 3,
    line: line - 1,
    blocks: [{ type: "text", line, end: line, text: value }],
  };
}

export function context(heading: string, line = 3): Section {
  return { level: 2, heading, line, blocks: [] };
}

export function table(heading: string, headers: string[], cells: string[][], line = 20): Section {
  const block: Table = {
    type: "table",
    line,
    headers,
    rows: cells.map((values, index) => ({ line: line + index + 2, cells: values })),
  };
  return { heading, level: 3, line: line - 1, blocks: [block] };
}

export function publication(pathway: string) {
  const run: PublishedRun = {
    issuer: "Example Issuer",
    pathway,
    folder,
    asOf: date,
    period: "",
    title: "",
    publicationVerified: true,
    assessmentScope: "partial",
    modules: {},
    evidence: {
      sources: [],
      unused: [],
      unrecorded: [],
      noSourcesModules: [],
      handoffs: [],
      zip: null,
      downloads: [],
      record: { hashes: [], instructions: [], calls: [], cap: null },
    },
  };
  const snapshot: Snapshot = {
    reportFolder: folder,
    catalogue: { real: [] },
    workspace: { runs: { [folder]: run }, outputs: {}, handoffs: {}, models: [] },
    chips: {},
  };
  function add(module: string, sections: Section[], key = "selected") {
    const id = `${folder}/${module}-${key}.md`;
    const sha256 = (Object.keys(snapshot.workspace.outputs).length + 1)
      .toString(16)
      .padStart(64, "a");
    snapshot.workspace.outputs[id] = { id, run: folder, module, sha256, label: "", href: "" };
    snapshot.workspace.handoffs[sha256] = sections;
    const slot = run.modules[module] ?? { outputs: [], default: id };
    slot.outputs.push(id);
    run.modules[module] = slot;
    return { id, sha256 };
  }
  return { snapshot, run, add };
}

export function open(snapshot: Snapshot, id: ExportId) {
  const report = reportExports(snapshot, folder, "live").resolve(id);
  if (report.state !== "ready") throw new Error(report.reason);
  return render(report.document.content);
}
