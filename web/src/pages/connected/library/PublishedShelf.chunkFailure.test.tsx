import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { resetIqCapabilityForTests } from "../iq/api";
import { ReportLibrary } from "../LibraryIndex";
import type * as PublishedShelfModule from "./PublishedShelf";

const state = vi.hoisted(() => ({ healthy: true }));
vi.mock("./PublishedShelf", async (importOriginal) => {
  if (!state.healthy) throw new Error("Failed to fetch dynamically imported module");
  return importOriginal<typeof PublishedShelfModule>();
});

const items = [
  {
    kind: "Credit Snapshot Edition",
    issuer: "Northbridge",
    author: "Jordan Lee",
    publishedAt: "2026-12-23",
    edition: "Edition 1",
    href: "/connected/deliverables/snapshot/1",
  },
] as const satisfies readonly PublishedShelfModule.PublishedItem[];

function stubLibrary(publishedItems?: readonly PublishedShelfModule.PublishedItem[]) {
  const fetch = vi.fn((url: RequestInfo | URL) => {
    if (url === "/connected/context") return Promise.resolve(Response.json({ iq_inputs: false }));
    if (url !== "/connected/library") return Promise.reject(new Error("Unexpected request"));
    return Promise.resolve(
      Response.json({
        catalogue: {
          real: [
            {
              id: "northbridge",
              name: "Northbridge",
              issuer: "Northbridge",
              title: "Lite credit assessment",
              date: "2026-12-22",
              period: "FY2026",
              metrics: {},
            },
          ],
        },
        workspace: { runs: {} },
        publishedItems,
      }),
    );
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

beforeEach(resetIqCapabilityForTests);

afterEach(() => {
  cleanup();
  state.healthy = true;
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("hides the shelf toggle when the Library response omits publications", async () => {
  stubLibrary();
  render(<ReportLibrary />);

  expect(await screen.findByRole("rowheader", { name: /Northbridge/ })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Published deliverables" })).toBeNull();
});

it("retries a failed shelf chunk without refetching the Library data", async () => {
  const fetch = stubLibrary(items);
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  state.healthy = false;
  render(<ReportLibrary />);

  const toggle = await screen.findByRole("button", { name: "Published deliverables" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("list", { name: "Published deliverables" })).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(2);

  fireEvent.click(toggle);
  expect(await screen.findByRole("alert")).toHaveTextContent("This section could not be loaded.");
  expect(screen.getByRole("rowheader", { name: /Northbridge/ })).toBeVisible();
  state.healthy = true;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("list", { name: "Published deliverables" })).toBeVisible();
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  fireEvent.click(toggle);
  expect(screen.queryByRole("list", { name: "Published deliverables" })).toBeNull();
  expect(fetch.mock.calls.map(([url]) => url)).toEqual([
    "/connected/library",
    "/connected/context",
  ]);
});
