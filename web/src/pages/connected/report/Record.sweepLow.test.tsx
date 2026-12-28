import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { OutputEntry, PublishedRun } from "../publishedReport";
import { ReportRecord } from "./Record";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("offers Try again beside an unreachable run record, and a retry clears the error", async () => {
  const fetchMock = vi
    .fn()
    .mockRejectedValueOnce(new TypeError("Failed to fetch"))
    .mockResolvedValue(Response.json({ id: "case", status: "finished", events: [] }));
  vi.stubGlobal("fetch", fetchMock);
  render(
    <ReportRecord
      run={
        {
          folder: "case",
          evidence: { record: { hashes: [], instructions: [], calls: [], cap: null } },
        } as unknown as PublishedRun
      }
      entries={[] as OutputEntry[]}
      mode="synthetic"
    />,
  );
  expect(await screen.findByText(/The service cannot be reached/u)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await vi.waitFor(() => {
    expect(screen.queryByText(/The service cannot be reached/u)).toBeNull();
  });
});
