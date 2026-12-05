// A table card already spans the full row (§1.9.7), so an Expand control widens nothing, and its
// top-right button covered the Forward model's "All" case chip: a click there expanded the card.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { BentoCard } from "@/components/kit/Bento";
import { northbridge, renderModulePage } from "./answerKey.fixture";

afterEach(cleanup);

it("offers no expand control on a table card, even when marked expandable", () => {
  render(
    <BentoCard size="table" title="Forward model" expandable>
      grid
    </BentoCard>,
  );
  expect(screen.getByRole("region", { name: "Forward model" })).toBeInTheDocument();
  expect(screen.queryByRole("button")).toBeNull();
});

it("draws the Forward model page's case chips with no Expand button on their card", () => {
  renderModulePage("CP-2G", "Forward model", northbridge("CP-2G"));
  // The card keeps its region name; the lead inside it may draw a region of the same name.
  expect(screen.getAllByRole("region", { name: "Forward model" })).not.toHaveLength(0);
  expect(screen.getByRole("radio", { name: "All" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Expand Forward model" })).toBeNull();
});
