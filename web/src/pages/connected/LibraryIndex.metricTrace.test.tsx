import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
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

function serve(snapshot: Snapshot, runExtra: object = {}) {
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
      : Promise.reject(new Error(`Unexpected request ${url}`)),
  );
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

it("keeps the preview reason visible and offers no Start run on a read-only preview", async () => {
  const snapshot = fixture();
  snapshot.preview = { reason: "Retained test record." };
  vi.stubGlobal("fetch", () => Promise.resolve(Response.json(snapshot)));
  render(<ReportLibrary readOnly />);
  fireEvent.click(await screen.findByRole("button", { name: "Status & schedule" }));
  const row = within(screen.getByRole("row", { name: /Acme/ }));
  expect(row.getByText("Test preview")).toBeVisible();
  expect(screen.queryByRole("link", { name: /^Start (?:a )?run$/ })).toBeNull();
  expect(screen.getByText("Retained test record.")).toBeVisible();
});

it("DG2-F1: Library numeric cells omit traces", async () => {
  const fetch = serve(fixture(), {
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
  fireEvent.click(screen.getByRole("button", { name: "Show runs of Acme" }));
  expect(screen.getByText("2.25x")).toBeVisible();
  expect(screen.getByText("1.75x")).toBeVisible();
  expect(screen.queryByRole("button", { name: /Show sources for/ })).toBeNull();
  // The analyst-inputs capability (`/connected/context`) is read once at most: the iq api module
  // caches it for the whole file, so it is 0 when an earlier test here already read it.
  const urls = fetch.mock.calls.map(([url]) => url);
  expect(urls.filter((url) => url === "/connected/context").length).toBeLessThanOrEqual(1);
  expect(urls.filter((url) => url !== "/connected/context")).toEqual(["/connected/library"]);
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
