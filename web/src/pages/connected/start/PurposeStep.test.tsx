import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { PurposeCards } from "../../run/start/Purpose";
import { PATHWAY_QUESTIONS } from "./pathways";

afterEach(cleanup);

describe("Purpose cards", () => {
  it("states the question, duration and modules, and every question is a question", () => {
    for (const text of Object.values(PATHWAY_QUESTIONS)) expect(text.endsWith("?")).toBe(true);
    render(
      <PurposeCards
        label="Pathway"
        value="a"
        onChange={() => undefined}
        purposes={[
          {
            id: "a",
            title: "Alpha",
            description: "Q?",
            modules: "3 base modules",
            time: "~25 min",
          },
          { id: "b", title: "Beta", description: "R?", modules: "4 base modules" },
        ]}
      />,
    );
    const group = screen.getByRole("radiogroup", { name: "Pathway" });
    expect(within(group).getByRole("radio", { name: "Alpha" })).toBeChecked();
    expect(within(group).getByRole("radio", { name: "Beta" })).not.toBeChecked();
    const duration = screen.getByText("~25 min");
    expect(duration).toHaveClass("text-text-small-strong", "tabular-nums");
    expect(duration.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    expect(screen.getByText("4 base modules")).toHaveClass(
      "text-text-small-strong",
      "tabular-nums",
    );
  });
});
