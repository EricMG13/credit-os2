import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { LibraryIndex } from "../publishedReport";
import { EVENT_HEADERS } from "../visuals/EventLane";
import { groupIssuers } from "./group";
import { ShelfList } from "./ShelfList";

// R18-19 to R18-22 (design round after the Impeccable critique): the issuer name links to its
// latest published report, Open is a quiet link button, a next event not read yet is a skeleton and
// never a dash, exact dates read "22 Jan 2027", and two rows with one name tell themselves apart.
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const SHA = "d".repeat(64);

class Seen {
  constructor(private readonly tell: (entries: { isIntersecting: boolean }[]) => void) {}
  observe() {
    this.tell([{ isIntersecting: true }]);
  }
  disconnect() {
    return undefined;
  }
}
class Unseen {
  observe() {}
  disconnect() {}
}

const snapshot = (rows: string[][]) => ({
  catalogue: { real: [] },
  workspace: {
    runs: {
      run: {
        folder: "acme-2026",
        asOf: "2026-03-31",
        modules: { "CP-2D": { outputs: ["acme-2026/liquidity"], default: "acme-2026/liquidity" } },
      },
    },
    outputs: {
      "acme-2026/liquidity": {
        id: "acme-2026/liquidity",
        run: "run",
        module: "CP-2D",
        label: "Liquidity",
        href: "",
        sha256: SHA,
        events: [{ table: 20, lane: "Dated events" }],
      },
    },
    handoffs: {
      [SHA]: [
        {
          heading: "Events: Dated events",
          line: 19,
          level: 3,
          blocks: [
            {
              type: "table",
              line: 20,
              headers: EVENT_HEADERS,
              rows: rows.map((cells, index) => ({ line: 22 + index, cells })),
            },
          ],
        },
      ],
    },
    models: [],
  },
  chips: {},
});
const event = (date: string, name: string) => [
  date,
  "day",
  "2026-01-01",
  name,
  "Scheduled — Contract",
  "Not a file",
  "Refinancing",
];

type Spec = {
  id: string;
  key: string;
  name?: string;
  ticker?: string;
  title?: string;
  pathway?: string;
  date?: string;
  published?: boolean;
};
const library = (specs: Spec[]) =>
  ({
    catalogue: {
      real: specs.map((s) => ({
        id: s.id,
        name: s.name ?? "Acme",
        issuer: s.name ?? "Acme",
        ticker: s.ticker ?? "",
        title: s.title ?? "Full credit assessment",
        date: s.date ?? "2026-03-31",
        sector: "Industrial",
        period: "FY2025",
        metrics: {},
      })),
    },
    workspace: {
      runs: Object.fromEntries(
        specs
          .filter((s) => s.published !== false)
          .map((s) => [
            s.key,
            {
              folder: s.id,
              issuerKey: s.key,
              pathway: s.pathway ?? "full_credit_assessment",
              publicationVerified: true,
              assessmentScope: "standard",
            },
          ]),
      ),
    },
  }) as unknown as LibraryIndex;

function draw(specs: Spec[], observer: unknown = Unseen, reply?: () => Promise<Response>) {
  vi.stubGlobal("IntersectionObserver", observer);
  vi.stubGlobal("fetch", vi.fn(reply ?? (() => Promise.reject(new TypeError("no reads")))));
  render(
    <ShelfList
      rows={groupIssuers(library(specs))}
      sort="issuer"
      groupBy="none"
      news={undefined}
      slots={new Map()}
      today="2026-03-31"
    />,
  );
}

it("R18-19: the issuer name links to its latest published report; an unpublished row's name is no link", () => {
  draw([
    { id: "pub-1", key: "pub", name: "Published Co" },
    { id: "none-1", key: "none", name: "Unpublished Co", published: false },
  ]);
  const published = screen.getByRole("heading", { name: "Published Co" });
  expect(within(published).getByRole("link", { name: "Published Co" })).toHaveAttribute(
    "href",
    "/report/pub-1",
  );
  const unpublished = screen.getByRole("heading", { name: "Unpublished Co" });
  expect(within(unpublished).queryByRole("link")).toBeNull();
});

it("R18-19: Open is a quiet link button, not the primary action; Coverage is a text link", () => {
  draw([{ id: "pub-1", key: "pub", name: "Published Co" }]);
  const row = within(screen.getByRole("listitem"));
  const open = row.getByRole("link", { name: /^Open/ });
  expect(open).toHaveAttribute("href", "/report/pub-1");
  expect(open.className).toContain("text-brand-secondary");
  expect(open.className).not.toContain("bg-brand-solid");
  const coverage = row.getByRole("link", { name: /^View in Coverage/ });
  expect(coverage).toHaveTextContent(/^View in Coverage for Published Co$/);
  expect(within(coverage).getByText("Coverage")).toBeVisible();
  expect(coverage.querySelector("svg")).toBeNull();
});

it("R18-20: a next event not read yet is a skeleton, never a dash", () => {
  draw([{ id: "pub-1", key: "pub", name: "Published Co" }]);
  const cell = within(screen.getByRole("listitem")).getAllByRole("cell")[5] as HTMLElement;
  expect(
    cell.querySelector(
      "[aria-hidden='true'].bg-surface-subtle, [aria-hidden='true'] .bg-surface-subtle",
    ),
  ).not.toBeNull();
  expect(cell.textContent).not.toContain("–");
  expect(cell).toHaveTextContent("Dates are read when the row comes into view");
});

it("R18-20: while the dates are being read the cell is a skeleton too, with no dash", () => {
  draw(
    [{ id: "pub-1", key: "pub", name: "Published Co" }],
    Seen,
    () => new Promise(() => undefined),
  );
  const cell = within(screen.getByRole("listitem")).getAllByRole("cell")[5] as HTMLElement;
  expect(cell.querySelector(".bg-surface-subtle")).not.toBeNull();
  expect(cell.textContent).not.toContain("–");
  expect(cell).toHaveTextContent("Checking dates");
});

it("R18-21: an exact date in the shelf reads 22 Jan 2027; a month or quarter stays period notation", async () => {
  draw([{ id: "acme-2026", key: "acme", date: "2026-03-31" }], Seen, () =>
    Promise.resolve(Response.json(snapshot([event("2027-01-22", "Notes due")]))),
  );
  const row = within(screen.getByRole("listitem"));
  expect(row.getByText("31 Mar 2026")).toBeVisible();
  const when = await waitFor(() => row.getByText("22 Jan 2027"));
  expect(when).toHaveAttribute("datetime", "2027-01-22");
  expect(row.queryByText("22 January 2027")).toBeNull();
  expect(row.queryByText("31 March 2026")).toBeNull();
});

it("R18-21: the date sits in a fixed-width track beside the event name", async () => {
  draw([{ id: "acme-2026", key: "acme" }], Seen, () =>
    Promise.resolve(Response.json(snapshot([event("2027-01-22", "Notes due")]))),
  );
  const when = await screen.findByText("22 Jan 2027");
  expect(when.parentElement?.className).toMatch(/grid-cols-\[\d+(\.\d+)?rem_/);
});

it("R18-22: two rows with one name and different tickers each show their own ticker", () => {
  draw([
    { id: "a-1", key: "a", name: "Twin Holdings", ticker: "TWA" },
    { id: "b-1", key: "b", name: "Twin Holdings", ticker: "TWB" },
  ]);
  const rows = screen.getAllByRole("listitem");
  expect(within(rows[0] as HTMLElement).getByText(/TWA/)).toBeVisible();
  expect(within(rows[1] as HTMLElement).getByText(/TWB/)).toBeVisible();
});

it("R18-22: two rows with one name and no ticker show pathway and as-of date, never a raw key", () => {
  draw([
    {
      id: "lite-1",
      key: "k-lite-raw",
      name: "Twin Holdings",
      title: "Lite credit assessment",
      pathway: "lite_credit_assessment",
      date: "2024-09-30",
    },
    {
      id: "deep-1",
      key: "k-deep-raw",
      name: "Twin Holdings",
      title: "Deep credit assessment",
      pathway: "deep_credit_assessment",
      date: "2024-09-30",
    },
  ]);
  const rowFor = (detail: string) =>
    screen
      .getAllByRole("listitem")
      .find((item) => item.textContent.includes(detail)) as HTMLElement;
  const lite = rowFor("Lite credit assessment · ");
  const deep = rowFor("Deep credit assessment · ");
  const liteDetail = within(lite).getByTestId("same-name-detail");
  const deepDetail = within(deep).getByTestId("same-name-detail");
  expect(liteDetail).toHaveTextContent("Lite credit assessment · 30 Sept 2024");
  expect(deepDetail).toHaveTextContent("Deep credit assessment · 30 Sept 2024");
  expect(lite.textContent).not.toContain("k-lite-raw");
  expect(deep.textContent).not.toContain("k-deep-raw");
});

it("R18-22: a row whose name is its own draws no same-name detail", () => {
  draw([
    { id: "a-1", key: "a", name: "Alone Co" },
    { id: "b-1", key: "b", name: "Other Co" },
  ]);
  expect(screen.queryByTestId("same-name-detail")).toBeNull();
});

it("R18-23: the Latest report pathway title wraps and is never truncated, the date on its own line", () => {
  draw([{ id: "pub-1", key: "pub", name: "Published Co" }]);
  const cell = within(screen.getByRole("listitem")).getAllByRole("cell")[1] as HTMLElement;
  const title = within(cell).getByText(/full credit assessment/i);
  expect(title.className).not.toContain("truncate");
  expect(title.className).not.toContain("line-clamp");
  expect(title.className).toContain("break-words");
  expect(title.className).toContain("block");
  expect(cell.querySelector("time")?.className).toContain("block");
});
