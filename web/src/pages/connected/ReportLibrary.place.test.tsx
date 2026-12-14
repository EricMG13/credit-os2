import {
  act,
  cleanup,
  configure,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { Profiler } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Shell } from "../../shell/Shell";
import { ConnectedApp } from "./ConnectedApp";
import type { Snapshot } from "./publishedReport";
import { ReportReader } from "./ReportLibrary";
import type * as Identity from "./report/IdentityBand";
import { reportIdentity } from "./report/IdentityBand";
import type * as ReportView from "./reportView";
import { buildReportView } from "./reportView";

// Both are counted, unchanged: the view built from a report, and a part drawn on every tab.
vi.mock("./reportView", async (original) => {
  const real = await original<typeof ReportView>();
  return { ...real, buildReportView: vi.fn(real.buildReportView) };
});
vi.mock("./report/IdentityBand", async (original) => {
  const real = await original<typeof Identity>();
  return { ...real, reportIdentity: vi.fn(real.reportIdentity) };
});

// The first render of the whole reader can pass the 1 s default on a busy machine.
configure({ asyncUtilTimeout: 5000 });
// Shorter than the test's own limit, so a missing effect fails on its assertion.
const SETTLE = { timeout: 2000 };

const EVIDENCE = {
  sources: [],
  unused: [],
  unrecorded: [],
  noSourcesModules: [],
  handoffs: [],
  zip: null,
  downloads: [],
  record: { hashes: [], instructions: [], calls: [], cap: null },
};

function snapshot(extra: readonly object[] = []): Snapshot {
  const id = "northbridge-2026/outputs/CP-1.md";
  const text = (line: number) => ({
    type: "text",
    line,
    end: line,
    text: `Sentence ${String(line)}.`,
  });
  return {
    catalogue: {
      real: [
        {
          id: "northbridge-2026",
          name: "Northbridge",
          issuer: "Northbridge",
          title: "Full credit assessment",
          date: "2026-10-31",
          sector: "Industrials",
          period: "FY2026",
          metrics: {},
        },
      ],
    },
    workspace: {
      runs: {
        north: {
          folder: "northbridge-2026",
          issuer: "Northbridge",
          issuerKey: "northbridge-2026",
          title: "Full credit assessment",
          period: "FY2026",
          asOf: "2026-10-31",
          pathway: "credit_snapshot",
          modules: { "CP-1": { outputs: [id], default: id } },
          changes: { first_run: true },
          evidence: EVIDENCE,
        },
      },
      outputs: {
        [id]: {
          id,
          run: "north",
          module: "CP-1",
          label: "Financial foundation",
          href: id,
          sha256: "digest",
          state: { established: true, declared: null },
        },
      },
      handoffs: {
        digest: [
          { heading: "Findings", level: 2, line: 5, blocks: [] },
          { heading: "Bottom line", level: 3, line: 10, blocks: [text(11)] },
          { heading: "Key findings", level: 3, line: 20, blocks: [text(21)] },
          { heading: "Limitations", level: 3, line: 30, blocks: [text(31)] },
          ...extra,
        ],
      },
      models: [],
    },
    chips: {},
  } as unknown as Snapshot;
}

function open(hash: string, extra: readonly object[] = []) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json(snapshot(extra)))),
  );
  window.history.replaceState(null, "", `/report/northbridge-2026${hash}`);
  render(<ConnectedApp path="/report/northbridge-2026" mode="synthetic" />);
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

describe("report redrawing", () => {
  it("does not redraw the underlying report view when the run switcher is opened", async () => {
    open("#modules/CP-1");
    await screen.findByRole("heading", { level: 2, name: "Financial foundation" });
    const built = vi.mocked(buildReportView).mock.calls.length;
    const drawn = vi.mocked(reportIdentity).mock.calls.length;
    fireEvent.keyDown(screen.getByRole("button", { name: /Switch run:/ }), { key: "ArrowDown" });
    expect(await screen.findByRole("menu", { name: /Switch run/ })).toBeVisible();
    expect(vi.mocked(reportIdentity).mock.calls).toHaveLength(drawn);
    expect(vi.mocked(buildReportView).mock.calls).toHaveLength(built);
  });

  it("draws a newly opened tab from the view already built for the report", async () => {
    open("#modules/CP-1");
    await screen.findByRole("heading", { level: 2, name: "Financial foundation" });
    const built = vi.mocked(buildReportView).mock.calls.length;
    const drawn = vi.mocked(reportIdentity).mock.calls.length;
    act(() => {
      window.location.hash = "#changes";
    });
    await waitFor(() => {
      expect(vi.mocked(reportIdentity).mock.calls.length).toBeGreaterThan(drawn);
    }, SETTLE);
    expect(vi.mocked(buildReportView).mock.calls).toHaveLength(built);
  });
});

// C-S2-21: the run charts moved to Evidence > Audit (#evidence/audit), so the old Forecast hash
// no longer names a section to focus.
describe("retired forecast hash", () => {
  it("does not focus a forecast run-charts section", async () => {
    const stale = document.createElement("div");
    stale.id = "forecast-run-charts";
    stale.tabIndex = -1;
    document.body.append(stale);
    try {
      open("#forecast/run-charts");
      await screen.findByRole("heading", { level: 2, name: "Forecast" });
      await new Promise((done) => setTimeout(done, 50));
      expect(document.activeElement).not.toBe(stale);
    } finally {
      stale.remove();
    }
  });
});

function stubWindowScroll() {
  let y = 0;
  const originalY = Object.getOwnPropertyDescriptor(window, "scrollY");
  Object.defineProperty(window, "scrollY", {
    configurable: true,
    get: () => y,
    set: (next: number) => {
      y = next;
    },
  });
  const scrollTo = vi.fn((xOrOptions?: number | ScrollToOptions, nextY?: number) => {
    if (typeof nextY === "number") y = nextY;
    else if (typeof xOrOptions === "object" && typeof xOrOptions.top === "number") {
      y = xOrOptions.top;
    }
  });
  vi.stubGlobal("scrollTo", scrollTo);
  return {
    scrollTo,
    setScrollY: (next: number) => {
      y = next;
      fireEvent.scroll(window);
    },
    restore: () => {
      if (originalY) Object.defineProperty(window, "scrollY", originalY);
      else Reflect.deleteProperty(window, "scrollY");
    },
  };
}

// `CleanShell` scrolls `window` while legacy `Shell` scrolls `main`, so each page of the report
// starts at its top and Back returns to the place the reader left.
describe("report page changes", () => {
  it("opens the page for a new address at its top", async () => {
    const win = stubWindowScroll();
    try {
      open("#modules/CP-1");
      await screen.findByRole("heading", { level: 2, name: "Financial foundation" });
      win.setScrollY(1500);
      act(() => {
        window.location.hash = "#changes";
      });
      await waitFor(() => {
        expect(win.scrollTo).toHaveBeenCalledWith(0, 0);
      }, SETTLE);
      expect(window.scrollY).toBe(0);
      expect(window.location.hash).toBe("#changes");
    } finally {
      win.restore();
    }
  });

  it("returns to the place the reader left when they go Back", async () => {
    const win = stubWindowScroll();
    try {
      open("#modules/CP-1");
      await screen.findByRole("heading", { level: 2, name: "Financial foundation" });
      win.setScrollY(1500);
      act(() => {
        window.location.hash = "#changes";
      });
      await waitFor(() => {
        expect(win.scrollTo).toHaveBeenCalledWith(0, 0);
      }, SETTLE);
      act(() => {
        window.history.back();
      });
      await waitFor(() => {
        expect(window.location.hash).toBe("#modules/CP-1");
      }, SETTLE);
      await waitFor(() => {
        expect(win.scrollTo).toHaveBeenCalledWith(0, 1500);
      }, SETTLE);
      expect(window.scrollY).toBe(1500);
    } finally {
      win.restore();
    }
  });

  it("scrolls main instead of window inside a legacy overflow-y-auto Shell", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json(snapshot()))),
    );
    window.history.replaceState(null, "", "/report/northbridge-2026#modules/CP-1");
    render(
      <Shell current="library">
        <ReportReader id="northbridge-2026" mode="synthetic" />
      </Shell>,
    );
    await screen.findByRole("heading", { level: 2, name: "Financial foundation" });
    const main = screen.getByRole("main");
    main.scrollTop = 1500;
    fireEvent.scroll(main);
    act(() => {
      window.location.hash = "#changes";
    });
    await waitFor(() => {
      expect(main.scrollTop).toBe(0);
    }, SETTLE);
    act(() => {
      window.history.back();
    });
    await waitFor(() => {
      expect(window.location.hash).toBe("#modules/CP-1");
    }, SETTLE);
    await waitFor(() => {
      expect(main.scrollTop).toBe(1500);
    }, SETTLE);
  });

  it("opens a new address at the top when it changes as the report first appears", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json(snapshot()))),
    );
    window.history.replaceState(null, "", "/report/northbridge-2026#modules/CP-1");
    const leaveFirstPage = () => {
      if (window.location.hash !== "#modules/CP-1") return;
      const main = screen.getByRole("main");
      if (!main.querySelector('[data-report-tab="modules"]')) return;
      main.scrollTop = 1500;
      main.dispatchEvent(new Event("scroll"));
      window.location.hash = "#changes";
    };
    render(
      <Shell current="library">
        {/* onRender runs after the reader's layout effects, before its passive effects. */}
        <Profiler id="report" onRender={leaveFirstPage}>
          <ReportReader id="northbridge-2026" mode="synthetic" />
        </Profiler>
      </Shell>,
    );
    await screen.findByRole("link", { name: "Changes", current: "page" });
    expect(screen.getByRole("main").scrollTop).toBe(0);
  });
});

// D216: the module page draws a name without its closing Bloomberg code; Evidence keeps it.
describe("a closing market identifier", () => {
  const peers = {
    heading: "Peers",
    level: 3,
    line: 40,
    blocks: [
      {
        type: "table",
        line: 41,
        headers: ["Comparator", "Size"],
        rows: [{ line: 43, cells: ["Synthetic peer / BL1111111", "1871"] }],
      },
    ],
  };

  it("leaves the module page and stays on Evidence", async () => {
    // An Evidence address needs a real-shaped hash.
    const sha = "a".repeat(64);
    const body = JSON.stringify(snapshot([peers])).replaceAll('"digest"', `"${sha}"`);
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json(JSON.parse(body)))),
    );
    window.history.replaceState(null, "", "/report/northbridge-2026#modules/CP-1/records");
    render(<ConnectedApp path="/report/northbridge-2026" mode="synthetic" />);
    expect(await screen.findAllByText("Synthetic peer", { exact: true })).not.toHaveLength(0);
    expect(document.body.innerHTML).not.toContain("BL1111111");
    act(() => {
      const id = encodeURIComponent("northbridge-2026/outputs/CP-1.md");
      window.location.hash = `#evidence/${id}~${sha}-43`;
    });
    expect(await screen.findAllByText(/Synthetic peer \/ BL1111111/)).not.toHaveLength(0);
  }, 30_000);
});

const STATEMENT = {
  heading: "Financials and credit metrics",
  level: 3,
  line: 40,
  blocks: [
    {
      type: "table",
      headers: ["Metric", "FY2026"],
      line: 41,
      rows: [{ line: 42, cells: ["Net debt", "1400"] }],
    },
  ],
};

describe("module records address", () => {
  it("opens the records at their title when the address names them", async () => {
    open("#modules/CP-1/records", [STATEMENT]);
    await screen.findByRole("button", { name: "Hide records" });
    await waitFor(() => {
      expect(document.activeElement?.id).toBe("module-records");
    }, SETTLE);
  });

  it("opens the records when the address moves to them within the module", async () => {
    open("#modules/CP-1", [STATEMENT]);
    await screen.findByRole("button", { name: "Show records" });
    act(() => {
      window.location.hash = "#modules/CP-1/records";
    });
    await screen.findByRole("button", { name: "Hide records" }, SETTLE);
  });

  it("draws the module when the address names a table with an escape that is not UTF-8", async () => {
    open("#modules/CP-1/records/%E0");
    expect(
      await screen.findByRole("heading", { level: 2, name: "Financial foundation" }),
    ).toBeInTheDocument();
  });
});
