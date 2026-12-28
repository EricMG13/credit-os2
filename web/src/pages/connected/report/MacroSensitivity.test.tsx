import { fireEvent, render, screen, within } from "@testing-library/react";
import { vi } from "vitest";
import type { OutputEntry, Section } from "../publishedReport";
import { tone } from "../signal";
import { HedgeTermsTile, MacroSensitivity, macroView } from "./MacroSensitivity";
import { rateLadderEntry, table } from "./fixtures/rateLadder";

function dataset(currency: string, net: string): OutputEntry {
  return rateLadderEntry(currency, [["Reference rate up, first shock", "100", "USD 8.00m", net]]);
}

// Review 3, P9: fewer than three steps is a figure, not a chart: the stated figures in words.
it("draws one step as stated figures, its verified zero after hedging kept", () => {
  const data = macroView(dataset("USD", "0.00"));
  if (!data) throw new Error("scenario was rejected");
  render(<MacroSensitivity data={data} href={(line) => `#evidence/1-${String(line)}`} />);
  const tile = screen.getByRole("region", { name: "Added annual interest" });
  expect(within(tile).queryByRole("img")).toBeNull();
  const steps = within(tile).getByRole("list", { name: /^Added annual interest by rate shock/ }); // G-14
  const [step] = within(steps).getAllByRole("listitem");
  if (!step) throw new Error("step missing");
  expect(within(step).getByText("+100 bp")).toBeVisible();
  // D-18 / spec 1.2: money in whole millions; a cell with no currency of its own stays as written.
  expect(within(step).getByText("$8m")).toBeVisible();
  // A stated zero is a figure, never a gap.
  expect(within(step).getByText("0.00")).toBeVisible();
  expect(within(step).queryByText(/Not supplied|Not stated/)).toBeNull();
  expect(within(step).getByRole("link", { name: "Source for +100 bp" })).toHaveAttribute(
    "href",
    "#evidence/1-13",
  );
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(within(tile).getByRole("cell", { name: "0.00" })).toBeInTheDocument();
  expect(
    within(tile)
      .getAllByRole("link", { name: /^Source for / })
      .at(-1),
  ).toHaveAttribute("href", "#evidence/1-13");
});

const steps = (rows: string[][]) => {
  const made = dataset("USD", "0.00");
  const rate = made.sections[1]?.blocks[0];
  if (rate?.type !== "table") throw new Error("rate table missing");
  rate.rows = rows.map((cells, at) => ({ line: 13 + at, cells: [...cells, "", "", "", "", ""] }));
  return made;
};

it("draws three or more steps as the ladder, a stated zero after hedges marked", () => {
  const data = macroView(
    steps([
      ["Reference rate up, first shock", "100", "8.00", "0.00"],
      ["Reference rate up, second shock", "200", "16.00", "4.00"],
      ["Reference rate up, third shock", "300", "24.00", "8.00"],
    ]),
  );
  if (!data) throw new Error("scenario was rejected");
  const { container } = render(<MacroSensitivity data={data} href={() => "#evidence/1"} />);
  // G-14: each shock draws its after-hedges bar, a stated zero included, beside its stated figure.
  expect(container.querySelectorAll('[data-case="After hedges"]')).toHaveLength(3); // G-14
  const tile = screen.getByRole("region", { name: "Added annual interest" });
  expect(within(tile).getByRole("list")).toHaveAccessibleName(
    // G-14
    /\+100 bp: before hedges 8\.00, after hedges 0\.00; \+200 bp: before hedges 16\.00/,
  );
  // The table states the currency and no magnitude: the unit is printed as stated.
  expect(within(tile).getByText("USD")).toBeVisible();
  expect(tile.textContent).not.toMatch(/US\$m|\$m|million/);
});

it.each([
  ["USD", "EUR 5.00m"],
  ["Unspecified", "5.00"],
])(
  "keeps mismatched or unsupported currency data in the source table (%s, %s)",
  (currency, net) => {
    const data = macroView(dataset(currency, net));
    if (!data) throw new Error("scenario was rejected");
    render(<MacroSensitivity data={data} href={() => "#evidence"} />);
    const tile = screen.getByRole("region", { name: "Added annual interest" });
    expect(within(tile).queryByRole("img")).toBeNull();
    expect(
      within(tile).getByText(
        "This page could not read comparable added annual interest for each rate shock.",
      ),
    ).toBeVisible();
    fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
    expect(within(tile).getByRole("cell", { name: net })).toBeInTheDocument();
  },
);

function fxDataset(moves: string[]): OutputEntry {
  const ordinal = ["first", "second", "third"];
  const base = dataset("USD", "5.00");
  base.sections = [
    base.sections[0] as Section,
    table(
      "Currency shock",
      [
        "Shock",
        "Currency move",
        "Change in debt",
        "Total debt after the move",
        "Change in EBITDA",
        "Total leverage after the move",
      ],
      moves.map((move, i) => [
        `Foreign currency strengthens, ${ordinal[i] ?? ""} move`,
        move,
        "0.00",
        String(800 + i),
        String(2 + i),
        `${String(3 + i / 100)}x`,
      ]),
      20,
    ),
  ];
  return base;
}

function drawFx(moves: string[]) {
  const data = macroView(fxDataset(moves));
  if (!data) throw new Error("scenario was rejected");
  render(<MacroSensitivity data={data} href={(line) => `#evidence/1-${String(line)}`} />);
}

const moveHeads = (figure: HTMLElement) =>
  [...figure.querySelectorAll("thead th")].map((item) => item.textContent);

it("draws every stated move in one compact table, each measure's cells as written", () => {
  drawFx(["5%", "10%"]);
  const tile = screen.getByRole("region", { name: "Foreign-currency strengthening" });
  // No selector with one option: both moves are columns of the one table.
  expect(within(tile).queryByRole("group", { name: /Compare with/ })).toBeNull();
  const figure = within(tile).getByRole("table", {
    name: "Foreign-currency strengthening, by currency move",
  });
  expect(moveHeads(figure)).toEqual(["5%", "10%"]);
  const debt = within(figure)
    .getByText(/^Total debt after the move/)
    .closest("tbody") as HTMLElement;
  expect(within(debt).getByText("800")).toBeInTheDocument();
  expect(within(debt).getByText("801")).toBeInTheDocument();
  expect(within(figure).getByText("Total leverage after the move (x)")).toBeInTheDocument();
  // The cells state no magnitude: the currency alone, as the handoff states it.
  expect(within(figure).getByText("Total debt after the move (USD)")).toBeInTheDocument();
  expect(tile.textContent).not.toMatch(/US\$m|\$m|million/);
  expect(within(figure).getAllByText("0.00")).toHaveLength(2);
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(within(tile).getByRole("cell", { name: "3.01x" })).toBeVisible();
});

// Review 4, Q7: a measure whose moves differ by under a tenth of its scale is figures only.
it("draws no bars for a measure whose range across moves is under a tenth of its scale", () => {
  drawFx(["5%", "10%"]);
  const figure = within(
    screen.getByRole("region", { name: "Foreign-currency strengthening" }),
  ).getByRole("table");
  const measure = (name: RegExp) => within(figure).getByText(name).closest("tbody") as HTMLElement;
  // 800 and 801: range 1 against a scale of 801, so no bars, the figures as written.
  const debt = measure(/^Total debt after the move/);
  expect(debt.querySelectorAll("[data-bar-cell]")).toHaveLength(0);
  expect(within(debt).getByText("801")).toBeInTheDocument();
  // 3.00x and 3.01x: no bars either.
  const leverage = measure(/^Total leverage after the move/);
  expect(leverage.querySelectorAll("[data-bar-cell]")).toHaveLength(0);
  expect(within(leverage).getByText("3.01x")).toBeInTheDocument();
  // 2 and 3: range 1 against a scale of 3, so each figure keeps its bar.
  const ebitda = measure(/^Change in EBITDA/);
  expect(ebitda.querySelectorAll("[data-bar-cell]")).toHaveLength(2);
});

it("a shock without an after-hedges figure draws its gap and reason, no bar", () => {
  const data = macroView(
    steps([
      ["Reference rate up, first shock", "100", "8.00", "0.00"],
      [
        "Reference rate up, second shock",
        "200",
        "16.00",
        "Not supplied: no hedge sensitivity retained",
      ],
      ["Reference rate up, third shock", "300", "24.00", "8.00"],
    ]),
  );
  if (!data) throw new Error("scenario was rejected");
  render(<MacroSensitivity data={data} href={() => "#evidence/1"} />);
  const tile = screen.getByRole("region", { name: "Added annual interest" });
  // G-14: the shock without an after-hedges figure draws the gap chip and its reason, no bar.
  const chip = within(tile).getByText("Not supplied");
  expect(within(tile).getByText("No hedge sensitivity retained")).toBeInTheDocument();
  expect(chip.closest("li")?.querySelector('[data-case="After hedges"]')).toBeNull();
});

it("draws a third move as a third column, never behind a selector", () => {
  drawFx(["5%", "10%", "15%"]);
  const tile = screen.getByRole("region", { name: "Foreign-currency strengthening" });
  expect(within(tile).queryByRole("group", { name: /Compare with/ })).toBeNull();
  const figure = within(tile).getByRole("table");
  expect(moveHeads(figure)).toEqual(["5%", "10%", "15%"]);
  expect(within(figure).getByText("802")).toBeInTheDocument();
});

it("says it could not read the moves when two read alike, and keeps the table", () => {
  drawFx(["5%", "5%"]);
  const tile = screen.getByRole("region", { name: "Foreign-currency strengthening" });
  expect(
    within(tile).getByText("This page could not read two or more distinct currency moves."),
  ).toBeVisible();
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(within(tile).getAllByRole("cell", { name: "5%" })).toHaveLength(2);
});

// D-18 / spec 1.2, worked by hand: whole millions, multiples at two places, a negative in a grid in
// parentheses. The Table view keeps each written cell.
it("draws the currency grid's money and leverage cells in the spec's notation", () => {
  const made = fxDataset(["5%", "10%"]);
  const fx = made.sections[1]?.blocks[0];
  if (fx?.type !== "table") throw new Error("currency table missing");
  fx.rows = [
    ["first", "5%", "USD 0.00m", "USD 800.00m", "USD 2.00m", "3x"],
    ["second", "10%", "-USD 421.4m", "USD 1,857.572m", "USD 4.00m", "3.525x"],
  ].map(([ordinal, ...cells], at) => ({
    line: 23 + at,
    cells: [`Foreign currency strengthens, ${ordinal ?? ""} move`, ...cells],
  }));
  const data = macroView(made);
  if (!data) throw new Error("scenario was rejected");
  render(<MacroSensitivity data={data} href={() => "#evidence"} />);
  const tile = screen.getByRole("region", { name: "Foreign-currency strengthening" });
  const figure = within(tile).getByRole("table");
  const cells = [...figure.querySelectorAll("tbody td")].map((cell) => cell.textContent);
  expect(cells).toEqual(["$0m", "($421m)", "$800m", "$1,858m", "$2m", "$4m", "3.00x", "3.53x"]);
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  for (const written of ["USD 0.00m", "-USD 421.4m", "USD 1,857.572m", "3x", "3.525x"])
    expect(within(tile).getByRole("cell", { name: written })).toBeInTheDocument();
});

it("G-14: the change after hedges is a badge on the two written amounts, its tone from tone()", () => {
  const data = macroView(
    steps([
      ["Reference rate up, first shock", "100", "USD 8.00m", "USD 5.00m"],
      ["Reference rate up, second shock", "200", "USD 0.00m", "USD 0.00m"],
    ]),
  );
  if (!data) throw new Error("scenario was rejected");
  render(<MacroSensitivity data={data} href={() => "#evidence/1"} />);
  const tile = screen.getByRole("region", { name: "Added annual interest" });
  const badges = within(tile).getAllByRole("img");
  // A zero base has no percentage change: no badge for the second shock.
  expect(badges).toHaveLength(1);
  // The tone is `tone()`'s answer for the written change (-3.00), whatever the table says today.
  expect(badges[0]).toHaveAttribute("data-tone", tone("added_interest", "-3.00"));
  expect(badges[0]).toHaveTextContent(/[–−-]37\.5% vs before hedges/);
});

it("W-03: renders Hedge terms inside a constrained scroll box with wrapped cells, comfortable padding, and scroll affordance", () => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  const origScrollWidth = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollWidth");
  const origClientWidth = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientWidth");
  vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockImplementation(function (
    this: HTMLElement,
  ) {
    if (
      this.getAttribute("role") === "region" &&
      this.getAttribute("aria-label")?.includes("Hedge terms")
    ) {
      return 1360;
    }
    const val: unknown = origScrollWidth?.get?.call(this);
    return typeof val === "number" ? val : 0;
  });
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(function (
    this: HTMLElement,
  ) {
    if (
      this.getAttribute("role") === "region" &&
      this.getAttribute("aria-label")?.includes("Hedge terms")
    ) {
      return 968;
    }
    const val: unknown = origClientWidth?.get?.call(this);
    return typeof val === "number" ? val : 0;
  });

  const hedgeSection = table(
    "Hedge register",
    ["Instrument", "Notional", "Covered", "Rate / Strike", "Maturity"],
    [
      [
        "Interest-rate swaps fixing variable borrowing",
        "USD 500m",
        "Senior Secured Term Loan B",
        "Three-month Term SOFR fixed at 4.15%; collar ceiling 4.75%",
        "2027-09-30",
      ],
    ],
    40,
  );
  const hedges = hedgeSection.blocks[0];
  if (hedges?.type !== "table") throw new Error("hedges table missing");
  render(<HedgeTermsTile hedges={hedges} href={(line) => `#evidence/${String(line)}`} />);

  const grid = screen.getByRole("grid", { name: "Hedge terms" });
  const scroller = grid.closest("[role='region']");
  expect(scroller).toHaveClass("overflow-x-auto");
  const wrap = scroller?.closest(".cs-mod-table-wrap");
  expect(wrap).not.toBeNull();
  expect(wrap).toHaveClass("w-full", "max-w-full", "min-w-0");
  expect(wrap).toHaveAttribute("data-overflows", "true");
  const textCell = screen.getByText("Three-month Term SOFR fixed at 4.15%; collar ceiling 4.75%");
  expect(textCell).toHaveClass("py-2", "whitespace-normal", "wrap-break-word");
  expect(screen.getByText(/Scroll horizontally/i)).toBeVisible();

  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
