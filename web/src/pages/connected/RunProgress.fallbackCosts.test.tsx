// The loading fallback hides "Spend, loading" and a failed read hides "Spend is not known" without an Admin.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RunProgress } from "./RunProgress";
import { AdminCosts } from "./costVisibility.testWrapper";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const pending = () => vi.stubGlobal("fetch", () => new Promise<Response>(() => undefined));
const failing = () =>
  vi.stubGlobal("fetch", () => Promise.resolve(new Response("x", { status: 500 })));

it("non-admin loading: no spend section", async () => {
  pending();
  render(<RunProgress id="r1" mode="live" />);
  await screen.findByLabelText("Pipeline, loading");
  expect(screen.queryByLabelText("Spend, loading")).toBeNull();
});
it("admin loading: spend section", async () => {
  pending();
  render(
    <AdminCosts>
      <RunProgress id="r1" mode="live" />
    </AdminCosts>,
  );
  expect(await screen.findByLabelText("Spend, loading")).toBeTruthy();
});
it("non-admin failed read: no 'Spend is not known'", async () => {
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  failing();
  const { container } = render(<RunProgress id="r1" mode="live" />);
  await new Promise((r) => setTimeout(r, 200));
  expect(container.textContent).not.toContain("Spend is not known");
});
