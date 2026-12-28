// Controller answer key re-keyed under docs/rulings/2026-12-08-shaped-credit-narrative.md (amends
// D-34 & G-4): both lead-less and Lead-line paragraphs draw openly without "Read more"; written
// order, numbering, and one trace control per paragraph hold; none behind "Show N more".
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Section, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import { Modules } from "./Modules";

afterEach(cleanup);

const text = (line: number, value: string) => ({
  type: "text" as const,
  line,
  end: line,
  text: value,
});

function page(bottom: string[], findings: string[]) {
  const sections: Section[] = [{ heading: "Findings", level: 2, line: 1, blocks: [] }];
  if (bottom.length > 0)
    sections.push({
      heading: "Bottom line",
      level: 3,
      line: 2,
      blocks: bottom.map((value, at) => text(3 + at, value)),
    });
  if (findings.length > 0)
    sections.push({
      heading: "Key findings",
      level: 3,
      line: 20,
      blocks: findings.map((value, at) => text(21 + at, value)),
    });
  const entry = {
    selected: true,
    output: {
      id: "r/CP-L10.md",
      module: "CP-L10",
      label: "a",
      href: "",
      sha256: "a".repeat(64),
    },
    sections,
  } as unknown as OutputEntry;
  const view = {
    entries: [entry],
    modules: [{ id: "CP-L10", name: "Credit screening", state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  } as unknown as ReportView;
  const run = { folder: "r", issuer: "Issuer", asOf: "2026-10-31", pathway: null } as PublishedRun;
  render(<Modules snapshot={{ chips: {} } as Snapshot} run={run} view={view} module="CP-L10" />);
  return screen.getByRole("region", { name: "Credit screening" });
}

const position = (a: Node, b: Node) => a.compareDocumentPosition(b);

it("draws lead-less Key findings in full with no disclosure and no Read more", () => {
  page([], ["Cover is adequate.", "Liquidity is ample."]);
  expect(screen.getByText("Cover is adequate.")).toBeVisible();
  expect(screen.getByText("Liquidity is ample.")).toBeVisible();
  expect(screen.queryByText("Key findings", { selector: "summary" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Read more" })).toBeNull();
});

it("draws lead-less Bottom line paragraphs in full", () => {
  page(["The call is stable.", "A second paragraph."], []);
  expect(screen.getByText("The call is stable.")).toBeVisible();
  expect(screen.getByText("A second paragraph.")).toBeVisible();
});

it("keeps written order in a mixed section and renders the led paragraph openly with no Read more", () => {
  page([], ["Alpha stands.", "Lead: Beta lead\nBeta body.", "Gamma stands."]);
  const a = screen.getByText("Alpha stands.");
  const b = screen.getByText("Beta lead");
  const body = screen.getByText("Beta body.");
  const c = screen.getByText("Gamma stands.");
  expect(a).toBeVisible();
  expect(b).toBeVisible();
  expect(body).toBeVisible();
  expect(c).toBeVisible();
  expect(position(a, b) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(position(b, c) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Read more" })).toBeNull();
  const numbers = ["1.", "2.", "3."].map((n) =>
    screen.getAllByText(n, { exact: false }).find((el) => el.textContent.trim() === n),
  );
  for (const n of numbers) expect(n).toBeDefined();
  expect(
    position(numbers[0] as Node, numbers[1] as Node) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(
    position(numbers[1] as Node, numbers[2] as Node) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
});

// Ruling 18 REVISED: every key finding is drawn in full, none behind "Show N more"
// (module prose is never truncated).
it("draws all five lead-less findings in full, in written order, with no Show N more", () => {
  page([], ["One.", "Two.", "Three.", "Four.", "Five."]);
  const els = ["One.", "Two.", "Three.", "Four.", "Five."].map((t) => screen.getByText(t));
  for (const el of els) expect(el).toBeVisible();
  for (let i = 1; i < els.length; i++)
    expect(
      (els[i - 1] as Node).compareDocumentPosition(els[i] as Node) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  expect(screen.queryAllByText(/Show \d+ more findings/)).toHaveLength(0);
  expect(screen.queryByRole("button", { name: /Show \d+ more findings/ })).toBeNull();
});

it("gives a lead that cites a source one trace control and no Evidence link", () => {
  page([], ["Lead: Cover is thin (Annual report p.2)\nThe body text."]);
  expect(screen.queryByRole("link", { name: /Read this passage in Evidence/ })).toBeNull();
  const row = screen.getByText(/Cover is thin/).closest("li");
  expect(row).not.toBeNull();
  expect(
    within(row as HTMLElement)
      .getByText(/Cover is thin/)
      .closest("li")
      ?.querySelectorAll("[aria-haspopup='dialog'], [aria-disabled='true']"),
  ).toHaveLength(1);
});
