import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { button, click, envelope, mountWorkbench } from "./invariantFixture";
import type { QueryRow } from "./workbenchTypes";

const metric = "net_debt_to_ebitda";
const cohort_key = ["FY", "2024-Q4", "group", "multiple", "USD"];
function leverage(value: string | null) {
  return {
    ratio: {
      [metric]: {
        metric,
        value,
        unit: "x",
        origin: "stated" as const,
        period_label: "FY2024",
        cohort_key,
        note: null,
        gap_reason: null,
      },
    },
  };
}

async function screener() {
  fireEvent.click(await screen.findByRole("button", { name: "Screener" }));
  return within(await screen.findByRole("table", { name: "Screener table" }));
}

// Keys deliberately disagree with the expected order and also identify otherwise identical gaps.
const sortedRows: QueryRow[] = [
  {
    key: "zulu",
    name: "Zulu",
    composite: "B2",
    maturity: { text: "Mar 2040", value: "2040-03-18" },
    cp1: leverage("12"),
  },
  { key: "lima", name: "Lima", composite: "C", maturity: "2030", cp1: leverage("8") },
  { key: "able", name: "Able", composite: "SD/RD", maturity: "2050", cp1: leverage("2") },
  { key: "echo", name: "Echo", composite: "D", maturity: "2029", cp1: leverage("4") },
  { key: "gap-1", name: "Unclassified", composite: "NR", maturity: "–", cp1: leverage("–") },
  {
    key: "gap-2",
    name: "–",
    composite: "–",
    maturity: "Unclassified",
    cp1: leverage("Unclassified"),
  },
  { key: "gap-3", name: null, composite: null, maturity: null, cp1: leverage(null) },
];

it.each([
  ["Issuer", "issuer.name", ["Able", "Echo", "Lima", "Zulu"], "desc"],
  ["Composite rating", "rating.rank", ["Zulu", "Lima", "Able", "Echo"], "asc"],
  ["Maturity", "rv.Maturity", ["Echo", "Lima", "Zulu", "Able"], "asc"],
  ["Net leverage", "cp1.ratio.net_lev", ["Able", "Echo", "Lima", "Zulu"], "asc"],
] as const)(
  "changes %s order on every single click and keeps gaps at the bottom",
  async (label, field, asc, first) => {
    const { queries } = mountWorkbench(sortedRows);
    const table = await screener();
    fireEvent.click(screen.getByRole("tab", { name: "Market & RV" }));
    fireEvent.click(screen.getByRole("button", { name: /^Columns \d+$/ }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Net leverage" }));
    fireEvent.click(screen.getByRole("button", { name: /^Columns \d+$/ }));
    const heading = table.getByRole("button", { name: label });
    const opposite = first === "asc" ? "desc" : "asc";
    for (const dir of [first, opposite, first]) {
      await waitFor(() =>
        expect(table.getByRole("checkbox", { name: "Select Able" })).toBeEnabled(),
      );
      const count = queries.length;
      fireEvent.click(heading);
      expect(heading.closest('[role="columnheader"]' /* D645 */)).toHaveAttribute(
        "aria-sort",
        dir === "asc" ? "ascending" : "descending",
      );
      await waitFor(() =>
        expect(table.getByRole("checkbox", { name: "Select Able" })).toBeEnabled(),
      );
      expect(queries.slice(count).map((query) => query.sort)).toEqual([[{ field, dir }]]);
      const names = [
        ...(dir === "asc" ? asc : [...asc].reverse()),
        "Unclassified",
        "–",
        "Unnamed issuer",
      ];
      expect(table.getAllByRole("checkbox").slice(1)).toEqual(
        names.map((name) => table.getByRole("checkbox", { name: `Select ${name}` })),
      );
    }
  },
);

it("uses the entire 1–23 rating scale and leaves NR last in both directions", async () => {
  const grades =
    "AAA AA+ AA AA- A+ A A- BBB+ BBB BBB- BB+ BB BB- B+ B B- CCC+ CCC CCC- CC C SD/RD D".split(" ");
  const rows = [...[...grades].reverse(), "NR"].map((composite, index) => ({
    key: String(index),
    name: `Grade ${composite}`,
    composite,
  }));
  mountWorkbench(rows);
  const table = await screener();
  const scroll = screen.getByRole("region", { name: "Screener table" });
  Object.defineProperty(scroll, "clientHeight", { value: 1200 });
  fireEvent.scroll(scroll);
  const heading = table.getByRole("button", { name: "Composite rating" });
  for (const order of [grades, [...grades].reverse()]) {
    fireEvent.click(heading);
    expect(
      table
        .getAllByRole("checkbox")
        .slice(1)
        .map((row) => row.getAttribute("aria-label")),
    ).toEqual([...order, "NR"].map((grade) => `Select Grade ${grade}`));
  }
});

it.each([2, 3])(
  "draws units and relative heatmap with median marks gated at n = %i",
  async (count) => {
    const rows = ["6", "7", "8"].slice(0, count).map((value, i) => ({
      key: value,
      name: `Issuer ${value}`,
      composite: ["BB+", "B", "B-"][i] ?? null,
      status: "proposed" as const,
      finalRecommendation: "Strong OW",
      cp1: leverage(value),
      currency: "USD",
      rv: { Size: 250, size_unit: "USD millions", mid_ytm: 6.5, mid_3y_dm: 350, Δ1M: 1.5 },
    }));
    const cohortStats = {
      count,
      min: "6",
      q1: "6",
      median: "7",
      q3: "8",
      max: "8",
      cohort_key,
      excluded: [],
    };
    mountWorkbench(rows, { query: { cohortStats } });
    const summary = within(await screen.findByRole("table", { name: "Monitor Summary Table" }));
    const marks = /^(?:At|Above|Below) cohort median$/;
    expect(summary.queryAllByRole("img", { name: marks }).map((mark) => mark.textContent)).toEqual(
      count === 3 ? ["▽", "○", "△"] : [],
    );
    const table = await screener();
    const heading = table.getByRole("button", { name: "Net leverage" });
    expect(heading).toHaveAccessibleDescription(/default unit: x.*cohort median.*three or more/i);
    expect(heading.getAttribute("title") ?? "").not.toMatch(/pastel shading|amber|red/i);
    const warm = table.getByRole("row", { name: /Select Issuer 6/ });
    const hot = table.getByRole("row", { name: /Select Issuer 7/ });
    expect(warm.querySelector("[data-temperature]")).toBeNull();
    expect(hot.querySelector("[data-temperature]")).toBeNull();
    expect(screen.queryByRole("button", { name: "Display" })).toBeNull();
    expect(screen.queryByRole("switch", { name: "Pastel Shading" })).toBeNull();
    click("Heatmap");
    fireEvent.click(screen.getByRole("radio", { name: /^Relative/ }));
    const c = (row: HTMLElement, t: string) => within(row).getByText(t).closest('[role="cell"]');
    const [low, mid] = [c(warm, "6.00x"), c(hot, "7.00x")];
    const h = (el: Element | null | undefined) => el?.getAttribute("data-heatmap") ?? null;
    expect([low, mid].map(h)).toEqual(count === 3 ? ["div-2", "div-0"] : [null, null]);
    if (count === 3) {
      const hi = c(table.getByRole("row", { name: /Select Issuer 8/ }), "8.00x");
      const cl = (el: Element | null | undefined, n: string) => el?.classList.contains(n);
      const [g, r] = ["bg-pastel-green-fill", "bg-pastel-red-fill"];
      expect([cl(low, g), cl(hi, r), cl(c(warm, "BB+"), g)]).toEqual([true, true, true]);
      expect([h(c(warm, "Strong OW")), cl(mid, g), cl(mid, r)]).toEqual([null, false, false]);
    }
    const ws = screen.getByRole("region", { name: "Screener workspace" });
    expect(within(ws).queryByText(/\bcomputed\b/i)).toBeNull();
    expect(within(warm).getByText("6.00x")).toBeVisible();
    expect(table.queryAllByRole("img", { name: marks }).map((mark) => mark.textContent)).toEqual(
      count === 3 ? ["▽", "○", "△"] : [],
    );
    fireEvent.click(screen.getByRole("tab", { name: "Market & RV" }));
    const market = within(table.getByRole("row", { name: /Select Issuer 6/ }));
    for (const text of ["$250m", "6.5%", "350bps", "1.5 pts"])
      expect(market.getByText(text)).toBeVisible();
  },
);

const acme = { key: "acme", name: "Acme", traceId: "acme-ratios" };
async function open(trigger: HTMLElement, name: string) {
  act(() => {
    trigger.focus({ preventScroll: true });
  });
  fireEvent.click(trigger);
  return screen.findByRole("dialog", { name });
}

it("applies multiple leaves and clears the submitted filters, chips and draft controls", async () => {
  const { queries } = mountWorkbench([acme]);
  const drawer = within(
    await open(await screen.findByRole("button", { name: "Filters" }), "Filters"),
  );
  for (const name of ["Has Forecast", "Has Covenants"])
    fireEvent.click(drawer.getByRole("checkbox", { name }));
  expect(queries.at(-1)?.filter).toBeNull();
  fireEvent.click(drawer.getByRole("button", { name: "Apply" }));
  const chips = within(await screen.findByRole("group", { name: "Active filters" }));
  expect(chips.getAllByRole("button")).toHaveLength(3);
  await waitFor(() => {
    expect(queries.at(-1)?.filter).toEqual({
      op: "and",
      children: [
        { op: "eq", field: "completeness.forecast", value: true },
        { op: "eq", field: "completeness.covenants", value: true },
      ],
    });
  });
  click("Clear all");
  await waitFor(() => {
    expect(queries.at(-1)?.filter).toBeNull();
  });
  expect(screen.queryByRole("group", { name: "Active filters" })).toBeNull();
  const reopened = within(await open(button("Filters"), "Filters"));
  for (const name of ["Has Forecast", "Has Covenants"])
    expect(reopened.getByRole("checkbox", { name })).not.toBeChecked();
});

it("closes Trace before Inspector, then dismisses Filters without moving the Screener scroll position", async () => {
  mountWorkbench([acme], {
    reply(path) {
      if (path.endsWith("/issuer/acme")) return envelope(acme);
      if (path.endsWith("/trace/acme-ratios"))
        return envelope({ formula: "Net debt ÷ EBITDA", operands: [], totalOperands: 0 });
      throw new Error(`Unexpected drawer request: ${path}`);
    },
  });
  const table = await screener();
  const scroll = screen.getByRole("region", { name: "Screener table" });
  scroll.scrollTop = 80;
  const issuer = table.getByRole("button", { name: "Open details for Acme" });
  const inspector = await open(issuer, "Issuer inspector");
  const traceTrigger = await within(inspector).findByRole("button", {
    name: "Trace for Key credit ratios",
  });
  const trace = await open(traceTrigger, "Trace");
  expect(await within(trace).findByText("Net debt ÷ EBITDA")).toBeVisible();

  for (const [dialog, trigger] of [
    [trace, traceTrigger],
    [inspector, issuer],
  ] as const) {
    const focus = vi.spyOn(trigger, "focus");
    fireEvent.keyDown(document.activeElement ?? dialog, { key: "Escape" });
    await waitFor(() => expect(dialog).not.toBeInTheDocument());
    await waitFor(() => expect(trigger).toHaveFocus());
    await waitFor(() => {
      expect(focus).toHaveBeenCalledWith({ preventScroll: true });
    });
    expect(scroll.scrollTop).toBe(80);
    focus.mockRestore();
  }

  const filterTrigger = button("Filters");
  const filters = await open(filterTrigger, "Filters");
  fireEvent.keyDown(within(filters).getByRole("tab", { name: "Quick & Scope" }), { key: "Escape" });
  await waitFor(() => expect(filters).not.toBeInTheDocument());
  await waitFor(() => expect(filterTrigger).toHaveFocus());
  expect(screen.getByRole("region", { name: "Screener table" })).toBe(scroll);
  expect(scroll.scrollTop).toBe(80);
});

it.each(["available", "Preview", "readOnly", "404"])(
  "gates saved-view and watchlist buttons in %s mode",
  async (mode) => {
    const { fetcher } = mountWorkbench([acme], {
      preview: mode === "Preview",
      readOnly: mode === "readOnly",
      collections: mode !== "404",
    });
    await screen.findByRole("table", { name: "Monitor Summary Table" });
    const names = [/^Saved views/, /^Watchlists/];
    for (const name of names) {
      if (mode === "available") expect(await screen.findByRole("button", { name })).toBeVisible();
      else expect(screen.queryByRole("button", { name })).toBeNull();
    }
    const calls = fetcher.mock.calls.map(([url]) => url);
    const requested = mode === "available" || mode === "404";
    for (const url of ["/connected/screens?schema=2", "/connected/watchlists"])
      expect(calls.includes(url)).toBe(requested);
  },
);
