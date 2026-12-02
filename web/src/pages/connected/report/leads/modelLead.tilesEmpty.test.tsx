// §1.9.6: no forecast tile qualifies, so no grid is drawn. Written values: proof/handoffs/CP-2G.md.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { dropTable } from "./fixtures/mutations";
import { leadProps } from "./lead.fixture";
import { ModelLead } from "./modelLead";
import { proofHandoff } from "./proof.fixture";

afterEach(cleanup);

it("draws no empty tile grid when the handoff writes no Base-case forecast ratio", () => {
  const { container } = render(
    <ModelLead {...leadProps(dropTable(proofHandoff("CP-2G"), "Coverage data"))} />,
  );
  expect(screen.queryByText(/Net leverage, highest forecast year/)).toBeNull();
  expect(container.querySelector(".grid-cols-3")).toBeNull();
});

it("still draws its three tiles when the handoff writes them", () => {
  const { container } = render(<ModelLead {...leadProps(proofHandoff("CP-2G"))} />);
  expect(container.querySelector(".grid-cols-3")?.children).toHaveLength(3);
});
