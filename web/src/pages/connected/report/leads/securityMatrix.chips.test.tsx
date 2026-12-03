import { readFileSync } from "node:fs";
import path from "node:path";
import { cleanup, render, screen } from "@testing-library/react";
import type { OutputEntry } from "../../publishedReport";
import { sectionsOf } from "./markdown.fixture";
import { afterEach, expect, it } from "vitest";
import { proofHandoff } from "./proof.fixture";
import { securityPage } from "./security.fixture";

afterEach(cleanup);

it("draws every chip's word inside a role-marked chip, as written", () => {
  render(securityPage(proofHandoff("CP-3")));
  for (const word of ["Requires More Work", "Neutral"])
    for (const el of screen.getAllByText(word, { exact: true }))
      expect(el.closest("[data-role]")).not.toBeNull();
});

function entryOf(markdown: string): OutputEntry {
  return {
    output: {
      module: "CP-3",
      id: "run/CP-3",
      label: "CP-3",
      sha256: "a".repeat(64),
      href: "CP-3.md",
    },
    sections: sectionsOf(markdown),
    selected: true,
  };
}

// The synthetic CP-3 handoff with the first row's RV and Bucket cells replaced.
const matrix = (rv: string, bucket: string) =>
  readFileSync(
    path.resolve(import.meta.dirname, "../../../../../../proof/handoffs/CP-3.md"),
    "utf8",
  ).replace(
    "| Fair | First lien; recovery not quantified | Neutral |",
    `| ${rv} | First lien; recovery not quantified | ${bucket} |`,
  );

it("strips a trailing source citation from the bucket and the RV word before role and text", () => {
  const { container } = render(
    securityPage(entryOf(matrix("Cheap (OM p.7)", "Requires More Work (OM p.12)"))),
  );
  const chips = screen
    .getAllByText("Requires More Work", { exact: true })
    .map((el) => el.closest("[data-role]"))
    .filter((el) => el !== null);
  expect(chips.length).toBeGreaterThan(0);
  for (const chip of chips) expect(chip).toHaveAttribute("data-role", "amber");
  expect(container.textContent).not.toContain("OM p.12");
  expect(container.textContent).not.toContain("OM p.7");
});

it("draws a stated-gap bucket as its gap word", () => {
  render(securityPage(entryOf(matrix("Fair", "Not supplied: no view written"))));
  const chips = screen
    .getAllByText("Not supplied", { exact: true })
    .map((el) => el.closest("[data-role]"))
    .filter((el) => el !== null);
  expect(chips.length).toBeGreaterThan(0);
});
