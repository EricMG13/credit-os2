import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReportLibrary } from "./LibraryIndex";
import { HeadlineFigures } from "./HeadlineFigures";
import type { Trace } from "@/pages/library/slice";
import type { Snapshot } from "./publishedReport";

const SHA = "e".repeat(64);
function fixture(): Snapshot {
  return {
    catalogue: {
      real: [
        {
          id: "current",
          issuer: "Acme",
          name: "Acme",
          title: "Full credit assessment",
          date: "2026-03-31",
          period: "FY2025",
          sector: "Industrial",
          metrics: { net_leverage: { value: "2.25", unit: "x", period: "FY2025" } },
        },
      ],
    },
    workspace: {
      runs: {
        current: {
          folder: "current",
          issuer: "Acme",
          issuerKey: "acme",
          title: "Full credit assessment",
          period: "FY2025",
          asOf: "2026-03-31",
          pathway: "credit_snapshot",
          modules: { "CP-1": { outputs: ["current/foundation"], default: "current/foundation" } },
          evidence: {
            sources: [],
            unused: [],
            unrecorded: [],
            noSourcesModules: [],
            handoffs: [],
            downloads: [],
            zip: null,
            record: { hashes: [], instructions: [], calls: [], cap: null },
          },
        },
      },
      outputs: {
        "current/foundation": {
          id: "current/foundation",
          run: "current",
          module: "CP-1",
          label: "Financial foundation",
          href: "",
          sha256: SHA,
        },
      },
      handoffs: {
        [SHA]: [
          {
            heading: "Chart data: leverage",
            level: 3,
            line: 19,
            blocks: [
              {
                type: "table",
                line: 20,
                headers: [
                  "Period",
                  "Total debt / Adjusted EBITDA",
                  "Net debt / Adjusted EBITDA",
                  "Reporting unit",
                  "Basis and limitation",
                ],
                rows: [
                  {
                    line: 22,
                    cells: ["FY2025", "3.00", "2.25", "x", "Original filing page 2"],
                  },
                ],
              },
            ],
          },
        ],
      },
      models: [],
    },
    chips: {},
  };
}

afterEach(() => {
  cleanup();
  window.history.replaceState(null, "", "/");
  vi.unstubAllGlobals();
});

function serve(
  snapshot: Snapshot,
  source: () => Response | Promise<Response>,
  runExtra: object = {},
) {
  const index = {
    catalogue: structuredClone(snapshot.catalogue),
    workspace: {
      runs: {
        current: { folder: "current", issuerKey: "acme", pathway: "credit_snapshot", ...runExtra },
      },
    },
  };
  const fetch = vi.fn((url: string) =>
    url === "/connected/library"
      ? Promise.resolve(Response.json(index))
      : Promise.resolve().then(source),
  );
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

async function openRevenueTrace(snapshot: Snapshot, source: () => Response | Promise<Response>) {
  serve(snapshot, source);
  render(<ReportLibrary />);
  await screen.findByRole("rowheader", { name: /Acme/ }); // G-19: a table row
  fireEvent.click(screen.getByRole("button", { name: "Show sources for Net lev, Acme" }));
}

it("keeps the preview reason visible and offers no Start run on a read-only preview", async () => {
  const snapshot = fixture();
  snapshot.preview = { reason: "Retained test record." };
  vi.stubGlobal("fetch", () => Promise.resolve(Response.json(snapshot)));
  render(<ReportLibrary readOnly />);
  // G-19: the state is a chip in the Report cell; the figure labels and Liquidity left with the shelf.
  const row = within(await screen.findByRole("row", { name: /Acme/ }));
  expect(row.getByText("Test preview")).toBeVisible();
  expect(screen.queryByRole("link", { name: /^Start (?:a )?run$/ })).toBeNull();
  expect(screen.getByText("Retained test record.")).toBeVisible();
});

it("J4-001 loads a scoped snapshot only when a figure is traced, reads it once, and opens its exact row", async () => {
  const snapshot = fixture();
  const fetch = serve(snapshot, () => Response.json(snapshot));
  render(<ReportLibrary />);
  await screen.findByRole("rowheader", { name: /Acme/ });
  // G-19: opening a row reads no report; only a trace asks for one.
  fireEvent.click(screen.getByRole("button", { name: "Show runs of Acme" }));
  expect(fetch.mock.calls.map(([url]) => url)).toEqual(["/connected/library"]);
  const trace = screen.getByRole("button", { name: "Show sources for Net lev, Acme" });
  // A real press: the table takes the pointer-down as its focused row before the button is focused.
  fireEvent.pointerDown(trace, { pointerType: "mouse", button: 0, isPrimary: true });
  fireEvent.mouseDown(trace, { button: 0 });
  trace.focus();
  fireEvent.pointerUp(trace, { pointerType: "mouse", button: 0, isPrimary: true });
  fireEvent.mouseUp(trace, { button: 0 });
  fireEvent.click(trace);
  const drawer = await screen.findByRole("dialog", { name: "Sources for Chart data: leverage" });
  expect(within(drawer).getByRole("heading", { level: 2, name: "Net lev" })).toBeVisible();
  expect(fetch.mock.calls.map(([url]) => url)).toEqual([
    "/connected/library",
    "/connected/snapshot?run=current",
  ]);
  expect(drawer).toHaveTextContent("Original filing page 2");
  expect(drawer).toHaveTextContent("Source table row 22");
  expect(drawer).not.toHaveTextContent(/Handoff line/i);
  expect(within(drawer).getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    `/report/current#evidence/current%2Ffoundation~${SHA}-22`,
  );
  fireEvent.keyDown(drawer, { key: "Escape" });
  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "Show sources for Net lev, Acme" })).toHaveFocus();
  });
});

it("J4-001 states a missing source instead of linking a same-valued figure in another currency", async () => {
  const snapshot = fixture();
  await openRevenueTrace(snapshot, () => {
    const metric = snapshot.catalogue.real[0]?.metrics.net_leverage;
    if (!metric) throw new Error("Missing exact net leverage fixture");
    metric.unit = "%";
    return Response.json(snapshot);
  });
  expect(
    await screen.findByText(
      "The original source row for this figure is not available in this run’s published record.",
    ),
  ).toBeVisible();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByText("2.25x")).toBeVisible(); // the drawn figure is the library's; the lookup stays exact.
});

it("J4-001 offers an honest source-load failure without drawing a trace", async () => {
  await openRevenueTrace(fixture(), () => Promise.reject(new TypeError("Failed to fetch")));
  expect(
    await screen.findByText(
      "Sources for this figure could not be loaded. Try its source control again.",
    ),
  ).toBeVisible();
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("J4-001 ignores a completed source lookup after its displayed figure changes", async () => {
  const catalogue = fixture().catalogue.real[0];
  if (!catalogue) throw new Error("Missing exact catalogue fixture");
  let finish: ((result: { trace: Trace; href: string }) => void) | undefined;
  let signal: AbortSignal | undefined;
  const pending = new Promise<{ trace: Trace; href: string }>((resolve) => {
    finish = resolve;
  });
  const requestSource = (_key: string, token: AbortSignal) => {
    signal = token;
    return pending;
  };
  const shown = render(<HeadlineFigures catalogue={catalogue} requestSource={requestSource} />);
  fireEvent.click(screen.getByRole("button", { name: "Show sources for Revenue" }));
  shown.rerender(
    <HeadlineFigures
      catalogue={{
        ...catalogue,
        metrics: { revenue: { value: "1300.00", period: "FY2025", unit: "US$m" } },
      }}
      requestSource={requestSource}
    />,
  );
  expect(signal?.aborted).toBe(true);
  const trace: Trace = {
    title: "Old figure source",
    heading: "Old figure",
    subtitle: "Original run",
    statement: "Original amount",
    derivation: { label: "Original", value: null, note: null, children: [] },
    excerpt: null,
    qualification: null,
    evidenceItem: "old",
  };
  await act(async () => {
    if (!finish) throw new Error("Missing pending source fixture");
    finish({ trace, href: "/report/current#evidence/old" });
    await pending;
  });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByText("$1,300.00m")).toBeVisible();
});

it("N1: a Secured lev value that carries its line and source opens the drawer at that row", async () => {
  const snapshot = fixture();
  serve(snapshot, () => Response.json(snapshot), {
    securedLeverage: {
      key: "secured_leverage",
      period: "FY2025",
      unit: "x",
      value: "1.75",
      line: 22,
      source: { output: "current/foundation", sha256: SHA },
    },
  });
  render(<ReportLibrary />);
  await screen.findByRole("rowheader", { name: /Acme/ });
  const trace = screen.getByRole("button", { name: "Show sources for Secured lev, Acme" });
  expect(trace).toHaveAttribute("data-trace-state", "source");
  fireEvent.pointerDown(trace, { pointerType: "mouse", button: 0, isPrimary: true });
  fireEvent.mouseDown(trace, { button: 0 });
  trace.focus();
  fireEvent.click(trace);
  const drawer = await screen.findByRole("dialog", { name: "Sources for Chart data: leverage" });
  expect(within(drawer).getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    `/report/current#evidence/current%2Ffoundation~${SHA}-22`,
  );
});
