import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { LibraryIndex } from "../publishedReport";
import { groupIssuers, libraryChoices } from "./group";
import { ShelfList } from "./ShelfList";

// R18-14 and R18-17, hand-copied from the re-review's and the pre-merge review's probes. Halden is
// one issuer with runs of two pathways; the shelf is filtered to one of them.
const asked: string[] = [];
beforeEach(() => {
  asked.length = 0;
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string) => {
      asked.push(input);
      return Promise.resolve(Response.json(null));
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const entry = (id: string, date: string, title: string) => ({
  id,
  name: "Halden Aerostructures",
  issuer: "Halden Aerostructures",
  ticker: "HAL",
  title,
  date,
  sector: "Aerospace",
  period: "FY2026",
  metrics: {},
});
const lead = { module: "CP-2", output: "x/CP-2.md", sha256: "a".repeat(64), line: 1, text: "Ok." };
const published = (folder: string, pathway: string, publishedAt: string) => ({
  folder,
  issuerKey: "halden",
  pathway,
  publicationVerified: true,
  assessmentScope: "standard",
  publishedAt,
  lead,
});
const unpublished = (folder: string, pathway: string) => ({
  folder,
  issuerKey: "halden",
  pathway,
  publicationVerified: false,
  assessmentScope: "unverified",
  publishedAt: null,
  lead: null,
});
const shelf = (rows: ReturnType<typeof groupIssuers>) =>
  render(
    <ShelfList
      rows={rows}
      sort="issuer"
      groupBy="none"
      news={undefined}
      slots={new Map()}
      today="2026-12-01"
    />,
  );

it("R18-14: Latest marks the latest published run across pathways whatever filter is on", () => {
  const index = {
    catalogue: {
      real: [
        entry("full", "2026-03-31", "Full credit assessment"),
        entry("lite", "2025-12-31", "Lite credit assessment"),
      ],
    },
    workspace: {
      runs: {
        a: published("full", "credit_snapshot", "2026-04-02T09:00:00+00:00"),
        b: published("lite", "lite_credit_assessment", "2026-01-05T09:00:00+00:00"),
      },
    },
  } as unknown as LibraryIndex;
  const lite = libraryChoices(index).pathways.find((p) => /Lite/i.test(p));
  if (!lite) throw new Error("no Lite pathway label");
  shelf(groupIssuers(index, lite));
  const row = screen
    .getByRole("heading", { level: 3, name: "Halden Aerostructures" })
    .closest("li");
  if (!row) throw new Error("no row");
  fireEvent.click(within(row).getByRole("button", { name: /Show runs/ }));
  const items = within(within(row).getByRole("region", { name: /Runs/ })).getAllByRole("listitem");
  expect(items[0]?.textContent).toContain("31 March 2026");
  expect(items[0]?.textContent).toContain("Latest");
  expect(items[1]?.textContent).not.toContain("Latest");
});

it("R18-14: with the filtered pathway unpublished, Latest still marks the issuer's latest published run", () => {
  const index = {
    catalogue: {
      real: [
        entry("deep", "2026-03-31", "Deep credit assessment"),
        entry("lite", "2025-12-31", "Lite credit assessment"),
      ],
    },
    workspace: {
      runs: {
        d: unpublished("deep", "deep_credit_assessment"),
        l: published("lite", "lite_credit_assessment", "2026-01-05T09:00:00+00:00"),
      },
    },
  } as unknown as LibraryIndex;
  shelf(groupIssuers(index, "Deep credit assessment"));
  const row = screen.getByRole("listitem");
  fireEvent.click(within(row).getByRole("button", { name: /Show runs/ }));
  const items = within(within(row).getByRole("region", { name: /Runs/ })).getAllByRole("listitem");
  expect(items[0]?.textContent).not.toContain("Latest");
  expect(items[1]?.textContent).toContain("31 December 2025");
  expect(items[1]?.textContent).toContain("Latest");
});

it("R18-17: a filtered row with no report of its pathway reads no other pathway's report", async () => {
  const index = {
    catalogue: {
      real: [
        entry("halden-deep", "2026-03-31", "Deep credit assessment"),
        entry("halden-lite", "2025-12-31", "Lite credit assessment"),
      ],
    },
    workspace: {
      runs: {
        d: unpublished("halden-deep", "deep_credit_assessment"),
        l: published("halden-lite", "lite_credit_assessment", "2026-01-05T09:00:00+00:00"),
      },
    },
  } as unknown as LibraryIndex;
  const rows = groupIssuers(index, "Deep credit assessment");
  expect(rows).toHaveLength(1);
  shelf(rows);
  const row = screen.getByRole("listitem");
  expect(within(row).getByText("No published report")).toBeInTheDocument();
  expect(within(row).getAllByText("No report published").length).toBeGreaterThan(0);
  fireEvent.click(within(row).getByRole("button", { name: /Show runs/ }));
  await new Promise((resolve) => setTimeout(resolve, 50));
  expect(within(row).getByText("No report to read dates from")).toBeInTheDocument();
  expect(asked).toEqual([]);
});
