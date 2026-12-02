import { readFileSync } from "node:fs";
import path from "node:path";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, expect, it, vi } from "vitest";
import { ConnectedApp } from "./ConnectedApp";

const entry = (id: string, name: string, sector: string, metrics: object = {}) => ({
  id,
  name,
  issuer: name,
  title: "Lite credit assessment",
  date: "2026-10-31",
  sector,
  period: "FY2026",
  metrics,
});
const BETTER_LEVERAGE = {
  net_leverage: {
    value: "2.25",
    unit: "x",
    period: "FY2026",
    prior: { value: "3.00", period: "FY2025" },
    change: "-0.75",
  },
};
const runs = (ids: string[]) =>
  Object.fromEntries(
    ids.map((id) => [id, { folder: id, issuerKey: id, pathway: "lite_credit_assessment" }]),
  );

function serve(real: object[], ids: string[]) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(Response.json({ catalogue: { real }, workspace: { runs: runs(ids) } })),
    ),
  );
}

beforeAll(async () => {
  await import("./LibraryIndex");
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

// G-19: the table draws no sector colours and no tint legend; "Colour key" went with the shelf.
it("draws no colour key, sector legend or tint legend above the table", async () => {
  serve(
    [
      entry("a", "Alpha", "Food", BETTER_LEVERAGE),
      entry("b", "Beta", "Tech"),
      entry("c", "Gamma", ""),
    ],
    ["a", "b", "c"],
  );
  render(<ConnectedApp path="/" mode="synthetic" />);
  await screen.findByRole("rowheader", { name: /Alpha/ });
  expect(screen.queryByText("Colour key")).toBeNull();
  expect(screen.queryByLabelText("Sector colours")).toBeNull();
  expect(screen.queryByLabelText("Tint colours")).toBeNull();
  expect(document.querySelectorAll("[data-sector-dot]")).toHaveLength(0);
});

it("draws a better change as a delta badge named for the figure and its periods", async () => {
  serve([entry("a", "Alpha", "Food", BETTER_LEVERAGE)], ["a"]);
  render(<ConnectedApp path="/" mode="synthetic" />);
  const row = within(await screen.findByRole("row", { name: /Alpha/ }));
  const badge = row.getByRole("img", { name: /^Net lev change, FY2025 to FY2026/ });
  expect(badge).toHaveAttribute("data-tone", "better");
  expect(badge.querySelector("[data-arrow='down']")).not.toBeNull();
  expect(badge).toHaveAccessibleName(/better$/);
});

it("draws no delta for a change that is not a number", async () => {
  serve(
    [
      entry("a", "Alpha", "", {
        net_leverage: {
          value: "2.25",
          unit: "x",
          period: "FY2026",
          prior: { value: "3.00", period: "FY2025" },
          change: "n/a",
        },
      }),
    ],
    ["a"],
  );
  render(<ConnectedApp path="/" mode="synthetic" />);
  const row = within(await screen.findByRole("row", { name: /Alpha/ }));
  expect(row.queryByRole("img", { name: /change/ })).toBeNull();
  expect(row.getByText("2.25x")).toBeVisible();
});

it("allows the filter bar to wrap at 1024px and keeps clean-sheet CSS tokens refined without raw hexes", async () => {
  serve([entry("a", "Alpha", "Consumer Discretionary & Retail", BETTER_LEVERAGE)], ["a"]);
  render(<ConnectedApp path="/" mode="synthetic" />);
  await screen.findByRole("rowheader", { name: /Alpha/ });
  const search = screen.getByRole("searchbox", { name: "Search the library" });
  expect(search.parentElement).toHaveClass("min-w-[16rem]", "max-w-full", "flex-1");
  const css = readFileSync(
    path.resolve(import.meta.dirname, "../../styles/clean-sheet.css"),
    "utf8",
  );
  expect(css).not.toMatch(/#[\da-f]{3}(?:[\da-f]{1,5})?\b/i);
  expect(css).toContain(".cs-topbar");
  expect(css).toMatch(/\.cs-topbar\s*\{[^}]*z-30/);
  expect(css).not.toMatch(/\.cs-filter-bar\s*\{[^}]*lg:flex-nowrap/);
  expect(css).toContain("var(--color-better-mark)");
  expect(css).toContain("var(--color-worse-mark)");
  expect(css).toContain("var(--color-scale-better-2)");
  expect(css).toContain("var(--color-scale-worse-2)");
});
