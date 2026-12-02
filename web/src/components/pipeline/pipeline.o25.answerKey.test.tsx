import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { Timeline } from "@/components/timeline/Timeline";
import { Pipeline } from "./Pipeline";

afterEach(cleanup);

// O-25 (G-27): an action-tone mark is drawn in pastel blue ink, never as text-action.
it("draws a Pipeline step of action tone with text-pastel-blue-ink and no text-action", () => {
  const { container } = render(
    <Pipeline
      label="Modules"
      stages={[{ name: "Financials", nodes: [{ id: "CP-1", name: "Model", state: "running" }] }]}
    />,
  );
  expect(container.querySelector(".text-pastel-blue-ink")).not.toBeNull();
  expect(container.querySelector(".text-action")).toBeNull();
});

it("draws a Timeline item of action tone with text-pastel-blue-ink and no text-action", () => {
  const { container } = render(
    <Timeline items={[{ date: "15 Mar 2025", title: "Call", state: "Next" }]} />,
  );
  expect(container.querySelector(".text-pastel-blue-ink")).not.toBeNull();
  expect(container.querySelector(".text-action")).toBeNull();
});
