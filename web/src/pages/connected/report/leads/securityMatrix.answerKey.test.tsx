import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { proofHandoff } from "./proof.fixture";
import { securityPage } from "./security.fixture";

afterEach(cleanup);

function drawn(word: string) {
  render(securityPage(proofHandoff("CP-3")));
  return screen.getAllByText(word, { exact: true });
}

it("draws Fair in grey", () => {
  for (const el of drawn("Fair"))
    expect(el.closest("[data-role]")).toHaveAttribute("data-role", "grey");
});
it("draws Unclear in amber", () => {
  for (const el of drawn("Unclear"))
    expect(el.closest("[data-role]")).toHaveAttribute("data-role", "amber");
});
it("draws Requires More Work in amber", () => {
  for (const el of drawn("Requires More Work"))
    expect(el.closest("[data-role]")).toHaveAttribute("data-role", "amber");
});
it("draws Neutral as an outline chip", () => {
  for (const el of drawn("Neutral"))
    expect(el.closest("[data-role]")).toHaveAttribute("data-role", "outline");
});
