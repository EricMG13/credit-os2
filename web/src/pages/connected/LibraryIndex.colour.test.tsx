import { readFileSync } from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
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

it("draws one sector legend and one tint legend, in words, above the list", async () => {
  serve(
    [
      entry("a", "Alpha", "Food", BETTER_LEVERAGE),
      entry("b", "Beta", "Tech"),
      entry("c", "Gamma", ""),
    ],
    ["a", "b", "c"],
  );
  render(<ConnectedApp path="/" mode="synthetic" />);
  fireEvent.click(await screen.findByText("Colour key"));
  const sectors = await screen.findByLabelText("Sector colours");
  const entries = within(sectors).getAllByRole("listitem");
  expect(entries.map((item) => item.textContent)).toEqual(["Food", "Tech"]);
  expect(entries[0]?.querySelector("circle")).toHaveClass("fill-category-3");
  expect(entries[1]?.querySelector("circle")).toHaveClass("fill-category-4");
  // The filter chips are the one group named Sector.
  expect(screen.getAllByRole("group", { name: "Sector" })).toHaveLength(1);
  const tint = screen.getByLabelText("Tint colours");
  for (const words of ["Green: better", "Orange: worse", "Grey arrow: no better or worse is drawn"])
    expect(within(tint).getByText(words)).toBeVisible();
  const dots = document.querySelectorAll<HTMLElement>("[data-sector-dot]");
  expect([...dots].map((dot) => dot.getAttribute("data-sector-slot"))).toEqual(["3", "4"]);
  expect([...dots].every((dot) => (dot.getAttribute("style") ?? "") === "")).toBe(true);
});

it("keeps a sector's colour under a filter and lists only the shown rows' sectors", async () => {
  serve([entry("a", "Alpha", "Food"), entry("b", "Beta", "Tech")], ["a", "b"]);
  window.history.replaceState(null, "", "/?sector=Tech");
  render(<ConnectedApp path="/" mode="synthetic" />);
  fireEvent.click(await screen.findByText("Colour key"));
  const sectors = await screen.findByLabelText("Sector colours");
  expect(
    within(sectors)
      .getAllByRole("listitem")
      .map((item) => item.textContent),
  ).toEqual(["Tech"]);
  expect(sectors.querySelector("circle")).toHaveClass("fill-category-4");
});

it("draws neither legend when no row has a sector or a change", async () => {
  serve([entry("a", "Alpha", "")], ["a"]);
  render(<ConnectedApp path="/" mode="synthetic" />);
  await screen.findByRole("heading", { name: "Alpha" });
  expect(screen.queryByLabelText("Sector colours")).toBeNull();
  expect(screen.queryByLabelText("Tint colours")).toBeNull();
});

it("draws no tint legend for a row whose only change is not a number", async () => {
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
  await screen.findByRole("heading", { name: "Alpha" });
  expect(screen.queryByLabelText("Tint colours")).toBeNull();
});

it("draws the tint legend as a group around a real list", async () => {
  serve([entry("a", "Alpha", "", BETTER_LEVERAGE)], ["a"]);
  render(<ConnectedApp path="/" mode="synthetic" />);
  fireEvent.click(await screen.findByText("Colour key"));
  const tint = await screen.findByLabelText("Tint colours");
  expect(tint.tagName).toBe("DIV");
  expect(tint).toHaveAttribute("role", "group");
  const items = within(tint).getAllByRole("listitem");
  expect(items).toHaveLength(3);
  for (const li of items) {
    expect(li.parentElement?.tagName).toBe("UL");
    expect(li.parentElement).not.toHaveAttribute("role");
  }
  const grey = items[2]?.querySelector("svg");
  expect(grey).toHaveAttribute("aria-hidden", "true");
  expect(grey).toHaveClass("text-text-secondary");
});

it("draws no tint legend for a figure that is not stated, even with a prior and a change", async () => {
  serve(
    [
      entry("a", "Alpha", "", {
        net_leverage: {
          value: "",
          unit: "x",
          period: "FY2026",
          prior: { value: "3.00", period: "FY2025" },
          change: "-0.75",
        },
      }),
    ],
    ["a"],
  );
  render(<ConnectedApp path="/" mode="synthetic" />);
  await screen.findByRole("heading", { name: "Alpha" });
  expect(screen.queryByLabelText("Tint colours")).toBeNull();
});

it("collapses more than 6 sectors in the legend into a summary dot and uses zero inline styles", async () => {
  const sectors = ["Auto", "Bank", "Chem", "Energy", "Food", "Media", "Retail", "Tech"];
  serve(
    sectors.map((sector, index) => entry(`r${String(index)}`, `Issuer ${sector}`, sector)),
    sectors.map((_, index) => `r${String(index)}`),
  );
  const view = render(<ConnectedApp path="/" mode="synthetic" />);
  fireEvent.click(await screen.findByText("Colour key"));
  const legend = await screen.findByLabelText("Sector colours");
  const items = within(legend).getAllByRole("listitem");
  expect(items.map((item) => item.textContent)).toEqual([
    "Auto",
    "Bank",
    "Chem",
    "Energy",
    "Food",
    "+3 more sectors",
  ]);
  expect(view.container.querySelectorAll("[style]")).toHaveLength(0);
});

it("allows the filter bar to wrap at 1024px and keeps clean-sheet CSS tokens refined without raw hexes", async () => {
  serve([entry("a", "Alpha", "Consumer Discretionary & Retail", BETTER_LEVERAGE)], ["a"]);
  render(<ConnectedApp path="/" mode="synthetic" />);
  await screen.findByRole("heading", { name: "Alpha" });
  const search = screen.getByRole("searchbox", { name: "Search issuers" });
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

it("draws the Colour key summary as a 32px target in near-black small text", async () => {
  serve([entry("a", "Alpha", "Food", BETTER_LEVERAGE)], ["a"]);
  render(<ConnectedApp path="/" mode="synthetic" />);
  const summary = (await screen.findByText("Colour key")).closest("summary");
  expect(summary).toHaveClass("min-h-8", "py-[7px]", "text-text-small-strong");
  expect(summary).not.toHaveClass("inline-flex"); // keeps the disclosure marker (display: list-item)
  fireEvent.click(summary as HTMLElement);
  expect(screen.getByLabelText("Tint colours").parentElement).toHaveClass("text-text-small-strong");
  expect(summary).not.toHaveClass("text-[var(--cs-ink-secondary)]");
});
