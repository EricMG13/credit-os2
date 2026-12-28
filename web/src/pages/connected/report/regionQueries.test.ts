import { render } from "@testing-library/react";
import { createElement } from "react";
import { describe, expect, it } from "vitest";

import { tileNamed } from "./regionQueries";

describe("tileNamed", () => {
  it("throws when the card has no tile headed with the name", () => {
    render(
      createElement(
        "section",
        { "aria-label": "Leverage" },
        createElement("p", null, "no tile here"),
      ),
    );
    expect(() => tileNamed("Leverage")).toThrow(/no tile headed Leverage/);
  });

  it("returns the tile when one is drawn inside the card", () => {
    render(
      createElement(
        "section",
        { "aria-label": "Leverage" },
        createElement(
          "div",
          { className: "cs-report-tile" },
          createElement("h3", null, "Leverage"),
        ),
      ),
    );
    expect(tileNamed("Leverage").className).toBe("cs-report-tile");
  });
});
