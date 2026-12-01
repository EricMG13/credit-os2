import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { CatalogueRun, LibraryRun } from "../publishedReport";
import { groupIssuers } from "./group";
import { ShelfList } from "./ShelfList";
import type { GroupBy, ShelfIndex, SortBy } from "./shelf";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// Hand-authored from the R18 answer key. TransDigm (Deep, as of 2024-09-30) and Northbridge
// (Credit Snapshot, as of 2025-03-31) are separate saved cases; Halden has two runs across pathways.
const entry = (
  id: string,
  name: string,
  date: string,
  title: string,
  sector: string,
  ticker: string | null,
  period: string,
): CatalogueRun => ({ id, name, issuer: name, ticker, title, date, sector, period, metrics: {} });

const published = (
  folder: string,
  issuerKey: string,
  pathway: string,
  publishedAt: string,
): LibraryRun => ({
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
});

const TD = "20261125-162721-01";
const NB = "20261130-205230-01";
const index = (news?: ShelfIndex["news"], preview?: ShelfIndex["preview"]): ShelfIndex => ({
  catalogue: {
    real: [
      entry(
        TD,
        "TransDigm Group Incorporated",
        "2024-09-30",
        "Deep credit assessment",
        "Aerospace",
        "TDG",
        "FY2024 / 2024-09-30",
      ),
      entry(
        NB,
        "Northbridge Synthetic Group",
        "2025-03-31",
        "Credit Snapshot",
        "Industrials",
        null,
        "FY2025",
      ),
      entry(
        "halden-2026",
        "Halden Aerostructures",
        "2026-03-31",
        "Credit Snapshot",
        "Aerospace",
        "HAL",
        "FY2026",
      ),
      entry(
        "halden-2025",
        "Halden Aerostructures",
        "2025-12-31",
        "Lite credit assessment",
        "Aerospace",
        "HAL",
        "FY2025",
      ),
    ],
  },
  workspace: {
    runs: {
      a: published(
        TD,
        "transdigm-group-incorporated",
        "deep_credit_assessment",
        "2026-11-25T16:27:21+00:00",
      ),
      b: published(
        NB,
        "northbridge-synthetic-group",
        "credit_snapshot",
        "2026-11-30T20:52:30+00:00",
      ),
      c: published(
        "halden-2026",
        "halden-aerostructures",
        "credit_snapshot",
        "2026-04-02T09:00:00+00:00",
      ),
      d: published(
        "halden-2025",
        "halden-aerostructures",
        "lite_credit_assessment",
        "2026-01-05T09:00:00+00:00",
      ),
    },
  },
  news,
  preview,
});

function draw(shelf: ShelfIndex, sort: SortBy = "issuer", groupBy: GroupBy = "none") {
  // No row is in view and no sort reads dates, so no report is read.
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.reject(new Error("no request expected"))),
  );
  return render(
    <ShelfList
      rows={groupIssuers(shelf)}
      sort={sort}
      groupBy={groupBy}
      news={shelf.news}
      slots={new Map([["Aerospace", 3]])}
    />,
  );
}

const rowOf = (name: string) => {
  const row = screen
    .getAllByRole("listitem")
    .find((item) => within(item).queryByRole("heading", { name }));
  if (!row) throw new Error(`no row for ${name}`);
  return row;
};

it("draws one row per issuer with ticker, sector, latest report pathway, period and state, Open and View in Coverage", () => {
  draw(index());
  expect(screen.getAllByRole("listitem")).toHaveLength(3);
  const td = within(rowOf("TransDigm Group Incorporated"));
  expect(td.getByText("TDG · Aerospace")).toBeVisible();
  expect(td.getByText("Deep credit assessment")).toBeVisible();
  expect(td.getByText("FY24")).toBeVisible();
  expect(td.getByText("30 September 2024")).toBeVisible();
  expect(td.getByText("Delivered")).toBeVisible();
  expect(td.getByText("1 run")).toBeVisible();
  expect(td.getByRole("link", { name: /^Open/ })).toHaveAttribute("href", `/report/${TD}`);
  expect(td.getByRole("link", { name: /^View in Coverage/ })).toHaveAttribute(
    "href",
    "/coverage?issuer=transdigm-group-incorporated",
  );
  const nb = within(rowOf("Northbridge Synthetic Group"));
  expect(nb.getByText("31 March 2025")).toBeVisible();
  expect(nb.getByRole("link", { name: /^Open/ })).toHaveAttribute("href", `/report/${NB}`);
  expect(nb.getByRole("link", { name: /^View in Coverage/ })).toHaveAttribute(
    "href",
    "/coverage?issuer=northbridge-synthetic-group",
  );
  // Each row's links stay with its own issuer.
  expect(td.queryByRole("link", { name: /northbridge/i })).toBeNull();
});

it("draws no metric tile: no figure, tint or trace control on a row", () => {
  const { container } = draw(index());
  expect(container.querySelector("[data-metric], [data-tone]")).toBeNull();
  expect(screen.queryByText(/leverage|interest cover|liquidity/i)).toBeNull();
});

it("draws the exact news count, 0 for a linked issuer with no stories, and no count for an unlinked one", () => {
  draw(
    index({
      "transdigm-group-incorporated": { count7d: 3, flag: null, latest: null },
      "northbridge-synthetic-group": { count7d: 0, flag: null, latest: null },
    }),
  );
  expect(within(rowOf("TransDigm Group Incorporated")).getByText("3")).toBeVisible();
  expect(
    within(rowOf("TransDigm Group Incorporated")).getByText(
      "stories in 7 days for TransDigm Group Incorporated",
    ),
  ).toBeInTheDocument();
  expect(within(rowOf("Northbridge Synthetic Group")).getByText("0")).toBeVisible();
  const halden = within(rowOf("Halden Aerostructures"));
  expect(halden.queryByText(/^\d+$/)).toBeNull();
  expect(halden.getByText("News not available for Halden Aerostructures")).toBeInTheDocument();
});

it("draws no news count anywhere when the reply carries no news, and none from another issuer's entry", () => {
  draw(index());
  expect(screen.queryByText(/stor(?:y|ies) in 7 days/)).toBeNull();
  cleanup();
  draw(index({ "someone-else": { count7d: 7, flag: null, latest: null } }));
  expect(screen.queryByText(/stor(?:y|ies) in 7 days/)).toBeNull();
});

it("opens a row to all its runs across pathways, each with its state and its own Open, Changes and Deliverables", () => {
  draw(index());
  const halden = rowOf("Halden Aerostructures");
  fireEvent.click(
    within(halden).getByRole("button", { name: /Show runs for Halden Aerostructures/ }),
  );
  const runs = within(
    within(halden).getByRole("region", { name: "Runs, Halden Aerostructures" }),
  ).getAllByRole("listitem");
  expect(runs).toHaveLength(2);
  const [first, second] = runs;
  if (!first || !second) throw new Error("expected two runs");
  const newer = within(first);
  const older = within(second);
  expect(newer.getByText("Full credit assessment")).toBeVisible();
  expect(newer.getByText("Delivered")).toBeVisible();
  expect(newer.getByRole("link", { name: /^Changes/ })).toHaveAttribute(
    "href",
    "/report/halden-2026#changes",
  );
  expect(newer.getByRole("link", { name: /^Deliverables/ })).toHaveAttribute(
    "href",
    "/report/halden-2026#deliverables",
  );
  expect(newer.getByRole("link", { name: /^Open report/ })).toHaveAttribute(
    "href",
    "/report/halden-2026",
  );
  expect(older.getByText("Lite credit assessment")).toBeVisible();
  expect(older.getByRole("link", { name: /^Changes/ })).toHaveAttribute(
    "href",
    "/report/halden-2025#changes",
  );
  expect(older.getByRole("link", { name: /^Deliverables/ })).toHaveAttribute(
    "href",
    "/report/halden-2025#deliverables",
  );
  // Another issuer's run is not listed under this row.
  expect(within(halden).queryByText(/TransDigm/)).toBeNull();
});

it("names a run with no published record and offers no report link for it", () => {
  const unpublished: ShelfIndex = {
    catalogue: {
      real: [
        entry(
          "g-2026",
          "Gamma GmbH",
          "2026-03-31",
          "Full credit assessment",
          "Food",
          null,
          "FY2026",
        ),
      ],
    },
    workspace: { runs: {} },
  };
  draw(unpublished);
  const row = within(rowOf("Gamma GmbH"));
  expect(row.getByText("No report published")).toBeVisible();
  expect(row.queryByRole("link", { name: /^Open/ })).toBeNull();
  fireEvent.click(row.getByRole("button", { name: /Show runs/ }));
  expect(row.getByText("Not published")).toBeVisible();
  expect(row.queryByRole("link", { name: /^Changes/ })).toBeNull();
});

it("marks a preview-only run Test preview and draws no preview notice of its own", () => {
  draw(index(undefined, { reason: "Retained test case." }));
  expect(screen.getAllByText("Test preview")).toHaveLength(3);
  expect(screen.queryByText("Retained test case.")).toBeNull();
});

it("orders rows by the chosen sort and sets sections under sector headings", () => {
  draw(index(), "updated");
  expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual([
    "Northbridge Synthetic Group",
    "TransDigm Group Incorporated",
    "Halden Aerostructures",
  ]);
  cleanup();
  draw(index(), "issuer", "sector");
  expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
    "Aerospace2",
    "Industrials1",
  ]);
});
