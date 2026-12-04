/** E-ST-14 (D188): a file the service read no text from is not shown as inspected. */
import { createRef } from "react";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { IntakeView } from "./intake";
import { DocumentFields } from "./DocumentsStep";

afterEach(cleanup);

const BIN = {
  source: "bin.pdf",
  kind: "unrecognised",
  period_end: undefined,
  executed: undefined,
  signal: "",
};
const GOOD = {
  source: "notes.txt",
  kind: "credit_agreement",
  period_end: "2025-12-31",
  executed: true,
  signal: "found 'Credit Agreement'",
};

function view(unread: string[]) {
  const docs = [BIN, GOOD];
  const rows = docs.map((d) => ({
    name: d.source,
    stored: d.source,
    pendingCopy: false,
    copied: false,
  }));
  const bare = { open: false, openPanel: vi.fn(), busy: false };
  return {
    step: "documents",
    unread,
    shownDocs: docs,
    documentRows: rows,
    inspected: new Map(docs.map((d) => [d.source, d.kind.replaceAll("_", " ")])),
    ignored: new Map(),
    repeatedContent: new Map(),
    read: true,
    inspections: 1,
    canRead: true,
    run: { as_of: "2025-12-31" },
    identity: { issuer_name: "", issuer_id: "" },
    comparison: { name: "", holds: "", files: [], fileProblem: "" },
    standing: { problem: "", working: {}, notes: {} },
    publicFilings: bare,
    addFiles: vi.fn(),
    discardDocument: vi.fn(),
    priorNote: "",
    issuerNotice: "",
    changeNotice: "",
    issuerId: "",
    submittedBy: "",
  } as unknown as IntakeView;
}

const draw = (v: IntakeView) =>
  render(<DocumentFields view={v} folderInput={createRef<HTMLInputElement>()} />);

describe("E-ST-14: a document with no readable text", () => {
  it("shows the warning badge and the sentence, not Inspected, for the unread file only", () => {
    draw(view(["bin.pdf"]));
    const rows = screen.getAllByRole("listitem");
    const bin = within(rows.find((r) => r.textContent.includes("bin.pdf")) as HTMLElement);
    expect(bin.getByText("No text read")).toBeVisible();
    expect(bin.queryByText("Inspected")).toBeNull();
    expect(bin.getByText(/bin\.pdf.*scanned or damaged file cannot be analysed/i)).toBeVisible();
    const good = within(rows.find((r) => r.textContent.includes("notes.txt")) as HTMLElement);
    expect(good.getByText("Inspected")).toBeVisible();
  });

  it("counts it as not read in the status line, and leaves the page free of the CLI prefix", () => {
    draw(view(["bin.pdf"]));
    expect(screen.getByText(/documents? inspected/)).toHaveTextContent(
      "1 document inspected, 1 could not be read",
    );
    expect(document.body.textContent).not.toContain("--sources:");
  });

  it("keeps the existing wording when every file read", () => {
    draw(view([]));
    expect(screen.getByText(/documents? inspected/)).toHaveTextContent(
      "2 documents inspected, 0 ignored.",
    );
    expect(screen.queryByText("No text read")).toBeNull();
  });
});
