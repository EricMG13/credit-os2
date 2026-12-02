// Answer key T6 (Northbridge proof handoff CP-2G): "Open the forecast" is a secondary button, not a text link.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { leadProps } from "./lead.fixture";
import { ModelLead } from "./modelLead";
import { proofHandoff } from "./proof.fixture";

afterEach(cleanup);

it("Open the forecast links to #forecast and is drawn as a secondary button at least 32 px tall", () => {
  render(<ModelLead {...leadProps(proofHandoff("CP-2G"))} />);
  const link = screen.getByRole("link", { name: "Open the forecast" });
  expect(link).toHaveAttribute("href", "#forecast");
  expect(link.className).toMatch(/(^|\s)(min-h-8|h-8|h-9|h-10)(\s|$)/);
  expect(link).toHaveClass("border");
  expect(link).not.toHaveClass("underline");
});
