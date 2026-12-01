import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry } from "../../publishedReport";
import { Modules } from "../Modules";
import { entry, section, table } from "../overview/rows.fixture";
import { leadProps } from "./fixtures/load";

afterEach(cleanup);

function credit(sections: OutputEntry["sections"]) {
  const output = entry("CP-2", [], sections);
  const { run, snapshot, view } = leadProps(output);
  render(
    <Modules
      run={run}
      snapshot={{ ...snapshot, chips: {} }}
      module="CP-2"
      view={{
        ...view,
        modules: [
          { id: "CP-2", name: "Fundamental credit", state: "Delivered", outputs: [output] },
        ],
      }}
    />,
  );
}

const found = { heading: "Findings", level: 2, line: 1, blocks: [] };

function passage(heading: string, line: number, text: string): OutputEntry["sections"][number] {
  return {
    heading,
    level: 3,
    line,
    blocks: [{ type: "text", line: line + 1, end: line + 1, text }],
  };
}

it("preserves published ranks and leaves repeated or unwritten ranks open", () => {
  credit([
    found,
    section(
      "cp2.cp_model_strengths_weaknesses",
      10,
      table(
        11,
        [
          "direction",
          "rank",
          "label",
          "mechanism",
          "evidence_ids",
          "status",
          "source_id",
          "source_locator",
          "as_of",
          "Source",
          "Figure",
          "Credit effect",
        ],
        [
          [
            "STRENGTH",
            "2",
            "Known rank",
            "Repeat demand",
            "M2",
            "READY",
            "annual.txt",
            "p. 4",
            "2024-09-30",
            "annual.txt",
            "3.29x",
            "Supports servicing",
          ],
          ["STRENGTH", "3", "Conflicting rank A", "", "M3", "READY", "", "", ""],
          ["STRENGTH", "3", "Conflicting rank B", "", "M4", "READY", "", "", ""],
        ],
      ),
    ),
  ]);
  const strengths = within(screen.getByRole("list", { name: "Strengths" }));
  const rows = strengths.getAllByRole("listitem");
  expect(rows[0]).toHaveTextContent("#1–");
  expect(rows[1]).toHaveTextContent("#2Known rank");
  expect(rows[1]).toHaveTextContent("Credit effectSupports servicing");
  const known = strengths.getByText("Known rank").closest("li");
  if (!known) throw new Error("Ranked item is missing");
  expect(within(known).getByRole("link", { name: "Source for Known rank: 3.29x" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-13$/),
  );
  expect(rows[2]).toHaveTextContent("#3–");
  expect(strengths.queryByText("Conflicting rank A")).toBeNull();
});

it("keeps unranked prose and leaves missing outlook horizons in place", () => {
  credit([
    found,
    passage("Strengths and weaknesses", 8, "A located finding."),
    passage(
      "Key findings",
      11,
      "The synthetic issuer's cover is thin at 3.1x.\nBasis: annual.txt, page 2",
    ),
    passage(
      "Outlook and qualitative downside",
      15,
      "Over the next 12 months to 24 months, funding matters.",
    ),
  ]);
  const ranks = within(screen.getByRole("region", { name: "Ranked strengths and weaknesses" }));
  fireEvent.click(ranks.getByText("Unranked findings"));
  expect(ranks.getByText("A located finding.")).toBeVisible();
  const outlook = within(screen.getByRole("region", { name: "Outlook" }));
  const near = within(outlook.getByRole("region", { name: "12–24m" }));
  fireEvent.click(near.getByText("Read the outlook"));
  expect(near.getByText("Over the next 12 months to 24 months, funding matters.")).toBeVisible();
  expect(within(outlook.getByRole("region", { name: "3–5y" })).getByText("–")).toBeVisible();
  expect(document.querySelectorAll("[id^=module-slot-]")).toHaveLength(4);
});

it("keeps the template with gaps when the module states it could not assess the issuer", () => {
  credit([
    found,
    passage("Bottom line", 3, "Not assessable: the issuer files were not supplied."),
    passage(
      "Outlook and qualitative downside",
      15,
      "Over the next 12 months to 24 months, an older draft expected stable funding.",
    ),
  ]);
  expect(document.querySelectorAll("[id^=module-slot-]")).toHaveLength(4);
  const outlook = within(screen.getByRole("region", { name: "Outlook" }));
  expect(outlook.getByText("–")).toBeVisible();
  expect(outlook.queryByText(/older draft/)).toBeNull();
});
