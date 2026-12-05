// S6-B4b fix round 1 (Q-M1): an expanded card that stops being drawn gives the layout back.
// S6-C11: the read line, the desk states and the stale marks of phase-c-plan 3.4 (own cases, beside K4-14).
import { cleanup, configure, fireEvent, render, screen, within } from "@testing-library/react";
import { Coverage } from "./Coverage";
import type { Coverage as Data } from "./coverageData";
import { build, fact, instrument, NET, type Options } from "./coverage/replyFixture";

configure({ asyncUtilTimeout: 4000 });

const KEYS = ["p1", "p2", "p3"];

function reply(): Data {
  return build(
    KEYS,
    KEYS.map((key, at) => fact(key, NET, String(at + 1), "x")),
    {
      instruments: KEYS.map((key, at) =>
        instrument(key, at + 1, { dm: { text: String((at + 1) * 100), unit: "bps" } }),
      ),
    },
  );
}

async function page(body: Data = reply()) {
  vi.stubGlobal(
    "fetch",
    vi.fn((address: string) =>
      Promise.resolve(
        address.includes("/connected/screens")
          ? new Response("{}", { status: 404 })
          : new Response(JSON.stringify(body), { status: 200 }),
      ),
    ),
  );
  render(<Coverage />);
  await screen.findByRole("region", { name: "Coverage grid" });
}

const cards = () =>
  [...screen.getByRole("region", { name: "Coverage" }).children]
    .filter((node) => node.tagName === "SECTION")
    .map((node) => node.getAttribute("aria-label"));
const search = (value: string) => {
  fireEvent.change(screen.getByRole("searchbox", { name: "Search issuers" }), {
    target: { value },
  });
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/coverage");
});

describe("a card that stops being drawn", () => {
  it("gives the layout back when it is expanded, and returns collapsed", async () => {
    await page();
    fireEvent.click(screen.getByRole("button", { name: "Expand Trend" }));
    expect(cards()[1]).toBe("Trend");
    search("zzz");
    expect(screen.queryByRole("button", { name: "Collapse Trend" })).toBeNull();
    search("");
    expect(screen.getByRole("button", { name: "Expand Trend" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Collapse Trend" })).toBeNull();
    expect(cards()).toEqual([
      "Screens and filters",
      "Issuers",
      "Scatter against DM",
      "Sector averages",
      "Index statistics",
      "Trend",
    ]);
  });

  it("keeps the selected issuer's card when search filters the issuer out", async () => {
    await page();
    fireEvent.click(screen.getByRole("button", { name: "Open Issuer P3 panel" }));
    search("zzz");
    const region = screen.getByRole("region", { name: "Quartiles and peers" });
    expect(within(region).getByRole("heading", { level: 3, name: "Issuer P3" })).toBeTruthy();
  });
});

const MARK = '[title="Last good read of the RV book"]';
const marks = (root: Element) => root.querySelectorAll(MARK).length;
const card = (name: string): HTMLElement => {
  const found = screen.getAllByRole("region", { name }).find((node) => node.tagName === "SECTION");
  if (!found) throw new Error(`no card ${name}`);
  return found;
};
const notices = () =>
  screen.queryAllByRole("status").filter((node) => /are not known/.test(node.textContent));

function withRv(rv: Options["rv"]): Data {
  return build(
    KEYS,
    KEYS.map((key, at) => fact(key, NET, String(at + 1), "x")),
    {
      instruments: KEYS.map((key, at) =>
        instrument(key, at + 1, { dm: { text: String((at + 1) * 100), unit: "bps" } }),
      ),
      rv,
    },
  );
}

describe("the read line and the desk states", () => {
  it("read fresh: the line with the read time, no mark, no notice, both RV cards", async () => {
    await page(withRv({}));
    expect(within(card("Screens and filters")).getByText(/^RV book · read /)).toBeTruthy();
    expect(marks(document.body)).toBe(0);
    expect(notices()).toHaveLength(0);
    expect(card("Sector averages")).toBeTruthy();
    expect(card("Index statistics")).toBeTruthy();
  });

  it("last good read: one mark on the strip, the Issuers card and each RV card, none in the grid", async () => {
    await page(withRv({ stale: true, lastError: "x" }));
    expect(marks(card("Screens and filters"))).toBe(1);
    expect(marks(card("Issuers"))).toBe(1);
    expect(marks(screen.getByRole("region", { name: "Coverage grid" }))).toBe(0);
    expect(marks(card("Sector averages"))).toBe(1);
    expect(marks(card("Index statistics"))).toBe(1);
    expect(marks(document.body)).toBe(4);
    expect(notices()).toHaveLength(0);
  });

  it("last good read, no RV column chosen: no mark on the Issuers card; with one, exactly one", async () => {
    await page(withRv({ stale: true, lastError: "x" }));
    const grid = card("Issuers");
    const chosen = () =>
      within(grid)
        .getAllByRole("checkbox")
        .filter((box) => (box as HTMLInputElement).checked);
    for (const box of chosen()) fireEvent.click(box);
    expect(within(grid).queryAllByRole("checkbox").length).toBeGreaterThan(0);
    expect(marks(card("Issuers"))).toBe(0);
    const target = within(grid).getByRole("checkbox", { name: /Margin/ });
    fireEvent.click(target);
    expect(marks(card("Issuers"))).toBe(1);
    expect(marks(screen.getByRole("region", { name: "Coverage grid" }))).toBe(0);
  });

  it("a kept tab only: no mark on the strip or the Issuers card", async () => {
    const body = withRv({
      tabs: [
        {
          tab: "book",
          readAt: "2026-11-20T09:00:00Z",
          stale: true,
          headers: {},
          sector: { l1: "Communications", l2: "Telecommunications" },
        },
      ],
    });
    await page(body);
    expect(marks(card("Screens and filters"))).toBe(0);
    // rows of the kept tab carry their own marks in the grid (C3-Q6); the card itself carries none
    const grid = screen.getByRole("region", { name: "Coverage grid" });
    expect(marks(card("Issuers")) - marks(grid)).toBe(0);
  });

  it("last good read with the side panel open: strip 1 + Issuers 1 + each RV card 1 + panel 1", async () => {
    await page(withRv({ stale: true, lastError: "x" }));
    fireEvent.click(screen.getByRole("button", { name: "Open Issuer P3 panel" }));
    const panelCard = card("Quartiles and peers");
    expect(marks(panelCard)).toBe(1);
    expect(marks(document.body)).toBe(1 + 1 + 2 + 1);
  });

  it.each([
    ["no market block", { ...withRv({}), market: null }, "the RV book is not set up"],
    ["never read", withRv({ readAt: null }), "the RV book has not been read"],
    [
      "store unreadable",
      { ...withRv({}), market: null, marketError: "market data unavailable" },
      "market data unavailable",
    ],
  ])("not known (%s): one notice, no read line, no RV card, no mark", async (_name, body, why) => {
    await page(body);
    expect(notices().map((node) => node.textContent)).toEqual([
      `Sector, DM and YTM are not known: ${why}.`,
    ]);
    expect(screen.queryByText(/RV book · read/)).toBeNull();
    expect(screen.queryByRole("region", { name: "Sector averages" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Index statistics" })).toBeNull();
    expect(marks(document.body)).toBe(0);
  });
});
