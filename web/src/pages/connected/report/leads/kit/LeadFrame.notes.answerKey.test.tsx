// Answer key S2 T7: a figure's basis notes ("Synthetic." and the like) are not a footer list under
// the card. With the source pane they sit in the opened dialog. Without a pane, where the note
// goes is the implementer's report item; this key only fixes that it is not the card footer.
// Retained TransDigm CP-1 entry (outdated evidence; shape only).
import { fireEvent, render, screen, within } from "@testing-library/react";
import { cp1Entry, leadProps } from "../fixtures/load";
import { FigureTile } from "./LeadFrame";

const NOTE = "Synthetic.";

function tile(sourcePane: boolean) {
  render(
    <FigureTile
      sourcePane={sourcePane}
      props={leadProps(cp1Entry())}
      span={6}
      label="Leverage"
      title="Leverage"
      kicker="x"
      source="leverage"
      notes={[NOTE]}
    >
      <svg role="img" aria-label="Leverage by period" />
    </FigureTile>,
  );
  return screen.getByRole("region", { name: "Leverage" });
}

describe("figure notes (T7)", () => {
  it("with the pane: hidden on the card, visible in the opened dialog", () => {
    const card = tile(true);
    expect(within(card).queryByText(NOTE)).toBeNull();
    fireEvent.click(within(card).getByRole("button", { name: /Sources|View source/ }));
    expect(within(screen.getByRole("dialog")).getByText(NOTE)).toBeVisible();
  });

  it("without the pane: not a footer list on the card", () => {
    const card = tile(false);
    expect(card.querySelector("ul.border-t")).toBeNull();
    expect(within(card).queryByText(NOTE)).toBeNull();
  });
});
