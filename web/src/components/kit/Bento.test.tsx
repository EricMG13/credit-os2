import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { BentoCard, BentoGrid } from "./Bento";

afterEach(cleanup);

it("aligns bento cards to the start of each row so short cards do not stretch", () => {
  const { container, rerender } = render(
    <BentoGrid>
      <BentoCard size="metric" title="Leverage">
        2.90x
      </BentoCard>
    </BentoGrid>,
  );
  expect(container.firstElementChild).toHaveClass("grid", "grid-cols-12", "items-start");

  rerender(
    <BentoGrid label="Module figures" density="terminal">
      <BentoCard size="chart" title="Coverage" rows={4}>
        chart
      </BentoCard>
    </BentoGrid>,
  );
  expect(screen.getByRole("region", { name: "Module figures" })).toHaveClass(
    "grid",
    "grid-cols-12",
    "items-start",
  );
});
