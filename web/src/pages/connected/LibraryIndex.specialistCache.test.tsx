import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReportLibrary } from "./LibraryIndex";

// G-19: an opened row lists its runs with Changes and Deliverables links. It reads no report and
// draws no specialist finding, so the per-publication finding cache this file pinned is gone.

const run = (folder: string, publishedAt: string) => ({
  folder,
  issuer: "Acme",
  issuerKey: "acme",
  title: "Relative value",
  period: "FY2025",
  asOf: "2026-03-31",
  pathway: "relative_value",
  publicationVerified: true,
  publishedAt,
  modules: {},
});
const entry = (id: string, date: string) => ({
  id,
  issuer: "Acme",
  name: "Acme",
  title: "Relative value",
  date,
  period: "FY2025",
  sector: "Industrial",
  metrics: {},
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("lists an opened row's runs newest first with their Changes and Deliverables, and reads no report", async () => {
  const fetch = vi.fn(() =>
    Promise.resolve(
      Response.json({
        catalogue: { real: [entry("run-old", "2026-03-31"), entry("run-new", "2026-06-30")] },
        workspace: {
          runs: {
            old: run("run-old", "2026-04-01T00:00:00Z"),
            new: run("run-new", "2026-07-01T00:00:00Z"),
          },
        },
      }),
    ),
  );
  vi.stubGlobal("fetch", fetch);
  render(<ReportLibrary />);
  fireEvent.click(await screen.findByRole("button", { name: "Show runs of Acme" }));
  const runs = within(await screen.findByRole("list"));
  const items = runs.getAllByRole("listitem");
  expect(items).toHaveLength(2);
  expect(items[0]).toHaveTextContent("30 June 2026");
  expect(items[1]).toHaveTextContent("31 March 2026");
  expect(within(items[0] as HTMLElement).getByRole("link", { name: "Changes" })).toHaveAttribute(
    "href",
    "/report/run-new#changes",
  );
  expect(
    within(items[1] as HTMLElement).getByRole("link", { name: "Deliverables" }),
  ).toHaveAttribute("href", "/report/run-old#deliverables");
  // The page also reads the analyst-inputs capability exactly once (`/connected/context`).
  const calls: unknown[][] = fetch.mock.calls;
  expect(calls.filter(([url]) => url === "/connected/context")).toHaveLength(1);
  expect(calls.filter(([url]) => url !== "/connected/context")).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Hide runs of Acme" }));
  expect(screen.queryByRole("list")).toBeNull();
});
