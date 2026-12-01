// R18-11 and the B2 ride-along: a row draws its issuer's latest PUBLISHED run (by as-of date; a tie
// goes to the later publication, then to Full, Deep, Lite, then the other pathways), whatever the
// pathway, and an issuer with no published run draws nothing of an unpublished one.
// Expected values are hand-written from the fixtures below, not read from the code.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { CatalogueRun, LibraryIndex, LibraryRun } from "../publishedReport";
import { groupIssuers } from "./group";
import { ShelfList } from "./ShelfList";

beforeEach(() => {
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.reject(new TypeError("no reads in this test"))),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const entry = (id: string, date: string, period: string, name = "Halden Aerostructures") =>
  ({
    id,
    name,
    issuer: name,
    ticker: "HAL",
    title: "Credit report",
    date,
    sector: "Aerospace",
    period,
    metrics: {},
  }) satisfies CatalogueRun;
const run = (folder: string, pathway: string, publishedAt: string | null, issuerKey = "halden") =>
  ({
    folder,
    issuerKey,
    pathway,
    publicationVerified: true,
    assessmentScope: "standard",
    publishedAt,
    lead: {
      module: "CP-2",
      output: `${folder}/CP-2.md`,
      sha256: "a".repeat(64),
      line: 1,
      text: "Ok.",
    },
  }) satisfies LibraryRun;

function draw(index: LibraryIndex, name = "Halden Aerostructures") {
  render(
    <ShelfList
      rows={groupIssuers(index)}
      sort="issuer"
      groupBy="none"
      news={undefined}
      slots={new Map()}
      today="2026-12-01"
    />,
  );
  const row = screen.getByRole("heading", { level: 3, name }).closest("li");
  if (!row) throw new Error("row not drawn");
  return row;
}

it("draws a newer published Lite over an older published Full", () => {
  const row = draw({
    catalogue: {
      real: [entry("full", "2025-12-31", "FY2025"), entry("lite", "2026-03-31", "FY2026")],
    },
    workspace: {
      runs: {
        a: run("full", "credit_snapshot", "2026-01-05T09:00:00+00:00"),
        b: run("lite", "lite_credit_assessment", "2026-04-02T09:00:00+00:00"),
      },
    },
  });
  const text = row.textContent;
  expect(text).toContain("Lite credit assessment");
  expect(text).toContain("31 March 2026");
  expect(text).toContain("FY26");
  expect(text).not.toContain("31 December 2025");
  expect(text).toContain("Delivered");
  expect(within(row).getByRole("link", { name: /^Open/ }).getAttribute("href")).toBe(
    "/report/lite",
  );
});

it("lets a newer run that is not published stand aside, and lists it in the run panel", () => {
  const row = draw({
    catalogue: {
      real: [entry("lite", "2026-03-31", "FY2026"), entry("full-new", "2026-06-30", "FY2026")],
    },
    workspace: {
      runs: {
        a: run("lite", "lite_credit_assessment", "2026-04-02T09:00:00+00:00"),
        b: { ...run("full-new", "credit_snapshot", null), publicationVerified: false },
      },
    },
  });
  const collapsed = row.textContent;
  expect(collapsed).toContain("31 March 2026");
  expect(collapsed).not.toContain("30 June 2026");
  fireEvent.click(within(row).getByRole("button", { name: /Show runs/ }));
  const panel = within(row).getByRole("region", { name: "Runs, Halden Aerostructures" });
  const items = within(panel).getAllByRole("listitem");
  // Newest first: the unpublished run leads the list, and "Latest" sits on the published Lite.
  expect(items).toHaveLength(2);
  expect(items[0]?.textContent).toContain("30 June 2026");
  expect(items[0]?.textContent).toContain("No report published");
  expect(items[0]?.textContent).not.toContain("Latest");
  expect(items[1]?.textContent).toContain("31 March 2026");
  expect(items[1]?.textContent).toContain("Latest");
});

it("breaks a same-day tie to the later publication, then to Full over Lite", () => {
  const later = groupIssuers({
    catalogue: {
      real: [entry("a-full", "2026-03-31", "FY2026"), entry("b-lite", "2026-03-31", "FY2026")],
    },
    workspace: {
      runs: {
        a: run("a-full", "credit_snapshot", "2026-04-01T09:00:00+00:00"),
        b: run("b-lite", "lite_credit_assessment", "2026-04-03T09:00:00+00:00"),
      },
    },
  });
  expect(later[0]?.standing.id).toBe("b-lite");
  const same = groupIssuers({
    catalogue: {
      real: [entry("a-lite", "2026-03-31", "FY2026"), entry("b-full", "2026-03-31", "FY2026")],
    },
    workspace: {
      runs: {
        a: run("a-lite", "lite_credit_assessment", "2026-04-01T09:00:00+00:00"),
        b: run("b-full", "credit_snapshot", "2026-04-01T09:00:00+00:00"),
      },
    },
  });
  expect(same[0]?.standing.id).toBe("b-full");
});

it("shows a dash and No report published, with no date or period, for an issuer with nothing published", () => {
  const row = draw(
    {
      catalogue: { real: [entry("d-2026", "2026-06-30", "FY2026", "Delta Corp")] },
      workspace: {
        runs: {
          n: {
            ...run("d-2026", "lite_credit_assessment", null, "delta"),
            publicationVerified: false,
          },
        },
      },
    },
    "Delta Corp",
  );
  const text = row.textContent;
  expect(text).toContain("No report published");
  expect(text).not.toContain("30 June 2026");
  expect(text).not.toContain("FY26");
  expect(within(row).queryByRole("link", { name: /^Open/ })).toBeNull();
  expect(within(row).getByText("No published report")).toBeInTheDocument();
});
