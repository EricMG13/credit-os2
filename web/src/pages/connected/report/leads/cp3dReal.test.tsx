// The whole replayed TDG CP-3D handoff, verbatim (fixtures/cp3d_tdg_replay.md): the module is not
// assessable, so the yield chart is not drawn; the page says so in the module's words.
import { readFileSync } from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry } from "../../publishedReport";
import { marketPage } from "./market.fixture";
import { sectionsOf } from "./markdown.fixture";
import { regionNamed } from "../regionQueries";

afterEach(cleanup);

function real(): OutputEntry {
  const markdown = readFileSync(
    path.resolve(import.meta.dirname, "fixtures", "cp3d_tdg_replay.md"),
    "utf8",
  );
  return {
    output: {
      module: "CP-3D",
      id: "run/CP-3D",
      label: "CP-3D",
      sha256: "h",
      href: "CP-3D.md",
      charts: [],
    },
    sections: sectionsOf(markdown),
    selected: true,
  };
}

it("says the yield chart is not drawn and why, in the module's words, for a module that is not assessable", () => {
  render(marketPage(real()));
  const tile = regionNamed("Yield against maturity"); // G-6
  expect(within(tile).getByText(/not drawn/i)).toBeVisible();
  expect(tile.textContent).toContain(
    "Not assessable: verified contemporaneous market observations are absent; the only quote sheet assigns its date for testing, so creditors cannot establish what TransDigm debt actually priced at the cutoff or whether a market dislocation existed.",
  );
  expect(tile.textContent.match(/not assessable/gi)).toHaveLength(1);
  expect(tile.querySelectorAll("[data-point]")).toHaveLength(0);
  const implied = regionNamed("Market-implied default"); // G-6
  expect(implied).toHaveTextContent("No model applied");
  expect(implied).toHaveTextContent("No approved default/loss horizon");
  expect(implied).toHaveTextContent("No supported recovery assumption or sensitivity bounds");
  fireEvent.click(
    within(implied).getByRole("button", { name: "Show sources for All quoted J/K/L/M/N entries" }),
  );
  const trace = screen.getByRole("dialog");
  expect(trace).toHaveTextContent("Recovery and horizon are missing, not zero.");
  expect(trace).toHaveTextContent(
    "Not applied: neither spread/LGD approximation nor discounted cash-flow model is justified",
  );
});

it("keeps the five transcribed records exact in the table and their original trace lines", () => {
  render(marketPage(real()));
  const tile = within(regionNamed("Yield against maturity")); // G-6
  fireEvent.click(tile.getByText("The table as written"));
  const expected = [
    ["J", "2031-02-28", "6.2", "247 bp three-year DM"],
    ["K", "2030-03-22", "5.9", "224 bp three-year DM"],
    ["L", "2032-01-20", "6.2", "250 bp three-year DM"],
    ["M", "2032-08-19", "6.2", "250 bp three-year DM"],
    ["N", "2033-02-10", "6.2", "248 bp three-year DM"],
  ] as const;
  for (const [instrument, ...cells] of expected) {
    const row = within(
      tile.getByRole("row", { name: new RegExp(`^TransDigm ${instrument} (?!/)`) }),
    );
    for (const name of cells) expect(row.getByRole("cell", { name })).toBeVisible();
  }
  fireEvent.click(tile.getByRole("button", { name: /sources for TransDigm L/ }));
  const trace = screen.getByRole("dialog");
  expect(trace).toHaveTextContent("Handoff line 46");
  expect(trace).toHaveTextContent(/TransDigm L \/ BL\d+/);
  expect(trace).toHaveTextContent(
    "Maturity reproduced from sheet, whereas annual report states 2032-01-19",
  );
  expect(trace).toHaveTextContent("TDG market quotes 2024-09-30.md");
});

it("keeps the yield slot when a blocked module wrote no yield chart", () => {
  const entry = real();
  entry.sections = entry.sections.filter(({ heading }) => !/^Chart data/.test(heading));
  render(marketPage(entry));
  const tile = regionNamed("Yield against maturity"); // G-6
  expect(within(tile).getByText(/not drawn/i)).toBeVisible();
  expect(within(tile).queryByText("The table as written")).toBeNull();
});
