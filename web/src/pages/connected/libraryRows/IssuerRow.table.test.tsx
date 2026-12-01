import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { LibraryIndex } from "../publishedReport";
import { groupIssuers } from "./group";
import { ShelfList } from "./ShelfList";

// R18-15 (WCAG 1.3.1): the shelf is a table to a screen reader, its column header exposed and each
// row's values cells of a row. R18-16: the State chip stays in its track and a period never breaks.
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
    vi.fn(() => Promise.reject(new TypeError("no reads"))),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const index = (title: string, pathway: string, period: string) =>
  ({
    catalogue: {
      real: [
        {
          id: "x-1",
          name: "Alpha Holdings",
          issuer: "Alpha Holdings",
          ticker: "ALP",
          title,
          date: "2026-06-30",
          sector: "Industrials",
          period,
          metrics: {},
        },
      ],
    },
    workspace: {
      runs: {
        a: {
          folder: "x-1",
          issuerKey: "alpha",
          pathway,
          publicationVerified: true,
          assessmentScope: "standard",
          publishedAt: "2026-07-10T09:00:00+00:00",
          lead: { module: "CP-RX", output: "x/x.md", sha256: "a".repeat(64), line: 1, text: "Ok." },
        },
      },
    },
  }) as unknown as LibraryIndex;

const draw = (shelf: LibraryIndex) =>
  render(
    <ShelfList
      rows={groupIssuers(shelf)}
      sort="issuer"
      groupBy="none"
      news={undefined}
      slots={new Map()}
      today="2026-12-01"
    />,
  );

const COLUMNS = ["Issuer", "Latest report", "Period", "State", "Runs", "Next event", "News"];

it("R18-15: the header is exposed as column headers of a table, and each row's values are its cells", () => {
  draw(index("Deep credit assessment", "deep_credit_assessment", "FY2026"));
  const table = screen.getByRole("table", { name: /Issuers/ });
  const headers = within(table).getAllByRole("columnheader");
  expect(headers.map((h) => h.textContent)).toEqual([...COLUMNS, "Open and View in Coverage"]);
  const rows = within(table).getAllByRole("row");
  // The header row, then the issuer's row.
  expect(rows).toHaveLength(2);
  const cells = within(rows[1] as HTMLElement).getAllByRole("cell");
  expect(cells).toHaveLength(headers.length);
  expect(cells[2]).toHaveTextContent("FY26");
  expect(cells[5]).toHaveTextContent(/Dates are read when the row comes into view/);
  expect(table.querySelector("[aria-hidden='true'] [role='columnheader']")).toBeNull();
});

it("R18-15: an opened run panel is a cell of its own row of the table and stays a named region", async () => {
  draw(index("Deep credit assessment", "deep_credit_assessment", "FY2026"));
  const table = screen.getByRole("table", { name: /Issuers/ });
  const button = within(table).getByRole("button", { name: /Show runs/ });
  button.click();
  const region = await within(table).findByRole("region", { name: /Runs, Alpha Holdings/ });
  expect(region.closest("[role='cell']")?.closest("[role='row']")).not.toBeNull();
  expect(button).toHaveAttribute("aria-controls", region.id);
  expect(button).toHaveAttribute("aria-expanded", "true");
});

it("R18-18: the State chip draws the state word alone, its reason in the title, inside its track", () => {
  draw(index("Distressed & Restructuring", "distressed_restructuring", "FY2026"));
  const label = screen.getByText("Partial");
  expect(label).toHaveAttribute("title", "Partial · Distressed & Restructuring");
  expect(label).toHaveClass("truncate");
  expect(label.parentElement).toHaveClass("max-w-full", "min-w-0");
  expect(screen.queryByText(/Partial ·/)).toBeNull();
});

it("R18-16: a compact period label never breaks", () => {
  draw(index("Deep credit assessment", "deep_credit_assessment", "LTM Q2 2026"));
  expect(screen.getByText("LTM Q2-26")).toHaveClass("whitespace-nowrap");
});
