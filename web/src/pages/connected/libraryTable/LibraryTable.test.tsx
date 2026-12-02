import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ReportLibrary } from "../LibraryIndex";

const pad = (n: number) => String(n).padStart(3, "0");

/** A reply of `count` issuers; the RV book places the first 120 in Technology and the rest in Utilities. */
function reply(count: number, extra: object = {}) {
  const real = [];
  const runs: Record<string, object> = {};
  const issuers: Record<string, object> = {};
  for (let n = 1; n <= count; n += 1) {
    const key = `i${pad(n)}`;
    real.push({
      id: `run-${pad(n)}`,
      name: `Issuer ${pad(n)}`,
      issuer: `Issuer ${pad(n)}`,
      title: "Full credit assessment",
      date: "2025-03-31",
      sector: "",
      period: "FY24",
      metrics:
        n % 10 === 0
          ? {}
          : { net_leverage: { value: `${String(n % 7)}.5`, unit: "x", period: "FY24" } },
    });
    runs[key] = {
      folder: `run-${pad(n)}`,
      issuerKey: key,
      pathway: "full_credit_assessment",
      publicationVerified: true,
      publishedAt: "2025-04-01T00:00:00Z",
    };
    issuers[key] = { sectorL1: n <= 120 ? "Technology" : "Utilities", indexRating: "BB+ / BB" };
  }
  return {
    catalogue: { real },
    workspace: { runs },
    rv: { desk: "configured", issuers },
    ...extra,
  };
}

function serve(body: object) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json(body))),
  );
}

let scrollTop = 0;

beforeEach(() => {
  scrollTop = 0;
  // jsdom has no layout: the scroll box is 600 px tall and keeps the scrollTop written to it.
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(600);
  vi.spyOn(HTMLElement.prototype, "scrollTop", "get").mockImplementation(() => scrollTop);
  vi.spyOn(HTMLElement.prototype, "scrollTop", "set").mockImplementation((value: number) => {
    scrollTop = value;
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

const issuerNames = () =>
  screen
    .getAllByRole("rowheader")
    .map((cell) => cell.textContent.replace(/^.*?(Issuer \d+)$/, "$1"));

describe("the Library table over 300 issuers", () => {
  it("draws a window of rows inside a named, focusable scroll box, and the rest as spacers", async () => {
    serve(reply(300));
    render(<ReportLibrary />);
    const box = await screen.findByRole("region", { name: "Library" });
    expect(box).toHaveAttribute("tabindex", "0");
    const drawn = within(box).getAllByRole("row").length;
    expect(drawn).toBeGreaterThan(5);
    expect(drawn).toBeLessThan(60);
    const table = within(box).getByRole("grid", { name: "Library" });
    // 300 issuers, two group header rows and the header row: the whole list is announced.
    expect(table).toHaveAttribute("aria-rowcount", "303");
    expect(issuerNames()).toContain("Issuer 001");
    expect(screen.queryByText("Issuer 300")).toBeNull();
  });

  it("End on a row scrolls to the last issuer and focuses it", async () => {
    serve(reply(300));
    render(<ReportLibrary />);
    const box = await screen.findByRole("region", { name: "Library" });
    const first = within(box).getAllByRole("row")[1];
    if (!first) throw new Error("no row drawn");
    act(() => {
      first.focus();
    });
    fireEvent.keyDown(first, { key: "End" });
    await vi.waitFor(() => {
      expect(screen.getByRole("rowheader", { name: /Issuer 300/ })).toBeVisible();
    });
    const last = screen.getByRole("rowheader", { name: /Issuer 300/ }).closest("tr");
    await vi.waitFor(() => {
      expect(last).toHaveFocus();
    });
    expect(last).toHaveAttribute("aria-rowindex", "303");
    fireEvent.keyDown(last as HTMLElement, { key: "Home" });
    await vi.waitFor(() => {
      expect(screen.getByRole("rowheader", { name: /Issuer 001/ })).toBeVisible();
    });
  });

  it("keeps focus inside the Library when the focused row leaves the window", async () => {
    serve(reply(300));
    render(<ReportLibrary />);
    const box = await screen.findByRole("region", { name: "Library" });
    const row = screen.getByRole("rowheader", { name: /Issuer 001/ }).closest("tr");
    if (!row) throw new Error("no row");
    act(() => {
      row.focus();
    });
    expect(row).toHaveFocus();
    act(() => {
      scrollTop = 9000;
      box.dispatchEvent(new Event("scroll"));
    });
    expect(screen.queryByRole("rowheader", { name: /Issuer 001/ })).toBeNull();
    // react-aria moves focus to a drawn row (accepted, H4); it never drops to the page.
    expect(box.contains(document.activeElement)).toBe(true);
  });

  it("sorts on a heading, missing figures last in both directions, and keeps groups", async () => {
    serve(reply(15));
    render(<ReportLibrary />);
    const heading = await screen.findByRole("columnheader", { name: /Net lev/ });
    fireEvent.click(heading);
    const rows = () =>
      screen
        .getAllByRole("rowheader")
        .map((cell) => cell.closest("tr")?.textContent ?? "")
        .filter((text) => /Issuer \d/.test(text));
    const ascending = rows();
    expect(ascending[0]).toContain("0.50x"); // n = 7 gives 0.5
    expect(ascending[ascending.length - 1]).toContain("Issuer 010"); // the one issuer with no figure is drawn last
    fireEvent.click(heading);
    const descending = rows();
    expect(descending[descending.length - 1]).toContain("Issuer 010");
    expect(screen.getByRole("button", { name: "Technology (15)" })).toBeVisible();
  });

  it("collapses and reopens a sector group", async () => {
    serve(reply(300));
    render(<ReportLibrary />);
    const group = await screen.findByRole("button", { name: "Technology (120)" });
    expect(group).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(group);
    expect(screen.queryByRole("rowheader", { name: /Issuer 001/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Technology (120)" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    fireEvent.click(screen.getByRole("button", { name: "Technology (120)" }));
    expect(screen.getByRole("rowheader", { name: /Issuer 001/ })).toBeVisible();
  });

  it("filters by sector in the address and says so when nothing is left", async () => {
    window.history.replaceState(null, "", "/?sector=Utilities&q=Issuer+299");
    serve(reply(300));
    render(<ReportLibrary />);
    expect(await screen.findByRole("rowheader", { name: /Issuer 299/ })).toBeVisible();
    expect(screen.queryByRole("rowheader", { name: /Issuer 001/ })).toBeNull();
    expect(window.location.search).toBe("?sector=Utilities&q=Issuer+299");
    fireEvent.change(screen.getByRole("searchbox", { name: "Search the library" }), {
      target: { value: "nothing like this" },
    });
    expect(screen.getByText("No issuers match these filters.")).toBeVisible();
    expect(screen.queryByRole("grid")).toBeNull();
  });
});

describe("a figure cell", () => {
  it("draws a Secured lev gap with its reason, and a stale value with its mark", async () => {
    const body = reply(2);
    const runs = body.workspace.runs as Record<string, Record<string, unknown>>;
    if (!runs.i001) throw new Error("fixture");
    runs.i001.securedLeverage = {
      key: "secured_leverage",
      period: "FY24",
      unit: "x",
      gap: "Not supplied: debt stack gives cumulative leverage by instrument",
    };
    body.rv.desk = "last good";
    serve(body);
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Issuer 001/ }));
    fireEvent.click(row.getByRole("button", { name: "Issuer 001 Secured lev: gap" }));
    expect(screen.getByRole("status")).toHaveTextContent("Not supplied: debt stack gives");
    expect(row.getAllByText("stale").length).toBeGreaterThan(0);
  });
});
