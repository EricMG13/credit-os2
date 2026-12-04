/**
 * Audit S1.2 (E-LB-06, E-LB-07), answer key SPEC-targets.md `### LB-042` and `### LB-046`.
 * Expected texts are literals written from the SPEC, not from the code.
 */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ReportLibrary } from "../LibraryIndex";

function run(id: string, name: string, pathway: string, period: string) {
  return {
    catalogue: {
      id,
      name,
      issuer: name,
      title: "Assessment",
      date: "2025-03-31",
      period,
      metrics: {},
    },
    record: {
      folder: id,
      issuerKey: name,
      pathway,
      publicationVerified: true,
      publishedAt: "2025-04-01T00:00:00Z",
    },
  };
}

// Alpha: Full FY24 + Lite FY20. Bravo: Full FY23 only. Charlie: Full FY22 only.
const RUNS = [
  run("a1", "Alpha", "full_credit_assessment", "FY24"),
  run("a2", "Alpha", "lite_credit_assessment", "FY20"),
  run("b1", "Bravo", "full_credit_assessment", "FY23"),
  run("c1", "Charlie", "full_credit_assessment", "FY22"),
];
const BODY = {
  catalogue: { real: RUNS.map((r) => r.catalogue) },
  workspace: { runs: Object.fromEntries(RUNS.map((r) => [r.catalogue.id, r.record])) },
  rv: { desk: "not configured", issuers: {} },
};

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(800);
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json(BODY))),
  );
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
  cleanup();
});

const open = async (query: string) => {
  window.history.replaceState(null, "", `/?${query}`);
  render(<ReportLibrary />);
  await screen.findByRole("button", { name: /Period/ });
};

describe("E-LB-06 period choices follow the Pathway filter", () => {
  it("lists only the periods of the rows under the chosen pathway, none marked unavailable", async () => {
    await open("pathway=Lite+credit+assessment&period=FY20");
    const period = screen.getByRole("button", { name: /Period/ });
    expect(period).toHaveTextContent("FY20");
    expect(period).not.toHaveTextContent("(unavailable)");
    // Alpha's Lite run is FY20 and no other run is Lite: the list is exactly All and FY20.
    const pointer = { button: 0, pointerType: "mouse", pointerId: 1 };
    fireEvent.pointerDown(period, pointer);
    fireEvent.pointerUp(period, pointer);
    fireEvent.click(period);
    const listed = within(screen.getByRole("listbox"))
      .getAllByRole("option")
      .map((option) => option.textContent.trim());
    expect(listed).toEqual(["All", "FY20"]);
  });
  it("marks a held period that no row under the pathway carries", async () => {
    await open("pathway=Lite+credit+assessment&period=FY24");
    expect(screen.getByRole("button", { name: /Period/ })).toHaveTextContent("FY24 (unavailable)");
  });
});

describe("E-LB-07 no-match count is the issuers under the Pathway filter", () => {
  it("counts the issuers with a row under the pathway", async () => {
    await open("pathway=Lite+credit+assessment&q=zzz");
    expect(await screen.findByText(/returned 0 of 1 issuer\./)).toBeVisible();
  });
  it("counts every issuer when no pathway is chosen", async () => {
    await open("q=zzz");
    expect(await screen.findByText(/returned 0 of 3 issuers\./)).toBeVisible();
  });
});
