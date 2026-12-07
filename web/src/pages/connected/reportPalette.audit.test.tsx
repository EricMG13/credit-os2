// Audit E-RP-01 (SPEC-targets.md RP-013): with a report open the palette never lists two options
// with the same visible label; the report's history item is "Run history" (href #history).
import { cleanup, configure, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, expect, it, vi } from "vitest";
import { ConnectedApp } from "./ConnectedApp";

// The first render of the whole reader can pass the 1 s default on a busy machine.
configure({ asyncUtilTimeout: 5000 });

// Load the lazily imported page module once, so no test waits on it inside its 5 s find.
beforeAll(() => import("./ReportLibrary"), 60000);

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const output = "northbridge-2026/outputs/CP-1.md";
const snapshot = {
  catalogue: {
    real: [
      {
        id: "northbridge-2026",
        name: "Northbridge",
        issuer: "Northbridge",
        date: "2026-10-31",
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
        pathway: "credit_snapshot",
        modules: { "CP-1": { outputs: [output], default: output } },
      },
    },
    outputs: {
      [output]: {
        id: output,
        run: "north",
        module: "CP-1",
        label: "Financial foundation",
        href: output,
        sha256: "digest",
        state: { established: true, declared: null },
      },
    },
    handoffs: { digest: [{ heading: "Findings", level: 2, line: 5, blocks: [] }] },
    models: [],
  },
  chips: {},
};

async function openPalette(query: string) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json(snapshot))),
  );
  window.history.replaceState(null, "", "/report/northbridge-2026#overview");
  render(<ConnectedApp path="/report/northbridge-2026" mode="synthetic" />);
  await screen.findByRole("navigation", { name: "Report sections" });
  fireEvent.click(
    screen.getByRole("button", {
      name: "Search issuers, watchlists, or metrics…, open command palette",
    }),
  );
  const palette = screen.getByRole("dialog", { name: "Command palette" });
  if (query) fireEvent.change(within(palette).getByRole("combobox"), { target: { value: query } });
  return palette;
}

it(
  "lists no two options with the same label, and labels the report item Run history",
  { timeout: 20000 },
  async () => {
    const palette = await openPalette("");
    const labels = within(palette)
      .getAllByRole("option")
      .map((option) => option.textContent);
    const history = within(palette).getByRole("option", { name: /Run history/ });
    expect(history.closest("a") ?? history.querySelector("a")).toHaveAttribute("href", "#history");
    expect(labels.filter((label) => label.startsWith("Runs")).length).toBeLessThanOrEqual(1);
    expect(labels).toEqual([...new Set(labels)]);
  },
);

it.each(["runs", "history", "earlier runs"])("finds Run history by %s", async (query) => {
  const palette = await openPalette(query);
  expect(within(palette).getByRole("option", { name: /Run history/ })).toBeVisible();
});
