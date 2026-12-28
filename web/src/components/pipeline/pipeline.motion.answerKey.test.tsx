import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { Pipeline } from "./Pipeline";

afterEach(cleanup);

it("gives every node box the pipeline-node class and the link no transition-colors", () => {
  const { container } = render(
    <Pipeline
      label="Modules"
      stages={[
        {
          name: "Financials",
          nodes: [
            { id: "CP-1", name: "Model", state: "running" },
            { id: "CP-2", name: "Ratios", state: "delivered", href: "/ratios" },
          ],
        },
      ]}
    />,
  );
  const nodes = [...container.querySelectorAll("[data-node]")];
  expect(nodes).toHaveLength(2);
  for (const n of nodes) expect(n).toHaveClass("pipeline-node");
  const a = container.querySelector("a[data-node]");
  expect(a).not.toBeNull();
  expect(a).not.toHaveClass("transition-colors");
});
