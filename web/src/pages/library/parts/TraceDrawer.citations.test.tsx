import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { Trace } from "../slice";
import { TraceCitations } from "./TraceCitations";
import { TraceDrawer } from "./TraceDrawer";
import type { TraceCitation } from "./TraceParts";

afterEach(cleanup);

const trace: Trace = {
  title: "Sources for Findings",
  heading: "Findings",
  subtitle: "Liquidity · Handoff line 5",
  statement: "Cover is thin.",
  derivation: { label: "Evidence", value: "", note: null, children: [] },
  excerpt: { quote: "first only", source: "a.pdf" },
  qualification: null,
  evidenceItem: "out~aaa-5",
};
const cite = (label: string, quote: string | null): TraceCitation => ({
  label,
  file: `${label}.pdf`,
  pages: "Cited page 3",
  quote,
  reason: quote === null ? "page not in source text" : null,
  sha256: "c".repeat(64),
});

function draw(
  lookup: ((item: string) => TraceCitation[] | undefined) | null,
  item = trace,
  cleanSheet = false,
) {
  render(
    <TraceCitations.Provider value={lookup}>
      <TraceDrawer
        trace={item}
        evidenceHref="#e"
        isOpen
        cleanSheet={cleanSheet}
        onClose={() => {}}
      />
    </TraceCitations.Provider>,
  );
}

function expectCleanDialog() {
  const dialog = screen.getByRole("dialog");
  expect(dialog.querySelector(".cs-limitation")).not.toBeNull();
  expect(dialog.querySelector(".gap-hatch")).toBeNull();
  return dialog;
}

it("shows every citation of the line, not only the first passage", () => {
  draw((item) =>
    item === "out~aaa-5"
      ? [cite("one", "Quote one"), cite("two", null), cite("three", "Quote three")]
      : undefined,
  );
  expect(screen.getByText("Quote one")).toBeVisible();
  expect(screen.getByText("Quote three")).toBeVisible();
  expect(screen.getByText("two.pdf")).toBeVisible();
  expect(screen.getByText("page not in source text")).toBeVisible();
  expect(screen.queryByText("first only")).toBeNull();
});

it("says no passage was recorded when the page's lookup finds the line has no citation", () => {
  draw(() => []);
  expect(screen.getByText("No source passage was recorded for this item.")).toBeVisible();
});

it("falls back to the trace's own excerpt where there is no lookup or it does not know the item", () => {
  draw(null);
  expect(screen.getByText("first only")).toBeVisible();
  cleanup();
  draw(() => undefined);
  expect(screen.getByText("first only")).toBeVisible();
});

it("has one way forward in its footer and one close control", () => {
  draw(null);
  expect(screen.getAllByRole("button", { name: "Close" })).toHaveLength(1);
  expect(screen.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute("href", "#e");
});

it("renders clean-sheet limitation instead of hatched gap box and replaces handoff subtitle when cleanSheet is true", () => {
  const missingBasisTrace: Trace = {
    ...trace,
    heading: "Chart data: leverage",
    statement: "Period — FY2025\nRevenue — 1250.00\nBasis and limitation — Original filing",
    derivation: {
      label: "Evidence retained with this item",
      value: "",
      note: null,
      children: [
        { label: "Basis was not recorded for this item", value: null, note: null, children: [] },
      ],
    },
    excerpt: null,
  };
  draw(() => [cite("two", null)], missingBasisTrace, true);
  const dialog = expectCleanDialog();
  expect(dialog).toHaveTextContent("Liquidity · Source table row 5");
  expect(dialog).not.toHaveTextContent(/Handoff line/i);
  expect(screen.getByRole("heading", { level: 2, name: "Leverage" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Close" })).toHaveClass(
    "border-[var(--cs-border-control)]",
  );
  const claim = screen.getByText(/Period — FY2025/);
  expect(claim).toHaveClass("whitespace-pre-line");
  expect(claim.textContent).not.toContain("Basis and limitation");
  expect(screen.getByText("Basis was not recorded for this item")).toBeVisible();
  expect(screen.getByText("No passage text was recorded for this citation.")).toBeVisible();
});

it("renders clean-sheet limitation when citations list is empty under cleanSheet", () => {
  draw(() => [], trace, true);
  expectCleanDialog();
  expect(screen.getByText("No source passage was recorded for this item.")).toBeVisible();
});

it("shows a quiet direct-table note when cleanSheet has a recorded basis and no formula steps", () => {
  draw(
    null,
    {
      ...trace,
      derivation: {
        label: "Evidence retained with this item",
        value: "",
        note: null,
        children: [{ label: "Basis", value: "Original filing page 2", note: null, children: [] }],
      },
    },
    true,
  );
  expect(
    screen.getByText("Direct table value — no separate formula steps recorded."),
  ).toBeVisible();
  expect(screen.queryByText("No derivation was recorded for this item.")).toBeNull();
});
