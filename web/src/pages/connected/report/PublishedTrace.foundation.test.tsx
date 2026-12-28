import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { evidencePath, type OutputEntry, type Snapshot } from "../publishedReport";
import replay from "./leads/foundation/cp1_replay_tdg.json";
import { PublishedSource, PublishedTraceProvider } from "./PublishedTrace";

// The checked-in 81,606-byte handoff is byte-for-byte the shared preview's retained CP-1.
// Read the answer from Markdown, independently of the parsed sections the report receives.
const markdown = readFileSync(
  resolve(import.meta.dirname, "../../../../../tests/fixtures/live_2026_11_25/CP-1-replay-tdg.md"),
  "utf8",
).split("\n");
const entry: OutputEntry = {
  output: {
    id: "tdg/CP-1.md",
    module: "CP-1",
    label: "Financial foundation",
    href: "CP-1.md",
    sha256: "a".repeat(64),
  },
  selected: true,
  sections: replay.sections as OutputEntry["sections"],
};
const snapshot = { chips: {} } as Snapshot;

function pane(line: number) {
  const mounted = render(
    <PublishedTraceProvider snapshot={snapshot} folder="tdg" entries={[entry]} route="modules">
      <PublishedSource href={evidencePath("tdg", entry, line)} name="the record">
        View source
      </PublishedSource>
    </PublishedTraceProvider>,
  );
  fireEvent.click(screen.getByRole("button"));
  const dialog = screen.getByRole("dialog");
  return { dialog, close: mounted.unmount };
}

it("retains all eleven prose Basis lines from TransDigm Financial foundation", () => {
  const basis = markdown.flatMap((line, i) =>
    line.startsWith("Basis: ") ? [{ i, written: line.slice(7) }] : [],
  );
  expect(basis.map(({ i }) => i + 1)).toEqual([30, 42, 45, 50, 55, 60, 65, 70, 75, 78, 83]);
  for (const { i, written } of basis) {
    let first = i;
    while (first > 0 && markdown[first - 1]?.trim()) first--;
    const { dialog, close } = pane(first + 1);
    // The reader rule omits methodology codes after a module's written name, not source IDs.
    expect(within(dialog).getByRole("region", { name: "Basis" })).toHaveTextContent(
      written.replaceAll("Source readiness (CP-0)", "Source readiness"),
    );
    close();
  }
});

it("retains all 23 written chart bases and all seven accompanying notes in their respective panes", () => {
  const starts = markdown.flatMap((line, i) => (line.startsWith("### Chart data: ") ? [i] : []));
  expect(starts).toHaveLength(7);
  let basisCount = 0;
  for (const start of starts) {
    const tail = markdown.slice(start + 1);
    const header = tail.findIndex((line) => line.startsWith("|"));
    const rows = tail.slice(header + 2);
    const end = rows.findIndex((line) => !line.startsWith("|"));
    const basis = rows.slice(0, end).map((row) => row.split("|").at(-2)?.trim() ?? "");
    basisCount += basis.length;
    const note = rows.slice(end).find((line) => line.trim()) ?? "";
    expect(note).not.toBe("");
    const { dialog, close } = pane(start + header + 2);
    for (const text of [...basis, note]) expect(dialog).toHaveTextContent(text);
    close();
  }
  expect(basisCount).toBe(23);
});

it("retains the whole written module-limitation paragraph under Limitations", () => {
  const { dialog, close } = pane(87);
  const limitations = within(dialog).getByRole("region", { name: "Limitations" });
  expect(limitations).toHaveTextContent(
    "Covenant capacity is not inferred: the credit agreement and indentures are not supplied, so the contractual definitions of consolidated EBITDA and net debt are not established. Interim quarters were not rebuilt from the quarterly filings, so quarterly trends and a constructed fourth quarter are not available here. Maintenance and growth capital expenditure are not split by the issuer.",
  );
  close();
});
