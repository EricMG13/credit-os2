// D-WRP3-002 (T-WRP3-007-E02). A module paragraph with a typed `Lead:` line that cites a source and
// a body that does not. The sentences are synthetic.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { RunContext } from "../library/parts/RunContext";
import { FindingParagraph } from "./ReportContent";

afterEach(cleanup);

describe("F-WRP3-007 ReportContent", () => {
  it("a lead that cites a source over a clean body leaves a pointer to Evidence", () => {
    const { container } = render(
      <RunContext.Provider value={{ traces: {}, open: () => undefined }}>
        <FindingParagraph
          block={{
            type: "text",
            line: 4,
            end: 5,
            text: "Lead: Cover is thin per filing.pdf p. 3.\nLiquidity remains adequate.",
          }}
          trace={null}
          href="#evidence"
        />
      </RunContext.Provider>,
    );
    expect(screen.getByText("Liquidity remains adequate.")).toBeVisible();
    // The source reference stays out of the narrative (AGENTS.md voice standard).
    expect(container.textContent).not.toContain("filing.pdf");
    const lead = screen.queryByText(/Cover is thin/);
    const link = screen.queryByRole("link", { name: "Read this passage in Evidence" });
    expect(lead ?? link, "the lead's words or a pointer to Evidence").not.toBeNull();
  });
});
