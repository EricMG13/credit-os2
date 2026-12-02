// S2 answer key T8 + T13: the Key findings leads and the prose timeline, read from the tracked
// CP-5 handoff.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, expect, it } from "vitest";
import type { PublishedRun, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import { fixtureEntry } from "./leads/markdown.fixture";
import { Modules } from "./Modules";

afterEach(cleanup);

const CP5 = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "../../../../../proof/handoffs/CP-5.md",
);

function page() {
  const entry = fixtureEntry("CP-5", CP5);
  const view = {
    entries: [entry],
    modules: [{ id: "CP-5", name: "Evidence validation", state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  } as unknown as ReportView;
  const run = { folder: "r", issuer: "Issuer", asOf: "2026-10-31", pathway: null } as PublishedRun;
  render(<Modules snapshot={{ chips: {} } as Snapshot} run={run} view={view} module="CP-5" />);
  return {
    header: screen.getByRole("region", { name: "Evidence validation" }),
    findings: screen.getByRole("region", { name: "Findings" }),
  };
}

const LEAD = "Interest cover is thin at 3.1x";
const FULL = "The synthetic issuer's cover is thin at 3.1x.";

it("draws Bottom line and Key findings leads open", () => {
  const { header, findings } = page();
  expect(within(header).getByText("One item was observed")).toBeVisible();
  expect(within(findings).getByText(LEAD)).toBeVisible();
});

it("numbers the key finding leads", () => {
  const li = within(page().findings).getByText(LEAD).closest("li");
  expect(li).not.toBeNull();
  expect(li?.closest("ol")).not.toBeNull();
  expect((li?.textContent ?? "").trim().startsWith("1.")).toBe(true);
});

it("gives each lead its source icon", () => {
  const { header, findings } = page();
  for (const [region, lead] of [
    [header, "One item was observed"],
    [findings, LEAD],
  ] as const) {
    const li = within(region).getByText(lead).closest("li");
    expect(li).not.toBeNull();
    expect(li?.querySelector("[aria-haspopup='dialog'], [aria-disabled='true']")).not.toBeNull();
  }
});

it("opens the full paragraphs behind Read more", () => {
  const { findings } = page();
  // Controller amendment (C-S3-13): other paragraphs with a Lead line (e.g. Contrary evidence)
  // carry their own Read more under C-O20, so the query is narrowed to this finding's item.
  const item = within(findings).getByText(LEAD).closest("li");
  expect(item).not.toBeNull();
  const own = within(item as HTMLElement);
  const before = own.queryByText(FULL);
  if (before) expect(before).not.toBeVisible();
  const buttons = own.getAllByRole("button", { name: "Read more" });
  expect(buttons).toHaveLength(1);
  fireEvent.click(buttons[0] as HTMLElement);
  const full = own.getByText(FULL);
  expect(full).toBeVisible();
  expect(full.closest("[data-timeline]")).not.toBeNull();
});

it("draws no lead of its own", () => {
  const { header } = page();
  expect(within(header).getAllByText(/^One item was observed$/)).toHaveLength(1);
  expect(within(header).queryByRole("heading", { name: "One item was observed" })).toBeNull();
});
