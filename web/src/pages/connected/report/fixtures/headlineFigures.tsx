// The Northbridge run both the headline-figure and gauge-gap tests read: one CP-1 output, the
// handoff charts the gauges draw from, and the helper that opens the reader on a snapshot.
import { render } from "@testing-library/react";
import { vi } from "vitest";
import { ConnectedApp } from "../../ConnectedApp";
import type { Snapshot } from "../../publishedReport";

const SHA = "e".repeat(64);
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

export const chart = (
  title: string,
  line: number,
  headers: string[],
  rows: [number, ...string[]][],
) => ({
  heading: `Chart data: ${title}`,
  level: 3,
  line,
  blocks: [
    {
      type: "table",
      line: line + 2,
      headers: ["Period", ...headers, "Reporting unit", "Basis and limitation"],
      rows: rows.map(([at, ...cells]) => ({ line: at, cells })),
    },
  ],
});

/** The leverage, interest cover and liquidity charts over two periods (the latest second). */
export function gaugeCharts(periods: [string, string], cash: string) {
  return [
    chart(
      "leverage",
      20,
      ["Total debt / EBITDA", "Net debt / EBITDA"],
      [
        [24, periods[0], "3.75", "3.00", "x", "Synthetic."],
        [25, periods[1], "2.80", "2.25", "x", "Synthetic."],
      ],
    ),
    chart(
      "interest cover",
      30,
      ["EBITDA / cash interest"],
      [
        [34, periods[0], "3.20", "x", "Synthetic."],
        [35, periods[1], "4.00", "x", "Synthetic."],
      ],
    ),
    chart(
      "liquidity",
      40,
      ["Cash"],
      [
        [44, periods[0], "300", "US$m", "Synthetic."],
        [45, periods[1], cash, "US$m", "Synthetic."],
      ],
    ),
  ];
}

/** A snapshot of the Northbridge run whose CP-1 handoff is the given blocks. */
export function northbridge(real: unknown[], handoff: unknown[]) {
  const id = "northbridge-2026/outputs/CP-1.md";
  return {
    catalogue: { real },
    workspace: {
      runs: {
        north: {
          folder: "northbridge-2026",
          issuer: "Northbridge",
          issuerKey: "northbridge-2026",
          title: "Full credit assessment",
          period: "FY2024",
          asOf: "2025-03-31",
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
          sha256: SHA,
          state: { established: true, declared: null },
        },
      },
      handoffs: { [SHA]: handoff },
      models: [],
    },
    chips: {},
  } as unknown as Snapshot;
}

/** Serves the snapshot as the published report and renders the reader at the hash. */
export function openSnapshot(data: Snapshot, hash: string) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json(data))),
  );
  window.history.replaceState(null, "", `/report/northbridge-2026#${hash}`);
  render(<ConnectedApp path="/report/northbridge-2026" mode="synthetic" />);
}
