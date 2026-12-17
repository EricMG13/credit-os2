import { Blob as NodeBlob } from "node:buffer";
import { readFileSync } from "node:fs";
import { URL as NodeURL } from "node:url";
import { useState } from "react";
import type { ComponentProps } from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { mountWorkbench } from "./invariantFixture";
import { ScreenerLens } from "./ScreenerPreview";
import { useVirtualRows } from "./useVirtualRows";
import type { QueryRow, SortSpec } from "./workbenchTypes";

vi.mock("./useVirtualRows", { spy: true });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const rows: QueryRow[] = [
  { key: "cedar", name: "Cedar, Inc.", runSector: "Energy", runFolder: "cedar-full" },
  { key: "alder", name: "Alder", runSector: "Technology", runFolder: "alder-full" },
  { key: "birch", name: "Birch", runSector: "Industrials", runFolder: "birch-full" },
];
const manyRows = Array.from({ length: 500 }, (_, i) => {
  const key = String(i + 1).padStart(3, "0");
  return { key, name: "Issuer " + key };
});
const smallColumns = ["issuer.name", "run.sector"];

function draw(props: Partial<ComponentProps<typeof ScreenerLens>> = {}) {
  const onIssuer = vi.fn();
  function Scene() {
    const [sort, setSort] = useState<SortSpec[]>([{ field: "issuer.name", dir: "asc" }]);
    const [mode, setMode] = useState<"issuers" | "instruments">("issuers");
    return (
      <ScreenerLens
        rows={rows}
        totalCount={rows.length}
        columns={smallColumns}
        mode={mode}
        sort={sort}
        onModeChange={setMode}
        onViewStateChange={(_columns, nextSort) => {
          setSort(nextSort);
        }}
        onIssuer={onIssuer}
        {...props}
      />
    );
  }
  return { ...render(<Scene />), onIssuer };
}

const table = () => screen.getByRole("table", { name: "Screener table" });
const frame = () => screen.getByRole("region", { name: "Screener table" });
const header = (name: string) => within(table()).getByRole("columnheader", { name });
const checkbox = (name: string) => within(table()).getByRole("checkbox", { name });
const choose = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const indexes = () =>
  within(table())
    .getAllByRole("row")
    .map((row) => row.getAttribute("aria-rowindex"));

function rowGroups() {
  const groups = within(table()).getAllByRole("rowgroup");
  const [head, body] = groups;
  if (groups.length !== 2 || !head || !body) throw new Error("Expected header and body rowgroups");
  return [head, body] as const;
}

it("D645 renders explicit div table roles and exact row and column metadata", () => {
  const { container } = draw();
  const grid = table();
  expect.soft(container.querySelector("table")?.tagName ?? null).toBeNull();
  expect.soft(container.querySelectorAll("thead, tbody, tr, th, td")).toHaveLength(0);
  expect.soft(grid.tagName).toBe("DIV");
  expect.soft(grid).toHaveAttribute("role", "table");
  expect(grid).toHaveAttribute("aria-label", "Screener table");
  expect(grid).toHaveAttribute("aria-rowcount", "4");
  expect.soft(grid).toHaveAttribute("aria-colcount", "3");

  const groups = rowGroups();
  expect.soft(groups.map((group) => [group.tagName, group.getAttribute("role")])).toEqual([
    ["DIV", "rowgroup"],
    ["DIV", "rowgroup"],
  ]);
  expect(within(groups[0]).getAllByRole("row")).toHaveLength(1);
  expect(within(groups[1]).getAllByRole("row")).toHaveLength(3);
  expect(indexes()).toEqual(["1", "2", "3", "4"]);
  for (const [role, count] of [
    ["row", 4],
    ["columnheader", 3],
    ["cell", 6],
    ["rowheader", 3],
  ] as const) {
    const elements = within(grid).getAllByRole(role);
    expect(elements).toHaveLength(count);
    expect
      .soft(elements.map((element) => [element.tagName, element.getAttribute("role")]))
      .toEqual(Array.from({ length: count }, () => ["DIV", role]));
  }
  expect(header("Issuer")).toHaveAttribute("aria-sort", "ascending");
  expect(header("Sector")).toHaveAttribute("aria-sort", "none");
});

function scroll(top: number) {
  frame().scrollTop = top;
  fireEvent.scroll(frame());
}

function expectSpacers(heights: string[]) {
  const elements = [...table().querySelectorAll<HTMLElement>('[aria-hidden="true"]')].filter(
    (element) => element.style.height,
  );
  expect(elements.map((spacer) => spacer.style.height)).toEqual(heights);
  expect.soft(elements.map((spacer) => spacer.tagName)).toEqual(heights.map(() => "DIV"));
  expect(elements.every((spacer) => !spacer.hasAttribute("role"))).toBe(true);
}

it("windows 500 rows using the real hook and keeps both spacers out of the row tree", () => {
  draw({ rows: manyRows, totalCount: 500 });
  expect(useVirtualRows).toHaveBeenCalledWith({ count: 500, rowHeight: 46 });
  expect(table()).toHaveAttribute("aria-rowcount", "501");
  expect.soft(table()).toHaveAttribute("aria-colcount", "3");
  expect(indexes()).toEqual(["1", ...Array.from({ length: 20 }, (_, i) => String(i + 2))]);
  expect(checkbox("Select Issuer 001")).toBeInTheDocument();
  expect(table()).not.toHaveTextContent("Issuer 021");
  expectSpacers(["22080px"]);
  fireEvent.click(checkbox("Select all matching rows"));
  expect(screen.getByRole("region", { name: "Selection actions" })).toHaveTextContent(
    "500 selected",
  );

  scroll(2300);
  expect(indexes()).toEqual(["1", ...Array.from({ length: 20 }, (_, i) => String(i + 52))]);
  expect(checkbox("Select Issuer 051")).toBeInTheDocument();
  expectSpacers(["2300px", "19780px"]);

  scroll(22954);
  expect(indexes()).toEqual(["1", ...Array.from({ length: 20 }, (_, i) => String(i + 482))]);
  expect(checkbox("Select Issuer 500")).toBeChecked();
  expectSpacers(["22080px"]);
});

it("sorts from the labelled buttons and resets the scroll window on sort, pack and mode changes", () => {
  draw({ rows: manyRows, totalCount: 500 });
  scroll(2300);
  choose("Issuer");
  expect(frame().scrollTop).toBe(0);
  expect(header("Issuer")).toHaveAttribute("aria-sort", "descending");
  expect(within(table()).getAllByRole("checkbox")[1]).toHaveAccessibleName("Select Issuer 500");
  choose("Issuer");
  expect(header("Issuer")).toHaveAttribute("aria-sort", "ascending");
  expect(within(table()).getAllByRole("checkbox")[1]).toHaveAccessibleName("Select Issuer 001");
  scroll(2300);
  fireEvent.click(screen.getByRole("tab", { name: "Full Financials" }));
  expect(frame().scrollTop).toBe(0);
  scroll(2300);
  choose("Instruments");
  expect(frame().scrollTop).toBe(0);
});

it("keeps per-row selection, select-all and the sticky selection actions", () => {
  draw();
  const all = checkbox("Select all matching rows");
  const alder = checkbox("Select Alder");
  fireEvent.click(alder);
  const actions = screen.getByRole("region", { name: "Selection actions" });
  expect(alder).toBeChecked();
  expect(all).not.toBeChecked();
  expect(actions).toHaveClass("sticky");
  expect(actions).toHaveTextContent("1 selected");
  for (const name of ["Clear selection", "Inspect first", "Export selected CSV"])
    expect(within(actions).getByRole("button", { name })).toBeEnabled();

  fireEvent.click(all);
  expect(actions).toHaveTextContent("3 selected");
  expect(
    within(table())
      .getAllByRole("checkbox")
      .every((box) => (box as HTMLInputElement).checked),
  ).toBe(true);
  fireEvent.click(all);
  expect(alder).not.toBeChecked();
  expect(actions).not.toBeInTheDocument();

  fireEvent.click(alder);
  choose("Clear selection");
  expect(alder).not.toBeChecked();
});

it("preserves all five column packs and lets the chooser add and remove a column", () => {
  draw({ columns: null });
  const packs = within(screen.getByRole("tablist", { name: "Column packs" }));
  expect(packs.getAllByRole("tab")).toHaveLength(5);
  for (const [name, count, representative] of [
    ["Credit Overview", 10, "Sector"],
    ["Full Financials", 12, "Gross leverage"],
    ["Market & RV", 16, "Maturity"],
    ["Credit Scorecard", 23, "Valuation score"],
    ["Risk, Covenants & Posture", 9, "Clearance"],
  ] as const) {
    const tab = packs.getByRole("tab", { name });
    fireEvent.click(tab);
    expect(tab).toHaveAttribute("aria-selected", "true");
    expect(header(representative)).toBeInTheDocument();
    expect(within(table()).getAllByRole("columnheader")).toHaveLength(count);
    expect.soft(table()).toHaveAttribute("aria-colcount", String(count));
  }
  fireEvent.click(screen.getByRole("button", { name: "Columns 8" }));
  const currency = screen.getByRole("checkbox", { name: "Currency" });
  expect(currency).not.toBeChecked();
  fireEvent.click(currency);
  expect(currency).toBeChecked();
  expect(header("Currency")).toBeInTheDocument();
  expect.soft(table()).toHaveAttribute("aria-colcount", "10");
  fireEvent.click(currency);
  expect(within(table()).queryByRole("columnheader", { name: "Currency" })).toBeNull();
  expect.soft(table()).toHaveAttribute("aria-colcount", "9");
});

it("marks the inspected issuer and leaves only the existing controls in the Tab order", () => {
  const { onIssuer } = draw({ selectedIssuer: "cedar" });
  const [, body] = rowGroups();
  const inspected = within(body).getByRole("row", { name: /Select Cedar/ });
  expect(inspected).toHaveAttribute("aria-current", "true");
  expect(inspected).toHaveClass("bg-surface-selected");
  expect(within(body).getByRole("row", { name: /Select Alder/ })).not.toHaveAttribute(
    "aria-current",
  );
  expect(frame()).toHaveAttribute("tabindex", "0");
  expect(screen.queryByRole("grid")).toBeNull();
  for (const row of within(body).getAllByRole("row")) expect(row.tabIndex).toBe(-1);
  expect(checkbox("Select Cedar, Inc.").tabIndex).toBe(0);
  const opener = within(inspected).getByRole("button", { name: "Open details for Cedar, Inc." });
  expect(opener.tabIndex).toBe(0);
  fireEvent.keyDown(inspected, { key: "Enter" });
  fireEvent.keyDown(inspected, { key: " " });
  fireEvent.keyDown(inspected, { key: "ArrowDown" });
  expect(onIssuer).not.toHaveBeenCalled();
  expect(checkbox("Select Cedar, Inc.")).not.toBeChecked();
  expect(table().querySelector("[data-motion]")).toBeNull();
});

it("keeps unnamed same-class tranches distinguishable when the grid is re-sorted", () => {
  const issuer = "Northbridge Holdings";
  const first = `${issuer} · Loan · USD · 2031-11-15 (1 of 2)`;
  const second = `${issuer} · Loan · USD · 2031-11-15 (2 of 2)`;
  const common: Omit<QueryRow, "key"> = {
    name: issuer,
    issuerKey: "nb",
    assetClass: "Loan",
    currency: "USD",
    maturity: { text: "2031-11-15", value: "2031-11-15" },
  };
  draw({
    rows: [
      { ...common, key: "private-b", rv: { bid: 99, "Loan Name": "-", "Loan Type": "–" } },
      { ...common, key: "private-a", rv: { bid: 98, "Loan Name": "   " } },
    ],
    totalCount: 2,
    mode: "instruments",
    columns: ["issuer.name", "rv.bid"],
  });

  const firstBox = checkbox(`Select ${first}`);
  const secondBox = checkbox(`Select ${second}`);
  const firstRow = within(rowGroups()[1]).getByRole("row", { name: /\(1 of 2\)/u });
  const secondRow = within(rowGroups()[1]).getByRole("row", { name: /\(2 of 2\)/u });
  expect(within(firstRow).getByText("Loan · USD · 2031-11-15 (1 of 2)")).toBeVisible();
  expect(within(secondRow).getByText("Loan · USD · 2031-11-15 (2 of 2)")).toBeVisible();
  expect(
    within(secondRow).getByRole("button", { name: `Open details for ${second}` }),
  ).toBeEnabled();
  expect(table()).not.toHaveTextContent(/private-[ab]/u);

  fireEvent.click(firstBox);
  choose("Bid");
  choose("Bid");
  expect(within(rowGroups()[1]).getAllByRole("row")).toEqual([secondRow, firstRow]);
  expect(firstBox).toBeChecked();
  expect(secondBox).not.toBeChecked();
});

it("guards row clicks from nested controls and selected text while keeping the details action", () => {
  const { onIssuer } = draw();
  const row = within(table()).getByRole("row", { name: /Select Alder/ });
  const sector = within(row).getByRole("cell", { name: "Technology" });
  const box = checkbox("Select Alder");
  const label = box.closest("label");
  if (!label) throw new Error("Missing checkbox label");
  const link = within(row).getByRole("link", { name: "Alder" });
  expect(link).toHaveAttribute("href", "/report/alder-full");
  for (const control of [link, box, label]) fireEvent.click(control);

  const selection = window.getSelection();
  if (!selection) throw new Error("Missing DOM selection");
  selection.selectAllChildren(sector);
  expect(selection.toString()).toBe("Technology");
  fireEvent.click(sector);
  selection.removeAllRanges();
  expect(onIssuer).not.toHaveBeenCalled();

  const details = within(row).getByRole("button", { name: "Open details for Alder" });
  fireEvent.click(details);
  expect(onIssuer).toHaveBeenCalledExactlyOnceWith("alder", { target: details });
  fireEvent.click(sector);
  expect(onIssuer).toHaveBeenCalledTimes(2);
  expect(onIssuer).toHaveBeenLastCalledWith("alder", { target: row });
});

it("preserves the exact CSV request and downloaded bytes for full and selected export", async () => {
  const filter = { op: "eq", field: "run.state", value: "Delivered" } as const;
  const full = {
    snapshotRevision: "s9a-fixture",
    scope: { kind: "all" },
    recommendationReference: { kind: "none" },
    periodKey: null,
    filter,
    mode: "issuers",
    sort: [{ field: "issuer.name", dir: "asc" }],
    columns: ["issuer.name", "run.sector"],
  };
  const selected = {
    ...full,
    filter: { op: "and", children: [filter, { op: "in", field: "issuer.key", values: ["cedar"] }] },
  };
  const expected = [
    'issuer.name,run.sector\nAlder,Technology\nBirch,Industrials\n"Cedar, Inc.",Energy\n',
    'issuer.name,run.sector\n"Cedar, Inc.",Energy\n',
  ];
  const fetchExport = vi.fn<typeof fetch>();
  for (const csv of expected) {
    fetchExport.mockResolvedValueOnce(
      new Response(csv, {
        headers: {
          "Content-Type": "text/csv",
          "Content-Disposition": 'attachment; filename="coverage-issuers.csv"',
        },
      }),
    );
  }
  // jsdom's Blob cannot be registered with Node's real object URL implementation.
  const makeUrl = vi.fn((blob: NodeBlob) => NodeURL.createObjectURL(blob));
  vi.stubGlobal("Blob", NodeBlob);
  vi.stubGlobal("fetch", fetchExport);
  vi.stubGlobal(
    "URL",
    Object.assign(class extends URL {}, {
      createObjectURL: makeUrl,
      revokeObjectURL: (url: string) => {
        NodeURL.revokeObjectURL(url);
      },
    }),
  );
  const downloads: [string, string][] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    downloads.push([this.download, this.href]);
  });

  draw({
    snapshotRevision: "s9a-fixture",
    scope: { kind: "all" },
    recommendationReference: { kind: "none" },
    filter,
  });
  choose("Export CSV");
  await screen.findByRole("button", { name: "Export CSV" });
  expect(fetchExport.mock.calls[0]?.[1]?.body).toBe(JSON.stringify(full));
  expect(makeUrl.mock.results[0]).toMatchObject({ type: "return" });
  expect(downloads).toHaveLength(1);
  fireEvent.click(checkbox("Select Cedar, Inc."));
  choose("Export selected CSV");
  await waitFor(() => {
    expect(downloads).toHaveLength(2);
  });
  expect(fetchExport).toHaveBeenCalledTimes(2);
  expect(fetchExport.mock.calls.map(([url, init]) => [url, init?.method, init?.body])).toEqual(
    [full, selected].map((payload) => [
      "/connected/coverage/export",
      "POST",
      JSON.stringify(payload),
    ]),
  );
  for (const [i, [filename, href]] of downloads.entries()) {
    expect(filename).toBe("coverage-issuers.csv");
    expect(makeUrl.mock.results[i]).toEqual({ type: "return", value: href });
  }
  for (const [i, [blob]] of makeUrl.mock.calls.entries()) {
    expect([...new Uint8Array(await blob.arrayBuffer())]).toEqual([
      ...new TextEncoder().encode(expected[i]),
    ]);
  }
});

const coverageCss = readFileSync(
  new NodeURL("../../../styles/clean-sheet-coverage.css", import.meta.url),
  "utf8",
).replace(/\/\*[\s\S]*?\*\//g, "");

it("leaves the shared native Coverage table rules intact", () => {
  const frozen = [
    ".cs-cov-table { @apply w-full border-collapse text-left text-small; }",
    ".cs-cov-table thead th { @apply sticky top-0 z-10 border-b border-[var(--cs-border)] bg-[var(--cs-surface-muted)] px-3 py-1 text-caption font-semibold text-text-small-strong; }",
    ".cs-cov-table tbody tr { @apply border-t border-[var(--cs-border)] transition-colors duration-100 hover:bg-[var(--cs-surface-muted)]; height: 40px; }",
    ".cs-cov-table-wrap tbody :is(tr, td, th) { scroll-margin-top: calc(var(--cs-topbar-h) + var(--cs-row-h)); }",
    ".cs-cov-table tbody td, .cs-cov-table tbody th { @apply px-3 py-1.5 align-middle; font-variant-numeric: tabular-nums lining-nums; white-space: nowrap; }",
  ];
  const normalized = coverageCss.replace(/\s+/g, " ");
  for (const rule of frozen) expect(normalized).toContain(rule);
});

it("R16-43 gives scroll margin only to Screener body rows and cells", () => {
  draw();
  const rules = Array.from(
    coverageCss.matchAll(/([^{}]+)\{([^{}]+)\}/g),
    ([, selector = "", declarations = ""]) => ({ selector: selector.trim(), declarations }),
  );
  const marginSelectors = rules
    .filter(({ declarations }) =>
      /scroll-margin-top:\s*calc\(var\(--cs-topbar-h\)\s*\+\s*var\(--cs-row-h\)\)/.test(
        declarations,
      ),
    )
    .map(({ selector }) => selector);
  const hasMargin = (element: HTMLElement) =>
    marginSelectors.some((selector) => element.matches(selector));
  const grid = within(table());
  const [head, body] = rowGroups();
  const rowsAndCells = grid.getAllByRole("cell").concat(within(body).getAllByRole("row"));
  expect
    .soft(
      rowsAndCells.every((element) => element.tagName === "DIV" && hasMargin(element)),
      "R16-43 requires the shared scroll margin on div body rows and cells",
    )
    .toBe(true);
  const headRowsAndCells = within(head)
    .getAllByRole("columnheader")
    .concat(within(head).getByRole("row"));
  expect(headRowsAndCells.some(hasMargin)).toBe(false);
  expect([table(), frame()].some(hasMargin)).toBe(false);
  expect(
    rules.some(
      ({ selector, declarations }) =>
        /scroll-padding(?:-[\w-]+)?\s*:/.test(declarations) && frame().matches(selector),
    ),
  ).toBe(false);
});

it("keeps the Monitor Summary Table native for S10", async () => {
  mountWorkbench(rows);
  const summary = await screen.findByRole("table", { name: "Monitor Summary Table" });
  expect(summary.tagName).toBe("TABLE");
  expect(summary.querySelector("thead tr th")).not.toBeNull();
  expect(summary.querySelector("tbody tr td")).not.toBeNull();
});

it("U14-S01 marks each tranche's identity cell as a row header and inspects one tranche, not its whole issuer", () => {
  const issuer = "Northbridge Holdings";
  const common: Omit<QueryRow, "key"> = {
    name: issuer,
    issuerKey: "nb",
    maturity: { text: "2031-11-15", value: "2031-11-15" },
  };
  const tranches: QueryRow[] = [
    { ...common, key: "nb-gbp", currency: "GBP", rv: { "Loan Name": "NB TL B GBP", bid: 99 } },
    { ...common, key: "nb-usd", currency: "USD", rv: { "Loan Name": "NB TL B USD", bid: 98 } },
  ];
  function Inspecting() {
    const [inspected, setInspected] = useState<string | null>(null);
    return (
      <ScreenerLens
        rows={tranches}
        totalCount={2}
        columns={["issuer.name", "rv.bid"]}
        mode="instruments"
        sort={[{ field: "issuer.name", dir: "asc" }]}
        selectedIssuer={inspected}
        onModeChange={vi.fn()}
        onViewStateChange={vi.fn()}
        onIssuer={(key) => {
          setInspected(key);
        }}
      />
    );
  }
  render(<Inspecting />);

  // Identity must survive horizontal panning: the identity cell is the row's header.
  const heads = within(table()).getAllByRole("rowheader");
  expect(heads).toHaveLength(2);
  expect(heads[0]).toHaveTextContent("NB TL B GBP");
  expect(heads[1]).toHaveTextContent("NB TL B USD");
  expect(heads[0]).toHaveTextContent("GBP");
  expect(heads[1]).toHaveTextContent("USD");

  // Check GBP only, inspect USD: the check and the inspector mark stay on different rows.
  const gbpBox = within(table()).getByRole("checkbox", { name: /NB TL B GBP/ });
  fireEvent.click(gbpBox);
  const usdDetails = within(table()).getByRole("button", {
    name: /Open details for .*NB TL B USD/,
  });
  fireEvent.click(usdDetails);
  const gbpRow = gbpBox.closest('[role="row"]');
  const usdRow = usdDetails.closest('[role="row"]');
  expect(usdRow).toHaveAttribute("aria-current", "true");
  expect(gbpRow).not.toHaveAttribute("aria-current");
  expect(gbpBox).toBeChecked();
  expect(screen.getByRole("region", { name: "Selection actions" })).toHaveTextContent("1 selected");
});
