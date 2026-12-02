// The whole replayed TDG CP-2H handoff, verbatim (fixtures/cp2h_tdg_replay.md), with the chart metadata
// the store publishes for it: the trigger chart table states a gap (reasons typed from the handoff).
import { readFileSync } from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry } from "../../publishedReport";
import { ratingsPage } from "./ratings.fixture";
import { sectionsOf } from "./markdown.fixture";
import { regionNamed } from "../regionQueries";

afterEach(cleanup);

function real(): OutputEntry {
  const markdown = readFileSync(
    path.resolve(import.meta.dirname, "fixtures", "cp2h_tdg_replay.md"),
    "utf8",
  );
  return {
    output: {
      module: "CP-2H",
      id: "run/CP-2H",
      label: "CP-2H",
      sha256: "h",
      href: "CP-2H.md",
      charts: [],
      chartGaps: [
        {
          title: "Rating triggers",
          table: 71,
          gap: "no agency trigger established; no agency threshold established; no agency-adjusted current metric established; no agency direction established",
        },
      ],
    },
    sections: sectionsOf(markdown),
    selected: true,
  };
}

it("keeps secondary facility labels available with no verified issuer rating inferred", () => {
  render(ratingsPage(real()));
  const register = within(regionNamed("Rating register")); // G-6
  const moodys = within(register.getByRole("region", { name: "Moody's" }));
  expect(moodys.getByText("Value not available")).toBeVisible();
  expect(moodys.queryByText("Ba3")).toBeNull();
  fireEvent.click(register.getByText("Other rating records"));
  expect(register.getAllByText("Ba3 / BB-")).toHaveLength(5);
  expect(register.getAllByText(/Secondary/)).toHaveLength(5);
  expect(register.getByText(/No issuer rating inferred/)).toBeVisible();
});

it("holds the exact written trigger gap in its source pane", () => {
  render(ratingsPage(real()));
  const trigger = within(regionNamed("Rating triggers")); // G-6
  expect(trigger.getByText("Value not available")).toBeVisible();
  expect(trigger.queryByRole("img")).toBeNull();
  expect(trigger.queryByText(/no agency threshold established/i)).toBeNull();
  fireEvent.click(trigger.getByRole("button", { name: /Sources/ }));
  expect(screen.getByRole("dialog")).toHaveTextContent(/no agency threshold established/i);
});
