import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { proofHandoff } from "./proof.fixture";
import { securityPage } from "./security.fixture";

afterEach(cleanup);

// jsdom has no layout, so the 32 px target minimum is observed as `min-h-8`.
it("draws every Why trigger at the 32 px target minimum", () => {
  const { container } = render(securityPage(proofHandoff("CP-3")));
  const whys = Array.from(container.querySelectorAll("button[aria-expanded]")).filter((s) =>
    s.textContent.trim().startsWith("Why"),
  );
  expect(whys.length).toBeGreaterThan(0);
  for (const s of whys) {
    const cls = Array.from(s.classList);
    expect(cls).toContain("min-h-8");
    expect(cls.some((c) => c === "inline-flex" || c === "flex")).toBe(true);
    expect(cls).toContain("items-center");
    const sr = s.querySelectorAll(".sr-only")[0];
    expect(sr).toBeDefined();
    expect(sr?.textContent.trim()).toBeTruthy();
  }
});
