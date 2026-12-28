/**
 * Audit S1.3 (E-LB-08, E-LB-09), answer key SPEC-targets.md `### LB-047` and `### LB-048`.
 * Expected texts are literals written from the SPEC, not from the code.
 */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ReportLibrary } from "../LibraryIndex";

function reply(count: number) {
  const real = Array.from({ length: count }, (_, i) => {
    const name = `Issuer ${String(i + 1).padStart(5, "0")}`;
    return {
      id: `r${String(i)}`,
      name,
      issuer: name,
      title: "T",
      date: "2025-03-31",
      period: "FY24",
      metrics: {},
    };
  });
  return {
    catalogue: { real },
    workspace: { runs: {} },
    rv: { desk: "not configured", issuers: {} },
  };
}

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(600);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const serve = (count: number) => {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json(reply(count)))),
  );
};

describe("E-LB-08 one tab stop before the rows", () => {
  it("has one stop before the first cell, no equal consecutive names; Home and End move to the end rows", async () => {
    serve(5);
    render(<ReportLibrary />);
    const box = await screen.findByRole("region", { name: "Library" });
    const stops = [box, ...Array.from(box.querySelectorAll<HTMLElement>("[tabindex]"))].filter(
      (el) => el.tabIndex >= 0,
    );
    const name = (el: HTMLElement) => el.getAttribute("aria-label") ?? el.textContent;
    expect(stops.filter((el) => el.closest("tbody") === null)).toHaveLength(1);
    stops.slice(1).forEach((el, i) => {
      expect(name(el)).not.toBe(name(stops[i] as HTMLElement));
    });
    const stop = stops[0] as HTMLElement;
    const rows = () => within(box).getAllByRole("row");
    expect(rows()[0]).toHaveAttribute("aria-rowindex", "1");
    act(() => {
      stop.focus();
    });
    await act(async () => {
      fireEvent.keyDown(stop, { key: "End" });
      await new Promise((resolve) => requestAnimationFrame(resolve));
    });
    expect(rows().at(-1)).toHaveFocus();
    await act(async () => {
      fireEvent.keyDown(rows().at(-1) as HTMLElement, { key: "Home" });
      await new Promise((resolve) => requestAnimationFrame(resolve));
    });
    expect(rows()[1]).toHaveFocus();
  });
});

describe("E-LB-09 a library over the 10,000-row cap", () => {
  it(
    "keeps the page, draws the first 10,000 display rows and says so",
    { timeout: 60_000 },
    async () => {
      serve(10_001);
      render(<ReportLibrary />);
      const box = await screen.findByRole("region", { name: "Library" }, { timeout: 30_000 });
      expect(screen.getByRole("button", { name: /Period/ })).toBeVisible();
      expect(
        screen.getByText("Showing the first 10,000 rows. Narrow the filters to see the rest."),
      ).toBeVisible();
      // 10,000 display rows and the header row.
      expect(within(box).getByRole("grid", { name: "Library" })).toHaveAttribute(
        "aria-rowcount",
        "10001",
      );
    },
  );
  it("shows no such line at or under the cap", async () => {
    serve(5);
    render(<ReportLibrary />);
    await screen.findByRole("region", { name: "Library" });
    expect(screen.queryByText(/Showing the first 10,000 rows/)).toBeNull();
  });
});

describe("S1.3 review L1 focus ring on the focused table", () => {
  it("colours the focused table's outline with the focus ring", async () => {
    serve(5);
    render(<ReportLibrary />);
    const box = await screen.findByRole("region", { name: "Library" });
    expect(box.className).toContain("[&_table:focus-visible]:outline-focus-ring");
  });
});
