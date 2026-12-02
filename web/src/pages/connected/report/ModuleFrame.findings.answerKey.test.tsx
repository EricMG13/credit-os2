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
  return screen.getByRole("region", { name: "Evidence validation" });
}

const LEAD = "Interest cover is thin at 3.1x";
const FULL = "The synthetic issuer's cover is thin at 3.1x.";

it("draws Bottom line and Key findings leads open", () => {
  const region = page();
  expect(within(region).getByText("One item was observed")).toBeVisible();
  expect(within(region).getByText(LEAD)).toBeVisible();
});

it("numbers the key finding leads", () => {
  const li = within(page()).getByText(LEAD).closest("li");
  expect(li).not.toBeNull();
  expect(li?.closest("ol")).not.toBeNull();
  expect((li?.textContent ?? "").trim().startsWith("1.")).toBe(true);
});

it("gives each lead its source icon", () => {
  const region = page();
  for (const lead of ["One item was observed", LEAD]) {
    const li = within(region).getByText(lead).closest("li");
    expect(li).not.toBeNull();
    expect(li?.querySelector("[aria-haspopup='dialog'], [aria-disabled='true']")).not.toBeNull();
  }
});

it("opens the full paragraphs behind Read more", () => {
  const region = page();
  const before = within(region).queryByText(FULL);
  if (before) expect(before).not.toBeVisible();
  const more = within(region).getAllByText((_, el) => el?.textContent === "Read more")[0];
  expect(more).toBeDefined();
  fireEvent.click(more as HTMLElement);
  const full = within(region).getByText(FULL);
  expect(full).toBeVisible();
  expect(full.closest("[data-timeline]")).not.toBeNull();
});

it("draws no lead of its own", () => {
  const region = page();
  expect(within(region).getAllByText(/^One item was observed$/)).toHaveLength(1);
  expect(within(region).queryByRole("heading", { name: "One item was observed" })).toBeNull();
});
