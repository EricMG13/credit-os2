import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ConnectedRun as Run } from "../api";
import type { PublishedRun } from "../publishedReport";
import { ReportRecord } from "./Record";

const record: Run = {
  id: "case",
  issuer_name: "Issuer",
  as_of: "2026-11-17",
  pathway: "credit_snapshot",
  status: "finished",
  reason: "",
  modules: [],
  observed_at: "2026-11-17T12:00:00Z",
  execution: "live-provider",
  cap: "25",
  spent: "17.75",
  events: [],
};
const run = {
  folder: "case",
  issuer: "Issuer",
  title: "Issuer credit view",
  period: "2026",
  asOf: "2026-11-17",
  pathway: "credit_snapshot",
  modules: {},
  record: { steps: [] },
  evidence: {
    sources: [],
    unused: [],
    unrecorded: [],
    noSourcesModules: [],
    handoffs: [],
    downloads: [],
    zip: null,
    record: { hashes: [], instructions: [], calls: [], cap: "25" },
  },
} as unknown as PublishedRun;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function showSpent(spent: string) {
  vi.stubGlobal("fetch", () => Promise.resolve(new Response(JSON.stringify({ ...record, spent }))));
  return render(<ReportRecord run={run} entries={[]} mode="live" />);
}

it.each(["17.75", "25.00"])(
  "omits the cap usage meter and USD figures from the run record (%s)",
  async (spent) => {
    const { container } = await showSpent(spent);
    await screen.findByText("Live provider");
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(container.textContent).not.toMatch(/Cap usage|At the cap|USD|17\.75|25\.00/);
  },
);
