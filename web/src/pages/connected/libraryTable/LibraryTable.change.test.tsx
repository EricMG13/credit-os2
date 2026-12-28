// R7b F2 (S2 spec 1.9.2, G-19): the Library's YoY badge is drawn in the reader's notation.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReportLibrary } from "../LibraryIndex";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

const body = {
  catalogue: {
    real: [
      {
        id: "run-001",
        name: "Alpha",
        issuer: "Alpha",
        title: "Lite credit assessment",
        date: "2025-03-31",
        sector: "",
        period: "FY24",
        metrics: {
          net_leverage: {
            value: "2.25",
            unit: "x",
            period: "FY24",
            prior: { value: "3.20", period: "FY23" },
            change: "-0.95",
          },
        },
      },
    ],
  },
  rv: {
    desk: "configured",
    issuers: { alpha: { sectorL1: "Technology", indexRating: "BB+ / BB" } },
  },
  workspace: {
    runs: {
      alpha: {
        folder: "run-001",
        issuerKey: "alpha",
        pathway: "lite_credit_assessment",
        publicationVerified: true,
        publishedAt: "2025-04-01T00:00:00Z",
      },
    },
  },
};

describe("the Library's change badge", () => {
  it("draws -0.95 with unit x as the reader's YoY text", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json(body))),
    );
    window.history.replaceState(null, "", "/?pathway=Lite+credit+assessment");
    render(<ReportLibrary />);
    const row = within(await screen.findByRole("row", { name: /Alpha/ }));
    expect(screen.getByText("Metric changes are YoY")).toBeVisible();
    expect(row.getByText("–0.95x")).toBeVisible();
    expect(
      row.getByRole("img", { name: "Net lev change, FY23 to FY24: –0.95x YoY, better" }),
    ).toBeVisible();
  });
});
