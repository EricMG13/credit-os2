import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { SectorRvReadiness } from "../api";
import { SectorRvBanner } from "./SectorRvBanner";

const book = {
  source_name: "SYNTHETIC.xlsx",
  observation_dates: ["2025-03-31"],
  classification: "formula_bearing",
} as const;

describe("Sector RV readiness", () => {
  it.each([
    ["formula_bearing", true, true, "public", "status", "Refresh runs automatically on Submit."],
    ["formula_bearing", false, true, "private", "alert", "Bloomberg refresh is not configured."],
    ["formula_bearing", true, true, "synthetic", "status", "This test case skips"],
    ["formula_bearing", true, false, "synthetic", "status", "This test case skips"],
    ["replay_fixture", true, true, "public", "alert", "Development replay."],
    ["replay_fixture", false, false, "synthetic", "status", "Development replay."],
  ] as const)(
    "shows %s configured=%s live=%s case=%s",
    (classification, configured, live, kind, role, text) => {
      const readiness: SectorRvReadiness = {
        refresh_configured: configured,
        workbooks: [{ ...book, classification, observation_dates: [...book.observation_dates] }],
      };
      render(<SectorRvBanner readiness={readiness} liveRun={live} caseKind={kind} />);
      const banner = screen.getByRole(role);
      expect(banner).toHaveTextContent(text);
      expect(banner).toHaveTextContent("Observation dates: 2025-03-31");
    },
  );

  it("U20-02 groups several workbooks under one title with every name and date", () => {
    const readiness: SectorRvReadiness = {
      refresh_configured: true,
      workbooks: [
        { ...book, observation_dates: ["2025-03-31"] },
        {
          ...book,
          source_name: "SYNTHETIC-2.xlsx",
          observation_dates: ["2025-06-30", "2025-07-31"],
        },
      ],
    };
    render(<SectorRvBanner readiness={readiness} liveRun caseKind="public" />);
    expect(screen.getAllByText("Sector relative value")).toHaveLength(1);
    for (const text of [
      "SYNTHETIC.xlsx",
      "SYNTHETIC-2.xlsx",
      "2025-03-31",
      "2025-06-30",
      "2025-07-31",
    ])
      expect(screen.getByText(text)).toBeVisible();
  });
});
