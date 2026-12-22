import { render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { EvidenceReply } from "./apiV2";
import { WorkflowCards } from "./WorkflowCards";

it("reports the limited check when a retained run is available without reported gaps", () => {
  const evidence: EvidenceReply = {
    outcome: "use_run",
    label: "run",
    offers: ["use_run"],
    gaps: [],
    runFolder: "retained-run",
  };
  render(<WorkflowCards evidence={evidence} onAction={vi.fn()} />);

  const card = screen.getByRole("region", { name: "Evidence check" });
  expect(card).not.toHaveTextContent("Retained run covers this.");
  expect(
    within(card).getByText("Retained run available. No gaps reported for checked fields."),
  ).toBeVisible();
});
