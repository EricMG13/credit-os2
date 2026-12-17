import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CleanShell } from "../../../clean-sheet/CleanShell";
import { ReportLibrary } from "../LibraryIndex";
import { EVENT_HEADERS } from "../visuals/EventLane";
import type { IssuerGroup } from "../libraryRows/group";
import { openName } from "./openName";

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
  it("draws a window of rows inside a named scroll box, and the rest as spacers", async () => {
    serve(reply(300));
    render(<ReportLibrary />);
    const box = await screen.findByRole("region", { name: "Library" });
    // The grid is the one tab stop (E-LB-08); the box repeats its name and takes none.
    expect(box).not.toHaveAttribute("tabindex");
    const drawn = within(box).getAllByRole("row").length;
    expect(drawn).toBeGreaterThan(5);
    expect(drawn).toBeLessThan(60);
    const table = within(box).getByRole("grid", { name: "Library" });
    // 300 issuers, two group header rows and the header row: the whole list is announced.
    expect(table).toHaveAttribute("aria-rowcount", "303");
    expect(issuerNames()).toContain("Issuer 001");
    expect(screen.queryByText("Issuer 300")).toBeNull();
  });

  // 300 rows render under coverage in 5-6 s on a loaded machine: the default 5 s is too tight.
  it("End on a row scrolls to the last issuer and focuses it", { timeout: 20_000 }, async () => {
    serve(reply(300));
    render(<ReportLibrary />);
    const box = await screen.findByRole("region", { name: "Library" });
    const first = within(box).getAllByRole("row")[1];
    if (!first) throw new Error("no row drawn");
    act(() => {
      first.focus();
    });
    // The end row is focused in the next animation frame; let it land inside act.
    await act(async () => {
      fireEvent.keyDown(first, { key: "End" });
      await new Promise((resolve) => requestAnimationFrame(resolve));
    });
    const last = screen.getByRole("rowheader", { name: /Issuer 300/ }).closest("tr");
    expect(last).toHaveFocus();
    expect(last).toHaveAttribute("aria-rowindex", "303");
  });

  it(
    "Home on a row scrolls back to the first row and focuses it",
    { timeout: 20_000 },
    async () => {
      serve(reply(300));
      render(<ReportLibrary />);
      const box = await screen.findByRole("region", { name: "Library" });
      act(() => {
        scrollTop = 9000;
        box.dispatchEvent(new Event("scroll"));
      });
      const drawn = within(box).getAllByRole("row")[2];
      if (!drawn) throw new Error("no row drawn");
      act(() => {
        drawn.focus();
      });
      await act(async () => {
        fireEvent.keyDown(drawn, { key: "Home" });
        await new Promise((resolve) => requestAnimationFrame(resolve));
      });
      expect(screen.getByRole("rowheader", { name: /Issuer 001/ })).toBeVisible();
      expect(within(box).getAllByRole("row")[1]).toHaveFocus();
    },
  );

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

  it("collapses and reopens a sector group", { timeout: 20_000 }, async () => {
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
  it("draws a Secured lev gap with its reason", async () => {
    const body = reply(2);
    const runs = body.workspace.runs as Record<string, Record<string, unknown>>;
    if (!runs.i001) throw new Error("fixture");
    runs.i001.securedLeverage = {
      key: "secured_leverage",
      period: "FY24",
      unit: "x",
      gap: "Not supplied: debt stack gives cumulative leverage by instrument",
    };
    serve(body);
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Issuer 001/ }));
    fireEvent.click(row.getByRole("button", { name: "Issuer 001 Secured lev: gap" }));
    expect(screen.getByRole("dialog")).toHaveTextContent("Not supplied: debt stack gives");
  });
});

// Fix round 1 (mx-precise review of S5-T6b).
describe("fix round 1", () => {
  const runOf = (folder: string, key: string, pathway: string, extra: object = {}) => ({
    folder,
    issuerKey: key,
    pathway,
    publicationVerified: true,
    publishedAt: "2025-04-01T00:00:00Z",
    ...extra,
  });
  const entryOf = (id: string, name: string, title: string, date: string, extra: object = {}) => ({
    id,
    name,
    issuer: name.toUpperCase(),
    title,
    date,
    sector: "",
    period: "FY24",
    metrics: {},
    ...extra,
  });
  /** Alpha has a Full run (2025-06-30) and a newer-by-publication Lite run (2025-03-31); Beta only a Full. */
  const two = () => ({
    catalogue: {
      real: [
        entryOf("alpha-full", "Alpha", "Full credit assessment", "2025-06-30", { ticker: "ALP" }),
        entryOf("alpha-lite", "Alpha", "Lite credit assessment", "2025-03-31", {
          ticker: "ALPL",
          metrics: { net_leverage: { value: "3.00", unit: "x", period: "FY24" } },
        }),
        entryOf("beta-full", "Beta", "Full credit assessment", "2025-06-30"),
      ],
    },
    workspace: {
      runs: {
        a1: runOf("alpha-full", "alpha", "credit_snapshot"),
        a2: runOf("alpha-lite", "alpha", "lite_credit_assessment"),
        b1: runOf("beta-full", "beta", "credit_snapshot"),
      },
    },
  });

  const northbridge = (folder: string) => ({
    catalogue: {
      real: [
        entryOf(
          "northbridge-2026-11-30-full",
          "Northbridge Holdings",
          "Full credit assessment",
          "2026-11-30",
        ),
        entryOf(
          "northbridge-2026-12-05-full",
          "Northbridge Holdings",
          "Full credit assessment",
          "2026-12-05",
        ),
        entryOf("quiet-full", "Quiet Issuer", "Full credit assessment", "2026-11-30"),
      ],
    },
    workspace: { runs: { n1: runOf(folder, "northbridge", "credit_snapshot") } },
  });

  it("AK-X1: the issuer name links to the latest completed report", async () => {
    serve(northbridge("northbridge-2026-11-30-full"));
    render(<ReportLibrary />);
    // A newer catalogue entry has no completed run, so the link still targets the 2026-11-30 run.
    const rows = await screen.findAllByRole("row", { name: /Northbridge Holdings/ });
    const links = rows.flatMap((r) =>
      within(r).queryAllByRole("link", { name: "Northbridge Holdings" }),
    );
    expect(links.map((l) => l.getAttribute("href"))).toEqual([
      "/report/northbridge-2026-11-30-full",
    ]);
  });

  it("AK-X2: an issuer with no completed report is text with No report yet", async () => {
    serve(northbridge("northbridge-2026-11-30-full"));
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Quiet Issuer/ }));
    expect(row.queryByRole("link", { name: "Quiet Issuer" })).toBeNull();
    expect(row.getByText("Quiet Issuer")).toBeVisible();
    expect(row.getByText("No report yet")).toBeVisible();
  });

  it("H1: View in Coverage carries the bare issuer key", async () => {
    serve(two());
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Alpha/ }));
    expect(row.getByRole("link", { name: "View in Coverage" })).toHaveAttribute(
      "href",
      "/coverage?issuer=alpha",
    );
  });

  it("M1: numeric figure cells omit per-cell trace controls in the Library table", async () => {
    serve(two());
    window.history.replaceState(null, "", "/?pathway=Lite+credit+assessment");
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Alpha/ }));
    expect(row.getByText("3.00x")).toBeVisible();
    expect(row.queryByRole("button", { name: "Show sources for Net lev, Alpha" })).toBeNull();
    expect(document.querySelector('[data-full-row="group"]')?.closest("tr")).toHaveClass(
      "bg-surface-subtle",
    );
  });

  it("M2: Secured lev renders its figure without a per-cell source note icon", async () => {
    const body = two();
    (body.workspace.runs.a1 as Record<string, unknown>).securedLeverage = {
      key: "secured_leverage",
      period: "FY24",
      unit: "x",
      value: "1.5",
    };
    serve(body);
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Alpha/ }));
    expect(row.getByText("1.50x")).toBeVisible();
    expect(row.queryByRole("button", { name: "Show sources for Secured lev, Alpha" })).toBeNull();
  });

  it("M3: search matches the drawn run's as-of date, ISO and long, and any run's ticker", async () => {
    serve(two());
    render(<ReportLibrary />);
    const search = await screen.findByRole("searchbox", { name: "Search the library" });
    const names = () => screen.queryAllByRole("rowheader").map((cell) => cell.textContent);
    fireEvent.change(search, { target: { value: "2025-06-30" } });
    expect(names().filter((text) => /Alpha|Beta/.test(text))).toHaveLength(2);
    fireEvent.change(search, { target: { value: "30 June 2025" } });
    expect(names().filter((text) => /Alpha|Beta/.test(text))).toHaveLength(2);
    fireEvent.change(search, { target: { value: "ALPL" } });
    expect(names().filter((text) => /Alpha/.test(text))).toHaveLength(1);
    expect(names().filter((text) => /Beta/.test(text))).toHaveLength(0);
  });

  it("M4: a pathway filter draws each issuer's newest run of that pathway and drops issuers with none", async () => {
    window.history.replaceState(null, "", "/?pathway=Lite+credit+assessment");
    serve(two());
    render(<ReportLibrary />);
    const alpha = within(await screen.findByRole("row", { name: /Alpha/ }));
    expect(alpha.getByText(/Lite credit assessment/)).toBeVisible();
    expect(alpha.getByRole("link", { name: /^Open Alpha/ })).toHaveAttribute(
      "href",
      "/report/alpha-lite",
    );
    expect(screen.queryByRole("rowheader", { name: /Beta/ })).toBeNull();
    // The options come from every run, so the other pathway is still offered.
    fireEvent.click(screen.getByRole("button", { name: /Pathway/ }));
    expect(await screen.findByRole("option", { name: "Full credit assessment" })).toBeVisible();
  });

  it("M5/N4: no upcoming event reads None stated; an unknown one is a dash with a note", async () => {
    serve(two());
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Alpha/ }));
    // No calendar payload in this reply: unknown.
    expect(row.queryByText("None stated")).toBeNull();
    fireEvent.click(row.getByRole("button", { name: /Alpha next event/ }));
    expect(screen.getByText("Next event not known")).toBeVisible();
  });

  it("N5: search matches the catalogue issuer id", async () => {
    const body = two();
    (body.catalogue.real[2] as Record<string, unknown>).issuer = "ZQX-ID";
    serve(body);
    render(<ReportLibrary />);
    fireEvent.change(await screen.findByRole("searchbox", { name: "Search the library" }), {
      target: { value: "zqx-id" },
    });
    expect(screen.getByRole("rowheader", { name: /Beta/ })).toBeVisible();
    expect(screen.queryByRole("rowheader", { name: /Alpha/ })).toBeNull();
  });

  it("N3: a note's words are announced: focus moves into the dialog and back on Escape", async () => {
    serve(two());
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Alpha/ }));
    const button = row.getByRole("button", { name: /Alpha next event/ });
    // A real press: the table takes the pointer-down as its focused row before the button is focused.
    fireEvent.pointerDown(button, { pointerType: "mouse", button: 0, isPrimary: true });
    fireEvent.mouseDown(button, { button: 0 });
    act(() => {
      button.focus();
    });
    fireEvent.click(button);
    expect(screen.getByRole("dialog", { name: /Alpha next event/ })).toHaveFocus();
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    expect(button).toHaveFocus();
  });

  it("L4: the expand control is a 32 px target", async () => {
    serve(two());
    render(<ReportLibrary />);
    expect(await screen.findByRole("button", { name: "Show runs of Alpha" })).toHaveClass("size-8");
  });

  it("L5: a gap note says it is expanded, closes on Escape and on a press outside", async () => {
    const body = two();
    (body.workspace.runs.a1 as Record<string, unknown>).securedLeverage = {
      key: "secured_leverage",
      period: "FY24",
      unit: "x",
      gap: "Not supplied",
    };
    serve(body);
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Alpha/ }));
    const button = row.getByRole("button", { name: "Alpha Secured lev: gap" });
    expect(button).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Not supplied")).toBeVisible();
    fireEvent.keyDown(button, { key: "Escape" });
    expect(screen.queryByText("Not supplied")).toBeNull();
    fireEvent.click(button);
    fireEvent.pointerDown(document.body);
    expect(screen.queryByText("Not supplied")).toBeNull();
  });

  it("L6: Open names the run it opens when that is not the drawn one", () => {
    const run = (id: string, title: string, date: string) => ({
      id,
      name: "Alpha",
      issuer: "ALPHA",
      title,
      date,
      sector: "",
      period: "FY24",
      metrics: {},
    });
    const drawn = run("alpha-lite", "Lite credit assessment", "2025-03-31");
    const opened = run("alpha-full", "Full credit assessment", "2025-06-30");
    const group = {
      newest: drawn,
      linked: opened,
      runsById: new Map([["alpha-full", { folder: "alpha-full", pathway: "credit_snapshot" }]]),
    } as unknown as IssuerGroup;
    expect(openName("Alpha", group)).toBe("Open Alpha, Full credit assessment, 30 June 2025");
    expect(openName("Alpha", { ...group, linked: drawn })).toBe("Open Alpha");
  });

  it("L7: the box refits when a bar above it changes height", async () => {
    let observed: (() => void) | undefined;
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(callback: () => void) {
          observed = callback;
        }
        observe() {}
        disconnect() {}
      },
    );
    serve(two());
    render(<ReportLibrary />);
    const box = await screen.findByRole("region", { name: "Library" });
    const before = box.style.height;
    const top = vi.spyOn(box, "getBoundingClientRect").mockReturnValue({ top: 100 } as DOMRect);
    act(() => {
      observed?.();
    });
    expect(top).toHaveBeenCalled();
    expect(box.style.height).not.toBe(before);
  });
});

describe("Discuss in Signal", () => {
  const acme = () => ({
    catalogue: {
      real: [
        {
          id: "acme-2026",
          name: "Acme Corp",
          issuer: "ACME",
          title: "Full credit assessment",
          date: "2026-03-31",
          sector: "",
          period: "FY25",
          metrics: {},
        },
      ],
    },
    workspace: {
      runs: { a: { folder: "acme-2026", issuerKey: "acme", pathway: "credit_snapshot" } },
    },
  });

  it("is absent from an opened row when Signal is not hosted", async () => {
    serve(acme());
    render(<ReportLibrary />);
    fireEvent.click(await screen.findByRole("button", { name: "Show runs of Acme Corp" }));
    expect(screen.getByRole("link", { name: "Changes" })).toBeVisible();
    expect(screen.queryByRole("link", { name: /^Discuss in Signal/ })).toBeNull();
  });

  it("links the opened row to Signal for the issuer when Signal is hosted", async () => {
    serve(acme());
    render(
      <CleanShell
        current="library"
        sections={[
          { area: "library", href: "/" },
          { area: "signal", href: "/signal" },
        ]}
      >
        <ReportLibrary />
      </CleanShell>,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Show runs of Acme Corp" }));
    expect(screen.getByRole("link", { name: "Discuss in Signal for Acme Corp" })).toHaveAttribute(
      "href",
      "/signal?issuer=Acme%20Corp",
    );
  });
});

describe("Run label", () => {
  const base = () => ({
    catalogue: {
      real: [
        {
          id: "acme-2026",
          name: "Acme Corp",
          issuer: "ACME",
          title: "Full credit assessment",
          date: "2026-03-31",
          sector: "",
          period: "",
          metrics: {},
        },
      ],
    },
    workspace: {
      runs: { a: { folder: "acme-2026", issuerKey: "id:acme", pathway: "credit_snapshot" } },
    },
  });

  it("drops the empty period from an opened run's label", async () => {
    serve(base());
    render(<ReportLibrary />);
    fireEvent.click(await screen.findByRole("button", { name: "Show runs of Acme Corp" }));
    expect(screen.getByText("Full credit assessment \u00b7 31 March 2026")).toBeVisible();
  });

  it("links Coverage with the last run record's issuer key", async () => {
    const reply = base();
    (reply.workspace as { runs: Record<string, unknown> }).runs = {
      a: { folder: "acme-2026", issuerKey: "id:other", pathway: "credit_snapshot" },
      b: { folder: "acme-2026", issuerKey: "id:acme", pathway: "credit_snapshot" },
    };
    serve(reply);
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Acme/ }));
    expect(row.getByRole("link", { name: "View in Coverage" })).toHaveAttribute(
      "href",
      "/coverage?issuer=id%3Aacme",
    );
  });

  it("links Coverage with a single record's issuer key", async () => {
    serve(base());
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Acme/ }));
    expect(row.getByRole("link", { name: "View in Coverage" })).toHaveAttribute(
      "href",
      "/coverage?issuer=id%3Aacme",
    );
  });
});

describe("Next event qualifiers and source", () => {
  const WITHIN = "Timing falls within the recorded period; the exact date is unresolved.";
  const UNPLACED =
    "Some dated rows in this report could not be placed on the Calendar, so an earlier date may exist.";
  const SHA = "d".repeat(64);
  const eventRow = (date: string, kind: string, name: string) => [
    date,
    kind,
    "2026-01-01",
    name,
    "Scheduled — Contract",
    "Not a file",
    "Refinancing",
  ];
  const withEvents = (rows: string[][]) => ({
    catalogue: {
      real: [
        {
          id: "acme-2026",
          name: "Acme Corp",
          issuer: "ACME",
          title: "Full credit assessment",
          date: "2026-03-31",
          sector: "",
          period: "FY25",
          metrics: {},
        },
      ],
    },
    workspace: {
      runs: {
        a: {
          folder: "acme-2026",
          issuerKey: "acme",
          pathway: "credit_snapshot",
          calendar: {
            folder: "acme-2026",
            asOf: "2026-03-31",
            pathway: "credit_snapshot",
            modules: {
              "CP-2D": { outputs: ["acme-2026/liquidity"], default: "acme-2026/liquidity" },
            },
            outputs: {
              "acme-2026/liquidity": {
                id: "acme-2026/liquidity",
                module: "CP-2D",
                sha256: SHA,
                state: { established: true },
                events: [{ table: 20, lane: "Dated events", gap: null }],
              },
            },
            handoffs: {
              [SHA]: [
                {
                  heading: "Events: Dated events",
                  level: 3,
                  line: 19,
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
          },
        },
      },
    },
  });
  const quarter = () => withEvents([eventRow("2026-Q1", "quarter", "Quarter-end test")]);
  const unplaced = () =>
    withEvents([
      eventRow("2029-06-30", "day", "Notes due"),
      eventRow("mid-2027", "mid", "Refinancing window"),
    ]);
  const plain = () => withEvents([eventRow("2026-09-15", "day", "Notes call date")]);

  const press = (button: HTMLElement) => {
    fireEvent.pointerDown(button, { pointerType: "mouse", button: 0, isPrimary: true });
    fireEvent.mouseDown(button, { button: 0 });
    act(() => {
      button.focus();
    });
    fireEvent.click(button);
  };

  it("the cell exposes the recorded-period sentence in full through a Date qualified control", async () => {
    serve(quarter());
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Acme Corp/ }));
    expect(row.getByText("Quarter-end test")).toBeVisible();
    press(row.getByRole("button", { name: "Date qualified, Acme Corp" }));
    const note = screen.getByRole("dialog", { name: "Date qualified, Acme Corp" });
    expect(within(note).getByText(WITHIN)).toBeVisible();
    expect(within(note).queryByText(UNPLACED)).toBeNull();
  });

  it("the cell exposes the unplaced sentence in full", async () => {
    serve(unplaced());
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Acme Corp/ }));
    press(row.getByRole("button", { name: "Date qualified, Acme Corp" }));
    const note = screen.getByRole("dialog", { name: "Date qualified, Acme Corp" });
    expect(within(note).getByText(UNPLACED)).toBeVisible();
    expect(within(note).queryByText(WITHIN)).toBeNull();
  });

  it("an unflagged next event has no qualifier control and an opened row no qualifier lines", async () => {
    serve(plain());
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Acme Corp/ }));
    expect(row.queryByRole("button", { name: "Date qualified, Acme Corp" })).toBeNull();
    fireEvent.click(row.getByRole("button", { name: "Show runs of Acme Corp" }));
    expect(screen.queryByText(WITHIN)).toBeNull();
    expect(screen.queryByText(UNPLACED)).toBeNull();
    expect(screen.queryByRole("link", { name: "Open its Calendar" })).toBeNull();
  });

  it("the opened row draws the qualifier in full, near-black, with the Calendar link for the unplaced one", async () => {
    serve(unplaced());
    render(<ReportLibrary />);
    fireEvent.click(await screen.findByRole("button", { name: "Show runs of Acme Corp" }));
    expect(screen.getByText(UNPLACED)).toHaveClass("text-text-small-strong");
    expect(screen.getByText(UNPLACED).closest("[data-qualifier]")).not.toBeNull();
    expect(screen.getByRole("link", { name: "Open its Calendar" })).toHaveAttribute(
      "href",
      "/report/acme-2026#calendar",
    );
    expect(screen.queryByText(WITHIN)).toBeNull();
  });

  it("the opened row draws the recorded-period sentence without a Calendar link", async () => {
    serve(quarter());
    render(<ReportLibrary />);
    fireEvent.click(await screen.findByRole("button", { name: "Show runs of Acme Corp" }));
    expect(screen.getByText(WITHIN)).toHaveClass("text-text-small-strong");
    expect(screen.getByText(WITHIN).closest("[data-qualifier]")).not.toBeNull();
    expect(screen.queryByRole("link", { name: "Open its Calendar" })).toBeNull();
  });

  it("a next event with an evidence address has a source control that asks for the run's report", async () => {
    const library = plain();
    const cal = library.workspace.runs.a.calendar;
    // The report snapshot the drawer reads: the same run, its module output and the event table.
    const snapshot = {
      catalogue: library.catalogue,
      workspace: {
        runs: {
          a: {
            folder: "acme-2026",
            issuer: "Acme Corp",
            issuerKey: "acme",
            title: "Full credit assessment",
            period: "FY25",
            asOf: "2026-03-31",
            pathway: "credit_snapshot",
            modules: cal.modules,
          },
        },
        outputs: Object.fromEntries(
          Object.entries(cal.outputs).map(([id, output]) => [
            id,
            { ...output, run: "a", label: "Liquidity", href: "" },
          ]),
        ),
        handoffs: cal.handoffs,
        models: [],
      },
      chips: {},
    };
    const fetch = vi.fn((url: string) =>
      Promise.resolve(Response.json(url === "/connected/library" ? library : snapshot)),
    );
    vi.stubGlobal("fetch", fetch);
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Acme Corp/ }));
    press(row.getByRole("button", { name: "Show source for the next event, Acme Corp" }));
    await vi.waitFor(() => {
      expect(fetch).toHaveBeenCalledWith("/connected/snapshot?run=acme-2026", expect.anything());
    });
    const drawer = await screen.findByRole("dialog", { name: /Sources for/ });
    expect(drawer).toHaveTextContent("Notes call date");
  });

  it("a row with no next event has no source control", async () => {
    serve(reply(1));
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Issuer 001/ }));
    expect(row.queryByRole("button", { name: /Show source for the next event/ })).toBeNull();
  });

  it("L1: each expanded runs row is spaced by its own measured height", async () => {
    const body = reply(30) as unknown as {
      workspace: { runs: Record<string, Record<string, unknown>> };
    };
    const calendar = (folder: string) => ({
      ...(quarter().workspace.runs.a.calendar as object),
      folder,
    });
    for (const n of ["001", "002"])
      (body.workspace.runs[`i${n}`] as Record<string, unknown>).calendar = calendar(`run-${n}`);
    // Mock the layout: the two runs rows measure 200 and 100 px (the first has a wrapped qualifier).
    const measured: Record<string, number> = { "runs:issuer:i001": 200, "runs:issuer:i002": 100 };
    // eslint-disable-next-line @typescript-eslint/unbound-method -- called with its receiver below
    const real = HTMLElement.prototype.getBoundingClientRect;
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
      this: HTMLElement,
    ) {
      const id = this.querySelector("[data-row-id]")?.getAttribute("data-row-id");
      const height = id === undefined || id === null ? undefined : measured[id];
      return height === undefined ? real.call(this) : ({ height, width: 100 } as DOMRect);
    });
    serve(body);
    render(<ReportLibrary />);
    fireEvent.click(await screen.findByRole("button", { name: "Show runs of Issuer 001" }));
    fireEvent.click(await screen.findByRole("button", { name: "Show runs of Issuer 002" }));
    const box = await screen.findByRole("region", { name: "Library" });
    act(() => {
      scrollTop = 900;
      box.dispatchEvent(new Event("scroll"));
    });
    const first = Number(
      /Issuer (\d+)/.exec(screen.getAllByRole("rowheader")[0]?.textContent ?? "")?.[1],
    );
    expect(first).toBeGreaterThan(2);
    const spacer = box.querySelector<HTMLElement>(':scope > div > [aria-hidden="true"]');
    // group header (40) + issuer rows above the window (36 each) + the two measured runs rows.
    expect(spacer?.style.height).toBe(`${String(40 + (first - 1) * 36 + 300)}px`);
  });
});
